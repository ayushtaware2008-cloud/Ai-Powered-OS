import time
import json
import pytest
from src.core.database.db import DatabaseManager
from src.core.database.recovery import CrashRecoveryManager

@pytest.fixture
def clean_db():
    db = DatabaseManager()
    db.execute_write("DELETE FROM plan_steps")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM executions")
    db.execute_write("DELETE FROM events")
    return db

def test_startup_recovery_interrupted_states(clean_db):
    db = clean_db
    
    # 1. Insert RUNNING plan and step (interrupted simulation)
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-RUN", "REQ-RUN", "running objective", "MEDIUM", "RUNNING", time.time(), time.time())
    )
    db.execute_write(
        "INSERT INTO plan_steps (plan_id, step_id, execution_id, sequence, description, tool_name, arguments, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-RUN", "STEP-1", "EXEC-1", 1, "desc", "filesystem.create_directory", "{}", "RUNNING")
    )
    
    # 2. Insert COMPLETED, FAILED, APPROVED, CANCELLED plans to assert they are unchanged
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-COMP", "REQ-COMP", "comp objective", "LOW", "COMPLETED", time.time(), time.time())
    )
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-FAIL", "REQ-FAIL", "fail objective", "LOW", "FAILED", time.time(), time.time())
    )
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-APP", "REQ-APP", "app objective", "LOW", "APPROVED", time.time(), time.time())
    )
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-CAN", "REQ-CAN", "can objective", "LOW", "CANCELLED", time.time(), time.time())
    )

    # 3. Perform recovery
    recovered = CrashRecoveryManager.recover_interrupted_plans(db)
    assert recovered == 1
    
    # 4. Verify plan state changed to FAILED
    plan_row = db.execute_read_one("SELECT status, failure_info FROM plans WHERE plan_id = ?", ("PLAN-RUN",))
    assert plan_row["status"] == "FAILED"
    assert "process termination" in plan_row["failure_info"]
    
    # Verify step state changed to FAILED with category PROCESS_INTERRUPTED
    step_row = db.execute_read_one("SELECT status, error, error_category FROM plan_steps WHERE plan_id = ?", ("PLAN-RUN",))
    assert step_row["status"] == "FAILED"
    assert step_row["error_category"] == "PROCESS_INTERRUPTED"

    # Verify other plans remain unchanged
    assert db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", ("PLAN-COMP",))["status"] == "COMPLETED"
    assert db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", ("PLAN-FAIL",))["status"] == "FAILED"
    assert db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", ("PLAN-APP",))["status"] == "APPROVED"
    assert db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", ("PLAN-CAN",))["status"] == "CANCELLED"

    # 5. Verify events logged
    events = db.execute_read("SELECT event_type FROM events WHERE plan_id = ?", ("PLAN-RUN",))
    event_types = [e["event_type"] for e in events]
    assert "PLAN_RECOVERED_AFTER_CRASH" in event_types
    assert "STEP_INTERRUPTED_AFTER_RESTART" in event_types

    # 6. Verify recovery is idempotent
    recovered_again = CrashRecoveryManager.recover_interrupted_plans(db)
    assert recovered_again == 0

def test_multiple_interrupted_plans_and_steps(clean_db):
    db = clean_db
    
    # Insert multiple plans and steps
    for i in range(3):
        pid = f"PLAN-RUN-{i}"
        db.execute_write(
            "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, f"REQ-{i}", "obj", "LOW", "RUNNING", time.time(), time.time())
        )
        db.execute_write(
            "INSERT INTO plan_steps (plan_id, step_id, execution_id, sequence, description, tool_name, arguments, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, "STEP-1", f"EXEC-{i}", 1, "desc", "filesystem.create_directory", "{}", "RUNNING")
        )
        
    recovered = CrashRecoveryManager.recover_interrupted_plans(db)
    assert recovered == 3

def test_database_failure_during_recovery_rollback(clean_db):
    db = clean_db
    
    db.execute_write(
        "INSERT INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("PLAN-ROLL", "REQ-ROLL", "obj", "LOW", "RUNNING", time.time(), time.time())
    )
    
    # Mock connection factory to return a wrapper
    original_conn_func = db.get_connection
    
    class MockCursor:
        def __init__(self, real_cursor):
            self.real_cursor = real_cursor
        def execute(self, query, params=()):
            if "INSERT INTO events" in query:
                raise Exception("Simulated DB Write Failure")
            return self.real_cursor.execute(query, params)
        def fetchall(self):
            return self.real_cursor.fetchall()
        def fetchone(self):
            return self.real_cursor.fetchone()
            
    class MockConnection:
        def __init__(self, real_conn):
            self.real_conn = real_conn
        def cursor(self):
            return MockCursor(self.real_conn.cursor())
        def commit(self):
            self.real_conn.commit()
        def rollback(self):
            self.real_conn.rollback()
        def close(self):
            self.real_conn.close()
        def __enter__(self):
            return self
        def __exit__(self, exc_type, exc_val, exc_tb):
            if exc_type is not None:
                self.rollback()
            else:
                self.commit()
            self.close()
            return False
            
    def mock_get_conn():
        return MockConnection(original_conn_func())
        
    db.get_connection = mock_get_conn
    
    # Assert exception raised during recovery
    with pytest.raises(Exception, match="Simulated DB Write Failure"):
        CrashRecoveryManager.recover_interrupted_plans(db)
        
    # Restore connection factory
    db.get_connection = original_conn_func
    
    # Verify rollback: plan must still be in RUNNING state
    plan_row = db.execute_read_one("SELECT status FROM plans WHERE plan_id = ?", ("PLAN-ROLL",))
    assert plan_row["status"] == "RUNNING"
