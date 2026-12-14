import pytest
from fastapi.testclient import TestClient
from src.core.config import config
from src.api.server import app, db_manager
from src.planner.models import PlanStatus

client = TestClient(app)

@pytest.fixture(autouse=True)
def clear_db():
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM executions")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM memory_items")

def test_api_plan_generation_and_retrieval():
    # Valid query
    res = client.post("/api/plan", json={"query": "java project structure"})
    assert res.status_code == 200
    data = res.json()
    assert "plan_id" in data
    assert data["objective"] == "Create Java project structure"
    
    # Query details
    plan_id = data["plan_id"]
    res_get = client.get(f"/api/plan/{plan_id}")
    assert res_get.status_code == 200
    assert res_get.json()["plan_id"] == plan_id

def test_api_plan_not_found():
    res = client.get("/api/plan/PLAN-NON-EXISTENT")
    assert res.status_code == 404
    assert res.json()["detail"]["category"] == "PLAN_NOT_FOUND"

def test_api_approval_rejection_workflows():
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    
    # Plan is AWAITING_APPROVAL because of MEDIUM risk tool
    assert res.json()["status"] == "AWAITING_APPROVAL"
    
    # Reject first
    res_rej = client.post(f"/api/plan/{plan_id}/reject")
    assert res_rej.status_code == 200
    assert res_rej.json()["status"] == "CANCELLED"
    
    # Generate new
    res2 = client.post("/api/plan", json={"query": "java project structure"})
    plan_id2 = res2.json()["plan_id"]
    
    # Approve
    res_app = client.post(f"/api/plan/{plan_id2}/approve")
    assert res_app.status_code == 200
    assert res_app.json()["status"] == "APPROVED"

def test_api_execution_without_approval_rejected():
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    
    # Try execution (status is AWAITING_APPROVAL)
    res_exec = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec.status_code == 403
    assert res_exec.json()["detail"]["category"] == "APPROVAL_REQUIRED"

def test_api_duplicate_execution_rejected():
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    
    # Approve and execute
    client.post(f"/api/plan/{plan_id}/approve")
    res_exec = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec.status_code == 200
    assert res_exec.json()["status"] == "COMPLETED"
    
    # Try executing again
    res_exec2 = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec2.status_code == 400
    assert res_exec2.json()["detail"]["category"] == "PLAN_ALREADY_EXECUTED"

def test_api_invalid_and_dangerous_plan_rejection():
    # Query maps to dangerous plan containing system.execute_command
    res = client.post("/api/plan", json={"query": "dangerous plan"})
    # Rejects during validation dry-run, returns 400
    assert res.status_code == 400
    assert res.json()["detail"]["category"] == "PLAN_VALIDATION_FAILED"

def test_api_malformed_input():
    # Empty payload
    res = client.post("/api/plan", json={})
    assert res.status_code == 422

def test_dashboard_route():
    res = client.get("/")
    assert res.status_code == 200
    assert "AIOS — Developer Web Dashboard" in res.text

def test_get_events():
    res = client.get("/api/events")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

def test_api_token_guard_when_configured(monkeypatch):
    monkeypatch.setattr(config.settings, "AIOS_API_TOKEN", "test-secret-token")

    # Missing token on mutating endpoint is rejected with 401
    res_missing = client.post("/api/plan", json={"query": "java project structure"})
    assert res_missing.status_code == 401
    assert res_missing.json()["detail"]["category"] == "UNAUTHORIZED"

    # Wrong token is rejected with 401
    res_wrong = client.post(
        "/api/plan",
        json={"query": "java project structure"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert res_wrong.status_code == 401

    # Valid Bearer token succeeds
    res_bearer = client.post(
        "/api/plan",
        json={"query": "java project structure"},
        headers={"Authorization": "Bearer test-secret-token"},
    )
    assert res_bearer.status_code == 200
    plan_id = res_bearer.json()["plan_id"]

    # Valid X-AIOS-Token header succeeds on approval endpoint
    res_approve = client.post(
        f"/api/plan/{plan_id}/approve",
        headers={"X-AIOS-Token": "test-secret-token"},
    )
    assert res_approve.status_code == 200
    assert res_approve.json()["status"] == "APPROVED"

    # Read-only dashboard and events routes remain accessible
    assert client.get("/").status_code == 200
    assert client.get("/api/events").status_code == 200

def test_config_defaults_derive_from_repo_root():
    from pathlib import Path

    repo_root = Path(config.__file__).resolve().parents[3]
    fresh = config.Settings()
    assert fresh.APPROVED_WORKSPACE_DIR == repo_root / "workspace"
    assert fresh.AIOS_DATA_DIR == repo_root / "workspace" / ".aios_data"
    assert fresh.AIOS_DB_PATH == repo_root / "workspace" / ".aios_data" / "aios.db"
