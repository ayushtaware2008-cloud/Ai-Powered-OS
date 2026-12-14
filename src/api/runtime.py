import json
import threading
from fastapi import HTTPException
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.core.database.recovery import CrashRecoveryManager
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.ai.llm.factory import get_llm_client
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.planner.models import TaskPlan, PlanStep, PlanStatus, StepStatus
from src.planner.validator import PlanValidator
from src.planner.executor import PlanExecutor
from src.memory.service import MemoryService
from src.memory.context import ContextService
from src.agents.workflow import WorkflowEngine
from src.agents.registry import AgentRegistry
from src.agents.supervisor import AIOSSupervisor
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent
from src.agents.research import ResearchAgent
from src.core.task import TaskService

from src.tools.filesystem import (
    CreateDirectoryTool,
    CreateTextFileTool,
    ReadTextFileTool,
    ListDirectoryTool,
)
from src.tools.system import (
    GetCpuUsageTool,
    GetMemoryUsageTool,
    GetDiskUsageTool,
)
from src.tools.application import LaunchApplicationTool
from src.windows_intelligence import (
    GetSystemHealthTool, ListProcessesTool, GetProcessTool,
    ListServicesTool, GetServiceTool, ListApplicationsTool, GetApplicationTool,
    GetCpuInfoTool, GetMemoryInfoTool, GetDiskInfoTool, GetGpuInfoTool, GetHardwareSummaryTool,
    ListNetworkInterfacesTool, GetNetworkStatsTool,
)
from src.windows_actions import (
    DeleteFileTool, TerminateProcessTool, RestartServiceTool,
)

# Initialize Database and Persistence Layer
db_manager = DatabaseManager()
CrashRecoveryManager.recover_interrupted_plans(db_manager)

workflow_engine = WorkflowEngine(db_manager)
workflow_engine.recover_active_workflows()

memory_service = MemoryService(db_manager)
context_service = ContextService(memory_service)

# Initialize AIOS Core Services with DB connection
policy = PermissionPolicy(
    allowed_permissions=[
        PermissionType.FILESYSTEM_READ,
        PermissionType.FILESYSTEM_WRITE,
        PermissionType.SYSTEM_INFO,
        PermissionType.SYSTEM_CONTROL,
    ],
    max_allowed_risk=RiskLevel.HIGH,
)
security_engine = SecurityEngine(policy, db_manager)
registry = ToolRegistry(security_engine)

for _tool in (
    CreateDirectoryTool(),
    CreateTextFileTool(),
    ReadTextFileTool(),
    ListDirectoryTool(),
    GetCpuUsageTool(),
    GetMemoryUsageTool(),
    GetDiskUsageTool(),
    LaunchApplicationTool(),
    GetSystemHealthTool(),
    ListProcessesTool(),
    GetProcessTool(),
    ListServicesTool(),
    GetServiceTool(),
    ListApplicationsTool(),
    GetApplicationTool(),
    GetCpuInfoTool(),
    GetMemoryInfoTool(),
    GetDiskInfoTool(),
    GetGpuInfoTool(),
    GetHardwareSummaryTool(),
    ListNetworkInterfacesTool(),
    GetNetworkStatsTool(),
    DeleteFileTool(),
    TerminateProcessTool(),
    RestartServiceTool(),
):
    registry.register_tool(_tool)

llm_client = get_llm_client()
intent_engine = IntentEngine(llm_client, registry)
validator = PlanValidator(registry, security_engine)
executor = PlanExecutor(registry, validator)

# Agent Layer Initialization
agent_registry = AgentRegistry()
agent_registry.register_agent(CodingAgent(llm_client))
agent_registry.register_agent(SystemAgent(llm_client))
agent_registry.register_agent(ResearchAgent(llm_client))

supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db_manager)

router = UnifiedIntentRouter(
    llm_client=llm_client,
    tool_registry=registry,
    agent_registry=agent_registry,
    context_service=context_service,
    supervisor=supervisor,
    workflow_engine=workflow_engine,
    plan_executor=executor,
    intent_engine=intent_engine,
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
    context_service=context_service,
)

# Global locking for state changes
plans_lock = threading.Lock()


def load_plan_from_db(plan_id: str) -> TaskPlan:
    """Reconstruct a TaskPlan from SQLite tables."""
    plan_row = db_manager.execute_read_one("SELECT * FROM plans WHERE plan_id = ?", (plan_id,))
    if not plan_row:
        raise HTTPException(status_code=404, detail={"error": "Plan not found", "category": "PLAN_NOT_FOUND"})

    step_rows = db_manager.execute_read("SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY sequence", (plan_id,))

    steps = []
    for sr in step_rows:
        args = {}
        if sr["arguments"]:
            try:
                args = json.loads(sr["arguments"])
            except Exception:
                pass
        res = None
        if sr["result"]:
            try:
                res = json.loads(sr["result"])
            except Exception:
                pass
        deps = []
        if "depends_on" in sr.keys() and sr["depends_on"]:
            try:
                deps = json.loads(sr["depends_on"])
            except Exception:
                pass

        steps.append(PlanStep(
            step_id=sr["step_id"],
            execution_id=sr["execution_id"],
            sequence=sr["sequence"],
            description=sr["description"],
            tool_name=sr["tool_name"],
            arguments=args,
            status=StepStatus(sr["status"]),
            depends_on=deps,
            result=res,
            error=sr["error"],
            error_category=sr["error_category"],
        ))

    return TaskPlan(
        plan_id=plan_row["plan_id"],
        request_id=plan_row["request_id"],
        objective=plan_row["objective"],
        risk_level=RiskLevel(plan_row["risk_level"]),
        status=PlanStatus(plan_row["status"]),
        steps=steps,
        created_at=plan_row["created_at"],
        completed_at=plan_row["completed_at"],
        failure_info=plan_row["failure_info"],
        plan_hash=plan_row["plan_hash"] if "plan_hash" in plan_row.keys() else None,
    )


def evict_terminated_plan_if_needed() -> None:
    """Enforce MAX_ACTIVE_PLANS by evicting the oldest terminated plan when at capacity."""
    total_rows = db_manager.execute_read("SELECT plan_id FROM plans")
    if len(total_rows) < settings.MAX_ACTIVE_PLANS:
        return

    terminated_rows = db_manager.execute_read(
        "SELECT plan_id, created_at FROM plans WHERE status IN ('COMPLETED', 'FAILED', 'CANCELLED') ORDER BY created_at ASC"
    )
    if not terminated_rows:
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"Active plans limit ({settings.MAX_ACTIVE_PLANS}) reached. No inactive plans to evict.",
                "category": "LIMIT_EXCEEDED",
            },
        )
    evict_id = terminated_rows[0]["plan_id"]
    db_manager.execute_write("DELETE FROM plan_steps WHERE plan_id = ?", (evict_id,))
    db_manager.execute_write("DELETE FROM plans WHERE plan_id = ?", (evict_id,))
