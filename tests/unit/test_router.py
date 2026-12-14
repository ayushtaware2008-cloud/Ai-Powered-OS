import pytest
from unittest.mock import MagicMock, patch
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, ReadTextFileTool, ListDirectoryTool
from src.tools.system import GetCpuUsageTool, GetMemoryUsageTool
from src.windows_intelligence import GetSystemHealthTool, ListProcessesTool, ListServicesTool
from src.ai.llm.mock import MockLLMClient
from src.memory.service import MemoryService
from src.memory.context import ContextService
from src.agents.registry import AgentRegistry
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent
from src.agents.research import ResearchAgent
from src.agents.supervisor import AIOSSupervisor
from src.agents.workflow import WorkflowEngine
from src.planner.validator import PlanValidator
from src.planner.executor import PlanExecutor
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType, IntentClassification, RouterExecutionResult

@pytest.fixture
def router_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path

    from src.core.database.db import DatabaseManager
    db = DatabaseManager()
    db.execute_write("DELETE FROM memory_items")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM workflows")
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM plans")

    memory_service = MemoryService(db)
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
    security_engine = SecurityEngine(policy, db)
    registry = ToolRegistry(security_engine)
    
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(ListDirectoryTool())
    registry.register_tool(GetSystemHealthTool())
    registry.register_tool(GetCpuUsageTool())
    registry.register_tool(GetMemoryUsageTool())
    registry.register_tool(ListProcessesTool())
    registry.register_tool(ListServicesTool())

    mock_llm = MockLLMClient()
    intent_engine = IntentEngine(mock_llm, registry)
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)

    agent_registry = AgentRegistry()
    agent_registry.register_agent(CodingAgent(mock_llm))
    agent_registry.register_agent(SystemAgent(mock_llm))
    agent_registry.register_agent(ResearchAgent(mock_llm))

    supervisor = AIOSSupervisor(agent_registry, context_service, intent_engine, db)
    workflow_engine = WorkflowEngine(db)

    router = UnifiedIntentRouter(
        llm_client=mock_llm,
        tool_registry=registry,
        agent_registry=agent_registry,
        context_service=context_service,
        supervisor=supervisor,
        workflow_engine=workflow_engine,
        plan_executor=executor,
        intent_engine=intent_engine
    )

    yield {
        "router": router,
        "mock_llm": mock_llm,
        "registry": registry,
        "context_service": context_service,
        "memory_service": memory_service,
        "db": db,
        "tmp_path": tmp_path
    }

    settings.APPROVED_WORKSPACE_DIR = old_workspace

# ==============================================================================
# Router Classification Tests
# ==============================================================================

def test_instant_query_cpu_classification(router_env):
    router = router_env["router"]
    res = router.process_request("What's my CPU usage?")
    
    assert res.success is True
    assert res.intent_type == IntentType.INSTANT_QUERY
    assert res.classification.target_tool in ("system.get_cpu_usage", "system.get_health", "system.get_cpu_info")
    assert res.instant_result is not None
    assert "CPU" in res.response_text or "Usage" in res.response_text or "Status" in res.response_text

def test_instant_query_ram_classification(router_env):
    router = router_env["router"]
    res = router.process_request("How much RAM am I using?")
    
    assert res.success is True
    assert res.intent_type == IntentType.INSTANT_QUERY
    assert res.instant_result is not None

def test_instant_query_processes_classification(router_env):
    router = router_env["router"]
    res = router.process_request("Show running processes list")
    
    assert res.success is True
    assert res.intent_type == IntentType.INSTANT_QUERY
    assert res.classification.target_tool == "system.list_processes"
    assert "processes" in res.instant_result

def test_single_agent_task_coding_classification(router_env):
    router = router_env["router"]
    res = router.process_request("Create a Python project structure in workspace")
    
    assert res.success is True
    assert res.intent_type == IntentType.SINGLE_AGENT_TASK
    assert res.plan is not None
    assert len(res.plan.steps) > 0

def test_multi_agent_workflow_classification(router_env):
    router = router_env["router"]
    res = router.process_request("Check my system performance and prepare a report")
    
    assert res.success is True
    assert res.intent_type == IntentType.MULTI_AGENT_WORKFLOW
    assert res.workflow is not None
    assert len(res.workflow["selected_agents"]) >= 1
    assert res.plan is not None

def test_ambiguous_request_triggers_clarification(router_env):
    router = router_env["router"]
    
    # Mock LLM returning needs_clarification
    clarification_classification = IntentClassification(
        intent_type=IntentType.SINGLE_AGENT_TASK,
        confidence=0.3,
        needs_clarification=True,
        clarification_prompt="What specific action would you like to perform?",
        reasoning_summary="Request is ambiguous."
    )
    
    with patch.object(router.llm, "generate_structured", return_value=clarification_classification):
        res = router.process_request("do that thing")
        assert res.success is True
        assert res.classification.needs_clarification is True
        assert "What specific action" in res.response_text

def test_unregistered_tool_in_instant_query_reclassified(router_env):
    router = router_env["router"]
    
    # Simulate LLM proposing unregistered tool for INSTANT_QUERY
    fake_classification = IntentClassification(
        intent_type=IntentType.INSTANT_QUERY,
        confidence=0.9,
        target_tool="system.unregistered_dangerous_tool",
        tool_arguments={},
        reasoning_summary="Attempting instant execution with fake tool."
    )
    
    with patch.object(router.llm, "generate_structured", return_value=fake_classification):
        classified = router.classify_intent("Query secret")
        # Must be safely reclassified away from INSTANT_QUERY
        assert classified.intent_type == IntentType.SINGLE_AGENT_TASK
        assert classified.target_tool is None

def test_fallback_heuristic_classification_when_llm_fails(router_env):
    router = router_env["router"]
    
    with patch.object(router.llm, "generate_structured", side_effect=Exception("LLM down")):
        # Read-only query fallback
        c1 = router.classify_intent("What is my CPU usage?")
        assert c1.intent_type == IntentType.INSTANT_QUERY
        assert c1.target_tool in ("system.get_cpu_info", "system.get_cpu_usage")

        # Coding task fallback
        c2 = router.classify_intent("Create a python script in workspace")
        assert c2.intent_type == IntentType.SINGLE_AGENT_TASK
        assert "coding_agent" in c2.selected_agents

        # Multi agent fallback
        c3 = router.classify_intent("Check system performance and prepare a report")
        assert c3.intent_type == IntentType.MULTI_AGENT_WORKFLOW

def test_format_instant_data_uses_actual_tool_schemas(router_env):
    router = router_env["router"]

    health_text = router._format_instant_data(
        "system.get_health",
        {"success": True, "data": {"cpu_percent": 42.5, "memory_percent": 61.0, "disk_percent": 75.2}},
    )
    assert health_text == "System Health Status: CPU 42.5%, RAM 61.0%, Disk 75.2%."

    assert router._format_instant_data("system.get_cpu_usage", {"usage_percent": 18.4}) == "CPU Usage is currently at 18.4%."
    assert router._format_instant_data("system.get_memory_usage", {"usage_percent": 55.1}) == "RAM Usage is currently at 55.1%."
    assert router._format_instant_data("system.get_disk_usage", {"usage_percent": 80.0}) == "Disk Usage is currently at 80.0%."

    list_text = router._format_instant_data(
        "filesystem.list_directory",
        {"items": [{"name": "a.txt", "is_dir": False, "size_bytes": 12}]},
    )
    assert "1 items: a.txt" in list_text
