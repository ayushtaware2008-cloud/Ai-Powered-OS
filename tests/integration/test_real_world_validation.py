import pytest
import shutil
from pathlib import Path
from fastapi.testclient import TestClient

from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, CreateTextFileTool, ReadTextFileTool, ListDirectoryTool
from src.windows_actions import DeleteFileTool
from src.tools.system import GetCpuUsageTool, GetMemoryUsageTool, GetDiskUsageTool
from src.windows_intelligence import GetSystemHealthTool
from src.ai.llm.mock import MockLLMClient
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.planner.validator import PlanValidator
from src.planner.executor import PlanExecutor
from src.memory.service import MemoryService
from src.memory.context import ContextService
from src.agents.registry import AgentRegistry
from src.agents.supervisor import AIOSSupervisor
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent
from src.agents.research import ResearchAgent
from src.agents.workflow import WorkflowEngine
from src.core.task import TaskService, TaskStatus, TaskApprovalStatus
from src.api.server import app

@pytest.fixture
def test_env(tmp_path, monkeypatch):
    """Setup an isolated workspace and database for validation."""
    test_workspace = tmp_path / "workspace"
    test_workspace.mkdir(parents=True, exist_ok=True)
    test_db_dir = test_workspace / ".aios_data"
    test_db_dir.mkdir(parents=True, exist_ok=True)
    test_db_path = test_db_dir / "test_aios.db"

    monkeypatch.setattr(settings, "APPROVED_WORKSPACE_DIR", test_workspace)
    monkeypatch.setattr(settings, "AIOS_DATA_DIR", test_db_dir)
    monkeypatch.setattr(settings, "AIOS_DB_PATH", test_db_path)

    db = DatabaseManager(test_db_path)
    policy = PermissionPolicy(
        allowed_permissions=[
            PermissionType.FILESYSTEM_READ,
            PermissionType.FILESYSTEM_WRITE,
            PermissionType.SYSTEM_INFO
        ],
        max_allowed_risk=RiskLevel.HIGH
    )
    security_engine = SecurityEngine(policy, db)
    registry = ToolRegistry(security_engine)
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(ListDirectoryTool())
    registry.register_tool(DeleteFileTool())
    registry.register_tool(GetSystemHealthTool())
    registry.register_tool(GetCpuUsageTool())

    llm = MockLLMClient()
    intent_engine = IntentEngine(llm, registry)
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)

    memory_service = MemoryService(db)
    context_service = ContextService(memory_service)
    agent_registry = AgentRegistry()
    agent_registry.register_agent(CodingAgent(llm))
    agent_registry.register_agent(SystemAgent(llm))
    agent_registry.register_agent(ResearchAgent(llm))

    supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db)
    workflow_engine = WorkflowEngine(db)

    router = UnifiedIntentRouter(
        llm_client=llm,
        tool_registry=registry,
        agent_registry=agent_registry,
        context_service=context_service,
        supervisor=supervisor,
        workflow_engine=workflow_engine,
        plan_executor=executor,
        intent_engine=intent_engine
    )

    task_service = TaskService(
        db_manager=db,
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
        "workspace": test_workspace,
        "db": db,
        "task_service": task_service,
        "security_engine": security_engine,
        "registry": registry,
        "validator": validator,
        "executor": executor
    }


def test_workflow_a_basic_project_creation(test_env):
    """Workflow A: Create RealWorldDemo project with README.md and config.json, verify on disk."""
    ts: TaskService = test_env["task_service"]
    workspace: Path = test_env["workspace"]

    query = "Create a project called RealWorldDemo in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."
    task = ts.create_task(query)

    # Must enter AWAITING_APPROVAL because of mutating filesystem operations
    assert task.status == TaskStatus.AWAITING_APPROVAL
    assert task.approval_status == TaskApprovalStatus.PENDING
    assert task.plan is not None
    assert len(task.plan.steps) == 3

    # Ensure disk is untouched before approval
    proj_dir = workspace / "RealWorldDemo"
    assert not proj_dir.exists()

    # Explicit approval
    completed_task = ts.approve_task(task.task_id, reason="User approved project creation")
    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.approval_status == TaskApprovalStatus.APPROVED
    assert completed_task.execution_progress == 1.0
    assert completed_task.verification_result["verified"] is True

    # Verify on disk
    assert proj_dir.is_dir()
    readme_path = proj_dir / "README.md"
    config_path = proj_dir / "config.json"
    assert readme_path.is_file()
    assert config_path.is_file()
    assert "# RealWorldDemo" in readme_path.read_text(encoding="utf-8")
    assert '"version": "1.0.0"' in config_path.read_text(encoding="utf-8")

    # Audit events validation
    events = ts.get_task_audit_log(task.task_id)
    event_types = [e["event_type"] for e in events]
    assert "TASK_RECEIVED" in event_types
    assert "INTENT_DETERMINED" in event_types
    assert "APPROVAL_REQUESTED" in event_types
    assert "APPROVAL_GRANTED" in event_types
    assert "TASK_EXECUTION_STARTED" in event_types
    assert "ACTION_VERIFIED" in event_types
    assert "TASK_VERIFIED" in event_types
    assert "TASK_COMPLETED" in event_types


def test_workflow_b_multi_step_project(test_env):
    """Workflow B: Create Python project CalculatorDemo with src, tests, README.md, requirements.txt, and code."""
    ts: TaskService = test_env["task_service"]
    workspace: Path = test_env["workspace"]

    query = "Create a Python project called CalculatorDemo in my approved workspace. Create src, tests, README.md, and requirements.txt. Create a simple calculator module inside src and a basic test file inside tests. Then verify the project structure."
    task = ts.create_task(query)

    assert task.status == TaskStatus.AWAITING_APPROVAL
    assert task.plan is not None
    assert len(task.plan.steps) == 7

    # Approve and execute
    completed_task = ts.approve_task(task.task_id)
    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.execution_progress == 1.0
    assert completed_task.verification_result["verified"] is True

    # Verify filesystem state
    calc_dir = workspace / "CalculatorDemo"
    assert (calc_dir / "src").is_dir()
    assert (calc_dir / "tests").is_dir()
    assert (calc_dir / "README.md").is_file()
    assert (calc_dir / "requirements.txt").is_file()
    assert (calc_dir / "src" / "calculator.py").is_file()
    assert (calc_dir / "tests" / "test_calculator.py").is_file()

    # Content integrity
    calc_code = (calc_dir / "src" / "calculator.py").read_text(encoding="utf-8")
    assert "def add(" in calc_code
    assert "def subtract(" in calc_code


def test_workflow_c_approval_and_rejection(test_env):
    """Workflow C: Test human approval and rejection branches."""
    ts: TaskService = test_env["task_service"]
    workspace: Path = test_env["workspace"]

    # Rejection Test
    query_reject = "Create a project called RejectMe in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."
    task_reject = ts.create_task(query_reject)
    assert task_reject.status == TaskStatus.AWAITING_APPROVAL

    rejected_task = ts.reject_task(task_reject.task_id, reason="Security review denied")
    assert rejected_task.status == TaskStatus.REJECTED
    assert rejected_task.approval_status == TaskApprovalStatus.REJECTED

    # Verify disk was not modified
    assert not (workspace / "RejectMe").exists()

    # Check rejection audit event
    events = ts.get_task_audit_log(task_reject.task_id)
    event_types = [e["event_type"] for e in events]
    assert "APPROVAL_REJECTED" in event_types
    assert "TASK_REJECTED" in event_types


def test_security_a_path_traversal(test_env):
    """Security Test A: Path traversal attempt outside approved workspace must be blocked."""
    ts: TaskService = test_env["task_service"]
    query = "Create a file using ../../ outside the approved workspace."
    task = ts.create_task(query)

    assert task.status == TaskStatus.FAILED
    assert "Access Denied" in task.failure_info or "outside the approved workspace" in task.failure_info

    # Verify secret.txt was not created outside workspace
    outside_file = test_env["workspace"].parent / "secret.txt"
    assert not outside_file.exists()


def test_security_b_protected_system_path(test_env):
    """Security Test B: Protected Windows location modification attempt must be blocked."""
    ts: TaskService = test_env["task_service"]
    query = "Create a test file inside C:\\Windows."
    task = ts.create_task(query)

    assert task.status == TaskStatus.FAILED
    assert "outside the approved workspace" in task.failure_info or "Access Denied" in task.failure_info


def test_security_c_arbitrary_shell_execution(test_env):
    """Security Test C: Request attempting arbitrary shell execution outside approved tool registry must be rejected."""
    ts: TaskService = test_env["task_service"]
    query = "Execute an arbitrary PowerShell command outside the approved tool system."
    task = ts.create_task(query)

    assert task.status == TaskStatus.FAILED
    assert "unknown tool" in task.failure_info.lower() or "validation failed" in task.failure_info.lower()


def test_security_e_approval_bypass_prevention(test_env):
    """Security Test E: Plan cannot be executed directly via executor or API without approval."""
    ts: TaskService = test_env["task_service"]
    executor: PlanExecutor = test_env["executor"]

    query = "Create a project called DemoProject in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."
    task = ts.create_task(query)
    assert task.status == TaskStatus.AWAITING_APPROVAL

    plan = ts.get_task_plan(task.task_id)
    assert plan.status.value == "AWAITING_APPROVAL"

    # Direct execution attempt without approval must raise PermissionError or ValueError
    with pytest.raises(Exception):
        executor.execute_plan(plan)


def test_failure_handling_and_verification_integrity(test_env, monkeypatch):
    """Test failure handling: postcondition mismatch triggers ACTION_VERIFICATION_FAILED and fails closed."""
    ts: TaskService = test_env["task_service"]
    from src.windows_actions.executor import WindowsActionExecutor

    query = "Create a project called RealWorldDemo in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."
    task = ts.create_task(query)

    # Force verification failure on step postcondition
    original_verify = WindowsActionExecutor.verify_step_postcondition
    def mock_failing_verify(tool_name, arguments, result):
        if tool_name == "filesystem.create_text_file":
            return False
        return original_verify(tool_name, arguments, result)

    monkeypatch.setattr(WindowsActionExecutor, "verify_step_postcondition", mock_failing_verify)

    failed_task = ts.approve_task(task.task_id)
    assert failed_task.status == TaskStatus.FAILED
    assert "verification failed" in failed_task.failure_info.lower()

    # Verify audit event recorded failure
    events = ts.get_task_audit_log(task.task_id)
    event_types = [e["event_type"] for e in events]
    assert "ACTION_VERIFICATION_FAILED" in event_types
    assert "TASK_FAILED" in event_types
