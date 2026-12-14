import shutil
import pytest
from pathlib import Path
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.core.database.recovery import CrashRecoveryManager
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import (
    CreateDirectoryTool,
    CreateTextFileTool,
    ReadTextFileTool,
    ListDirectoryTool
)
from src.tools.system import (
    GetCpuUsageTool,
    GetMemoryUsageTool,
    GetDiskUsageTool
)
from src.windows_intelligence import GetSystemHealthTool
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
def stack():
    db_manager = DatabaseManager()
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
    registry.register_tool(GetSystemHealthTool())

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
        "executor": executor,
        "registry": registry,
        "llm": llm
    }

def test_task_approval_rejection_workflow(stack):
    """Test rejecting a task in AWAITING_APPROVAL."""
    ts: TaskService = stack["task_service"]

    task = ts.create_task("Create a project called DemoProject")
    assert task.status == TaskStatus.AWAITING_APPROVAL

    # Reject task
    rejected = ts.reject_task(task.task_id, reason="User cancelled execution")
    assert rejected.status == TaskStatus.REJECTED
    assert rejected.approval_status == TaskApprovalStatus.REJECTED
    assert rejected.failure_info == "User cancelled execution"

    # Verify cannot approve a rejected task
    with pytest.raises(ValueError, match="Invalid transition"):
        ts.approve_task(task.task_id)

    # Check audit event
    audit = ts.get_task_audit_log(task.task_id)
    event_types = [e["event_type"] for e in audit]
    assert "APPROVAL_REJECTED" in event_types

def test_task_instant_query_flow(stack):
    """Test read-only instant query traversing task lifecycle."""
    ts: TaskService = stack["task_service"]

    task = ts.create_task("Show system health status")
    assert task.status == TaskStatus.COMPLETED
    assert task.intent_type == IntentType.INSTANT_QUERY
    assert task.approval_status == TaskApprovalStatus.NOT_REQUIRED
    assert task.execution_progress == 1.0
    assert task.final_result is not None
    assert "data" in task.final_result

    audit = ts.get_task_audit_log(task.task_id)
    event_types = [e["event_type"] for e in audit]
    assert "TASK_RECEIVED" in event_types
    assert "TOOL_INVOKED" in event_types
    assert "TASK_VERIFIED" in event_types
    assert "TASK_COMPLETED" in event_types

def test_task_idempotency_deduplication(stack):
    """Test that submitting duplicate request_id returns existing task."""
    ts: TaskService = stack["task_service"]

    req_id = "CLIENT-REQ-UNIQUE-123"
    task1 = ts.create_task("Create a project called DemoProject", request_id=req_id)
    task2 = ts.create_task("Create a project called DemoProject", request_id=req_id)

    assert task1.task_id == task2.task_id
    assert task1.request_id == task2.request_id == req_id

def test_task_step_failure_fails_closed(stack):
    """Test that if a plan step fails, downstream steps are skipped and task fails closed."""
    ts: TaskService = stack["task_service"]
    db: DatabaseManager = stack["db"]

    task = ts.create_task("Create a project called DemoProject")
    assert task.status == TaskStatus.AWAITING_APPROVAL

    # Invalidate step 1 path to provoke failure
    db.execute_write(
        "UPDATE plan_steps SET arguments = ? WHERE plan_id = ? AND step_id = 'step1'",
        ('{"path": "../../escape_jail"}', task.plan_id)
    )

    # Re-calculate hash so plan hash check passes and tool registry rejects the path
    from src.windows_actions.executor import calculate_plan_hash
    plan = ts._load_plan(task.plan_id)
    plan.plan_hash = calculate_plan_hash(plan)
    db.execute_write("UPDATE plans SET plan_hash = ? WHERE plan_id = ?", (plan.plan_hash, task.plan_id))

    # Approve task
    failed_task = ts.approve_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert "failed" in failed_task.failure_info.lower()

    # Verify remaining steps were SKIPPED
    updated_plan = ts.get_task_plan(task.task_id)
    step1 = next(s for s in updated_plan.steps if s.step_id == "step1")
    step2 = next(s for s in updated_plan.steps if s.step_id == "step2")
    assert step1.status.value == "FAILED"
    assert step2.status.value == "SKIPPED"

def test_task_crash_recovery(stack):
    """Test recovering an in-flight task after crash/restart."""
    ts: TaskService = stack["task_service"]
    db: DatabaseManager = stack["db"]

    task = ts.create_task("Create a project called DemoProject")
    
    # Simulate task being in EXECUTING state when process crashed
    db.execute_write("UPDATE tasks SET status = 'EXECUTING' WHERE task_id = ?", (task.task_id,))

    recovered = CrashRecoveryManager.recover_interrupted_tasks(db)
    assert recovered == 1

    recovered_task = ts.get_task(task.task_id)
    assert recovered_task.status == TaskStatus.FAILED
    assert "interrupted by process termination" in recovered_task.failure_info.lower()

def test_unauthorized_tool_rejected_at_validation(stack):
    """Test that unauthorized tools in a plan cause immediate task failure."""
    ts: TaskService = stack["task_service"]

    # "dangerous plan" triggers system.execute_command in MockLLMClient
    task = ts.create_task("Run dangerous plan with format c:")
    assert task.status == TaskStatus.FAILED
    assert "Plan validation failed" in task.failure_info
