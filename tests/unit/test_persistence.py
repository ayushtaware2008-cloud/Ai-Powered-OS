import time
import os
import pytest
from fastapi.testclient import TestClient
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.memory.service import MemoryService, SensitiveDataException
from src.memory.context import ContextService
from src.api.server import app, db_manager, memory_service, context_service
from src.planner.models import TaskPlan, PlanStatus, StepStatus

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_clean_db():
    """Wipe database rows before each test run."""
    db = db_manager
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM executions")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM memory_items")

def test_database_and_schema_creation():
    # Verify tables exist
    db = db_manager
    tables = db.execute_read("SELECT name FROM sqlite_master WHERE type='table'")
    table_names = [t["name"] for t in tables]
    
    assert "plans" in table_names
    assert "plan_steps" in table_names
    assert "executions" in table_names
    assert "events" in table_names
    assert "memory_items" in table_names

def test_plan_and_step_persistence_and_status():
    # Post query to generate and persist plan
    res = client.post("/api/plan", json={"query": "java project structure"})
    assert res.status_code == 200
    plan_id = res.json()["plan_id"]
    
    # Retrieve from DB directly to test persistence
    db = db_manager
    row = db.execute_read_one("SELECT * FROM plans WHERE plan_id = ?", (plan_id,))
    assert row is not None
    assert row["objective"] == "Create Java project structure"
    assert row["status"] in ("APPROVED", "AWAITING_APPROVAL")
    
    step_rows = db.execute_read("SELECT * FROM plan_steps WHERE plan_id = ?", (plan_id,))
    assert len(step_rows) > 0
    
    # Approve plan and assert DB status updates
    if row["status"] == "AWAITING_APPROVAL":
        client.post(f"/api/plan/{plan_id}/approve")
        row_approved = db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", (plan_id,))
        assert row_approved["status"] == "APPROVED"

def test_persistent_idempotency_and_event_logging():
    # Create plan and execution
    res = client.post("/api/plan", json={"query": "java project structure"})
    plan_id = res.json()["plan_id"]
    client.post(f"/api/plan/{plan_id}/approve")
    
    # Execute plan once
    client.post(f"/api/plan/{plan_id}/execute")
    
    db = db_manager
    # Verify execution was cached in executions table
    execs = db.execute_read("SELECT * FROM executions WHERE request_id = ?", (res.json()["request_id"],))
    assert len(execs) > 0
    
    # Verify events table contains trace events
    events = db.execute_read("SELECT * FROM events WHERE plan_id = ?", (plan_id,))
    event_types = [e["event_type"] for e in events]
    assert "PLAN_CREATED" in event_types
    assert "PLAN_STARTED" in event_types
    assert "PLAN_COMPLETED" in event_types

def test_memory_crud_and_search_filters():
    # Create memory via API
    res = client.post(
        "/api/memory",
        json={
            "memory_type": "USER_PREFERENCE",
            "content": "Developer prefers Outfit font styling.",
            "source": "USER_PROVIDED",
            "importance": 5
        }
    )
    assert res.status_code == 200
    mem_id = res.json()["memory_id"]
    
    # Read memory
    row = memory_service.get_memory(mem_id)
    assert row is not None
    assert row["content"] == "Developer prefers Outfit font styling."
    
    # Search memories with type and source filters
    matched = memory_service.search_memory(query="styling", memory_type="USER_PREFERENCE", source="USER_PROVIDED")
    assert len(matched) == 1
    assert matched[0]["memory_id"] == mem_id
    
    # Delete memory
    res_del = client.delete(f"/api/memory/{mem_id}")
    assert res_del.status_code == 200
    assert memory_service.get_memory(mem_id) is None

def test_context_budget_size_limits():
    # Create multiple memory items
    for i in range(15):
        memory_service.create_memory(
            memory_type="FACT",
            content=f"Memory statement number {i} containing arbitrary text data.",
            source="LLM_DERIVED",
            importance=1
        )
        
    # Get context
    res = client.get("/api/context?query=number")
    assert res.status_code == 200
    ctx_string = res.json()["context"]
    
    # Verify context is bounded to maximum items
    assert ctx_string.count("=== CONTEXT DATA BLOCK") <= settings.CONTEXT_BUDGET_ITEMS
    assert len(ctx_string) <= settings.CONTEXT_BUDGET_CHARS
