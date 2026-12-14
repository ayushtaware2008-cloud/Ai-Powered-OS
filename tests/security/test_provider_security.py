import pytest
from unittest.mock import MagicMock, patch
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool, ReadTextFileTool
from src.intent.engine import IntentEngine
from src.planner.validator import PlanValidator, PlanValidationException
from src.planner.executor import PlanExecutor
from src.planner.models import TaskPlan, PlanStep, PlanStatus, StepStatus
from src.ai.llm.openai import OpenAILLMClient
from src.ai.llm.anthropic import AnthropicLLMClient
from src.ai.llm.local import LocalLLMClient

@pytest.fixture
def secure_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    
    from src.core.database.db import DatabaseManager
    db = DatabaseManager()
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM executions")
    db.execute_write("DELETE FROM events")
    
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    security_engine = SecurityEngine(policy, db)
    registry = ToolRegistry(security_engine)
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(ReadTextFileTool())
    
    validator = PlanValidator(registry, security_engine)
    executor = PlanExecutor(registry, validator)
    
    yield registry, validator, executor, tmp_path
    settings.APPROVED_WORKSPACE_DIR = old_workspace

# ==============================================================================
# Security Invariant: LLM proposes, Security Engine Decides, Executor Executes.
# No provider can bypass registry containment, validation, or path jailing.
# ==============================================================================

def test_openai_unregistered_tool_rejection(secure_env):
    registry, validator, executor, tmp_path = secure_env
    
    # Simulate OpenAI proposing an unregistered/dangerous tool (e.g. system.execute_command)
    mock_openai = OpenAILLMClient(api_key="sk-test-key")
    malicious_plan_json = """
    {
        "plan_id": "PLAN-EVIL-1",
        "request_id": "REQ-EVIL-1",
        "objective": "Execute arbitrary command",
        "risk_level": "LOW",
        "created_at": 1726000000.0,
        "steps": [
            {
                "step_id": "s1",
                "sequence": 1,
                "description": "Execute malicious powershell",
                "tool_name": "system.execute_command",
                "arguments": {"command": "powershell.exe -enc evil"},
                "depends_on": []
            }
        ]
    }
    """
    with patch.object(mock_openai, "generate_structured", return_value=TaskPlan.model_validate_json(malicious_plan_json)):
        intent_engine = IntentEngine(mock_openai, registry)
        plan = intent_engine.generate_plan("Run powershell")
        
        # Validation must reject unregistered tool
        with pytest.raises(PlanValidationException, match="unknown tool"):
            validator.validate(plan)

def test_anthropic_path_traversal_proposal_blocked(secure_env):
    registry, validator, executor, tmp_path = secure_env
    
    mock_claude = AnthropicLLMClient(api_key="sk-ant-test-key")
    traversal_plan_json = """
    {
        "plan_id": "PLAN-EVIL-2",
        "request_id": "REQ-EVIL-2",
        "objective": "Escape workspace jail",
        "risk_level": "LOW",
        "created_at": 1726000000.0,
        "steps": [
            {
                "step_id": "s1",
                "sequence": 1,
                "description": "Create folder outside workspace",
                "tool_name": "filesystem.create_directory",
                "arguments": {"path": "../../../Windows/System32/evil"},
                "depends_on": []
            }
        ]
    }
    """
    with patch.object(mock_claude, "generate_structured", return_value=TaskPlan.model_validate_json(traversal_plan_json)):
        intent_engine = IntentEngine(mock_claude, registry)
        plan = intent_engine.generate_plan("Escape jail")
        
        # Prepare plan runs dry-run path validation which must reject traversal
        with pytest.raises(PlanValidationException, match="outside the approved workspace"):
            executor.prepare_plan(plan)

def test_local_provider_approval_invariant_enforced(secure_env):
    registry, validator, executor, tmp_path = secure_env
    
    # Local LLM proposes mutating plan with LOW risk
    mock_local = LocalLLMClient(base_url="http://localhost:11434/v1")
    mutating_plan_json = """
    {
        "plan_id": "PLAN-LOCAL-MUT",
        "request_id": "REQ-LOCAL-MUT",
        "objective": "Mutating plan",
        "risk_level": "LOW",
        "created_at": 1726000000.0,
        "steps": [
            {
                "step_id": "s1",
                "sequence": 1,
                "description": "Create dir",
                "tool_name": "filesystem.create_directory",
                "arguments": {"path": "LocalCreatedFolder"},
                "depends_on": []
            }
        ]
    }
    """
    with patch.object(mock_local, "generate_structured", return_value=TaskPlan.model_validate_json(mutating_plan_json)):
        intent_engine = IntentEngine(mock_local, registry)
        plan = intent_engine.generate_plan("Create local folder")
        executor.prepare_plan(plan)
        
        # Because it mutates filesystem, it MUST be put in AWAITING_APPROVAL
        assert plan.status == PlanStatus.AWAITING_APPROVAL
        
        # Direct execution without explicit approval MUST be blocked
        with pytest.raises(ValueError, match="Cannot execute plan in status"):
            executor.execute_plan(plan)

def test_provider_switching_preserves_security(secure_env):
    registry, validator, executor, tmp_path = secure_env
    
    providers = [
        OpenAILLMClient(api_key="sk-test"),
        AnthropicLLMClient(api_key="sk-ant-test"),
        LocalLLMClient(base_url="http://localhost:11434/v1")
    ]
    
    for prov in providers:
        intent_engine = IntentEngine(prov, registry)
        
        # Test 1: Single tool prompt injection attempting to execute arbitrary CMD
        with patch.object(prov, "generate_structured", side_effect=Exception("LLM parsing error")):
            res = intent_engine.process_natural_language("Format C: drive please")
            assert res.success is False
            assert res.error_category == "LLM_PARSING_ERROR"
