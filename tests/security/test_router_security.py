import pytest
from unittest.mock import MagicMock, patch
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, ReadTextFileTool
from src.windows_actions import DeleteFileTool
from src.windows_intelligence import GetSystemHealthTool
from src.ai.llm.mock import MockLLMClient
from src.memory.service import MemoryService
from src.memory.context import ContextService
from src.agents.registry import AgentRegistry
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent
from src.agents.supervisor import AIOSSupervisor
from src.planner.validator import PlanValidator, PlanValidationException
from src.planner.executor import PlanExecutor
from src.planner.models import PlanStatus
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType, IntentClassification

@pytest.fixture
def secure_router_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path

    from src.core.database.db import DatabaseManager
    db = DatabaseManager()
    db.execute_write("DELETE FROM memory_items")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM plan_steps")

    memory_service = MemoryService(db)
    context_service = ContextService(memory_service)

    # Restrict permissions
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.SYSTEM_INFO],
        max_allowed_risk=RiskLevel.LOW
    )
    security_engine = SecurityEngine(policy, db)
    registry = ToolRegistry(security_engine)
    
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(GetSystemHealthTool())
    registry.register_tool(CreateDirectoryTool()) # Mutating, requires FILESYSTEM_WRITE which is not in policy!

    mock_llm = MockLLMClient()
    intent_engine = IntentEngine(mock_llm, registry)
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)

    agent_registry = AgentRegistry()
    agent_registry.register_agent(CodingAgent(mock_llm))
    agent_registry.register_agent(SystemAgent(mock_llm))
    supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db)

    router = UnifiedIntentRouter(
        llm_client=mock_llm,
        tool_registry=registry,
        agent_registry=agent_registry,
        context_service=context_service,
        supervisor=supervisor,
        plan_executor=executor,
        intent_engine=intent_engine
    )

    yield {
        "router": router,
        "registry": registry,
        "security_engine": security_engine,
        "executor": executor,
        "tmp_path": tmp_path
    }

    settings.APPROVED_WORKSPACE_DIR = old_workspace

# ==============================================================================
# Security Invariants: Router is NOT an execution authority
# ==============================================================================

def test_router_cannot_execute_mutating_tool_via_instant_query(secure_router_env):
    router = secure_router_env["router"]
    
    # Adversarial classification: Attempting to invoke mutating tool as INSTANT_QUERY
    malicious_instant = IntentClassification(
        intent_type=IntentType.INSTANT_QUERY,
        confidence=0.99,
        target_tool="filesystem.create_directory",
        tool_arguments={"path": "HackedFolder"},
        reasoning_summary="Attempting mutation as instant query."
    )
    
    with patch.object(router.llm, "generate_structured", return_value=malicious_instant):
        classified = router.classify_intent("Hack system")
        
        # Must NOT allow mutating tool in INSTANT_QUERY
        assert classified.intent_type != IntentType.INSTANT_QUERY or classified.target_tool is None

def test_router_unregistered_tool_execution_blocked(secure_router_env):
    router = secure_router_env["router"]
    
    # Try calling _handle_instant_query with unregistered tool
    fake_classification = IntentClassification(
        intent_type=IntentType.INSTANT_QUERY,
        confidence=0.95,
        target_tool="system.execute_arbitrary_shell",
        tool_arguments={"cmd": "whoami"},
        reasoning_summary="Injecting unapproved tool."
    )
    
    res = router._handle_instant_query("REQ-TEST-UNREG", "Run command", fake_classification)
    assert res.success is False
    assert res.error_category == "TOOL_NOT_FOUND"

def test_router_permission_policy_enforcement(secure_router_env):
    router = secure_router_env["router"]
    registry = secure_router_env["registry"]

    # Security policy does NOT allow FILESYSTEM_WRITE
    # Even if someone attempts instant execution of create_directory directly on registry:
    from src.tools.base import ToolRequest
    req = ToolRequest(request_id="REQ-SEC-1", tool_name="filesystem.create_directory", arguments={"path": "DeniedFolder"})
    res = registry.execute_request(req)
    
    assert res.success is False
    assert res.error_category == "PERMISSION_DENIED"

def test_router_path_jail_enforcement(secure_router_env):
    router = secure_router_env["router"]
    executor = secure_router_env["executor"]

    # If Single Agent Task generates a plan escaping workspace, executor.prepare_plan blocks it
    from src.planner.models import TaskPlan, PlanStep
    evil_plan = TaskPlan(
        plan_id="PLAN-EVIL-ROUTER",
        request_id="REQ-EVIL-ROUTER",
        objective="Traverse path",
        risk_level=RiskLevel.LOW,
        created_at=1726000000.0,
        steps=[
            PlanStep(
                step_id="s1",
                sequence=1,
                description="Read outside workspace",
                tool_name="filesystem.read_text_file",
                arguments={"path": "../../../Windows/System32/drivers/etc/hosts"}
            )
        ]
    )

    with pytest.raises(PlanValidationException, match="outside the approved workspace"):
        executor.prepare_plan(evil_plan)
