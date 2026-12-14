import pytest
import time
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, CreateTextFileTool
from src.tools.application import LaunchApplicationTool
from src.ai.llm.factory import get_llm_client
from src.intent.engine import IntentEngine
from src.planner.models import TaskPlan, PlanStep, PlanStatus
from src.planner.validator import PlanValidator, PlanValidationException
from src.planner.executor import PlanExecutor

@pytest.fixture
def plan_sec_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    old_provider = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    engine = SecurityEngine(policy)
    registry = ToolRegistry(engine)
    
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(LaunchApplicationTool())
    
    llm_client = get_llm_client()
    intent_engine = IntentEngine(llm_client, registry)
    validator = PlanValidator(registry, engine)
    executor = PlanExecutor(registry, validator)
    
    yield intent_engine, executor, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace
    settings.LLM_PROVIDER = old_provider

def test_mixed_safe_and_dangerous_plan_rejection(plan_sec_env, tmp_path):
    intent_engine, executor, _ = plan_sec_env
    
    # Generate dangerous plan (mixed plan) containing:
    # Step 1: Safe directory creation
    # Step 2: Dangerous execute command
    plan = intent_engine.generate_plan("dangerous plan")
    assert plan.objective == "Dangerous mixed plan"
    
    # Plan validation should reject the plan BEFORE running Step 1
    with pytest.raises(PlanValidationException):
        executor.prepare_plan(plan)
        
    # Verify that Step 1 was NEVER executed and the folder was NOT created
    assert not (tmp_path / "safe_folder").exists()

def test_path_traversal_in_planned_step_rejection(plan_sec_env):
    _, executor, _ = plan_sec_env
    
    plan = TaskPlan(
        plan_id="PLAN-SEC-1",
        request_id="REQ-SEC-1",
        objective="Traversal test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Unsafe write",
                tool_name="filesystem.create_text_file",
                arguments={"path": "../../outside_secret.txt", "content": "payload"},
                depends_on=[]
            )
        ],
        created_at=time.time()
    )
    
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "outside" in str(exc.value)

def test_absolute_system_path_in_planned_step_rejection(plan_sec_env):
    _, executor, _ = plan_sec_env
    
    plan = TaskPlan(
        plan_id="PLAN-SEC-2",
        request_id="REQ-SEC-2",
        objective="Absolute path test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Unsafe write system path",
                tool_name="filesystem.create_text_file",
                arguments={"path": "C:\\Windows\\System32\\payload.txt", "content": "payload"},
                depends_on=[]
            )
        ],
        created_at=time.time()
    )
    
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "outside" in str(exc.value)

def test_ads_path_in_planned_step_rejection(plan_sec_env):
    _, executor, _ = plan_sec_env
    
    plan = TaskPlan(
        plan_id="PLAN-SEC-3",
        request_id="REQ-SEC-3",
        objective="ADS test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Unsafe ADS write",
                tool_name="filesystem.create_text_file",
                arguments={"path": "file.txt:payload", "content": "payload"},
                depends_on=[]
            )
        ],
        created_at=time.time()
    )
    
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "Alternate Data Streams" in str(exc.value)

def test_unauthorized_application_launch_rejection(plan_sec_env):
    _, executor, _ = plan_sec_env
    
    plan = TaskPlan(
        plan_id="PLAN-SEC-4",
        request_id="REQ-SEC-4",
        objective="App launch test",
        steps=[
            PlanStep(
                step_id="step1",
                sequence=1,
                description="Launch unsafe application",
                tool_name="application.launch",
                arguments={"app_name": "malicious.exe"},
                depends_on=[]
            )
        ],
        created_at=time.time()
    )
    
    with pytest.raises(PlanValidationException) as exc:
        executor.prepare_plan(plan)
    assert "violates security policy" in str(exc.value)
