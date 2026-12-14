import shutil
from pathlib import Path
import pytest
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import (
    CreateDirectoryTool,
    CreateTextFileTool,
    ReadTextFileTool,
    ListDirectoryTool
)
from src.ai.llm.mock import MockLLMClient
from src.intent.engine import IntentEngine
from src.planner.validator import PlanValidator
from src.planner.executor import PlanExecutor
from src.memory.service import MemoryService
from src.memory.context import ContextService
from src.agents.registry import AgentRegistry
from src.agents.supervisor import AIOSSupervisor
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent
from src.agents.research import ResearchAgent
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType
from src.core.task import TaskService, TaskStatus, TaskApprovalStatus

@pytest.fixture
def clean_workspace():
    ws = settings.resolved_workspace
    demo_dir = ws / "DemoProject"
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)
    yield ws
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)

@pytest.fixture
def e2e_stack(clean_workspace):
    db_manager = DatabaseManager()
    # Clean DB state
    db_manager.execute_write("DELETE FROM tasks")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM executions")

    memory_service = MemoryService(db_manager)
    context_service = ContextService(memory_service)

    policy = PermissionPolicy(
        allowed_permissions=[
            PermissionType.FILESYSTEM_READ,
            PermissionType.FILESYSTEM_WRITE,
            PermissionType.SYSTEM_INFO,
            PermissionType.SYSTEM_CONTROL
        ],
        max_allowed_risk=RiskLevel.HIGH
    )
    security_engine = SecurityEngine(policy, db_manager)
    registry = ToolRegistry(security_engine)

    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(ListDirectoryTool())

    llm = MockLLMClient()
    intent_engine = IntentEngine(llm, registry)
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)

    agent_registry = AgentRegistry()
    agent_registry.register_agent(CodingAgent(llm))
    agent_registry.register_agent(SystemAgent(llm))
    agent_registry.register_agent(ResearchAgent(llm))

    supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db_manager)

    router = UnifiedIntentRouter(
        llm_client=llm,
        tool_registry=registry,
        agent_registry=agent_registry,
        context_service=context_service,
        supervisor=supervisor,
        plan_executor=executor,
        intent_engine=intent_engine
    )

    task_service = TaskService(
        db_manager=db_manager,
        router=router,
        supervisor=supervisor,
        intent_engine=intent_engine,
        plan_validator=validator,
        plan_executor=executor,
        tool_registry=registry,
        security_engine=security_engine,
        context_service=context_service
    )

    return {
        "task_service": task_service,
        "db": db_manager,
        "workspace": clean_workspace,
        "registry": registry
    }

def test_reference_scenario_full_lifecycle(e2e_stack):
    """E2E Test of the Reference Scenario:
    
    User says:
    'Create a project called DemoProject in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created.'
    """
    task_service: TaskService = e2e_stack["task_service"]
    db: DatabaseManager = e2e_stack["db"]
    workspace: Path = e2e_stack["workspace"]

    user_query = "Create a project called DemoProject in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."

    # 1. Initiate task
    task = task_service.create_task(user_query)

    # 2. Verify Intent & Routing
    assert task.task_id.startswith("TASK-")
    assert task.intent_type == IntentType.SINGLE_AGENT_TASK
    assert "coding_agent" in task.selected_agents

    # 3. Verify Plan Generation & Security Assessment
    assert task.plan_id is not None
    assert task.plan is not None
    assert len(task.plan.steps) == 3
    assert task.risk_level == RiskLevel.LOW

    # 4. Verify Approval Gating: Because mutating filesystem operations are present,
    # the task must PAUSE in AWAITING_APPROVAL before touching the OS.
    assert task.status == TaskStatus.AWAITING_APPROVAL
    assert task.approval_status == TaskApprovalStatus.PENDING

    # Verify no files were created yet before approval
    demo_dir = workspace / "DemoProject"
    readme_file = demo_dir / "README.md"
    config_file = demo_dir / "config.json"
    assert not demo_dir.exists()
    assert not readme_file.exists()
    assert not config_file.exists()

    # 5. Check Audit Log records APPROVAL_REQUESTED
    audit_events = task_service.get_task_audit_log(task.task_id)
    event_types = [e["event_type"] for e in audit_events]
    assert "TASK_RECEIVED" in event_types
    assert "INTENT_DETERMINED" in event_types
    assert "APPROVAL_REQUESTED" in event_types

    # 6. Approve the task to resume controlled execution
    approved_task = task_service.approve_task(task.task_id, reason="User approved via UI/CLI")

    # 7. Verify Task Completion
    assert approved_task.status == TaskStatus.COMPLETED
    assert approved_task.approval_status == TaskApprovalStatus.APPROVED
    assert approved_task.execution_progress == 1.0

    # 8. Verify Actual Filesystem State on Windows Disk
    assert demo_dir.exists() and demo_dir.is_dir()
    assert readme_file.exists() and readme_file.is_file()
    assert config_file.exists() and config_file.is_file()
    assert "# DemoProject" in readme_file.read_text(encoding="utf-8")
    assert "DemoProject" in config_file.read_text(encoding="utf-8")

    # 9. Verify ActionVerifier results in Task
    assert approved_task.verification_result is not None
    assert approved_task.verification_result["verified"] is True
    assert len(approved_task.verification_result["successful_steps"]) == 3

    # 10. Verify Full Tamper-Evident Audit Event Trail
    final_audit = task_service.get_task_audit_log(task.task_id)
    final_event_types = [e["event_type"] for e in final_audit]
    assert "APPROVAL_GRANTED" in final_event_types
    assert "TASK_EXECUTION_STARTED" in final_event_types
    assert "STEP_STARTED" in final_event_types
    assert "ACTION_VERIFIED" in final_event_types
    assert "STEP_COMPLETED" in final_event_types
    assert "TASK_VERIFIED" in final_event_types
    assert "TASK_COMPLETED" in final_event_types

    # 11. Verify SQLite Persistence
    persisted_task = task_service.get_task(task.task_id)
    assert persisted_task is not None
    assert persisted_task.status == TaskStatus.COMPLETED
    assert persisted_task.completed_at is not None
