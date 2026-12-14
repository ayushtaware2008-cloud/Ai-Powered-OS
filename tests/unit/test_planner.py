import pytest
import time
from pydantic import ValidationError
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, ReadTextFileTool
from src.ai.llm.factory import get_llm_client
from src.intent.engine import IntentEngine
from src.planner.models import TaskPlan, PlanStep, PlanStatus, StepStatus
from src.planner.validator import PlanValidator, PlanValidationException
from src.planner.executor import PlanExecutor

@pytest.fixture
def plan_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    old_provider = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    
    from src.core.database.db import DatabaseManager
    db = DatabaseManager()
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM executions")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM memory_items")

    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    engine = SecurityEngine(policy, db)
    registry = ToolRegistry(engine)
    
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(ReadTextFileTool())
    
    llm_client = get_llm_client()
    intent_engine = IntentEngine(llm_client, registry)
    validator = PlanValidator(registry, engine)
    executor = PlanExecutor(registry, validator)
    
    yield intent_engine, executor, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace
    settings.LLM_PROVIDER = old_provider

def test_generate_and_execute_valid_plan(plan_env):
    intent_engine, executor, tmp_path = plan_env
    
    plan = intent_engine.generate_plan("java project structure")
    assert plan.objective == "Create Java project structure"
    
    executor.prepare_plan(plan)
    assert plan.status == PlanStatus.AWAITING_APPROVAL
    
    executor.approve_plan(plan)
    assert plan.status == PlanStatus.APPROVED
    
    executor.execute_plan(plan)
    assert plan.status == PlanStatus.COMPLETED
    assert (tmp_path / "JavaProject").is_dir()
    assert (tmp_path / "JavaProject" / "src").is_dir()
    assert (tmp_path / "JavaProject" / "tests").is_dir()

def test_validation_empty_plan(plan_env):
    _, executor, _ = plan_env
    empty_plan = TaskPlan(
        plan_id="PLAN-EMPTY",
        request_id="REQ-EMPTY",
        objective="Empty",
        steps=[],
        created_at=time.time()
    )
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(empty_plan)
    assert "Plan cannot be empty" in str(exc.value)

def test_validation_oversized_plan(plan_env):
    intent_engine, executor, _ = plan_env
    plan = intent_engine.generate_plan("huge plan")
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "exceeds maximum allowed limit" in str(exc.value)

def test_validation_duplicate_step_ids(plan_env):
    intent_engine, executor, _ = plan_env
    plan = intent_engine.generate_plan("duplicate step ids")
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "Duplicate step_id" in str(exc.value)

def test_validation_circular_dependency(plan_env):
    intent_engine, executor, _ = plan_env
    plan = intent_engine.generate_plan("circular plan")
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "Circular dependency detected" in str(exc.value)

def test_validation_unknown_tool(plan_env):
    intent_engine, executor, _ = plan_env
    plan = intent_engine.generate_plan("invalid tool")
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "unknown tool" in str(exc.value)

def test_execution_failure_stops_downstream_steps(plan_env, tmp_path):
    _, executor, _ = plan_env
    
    # Step 2 depends on Step 1. Step 1 fails because of invalid directory arguments (empty path)
    plan = TaskPlan(
        plan_id="PLAN-FAIL",
        request_id="REQ-FAIL",
        objective="Failure propagation test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Invalid read",
                tool_name="filesystem.read_text_file",
                arguments={"path": "non_existent.txt"}, # Fails with FileNotFoundError
                depends_on=[]
            ),
            PlanStep(
                step_id="step2",
                sequence=2,
                description="Dependent step",
                tool_name="filesystem.create_directory",
                arguments={"path": "JavaProject/src"},
                depends_on=["step1"]
            )
        ],
        created_at=time.time()
    )
    
    executor.prepare_plan(plan)
    if plan.status == PlanStatus.AWAITING_APPROVAL:
        executor.approve_plan(plan)
    executor.execute_plan(plan)
    
    assert plan.status == PlanStatus.FAILED
    assert plan.steps[0].status == StepStatus.FAILED
    assert plan.steps[1].status == StepStatus.SKIPPED

def test_plan_approval_states(plan_env):
    _, executor, _ = plan_env
    
    # Simulate a plan with risk level higher than LOW (e.g. MEDIUM risk tool like directory creation,
    # but we will manually trigger manual approval by setting PLAN_AUTO_EXECUTE_LOW_RISK to False)
    old_auto = settings.PLAN_AUTO_EXECUTE_LOW_RISK
    settings.PLAN_AUTO_EXECUTE_LOW_RISK = False
    
    plan = TaskPlan(
        plan_id="PLAN-APP",
        request_id="REQ-APP",
        objective="Approval test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Safe step",
                tool_name="filesystem.create_directory",
                arguments={"path": "safe_dir"},
                depends_on=[]
            )
        ],
        created_at=time.time()
    )
    
    executor.prepare_plan(plan)
    assert plan.status == PlanStatus.AWAITING_APPROVAL
    
    # Cannot execute yet
    with pytest.raises(ValueError):
        executor.execute_plan(plan)
        
    # Approve plan
    executor.approve_plan(plan)
    assert plan.status == PlanStatus.APPROVED
    
    executor.execute_plan(plan)
    assert plan.status == PlanStatus.COMPLETED
    
    settings.PLAN_AUTO_EXECUTE_LOW_RISK = old_auto

def test_step_failure_triggers_audited_rollback(plan_env, tmp_path):
    _, executor, _ = plan_env
    from src.tools.filesystem import CreateTextFileTool

    executor.registry.register_tool(CreateTextFileTool())

    plan = TaskPlan(
        plan_id="PLAN-RB",
        request_id="REQ-RB",
        objective="Create file then fail on missing read",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Create temp file",
                tool_name="filesystem.create_text_file",
                arguments={"path": "rollback_me.txt", "content": "temp"},
                depends_on=[]
            ),
            PlanStep(
                step_id="step2",
                sequence=2,
                description="Read missing file",
                tool_name="filesystem.read_text_file",
                arguments={"path": "does_not_exist.txt"},
                depends_on=["step1"]
            ),
        ],
        created_at=time.time()
    )

    executor.prepare_plan(plan)
    executor.approve_plan(plan)
    executor.execute_plan(plan)

    assert plan.status == PlanStatus.FAILED
    assert not (tmp_path / "rollback_me.txt").exists()

    events = executor.registry.security_engine.db.execute_read(
        "SELECT event_type FROM events WHERE plan_id = ? ORDER BY timestamp ASC",
        (plan.plan_id,)
    )
    event_types = [e["event_type"] for e in events]
    assert "STEP_ROLLED_BACK" in event_types
