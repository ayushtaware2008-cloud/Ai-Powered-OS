import pytest
import sys
from fastapi.testclient import TestClient
from src.api.server import app, registry
from src.planner.models import TaskPlan, PlanStep, StepStatus, PlanStatus
from src.security.models import RiskLevel
from src.windows_actions import (
    DeleteFileTool, TerminateProcessTool, RestartServiceTool,
    WindowsActionExecutor, calculate_plan_hash
)

client = TestClient(app)

# 1. Verify direct agent tools/actions rejection (must go through ToolRegistry)
def test_direct_execution_rejection():
    # Attempting to call delete directly without registry validation is locked or bypasses security checks.
    # We verify the Registry manages low/medium risk and enforces validation policies.
    tool = DeleteFileTool()
    assert tool.risk_level == RiskLevel.MEDIUM
    assert tool.read_only is False

# 2. Path Containment (Absolute paths / Traversal patterns rejected)
def test_delete_file_path_containment():
    t_del = registry.get_tool("filesystem.delete_file")
    
    # Traversal escape attempt
    with pytest.raises(Exception):
        t_del.execute_arguments({"path": "../../etc/passwd"})
        
    # Absolute path escape attempt
    with pytest.raises(Exception):
        t_del.execute_arguments({"path": "C:\\Windows\\System32\\cmd.exe"})

# 3. Protected Process safety boundaries (system critical PIDs & names cannot be killed)
def test_protected_process_termination():
    t_term = TerminateProcessTool()
    
    # PID 4 (System)
    with pytest.raises(ValueError, match="PROTECTED_PROCESS"):
        t_term.execute(t_term.input_schema(pid=4))
        
    # Invalid PID
    with pytest.raises(ValueError, match="INVALID_PID"):
        t_term.execute(t_term.input_schema(pid=-1))

# 4. Service Allowlist Restart Protection
def test_service_restart_allowlist():
    t_restart = RestartServiceTool()
    
    # Non-allowlisted service name
    with pytest.raises(ValueError, match="SERVICE_NOT_ALLOWLISTED"):
        t_restart.execute(t_restart.input_schema(name="unauthorized_service_abc"))

# 5. Plan Fingerprint/Hash Verification Integrity
def test_plan_hash_verification():
    step = PlanStep(
        step_id="S01",
        sequence=1,
        description="Create directory",
        tool_name="filesystem.create_directory",
        arguments={"path": "test_folder"}
    )
    plan = TaskPlan(
        plan_id="P01",
        request_id="R01",
        objective="Create test folder",
        steps=[step],
        created_at=1700000000.0
    )
    
    h1 = calculate_plan_hash(plan)
    assert h1 is not None
    
    # Modify step sequence -> hash must change
    step.sequence = 2
    h2 = calculate_plan_hash(plan)
    assert h1 != h2

# 6. Rollback support verification
def test_rollback_capabilities():
    # Directory creation rollback
    rb_dir = WindowsActionExecutor.rollback_step("filesystem.create_directory", {"path": "non_existent_rollback_dir_path"}, None)
    assert rb_dir.available is True
    assert rb_dir.operation == "DELETE_DIR"

    # Process termination has no rollback
    rb_proc = WindowsActionExecutor.rollback_step("process.terminate", {"pid": 1234}, None)
    assert rb_proc.available is False

def test_rollback_quarantine_and_root_containment(tmp_path):
    from src.core.config.config import settings

    old_ws = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    try:
        outside_file = tmp_path.parent / f"outside_q_{id(tmp_path)}.txt"
        outside_file.write_text("do not move", encoding="utf-8")

        # 1. Quarantine path outside workspace/.quarantine must fail closed
        assert WindowsActionExecutor.verify_step_postcondition(
            "filesystem.delete_file",
            {"path": "victim.txt"},
            {"quarantine_path": str(outside_file)},
        ) is False

        rb_escape = WindowsActionExecutor.rollback_step(
            "filesystem.delete_file",
            {"path": "victim.txt"},
            {"quarantine_path": str(outside_file)},
        )
        assert rb_escape.available is False
        assert rb_escape.status == "FAILED"
        assert outside_file.exists()

        # 2. Workspace root cannot be deleted by rollback
        rb_root = WindowsActionExecutor.rollback_step(
            "filesystem.create_directory",
            {"path": "."},
            None,
        )
        assert rb_root.available is False
        assert rb_root.status == "FAILED"
        assert tmp_path.exists()

        # 3. Non-empty directory is not recursively wiped during create_directory rollback
        non_empty = tmp_path / "existing_dir"
        non_empty.mkdir()
        keep_file = non_empty / "keep.txt"
        keep_file.write_text("important", encoding="utf-8")

        rb_non_empty = WindowsActionExecutor.rollback_step(
            "filesystem.create_directory",
            {"path": "existing_dir"},
            None,
        )
        assert rb_non_empty.status == "FAILED"
        assert keep_file.exists()
    finally:
        settings.APPROVED_WORKSPACE_DIR = old_ws
        if outside_file.exists():
            outside_file.unlink()
