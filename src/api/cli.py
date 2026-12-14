import sys
from typing import Optional
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.ai.llm.factory import get_llm_client
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType, RouterExecutionResult
from src.planner.models import PlanStatus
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

# Tool Imports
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
from src.tools.application import LaunchApplicationTool
from src.windows_intelligence import (
    GetSystemHealthTool, ListProcessesTool, GetProcessTool,
    ListServicesTool, GetServiceTool, ListApplicationsTool, GetApplicationTool,
    GetCpuInfoTool, GetMemoryInfoTool, GetDiskInfoTool, GetGpuInfoTool, GetHardwareSummaryTool,
    ListNetworkInterfacesTool, GetNetworkStatsTool
)
from src.windows_actions import DeleteFileTool, TerminateProcessTool, RestartServiceTool

def initialize_all():
    """Initialize complete AIOS stack for CLI."""
    db_manager = DatabaseManager()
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
    
    # Register safe tools
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(ListDirectoryTool())
    registry.register_tool(GetCpuUsageTool())
    registry.register_tool(GetMemoryUsageTool())
    registry.register_tool(GetDiskUsageTool())
    registry.register_tool(LaunchApplicationTool())
    registry.register_tool(GetSystemHealthTool())
    registry.register_tool(ListProcessesTool())
    registry.register_tool(GetProcessTool())
    registry.register_tool(ListServicesTool())
    registry.register_tool(GetServiceTool())
    registry.register_tool(ListApplicationsTool())
    registry.register_tool(GetApplicationTool())
    registry.register_tool(GetCpuInfoTool())
    registry.register_tool(GetMemoryInfoTool())
    registry.register_tool(GetDiskInfoTool())
    registry.register_tool(GetGpuInfoTool())
    registry.register_tool(GetHardwareSummaryTool())
    registry.register_tool(ListNetworkInterfacesTool())
    registry.register_tool(GetNetworkStatsTool())
    registry.register_tool(DeleteFileTool())
    registry.register_tool(TerminateProcessTool())
    registry.register_tool(RestartServiceTool())

    llm_client = get_llm_client()
    intent_engine = IntentEngine(llm_client, registry)
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)

    agent_registry = AgentRegistry()
    agent_registry.register_agent(CodingAgent(llm_client))
    agent_registry.register_agent(SystemAgent(llm_client))
    agent_registry.register_agent(ResearchAgent(llm_client))

    supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db_manager)
    workflow_engine = WorkflowEngine(db_manager)

    router = UnifiedIntentRouter(
        llm_client=llm_client,
        tool_registry=registry,
        agent_registry=agent_registry,
        context_service=context_service,
        supervisor=supervisor,
        workflow_engine=workflow_engine,
        plan_executor=executor,
        intent_engine=intent_engine
    )

    from src.core.task import TaskService, TaskStatus, TaskApprovalStatus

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
        "router": router,
        "executor": executor,
        "intent_engine": intent_engine,
        "context_service": context_service,
        "memory_service": memory_service,
        "db_manager": db_manager,
        "registry": registry
    }

def initialize_engine() -> IntentEngine:
    """Backward-compatible helper returning IntentEngine."""
    stack = initialize_all()
    return stack["intent_engine"]

def run_cli():
    print("=" * 60)
    print("AIOS — Safe Task Planner Developer CLI (v0.9.0)")
    print(f"Workspace: {settings.resolved_workspace}")
    print(f"LLM Provider: {settings.LLM_PROVIDER}")
    print("Controlled End-to-End Pipeline: Active")
    print("Type any request in natural language or 'exit' to quit.")
    print("=" * 60)

    try:
        stack = initialize_all()
        task_service: TaskService = stack["task_service"]
    except Exception as e:
        print(f"CRITICAL: Failed to initialize AIOS: {str(e)}")
        sys.exit(1)

    while True:
        try:
            user_input = input("\nAIOS User > ").strip()
            if not user_input:
                continue
            if user_input.lower() in ("exit", "quit"):
                print("Exiting AIOS Developer CLI. Goodbye!")
                break

            print("-" * 60)
            from src.core.task import TaskStatus
            task = task_service.create_task(user_input)

            print(f"Task ID: {task.task_id}")
            print(f"Intent: {task.intent_type.value}")
            if task.selected_agents:
                print(f"Selected Agent(s): {', '.join(task.selected_agents)}")
            print(f"Risk Level: {task.risk_level.value}")
            print(f"Status: {task.status.value}")

            if task.plan and task.plan.steps:
                print("\nPlan Steps:")
                for idx, step in enumerate(task.plan.steps, 1):
                    deps = f" (Depends on: {', '.join(step.depends_on)})" if step.depends_on else ""
                    print(f"  {idx}. {step.description}")
                    print(f"     Tool: {step.tool_name}{deps}")
                    print(f"     Arguments: {step.arguments}")

            if task.status == TaskStatus.AWAITING_APPROVAL:
                print("\nSecurity:")
                print(f"Risk: {task.risk_level.value}")
                choice = input("\nPlan requires authorization. Approve plan? [y/N]: ").strip().lower()
                if choice == 'y':
                    print("\nExecuting controlled pipeline...")
                    task = task_service.approve_task(task.task_id)
                    if task.plan:
                        for step in task.plan.steps:
                            if step.status.value == "SUCCESS":
                                print(f"  ✓ {step.description}")
                            elif step.status.value == "FAILED":
                                print(f"  ✗ {step.description} ({step.error or 'Failed'})")
                    if task.verification_result and task.verification_result.get("verified"):
                        print("  ✓ Verification passed")
                    if task.status == TaskStatus.COMPLETED:
                        print(f"\nTask completed successfully.\nTask ID: {task.task_id}")
                    else:
                        print(f"\nTask failed: {task.failure_info}")
                else:
                    task = task_service.reject_task(task.task_id)
                    print(f"\nPlan execution REJECTED. (Task ID: {task.task_id})")

            elif task.status == TaskStatus.COMPLETED:
                if task.final_result:
                    if "response" in task.final_result:
                        print(f"\nResponse: {task.final_result['response']}")
                    elif "summary" in task.final_result:
                        print(f"\nResult: {task.final_result['summary']}")
                if task.verification_result and task.verification_result.get("verified"):
                    print("✓ Verification passed")
                print(f"\nTask completed successfully.\nTask ID: {task.task_id}")

            elif task.status == TaskStatus.FAILED:
                print(f"\n✗ Task failed: {task.failure_info}")

            print("-" * 60)

        except KeyboardInterrupt:
            print("\nExiting AIOS Developer CLI.")
            break
        except Exception as e:
            print(f"Error: {str(e)}")

if __name__ == "__main__":
    run_cli()
