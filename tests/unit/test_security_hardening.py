import time
import threading
import pytest
from fastapi.testclient import TestClient
from src.core.config import config
from src.core.config.config import settings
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

def test_frontend_xss_protection_checks():
    # Read templates index.html and verify innerHTML is not used for steps
    templates_dir = settings.resolved_workspace.parent / "src" / "api" / "templates"
    index_path = templates_dir / "index.html"
    
    content = index_path.read_text(encoding="utf-8")
    # Verify that we don't use innerHTML in the step rendering loop
    assert "card.innerHTML = " not in content
    # Verify that textContent is used
    assert "textContent =" in content

def test_state_machine_invalid_transitions():
    # Generate plan
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    
    # Force state to COMPLETED manually in the database
    db_manager.execute_write("UPDATE plans SET status = ? WHERE plan_id = ?", (PlanStatus.COMPLETED.value, plan_id))
    
    # Try to execute a completed plan -> reject
    res_exec = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec.status_code == 400
    assert res_exec.json()["detail"]["category"] == "PLAN_ALREADY_EXECUTED"

    # Force status to CANCELLED
    db_manager.execute_write("UPDATE plans SET status = ? WHERE plan_id = ?", (PlanStatus.CANCELLED.value, plan_id))
    res_exec2 = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec2.status_code == 400
    assert res_exec2.json()["detail"]["category"] == "INVALID_STATE"

def test_concurrent_plan_execution_locks():
    # Generate and approve plan
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    client.post(f"/api/plan/{plan_id}/approve")
    
    results = []
    def call_execute():
        response = client.post(f"/api/plan/{plan_id}/execute")
        results.append(response)
        
    # Start two concurrent execution requests using OS threads
    t1 = threading.Thread(target=call_execute)
    t2 = threading.Thread(target=call_execute)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    
    # Assert that only ONE of the execute requests returns success, and the other is rejected
    successes = [r for r in results if r.status_code == 200]
    failures = [r for r in results if r.status_code == 400]
    
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].json()["detail"]["category"] == "PLAN_ALREADY_EXECUTED"

def test_max_active_plans_limit_and_eviction():
    old_max = settings.MAX_ACTIVE_PLANS
    settings.MAX_ACTIVE_PLANS = 3
    
    try:
        # Create 3 plans
        res1 = client.post("/api/plan", json={"query": "java project structure"})
        pid1 = res1.json()["plan_id"]
        res2 = client.post("/api/plan", json={"query": "java project structure"})
        pid2 = res2.json()["plan_id"]
        res3 = client.post("/api/plan", json={"query": "java project structure"})
        pid3 = res3.json()["plan_id"]
        
        # Verify 3 plans exist
        assert len(db_manager.execute_read("SELECT plan_id FROM plans")) == 3
        
        # Try to generate 4th plan. Since all 3 are active (AWAITING_APPROVAL), it must reject with LIMIT_EXCEEDED
        res4 = client.post("/api/plan", json={"query": "java project structure"})
        assert res4.status_code == 400
        assert res4.json()["detail"]["category"] == "LIMIT_EXCEEDED"
        
        # Transition plan 1 to CANCELLED (making it terminated/evictable)
        client.post(f"/api/plan/{pid1}/reject")
        
        # Try generating 4th plan again. It should evict the cancelled plan 1 and succeed
        res4_retry = client.post("/api/plan", json={"query": "java project structure"})
        assert res4_retry.status_code == 200
        assert db_manager.execute_read_one("SELECT plan_id FROM plans WHERE plan_id = ?", (pid1,)) is None
        assert len(db_manager.execute_read("SELECT plan_id FROM plans")) == 3
        
    finally:
        settings.MAX_ACTIVE_PLANS = old_max
