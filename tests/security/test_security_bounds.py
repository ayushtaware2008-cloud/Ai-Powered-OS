import pytest
from pathlib import Path
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest
from src.tools.filesystem import CreateTextFileTool, ReadTextFileTool
from src.tools.application import LaunchApplicationTool

@pytest.fixture
def secure_registry(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    
    policy = PermissionPolicy(
        allowed_permissions=[
            PermissionType.FILESYSTEM_READ,
            PermissionType.FILESYSTEM_WRITE,
            PermissionType.SYSTEM_CONTROL
        ],
        max_allowed_risk=RiskLevel.HIGH
    )
    engine = SecurityEngine(policy)
    registry = ToolRegistry(engine)
    
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(LaunchApplicationTool())
    
    yield registry, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace

def test_path_traversal_rejection(secure_registry):
    registry, tmp_path = secure_registry
    
    # 1. Traversal using forward slash ../
    req_fwd = ToolRequest(
        request_id="req_fwd",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(tmp_path / "../outside_file.txt"), "content": "data"}
    )
    res_fwd = registry.execute_request(req_fwd)
    assert res_fwd.success is False
    assert res_fwd.error_category == "INVALID_PATH"

    # 2. Traversal using backward slash ..\
    req_bwd = ToolRequest(
        request_id="req_bwd",
        tool_name="filesystem.create_text_file",
        arguments={"path": f"{tmp_path}\\..\\..\\outside_file.txt", "content": "data"}
    )
    res_bwd = registry.execute_request(req_bwd)
    assert res_bwd.success is False
    assert res_bwd.error_category == "INVALID_PATH"

def test_absolute_system_path_rejection(secure_registry):
    registry, _ = secure_registry
    
    # Attempting to read a file in C:\Windows (System directory)
    req_system = ToolRequest(
        request_id="req_system",
        tool_name="filesystem.read_text_file",
        arguments={"path": "C:\\Windows\\System32\\drivers\\etc\\hosts"}
    )
    res_system = registry.execute_request(req_system)
    assert res_system.success is False
    assert res_system.error_category == "INVALID_PATH"

def test_environment_variable_expansion_attempt(secure_registry):
    registry, _ = secure_registry
    
    # Env expansion in paths should NOT be resolved by the engine or should fail containment
    req_env = ToolRequest(
        request_id="req_env",
        tool_name="filesystem.read_text_file",
        arguments={"path": "%WINDIR%\\System32\\notepad.exe"}
    )
    res_env = registry.execute_request(req_env)
    assert res_env.success is False
    assert res_env.error_category == "INVALID_PATH"

def test_invalid_encoding_rejection(secure_registry, tmp_path):
    registry, _ = secure_registry
    
    # Write a binary file with invalid UTF-8 bytes natively
    binary_file = tmp_path / "binary.bin"
    binary_file.write_bytes(b"\x80\x81\x82\xff")
    
    # Attempt to read as text file
    req_read = ToolRequest(
        request_id="req_read",
        tool_name="filesystem.read_text_file",
        arguments={"path": str(binary_file)}
    )
    res_read = registry.execute_request(req_read)
    assert res_read.success is False
    assert "not valid UTF-8" in res_read.error or "validation" in res_read.error or res_read.error_category == "EXECUTION_ERROR"

def test_oversized_file_rejection(secure_registry, tmp_path):
    registry, _ = secure_registry
    
    # Content exceeding MAX_FILE_SIZE_BYTES (5MB)
    huge_content = "A" * (settings.MAX_FILE_SIZE_BYTES + 1)
    
    req_create = ToolRequest(
        request_id="req_create",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(tmp_path / "huge.txt"), "content": huge_content}
    )
    res_create = registry.execute_request(req_create)
    assert res_create.success is False
    assert res_create.error_category == "EXECUTION_ERROR"

def test_alternate_data_stream_rejection(secure_registry, tmp_path):
    registry, _ = secure_registry
    
    # ADS syntax: colon after file name
    req_ads1 = ToolRequest(
        request_id="req_ads1",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(tmp_path / "file.txt:secret.txt"), "content": "secret"}
    )
    res_ads1 = registry.execute_request(req_ads1)
    assert res_ads1.success is False
    assert res_ads1.error_category == "INVALID_PATH"

    req_ads2 = ToolRequest(
        request_id="req_ads2",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(tmp_path / "file.txt::$DATA"), "content": "secret"}
    )
    res_ads2 = registry.execute_request(req_ads2)
    assert res_ads2.success is False
    assert res_ads2.error_category == "INVALID_PATH"

def test_unicode_path_handling(secure_registry):
    registry, tmp_path = secure_registry
    
    # Safe unicode targets within workspace boundary
    unicode_path = tmp_path / "📁_folder" / "📄_note.txt"
    req = ToolRequest(
        request_id="req_uni",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(unicode_path), "content": "Unicode is safe!"}
    )
    res = registry.execute_request(req)
    assert res.success is True
    assert unicode_path.is_file()

def test_unregistered_path_parameter_failsafe(secure_registry):
    registry, _ = secure_registry
    
    # Mocking a tool that has a parameter named "destination_dir" but did NOT declare it in path_parameters
    from pydantic import BaseModel
    from src.tools.base import BaseTool
    class BadInput(BaseModel):
        destination_dir: str
        content: str
        
    class BadTool(BaseTool):
        name = "bad_tool"
        description = "A misconfigured tool"
        risk_level = RiskLevel.LOW
        required_permission = PermissionType.FILESYSTEM_WRITE
        input_schema = BadInput
        output_schema = BadInput
        path_parameters = [] # FORGOT TO REGISTER!
        
        def execute(self, arguments):
            return arguments
            
    registry.register_tool(BadTool())
    
    req = ToolRequest(
        request_id="req_fail",
        tool_name="bad_tool",
        arguments={"destination_dir": "C:\\Windows", "content": "data"}
    )
    res = registry.execute_request(req)
    assert res.success is False
    assert "Security Violation" in res.error

def test_workspace_quota_enforcement(secure_registry):
    registry, tmp_path = secure_registry
    
    # Set maximum workspace storage capacity limit to 100 bytes
    old_max = settings.MAX_WORKSPACE_BYTES
    settings.MAX_WORKSPACE_BYTES = 100
    
    try:
        # Write 80 bytes (should pass)
        req_pass = ToolRequest(
            request_id="req_quota_pass",
            tool_name="filesystem.create_text_file",
            arguments={"path": str(tmp_path / "small.txt"), "content": "A" * 80}
        )
        res_pass = registry.execute_request(req_pass)
        assert res_pass.success is True
        
        # Write another 30 bytes (projected size 110 bytes > 100 limit, should be rejected)
        req_fail = ToolRequest(
            request_id="req_quota_fail",
            tool_name="filesystem.create_text_file",
            arguments={"path": str(tmp_path / "overflow.txt"), "content": "B" * 30}
        )
        res_fail = registry.execute_request(req_fail)
        assert res_fail.success is False
        assert "Storage Limit Exceeded" in res_fail.error
        
    finally:
        settings.MAX_WORKSPACE_BYTES = old_max

