import pytest
from pathlib import Path
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest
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

@pytest.fixture
def test_registry(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    
    # Policy that permits everything for unit testing normal paths
    policy = PermissionPolicy(
        allowed_permissions=[
            PermissionType.FILESYSTEM_READ,
            PermissionType.FILESYSTEM_WRITE,
            PermissionType.SYSTEM_INFO,
            PermissionType.SYSTEM_CONTROL
        ],
        max_allowed_risk=RiskLevel.HIGH
    )
    engine = SecurityEngine(policy)
    registry = ToolRegistry(engine)
    
    # Register all tools
    registry.register_tool(CreateDirectoryTool())
    registry.register_tool(CreateTextFileTool())
    registry.register_tool(ReadTextFileTool())
    registry.register_tool(ListDirectoryTool())
    registry.register_tool(GetCpuUsageTool())
    registry.register_tool(GetMemoryUsageTool())
    registry.register_tool(GetDiskUsageTool())
    registry.register_tool(LaunchApplicationTool())
    
    yield registry, tmp_path
    
    settings.APPROVED_WORKSPACE_DIR = old_workspace

def test_registry_lookup_and_unknown_rejection(test_registry):
    registry, _ = test_registry
    
    # Lookup exists
    tool = registry.get_tool("filesystem.create_directory")
    assert tool.name == "filesystem.create_directory"
    
    # Unknown rejection
    req = ToolRequest(request_id="req_001", tool_name="unknown.tool", arguments={})
    res = registry.execute_request(req)
    assert res.success is False
    assert res.error_category == "NOT_FOUND"

def test_filesystem_workflow(test_registry):
    registry, tmp_path = test_registry
    
    # Create Dir
    req_dir = ToolRequest(
        request_id="req_dir",
        tool_name="filesystem.create_directory",
        arguments={"path": str(tmp_path / "SubDir")}
    )
    res_dir = registry.execute_request(req_dir)
    assert res_dir.success is True
    
    # Create File
    req_file = ToolRequest(
        request_id="req_file",
        tool_name="filesystem.create_text_file",
        arguments={"path": str(tmp_path / "SubDir" / "hello.txt"), "content": "Welcome to AIOS!"}
    )
    res_file = registry.execute_request(req_file)
    assert res_file.success is True
    
    # Read File
    req_read = ToolRequest(
        request_id="req_read",
        tool_name="filesystem.read_text_file",
        arguments={"path": str(tmp_path / "SubDir" / "hello.txt")}
    )
    res_read = registry.execute_request(req_read)
    assert res_read.success is True
    assert res_read.data["content"] == "Welcome to AIOS!"
    
    # List Directory
    req_list = ToolRequest(
        request_id="req_list",
        tool_name="filesystem.list_directory",
        arguments={"path": str(tmp_path / "SubDir")}
    )
    res_list = registry.execute_request(req_list)
    assert res_list.success is True
    assert len(res_list.data["items"]) == 1
    assert res_list.data["items"][0]["name"] == "hello.txt"

def test_system_info_tools(test_registry):
    registry, _ = test_registry
    
    for tool_name in ["system.get_cpu_usage", "system.get_memory_usage", "system.get_disk_usage"]:
        req = ToolRequest(request_id=f"req_{tool_name}", tool_name=tool_name, arguments={})
        res = registry.execute_request(req)
        assert res.success is True
        assert "timestamp" in res.data

def test_application_launch_and_allowlist(test_registry):
    registry, _ = test_registry
    
    # Valid app (we mock it or run it, but notepad usually runs without issues and finishes or runs in bg. 
    # To avoid hanging tests, note that subprocess.Popen is non-blocking!)
    req_launch = ToolRequest(
        request_id="req_launch",
        tool_name="application.launch",
        arguments={"app_name": "notepad"}
    )
    res_launch = registry.execute_request(req_launch)
    assert res_launch.success is True
    assert res_launch.data["pid"] > 0
    
    # Invalid app rejection
    req_bad_launch = ToolRequest(
        request_id="req_bad_launch",
        tool_name="application.launch",
        arguments={"app_name": "malicious.exe"}
    )
    res_bad_launch = registry.execute_request(req_bad_launch)
    assert res_bad_launch.success is False
    assert res_bad_launch.error_category == "EXECUTION_ERROR"
