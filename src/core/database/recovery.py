import time
import uuid
import json
from typing import Dict
from src.core.database.db import DatabaseManager
from src.core.logging.logger import logger

class CrashRecoveryManager:
    @staticmethod
    def recover_interrupted_plans(db: DatabaseManager) -> int:
        """Scan plans and steps in sqlite state and transition RUNNING states to FAILED."""
        # Query plans stuck in RUNNING
        running_plans = db.execute_read("SELECT plan_id, request_id FROM plans WHERE status = 'RUNNING'")
        if not running_plans:
            return 0

        recovered_count = 0
        conn = db.get_connection()
        try:
            cursor = conn.cursor()
            
            for p in running_plans:
                plan_id = p["plan_id"]
                req_id = p["request_id"]
                now = time.time()
                
                # 1. Update plan status
                cursor.execute(
                    """
                    UPDATE plans 
                    SET status = 'FAILED', failure_info = 'Execution interrupted by process termination.', updated_at = ?, completed_at = ?
                    WHERE plan_id = ?
                    """,
                    (now, now, plan_id)
                )
                
                # 2. Query steps in RUNNING state for this plan
                running_steps = db.execute_read(
                    "SELECT step_id, execution_id FROM plan_steps WHERE plan_id = ? AND status = 'RUNNING'",
                    (plan_id,)
                )
                
                for s in running_steps:
                    step_id = s["step_id"]
                    exec_id = s["execution_id"]
                    
                    err_msg = 'Execution interrupted by process termination.'
                    err_cat = 'PROCESS_INTERRUPTED'
                    
                    # Update step status
                    cursor.execute(
                        """
                        UPDATE plan_steps
                        SET status = 'FAILED', error = ?, error_category = ?
                        WHERE plan_id = ? AND step_id = ?
                        """,
                        (err_msg, err_cat, plan_id, step_id)
                    )
                    
                    # Log step interruption event
                    evt_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
                    meta = json.dumps({"step_id": step_id, "execution_id": exec_id})
                    cursor.execute(
                        """
                        INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (evt_id, req_id, plan_id, step_id, exec_id, "STEP_INTERRUPTED_AFTER_RESTART", now, meta)
                    )

                # Log plan recovery event
                evt_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
                meta = json.dumps({"plan_id": plan_id})
                cursor.execute(
                    """
                    INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (evt_id, req_id, plan_id, None, None, "PLAN_RECOVERED_AFTER_CRASH", now, meta)
                )
                
                recovered_count += 1
                
            conn.commit()
            logger.info(f"Crash Recovery: Recovered {recovered_count} interrupted plans from RUNNING state.")
            
        except Exception as e:
            conn.rollback()
            logger.error(f"Crash Recovery: Database failure during recovery transaction. Rolled back. Error: {str(e)}")
            raise e
        finally:
            conn.close()

        return recovered_count

    @staticmethod
    def recover_interrupted_tasks(db: DatabaseManager) -> int:
        """Scan tasks in sqlite state and transition in-flight (EXECUTING, VERIFYING, PLANNING, VALIDATING) states to FAILED."""
        in_flight_tasks = db.execute_read(
            "SELECT task_id, request_id, plan_id, status FROM tasks WHERE status IN ('EXECUTING', 'VERIFYING', 'PLANNING', 'VALIDATING')"
        )
        if not in_flight_tasks:
            return 0

        recovered_count = 0
        conn = db.get_connection()
        try:
            cursor = conn.cursor()
            for t in in_flight_tasks:
                task_id = t["task_id"]
                req_id = t["request_id"]
                plan_id = t["plan_id"]
                prev_status = t["status"]
                now = time.time()
                
                cursor.execute(
                    """
                    UPDATE tasks 
                    SET status = 'FAILED', failure_info = 'Task execution interrupted by process termination.', updated_at = ?, completed_at = ?
                    WHERE task_id = ?
                    """,
                    (now, now, task_id)
                )

                evt_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
                meta = json.dumps({"task_id": task_id, "previous_status": prev_status, "recovery_action": "TRANSITION_TO_FAILED"})
                cursor.execute(
                    """
                    INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (evt_id, req_id, plan_id, None, None, "TASK_RECOVERED_AFTER_CRASH", now, meta)
                )
                recovered_count += 1

            conn.commit()
            logger.info(f"Crash Recovery: Recovered {recovered_count} interrupted tasks from in-flight states.")
        except Exception as e:
            conn.rollback()
            logger.error(f"Crash Recovery: Failed recovering tasks. Error: {str(e)}")
            raise e
        finally:
            conn.close()

        return recovered_count

    @staticmethod
    def recover_all(db: DatabaseManager) -> Dict[str, int]:
        """Recover all interrupted plans and tasks."""
        plans_recovered = CrashRecoveryManager.recover_interrupted_plans(db)
        tasks_recovered = CrashRecoveryManager.recover_interrupted_tasks(db)
        return {
            "plans_recovered": plans_recovered,
            "tasks_recovered": tasks_recovered
        }
