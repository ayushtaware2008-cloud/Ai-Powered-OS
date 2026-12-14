import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from src.core.config.config import settings
from src.api.server import app, db_manager

client = TestClient(app)

@pytest.fixture(autouse=True)
def clean_db():
    db_manager.execute_write("DELETE FROM tasks")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM executions")
    ws = settings.resolved_workspace
    demo_dir = ws / "DemoProject"
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)
    yield
    if demo_dir.exists():
        shutil.rmtree(str(demo_dir), ignore_errors=True)

def test_api_create_and_get_task():
    """Test POST /tasks and GET /tasks/{id}."""
    res = client.post("/tasks", json={"query": "Create a project called DemoProject"})
    assert res.status_code == 200
    data = res.json()
    assert "task_id" in data
    assert data["status"] == "AWAITING_APPROVAL"
    assert data["risk_level"] == "LOW"
    assert data["approval_status"] == "PENDING"
    assert len(data["plan"]["steps"]) == 3

    task_id = data["task_id"]

    # Test GET /tasks/{id}
    res_get = client.get(f"/tasks/{task_id}")
    assert res_get.status_code == 200
    assert res_get.json()["task_id"] == task_id

    # Test GET /api/tasks/{id} alias
    res_get_alias = client.get(f"/api/tasks/{task_id}")
    assert res_get_alias.status_code == 200
    assert res_get_alias.json()["task_id"] == task_id

def test_api_get_task_plan_and_status():
    """Test GET /tasks/{id}/plan and GET /tasks/{id}/status."""
    res = client.post("/api/tasks", json={"query": "Create a project called DemoProject"})
    task_id = res.json()["task_id"]

    # Plan endpoint
    res_plan = client.get(f"/api/tasks/{task_id}/plan")
    assert res_plan.status_code == 200
    assert len(res_plan.json()["steps"]) == 3

    # Status endpoint
    res_status = client.get(f"/api/tasks/{task_id}/status")
    assert res_status.status_code == 200
    assert res_status.json()["status"] == "AWAITING_APPROVAL"
    assert len(res_status.json()["steps"]) == 3

def test_api_approve_task_execution():
    """Test POST /tasks/{id}/approve."""
    res = client.post("/tasks", json={"query": "Create a project called DemoProject"})
    task_id = res.json()["task_id"]

    res_app = client.post(f"/tasks/{task_id}/approve", json={"reason": "Approved by user"})
    assert res_app.status_code == 200
    approved_data = res_app.json()
    assert approved_data["status"] == "COMPLETED"
    assert approved_data["approval_status"] == "APPROVED"
    assert approved_data["execution_progress"] == 1.0

    # Verify audit endpoint
    res_audit = client.get(f"/tasks/{task_id}/audit")
    assert res_audit.status_code == 200
    events = res_audit.json()
    event_types = [e["event_type"] for e in events]
    assert "APPROVAL_GRANTED" in event_types
    assert "TASK_COMPLETED" in event_types

def test_api_reject_task():
    """Test POST /tasks/{id}/reject."""
    res = client.post("/tasks", json={"query": "Create a project called DemoProject"})
    task_id = res.json()["task_id"]

    res_rej = client.post(f"/tasks/{task_id}/reject", json={"reason": "Security review denied"})
    assert res_rej.status_code == 200
    assert res_rej.json()["status"] == "REJECTED"
    assert res_rej.json()["approval_status"] == "REJECTED"

def test_api_list_tasks():
    """Test GET /tasks list endpoint."""
    client.post("/tasks", json={"query": "Create a project called DemoProject"})
    client.post("/tasks", json={"query": "Show system health"})

    res_list = client.get("/tasks")
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 2
