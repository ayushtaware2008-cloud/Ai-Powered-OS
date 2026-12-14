import time
import json
import uuid
from typing import Dict, List, Set, Optional, Any
from src.core.config.config import settings
from src.core.logging.logger import logger
from src.security.models import RiskLevel
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest, ToolResult
from src.planner.models import TaskPlan, PlanStep, PlanStatus, StepStatus
from src.planner.validator import PlanValidator

class PlanExecutor:
    def __init__(self, registry: ToolRegistry, validator: PlanValidator):
        self.registry = registry
        self.validator = validator

    def aggregate_risk(self, plan: TaskPlan) -> RiskLevel:
        """Derive the aggregated risk of the plan based on the highest risk step."""
        risk_hierarchy = {
            RiskLevel.LOW: 0,
            RiskLevel.MEDIUM: 1,
            RiskLevel.HIGH: 2,
            RiskLevel.CRITICAL: 3
        }
        
        max_val = 0
        for step in plan.steps:
            try:
                tool = self.registry.get_tool(step.tool_name)
                val = risk_hierarchy.get(tool.risk_level, 0)
                if val > max_val:
                    max_val = val
            except KeyError:
                pass
                
        reverse_map = {v: k for k, v in risk_hierarchy.items()}
        return reverse_map.get(max_val, RiskLevel.LOW)

    def log_event(
        self,
        plan: TaskPlan,
        event_type: str,
        step_id: Optional[str] = None,
        execution_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Log plan-specific lifecycle events to the database."""
        db = self.registry.security_engine.db
        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        metadata_str = json.dumps(metadata or {})
        db.execute_write(
            """
            INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, plan.request_id, plan.plan_id, step_id, execution_id, event_type, time.time(), metadata_str)
        )

    def persist_plan(self, plan: TaskPlan) -> None:
        """Save/update the TaskPlan state and all its steps in the SQLite database."""
        db = self.registry.security_engine.db
        
        # Calculate/update plan hash
        from src.windows_actions import calculate_plan_hash
        plan.plan_hash = calculate_plan_hash(plan)

        # Save plan
        db.execute_write(
            """
            INSERT OR REPLACE INTO plans (plan_id, request_id, objective, risk_level, status, created_at, updated_at, completed_at, failure_info, plan_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (plan.plan_id, plan.request_id, plan.objective, plan.risk_level.value, plan.status.value, plan.created_at, time.time(), plan.completed_at, plan.failure_info, plan.plan_hash)
        )
        
        # Save steps
        for step in plan.steps:
            args_str = json.dumps(step.arguments)
            res_str = json.dumps(step.result) if step.result else None
            db.execute_write(
                """
                INSERT OR REPLACE INTO plan_steps (plan_id, step_id, execution_id, sequence, description, tool_name, arguments, status, result, error, error_category)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (plan.plan_id, step.step_id, step.execution_id, step.sequence, step.description, step.tool_name, args_str, step.status.value, res_str, step.error, step.error_category)
            )

    def prepare_plan(self, plan: TaskPlan) -> None:
        """Validate and prepare a plan for execution, setting status and aggregated risk."""
        # 1. Validate structural and security properties
        self.validator.validate(plan)
        
        # 2. Aggregated Risk calculation
        plan.risk_level = self.aggregate_risk(plan)
        plan.status = PlanStatus.VALIDATED
        
        # Check if plan contains mutating actions
        has_mutations = False
        for step in plan.steps:
            try:
                tool = self.registry.get_tool(step.tool_name)
                if not getattr(tool, "read_only", True):
                    has_mutations = True
                    break
            except KeyError:
                pass

        # 3. Determine approval state
        if plan.risk_level == RiskLevel.LOW and settings.PLAN_AUTO_EXECUTE_LOW_RISK and not has_mutations:
            plan.status = PlanStatus.APPROVED
            logger.info(f"[{plan.request_id}] Low risk plan automatically approved.")
        else:
            plan.status = PlanStatus.AWAITING_APPROVAL
            logger.info(f"[{plan.request_id}] Plan requires approval due to risk level '{plan.risk_level.value}' or mutations.")
            
        # Persist DRAFT -> VALIDATED/AWAITING_APPROVAL/APPROVED state
        self.persist_plan(plan)
        self.log_event(plan, "PLAN_CREATED", metadata={"plan_id": plan.plan_id})
        self.log_event(plan, "PLAN_VALIDATED", metadata={"plan_id": plan.plan_id})

    def approve_plan(self, plan: TaskPlan) -> None:
        """Explicitly approve a plan currently awaiting approval."""
        if plan.status != PlanStatus.AWAITING_APPROVAL:
            raise ValueError(f"Plan cannot be approved from status: {plan.status.value}")
        plan.status = PlanStatus.APPROVED
        self.persist_plan(plan)
        self.log_event(plan, "PLAN_APPROVED", metadata={"plan_id": plan.plan_id})
        logger.info(f"[{plan.request_id}] Plan '{plan.plan_id}' approved.")

    def reject_plan(self, plan: TaskPlan) -> None:
        """Explicitly reject/cancel a plan."""
        plan.status = PlanStatus.CANCELLED
        self.persist_plan(plan)
        self.log_event(plan, "PLAN_REJECTED", metadata={"plan_id": plan.plan_id})
        logger.info(f"[{plan.request_id}] Plan '{plan.plan_id}' rejected/cancelled.")

    def _rollback_executed_steps(self, plan: TaskPlan, steps_to_rollback: List[tuple]) -> None:
        """Best-effort, audited rollback of executed mutating steps in reverse order."""
        from src.windows_actions.executor import WindowsActionExecutor

        for rb_step, rb_data in reversed(steps_to_rollback):
            try:
                tool = self.registry.get_tool(rb_step.tool_name)
                if getattr(tool, "read_only", True):
                    continue
            except KeyError:
                continue

            rb_result = WindowsActionExecutor.rollback_step(rb_step.tool_name, rb_step.arguments, rb_data)
            if not rb_result.available:
                continue

            event_type = "STEP_ROLLED_BACK" if rb_result.status == "COMPLETED" else "STEP_ROLLBACK_FAILED"
            self.log_event(
                plan,
                event_type,
                step_id=rb_step.step_id,
                execution_id=rb_step.execution_id,
                metadata={
                    "tool_name": rb_step.tool_name,
                    "operation": rb_result.operation,
                    "status": rb_result.status,
                },
            )

    def _fail_plan_at_step(
        self,
        plan: TaskPlan,
        sorted_steps: List[PlanStep],
        failed_step: PlanStep,
        error_msg: str,
        error_category: Optional[str],
        rollback_candidates: Optional[List[tuple]] = None,
    ) -> TaskPlan:
        """Persist step/plan failure, mark remaining steps SKIPPED, and roll back mutating candidates."""
        db = self.registry.security_engine.db

        failed_step.status = StepStatus.FAILED
        failed_step.error = error_msg
        failed_step.error_category = error_category
        db.execute_write(
            "UPDATE plan_steps SET status = ?, error = ?, error_category = ? WHERE plan_id = ? AND step_id = ?",
            (StepStatus.FAILED.value, error_msg, error_category, plan.plan_id, failed_step.step_id),
        )
        self.log_event(
            plan,
            "STEP_FAILED",
            step_id=failed_step.step_id,
            execution_id=failed_step.execution_id,
            metadata={"error": error_msg},
        )
        logger.error(f"[{plan.request_id}] Step '{failed_step.step_id}' failed: {error_msg} ({error_category})")

        if rollback_candidates:
            self._rollback_executed_steps(plan, rollback_candidates)

        plan.status = PlanStatus.FAILED
        plan.failure_info = f"Step '{failed_step.step_id}' failed: {error_msg}"
        plan.completed_at = time.time()

        db.execute_write(
            "UPDATE plans SET status = ?, updated_at = ?, completed_at = ?, failure_info = ? WHERE plan_id = ?",
            (PlanStatus.FAILED.value, time.time(), plan.completed_at, plan.failure_info, plan.plan_id),
        )

        for remaining_step in sorted_steps:
            if remaining_step.status == StepStatus.PENDING:
                remaining_step.status = StepStatus.SKIPPED
                db.execute_write(
                    "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.SKIPPED.value, plan.plan_id, remaining_step.step_id),
                )

        self.log_event(plan, "PLAN_FAILED", metadata={"plan_id": plan.plan_id, "error": plan.failure_info})
        return plan

    def execute_plan(self, plan: TaskPlan) -> TaskPlan:
        """Execute all steps of an approved TaskPlan sequentially, respecting dependency ordering."""
        if plan.status != PlanStatus.APPROVED:
            raise ValueError(f"Cannot execute plan in status: {plan.status.value}")

        db = self.registry.security_engine.db
        
        # Verify Plan Hash matches database approved plan hash (Integrity Check)
        row = db.execute_read("SELECT plan_hash FROM plans WHERE plan_id = ?", (plan.plan_id,))
        if not row or not row[0] or row[0]["plan_hash"] != plan.plan_hash:
            plan.status = PlanStatus.FAILED
            plan.failure_info = "PLAN_CHANGED_AFTER_APPROVAL"
            db.execute_write("UPDATE plans SET status = ?, failure_info = ? WHERE plan_id = ?", (PlanStatus.FAILED.value, plan.failure_info, plan.plan_id))
            raise ValueError("PLAN_CHANGED_AFTER_APPROVAL")

        plan.status = PlanStatus.RUNNING
        self.persist_plan(plan)
        self.log_event(plan, "PLAN_STARTED", metadata={"plan_id": plan.plan_id})
        
        logger.info(f"[{plan.request_id}] Execution started for Plan '{plan.plan_id}'")

        db = self.registry.security_engine.db
        steps_map: Dict[str, PlanStep] = {s.step_id: s for s in plan.steps}
        sorted_steps = sorted(plan.steps, key=lambda s: s.sequence)
        executed_mutating_steps: List[tuple] = []

        for step in sorted_steps:
            # Check dependencies
            dep_failed = False
            for dep_id in step.depends_on:
                dep_step = steps_map[dep_id]
                if dep_step.status != StepStatus.SUCCESS:
                    dep_failed = True
                    break

            if dep_failed:
                step.status = StepStatus.SKIPPED
                db.execute_write(
                    "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.SKIPPED.value, plan.plan_id, step.step_id)
                )
                logger.info(f"[{plan.request_id}] Step '{step.step_id}' SKIPPED because dependencies failed.")
                continue

            # Execute step
            step.status = StepStatus.RUNNING
            if not step.execution_id:
                step.execution_id = f"{plan.request_id}-STEP-{step.step_id}-EXEC-001"

            db.execute_write(
                "UPDATE plan_steps SET status = ?, execution_id = ? WHERE plan_id = ? AND step_id = ?",
                (StepStatus.RUNNING.value, step.execution_id, plan.plan_id, step.step_id)
            )
            self.log_event(plan, "STEP_STARTED", step_id=step.step_id, execution_id=step.execution_id)

            logger.info(f"[{plan.request_id}] Executing step '{step.step_id}' using tool '{step.tool_name}'...")
            
            tool_req = ToolRequest(
                request_id=plan.request_id,
                tool_name=step.tool_name,
                arguments=step.arguments,
                step_id=step.step_id,
                execution_id=step.execution_id
            )

            res: ToolResult = self.registry.execute_request(tool_req)

            if res.success:
                from src.windows_actions.executor import WindowsActionExecutor
                verified = WindowsActionExecutor.verify_step_postcondition(step.tool_name, step.arguments, res.data)
                
                if verified:
                    step.status = StepStatus.SUCCESS
                    step.result = res.data
                    executed_mutating_steps.append((step, res.data))
                    res_str = json.dumps(res.data)
                    db.execute_write(
                        "UPDATE plan_steps SET status = ?, result = ? WHERE plan_id = ? AND step_id = ?",
                        (StepStatus.SUCCESS.value, res_str, plan.plan_id, step.step_id)
                    )
                    self.log_event(plan, "STEP_COMPLETED", step_id=step.step_id, execution_id=step.execution_id)
                    logger.info(f"[{plan.request_id}] Step '{step.step_id}' succeeded.")
                else:
                    res.success = False
                    res.error = "Verification failed after execution"
                    res.error_category = "ACTION_VERIFICATION_FAILED"
                    self.log_event(plan, "ACTION_VERIFICATION_FAILED", step_id=step.step_id, execution_id=step.execution_id)
                    rollback_list = executed_mutating_steps + [(step, res.data)]
                    return self._fail_plan_at_step(
                        plan,
                        sorted_steps,
                        step,
                        res.error,
                        res.error_category,
                        rollback_candidates=rollback_list,
                    )
            else:
                return self._fail_plan_at_step(
                    plan,
                    sorted_steps,
                    step,
                    res.error or "Step execution failed",
                    res.error_category,
                    rollback_candidates=executed_mutating_steps,
                )

        # If we successfully executed all steps
        plan.status = PlanStatus.COMPLETED
        plan.completed_at = time.time()
        db.execute_write(
            "UPDATE plans SET status = ?, updated_at = ?, completed_at = ? WHERE plan_id = ?",
            (PlanStatus.COMPLETED.value, time.time(), plan.completed_at, plan.plan_id)
        )
        self.log_event(plan, "PLAN_COMPLETED", metadata={"plan_id": plan.plan_id})
        logger.info(f"[{plan.request_id}] Plan '{plan.plan_id}' completed successfully.")
        return plan
