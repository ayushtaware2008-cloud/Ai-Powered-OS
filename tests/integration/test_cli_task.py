import pytest
from src.api.cli import initialize_all
from src.core.task import TaskService, TaskStatus, TaskApprovalStatus

@pytest.fixture
def cli_stack():
    import shutil
    from src.core.config.config import settings
    ws = settings.resolved_workspace
    demo_dir = ws / "DemoProject"
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)

    stack = initialize_all()
    db = stack["db_manager"]
    db.execute_write("DELETE FROM tasks")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM executions")
    yield stack
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)

def test_cli_initialize_all_provides_task_service(cli_stack):
    """Verify initialize_all includes TaskService for shared workflow execution."""
    assert "task_service" in cli_stack
    assert isinstance(cli_stack["task_service"], TaskService)

def test_cli_task_lifecycle(cli_stack):
    """Test CLI invoking TaskService and approving task."""
    task_service: TaskService = cli_stack["task_service"]

    # 1. User starts task
    task = task_service.create_task("Create a project called DemoProject")
    assert task.status == TaskStatus.AWAITING_APPROVAL
    assert task.plan is not None
    assert len(task.plan.steps) == 3

    # 2. CLI prompts user and user enters 'y'
    executed = task_service.approve_task(task.task_id)
    assert executed.status == TaskStatus.COMPLETED
    assert executed.execution_progress == 1.0
    assert executed.verification_result["verified"] is True
