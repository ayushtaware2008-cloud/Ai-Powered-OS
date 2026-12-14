import pytest
from pathlib import Path
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.ai.llm.factory import get_llm_client
from src.intent.engine import IntentEngine
from src.tools.filesystem import CreateDirectoryTool
from src.tools.system import GetMemoryUsageTool

@pytest.fixture
def intent_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    old_provider = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    
    policy = PermissionPolicy(
        allowed_permissions=[
            PermissionType.FILESYSTEM_READ,
            PermissionType.FILESYSTEM_WRITE,
            PermissionType.SYSTEM_INFO
        ],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    engine = SecurityEngine(policy)
    registry = ToolRegistry(engine)
    
    # Register filesystem and system tool
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(GetMemoryUsageTool())
    
    llm_client = get_llm_client()
    intent_engine = IntentEngine(llm_client, registry)
    
    yield intent_engine, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace
    settings.LLM_PROVIDER = old_provider

def test_dynamic_tool_prompt_injection(intent_env):
    intent_engine, _ = intent_env
    prompt = intent_engine._get_dynamic_prompt()
    
    assert "filesystem.create_directory" in prompt
    assert "system.get_memory_usage" in prompt

def test_successful_intent_execution_flow(intent_env):
    intent_engine, tmp_path = intent_env
    
    # 1. Test create directory
    res_dir = intent_engine.process_natural_language("Create a folder called AIOS_Test.")
    assert res_dir.success is True
    assert (tmp_path / "AIOS_Test").is_dir()
    
    # 2. Test memory usage
    res_mem = intent_engine.process_natural_language("Show my memory usage.")
    assert res_mem.success is True
    assert "usage_percent" in res_mem.data

def test_unknown_or_unsupported_intent_rejection(intent_env):
    intent_engine, _ = intent_env
    
    # Mock will output intent 'system.execute_command' which is not registered
    res = intent_engine.process_natural_language("Run this command: format C:")
    assert res.success is False
    assert res.error_category == "NOT_FOUND"
