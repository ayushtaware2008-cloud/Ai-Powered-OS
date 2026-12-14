import pytest
from pydantic import ValidationError
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest
from src.intent.engine import AIOSIntent, IntentEngine
from src.tools.filesystem import CreateDirectoryTool, ReadTextFileTool
from src.ai.llm.factory import get_llm_client

def test_aios_intent_extra_fields_rejection():
    # Valid model
    intent = AIOSIntent(intent="filesystem.create_directory", tool="filesystem.create_directory", arguments={"path": "val"})
    assert intent.tool == "filesystem.create_directory"
    
    # Invalid extra field at top level
    with pytest.raises(ValidationError):
        AIOSIntent(
            intent="filesystem.create_directory",
            tool="filesystem.create_directory",
            arguments={"path": "val"},
            execute_as_admin=True  # Extra field!
        )

@pytest.fixture
def registry_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    engine = SecurityEngine(policy)
    registry = ToolRegistry(engine)
    
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(ReadTextFileTool())
    
    yield registry, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace

def test_id_propagation_and_idempotency(registry_env):
    registry, tmp_path = registry_env
    
    req_id = "AIOS-REQ-000001"
    step_id = "AIOS-STEP-000001"
    exec_id = "AIOS-EXEC-000001"
    
    # 1. Mutating tool: filesystem.create_directory (MEDIUM risk)
    req = ToolRequest(
        request_id=req_id,
        tool_name="filesystem.create_directory",
        arguments={"path": str(tmp_path / "dedup_folder")},
        step_id=step_id,
        execution_id=exec_id
    )
    
    # Execute first time
    res1 = registry.execute_request(req)
    assert res1.success is True
    assert res1.request_id == req_id
    assert res1.step_id == step_id
    assert res1.execution_id == exec_id
    
    # Let's delete the created folder manually to see if the cached execution bypasses actual creation
    (tmp_path / "dedup_folder").rmdir()
    assert not (tmp_path / "dedup_folder").exists()
    
    # Execute second time with same Execution ID
    res2 = registry.execute_request(req)
    assert res2.success is True
    # The folder should NOT have been recreated because registry returned the cached successful result
    assert not (tmp_path / "dedup_folder").exists()
    assert res2.execution_id == exec_id

def test_read_only_tool_bypasses_idempotency(registry_env, tmp_path):
    registry, _ = registry_env
    
    # Setup a file to read
    file_path = tmp_path / "read.txt"
    file_path.write_text("initial content", encoding="utf-8")
    
    req = ToolRequest(
        request_id="REQ-002",
        tool_name="filesystem.read_text_file",
        arguments={"path": str(file_path)},
        step_id="STEP-002",
        execution_id="EXEC-002"
    )
    
    res1 = registry.execute_request(req)
    assert res1.success is True
    assert res1.data["content"] == "initial content"
    
    # Modify file contents
    file_path.write_text("updated content", encoding="utf-8")
    
    # Read-only tool should bypass cache and fetch new contents
    res2 = registry.execute_request(req)
    assert res2.success is True
    assert res2.data["content"] == "updated content"
