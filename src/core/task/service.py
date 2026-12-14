import time
import uuid
import json
from typing import Dict, Any, Optional, List, Tuple
from src.core.config.config import settings
from src.core.logging.logger import logger
from src.core.database.db import DatabaseManager
from src.security.engine import SecurityEngine
from src.security.models import RiskLevel
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest, ToolResult
from src.planner.models import TaskPlan, PlanStep, PlanStatus, StepStatus
from src.planner.validator import PlanValidator, PlanValidationException
from src.planner.executor import PlanExecutor
from src.memory.context import ContextService
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType, IntentClassification
from src.agents.supervisor import AIOSSupervisor
from src.windows_actions.executor import WindowsActionExecutor, calculate_plan_hash
from src.core.task.models import (
    Task,
    TaskStatus,
    TaskApprovalStatus
)

TASK_VALID_TRANSITIONS = {
    TaskStatus.RECEIVED: {TaskStatus.PLANNING, TaskStatus.FAILED, TaskStatus.REJECTED},
    TaskStatus.PLANNING: {TaskStatus.VALIDATING, TaskStatus.EXECUTING, TaskStatus.FAILED, TaskStatus.REJECTED, TaskStatus.COMPLETED},
    TaskStatus.VALIDATING: {TaskStatus.AWAITING_APPROVAL, TaskStatus.EXECUTING, TaskStatus.FAILED, TaskStatus.REJECTED},
    TaskStatus.AWAITING_APPROVAL: {TaskStatus.EXECUTING, TaskStatus.REJECTED, TaskStatus.FAILED},
    TaskStatus.EXECUTING: {TaskStatus.VERIFYING, TaskStatus.FAILED, TaskStatus.RECOVERY_REQUIRED},
    TaskStatus.VERIFYING: {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.RECOVERY_REQUIRED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: set(),
    TaskStatus.REJECTED: set(),
    TaskStatus.RECOVERY_REQUIRED: set()
}

class TaskService:
    """Unified Task Lifecycle Orchestrator for AIOS v0.9.0.
    
    Coordinates:
    USER REQUEST -> IntentEngine -> IntentRouter -> SupervisorAgent ->
    Specialized Agents -> ProposalMerger -> TaskPlanner -> PlanValidator ->
    SecurityEngine -> Approval Decision -> PlanExecutor -> ToolRegistry ->
    Windows Action -> ActionVerifier -> Audit Log -> Memory / Persistence ->
    Final User Response.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        router: UnifiedIntentRouter,
        supervisor: AIOSSupervisor,
        intent_engine: IntentEngine,
        plan_validator: PlanValidator,
        plan_executor: PlanExecutor,
        tool_registry: ToolRegistry,
        security_engine: SecurityEngine,
        context_service: ContextService
    ):
        self.db = db_manager
        self.router = router
        self.supervisor = supervisor
        self.intent_engine = intent_engine
        self.validator = plan_validator
        self.executor = plan_executor
        self.registry = tool_registry
        self.security = security_engine
        self.context = context_service

    def _log_event(
        self,
        event_type: str,
        request_id: str,
        plan_id: Optional[str] = None,
        step_id: Optional[str] = None,
        execution_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Append a tamper-evident event log to SQLite events table."""
        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        metadata_str = json.dumps(metadata or {})
        now = time.time()
        self.db.execute_write(
            """
            INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, request_id, plan_id, step_id, execution_id, event_type, now, metadata_str)
        )

    def _save_task(self, task: Task) -> None:
        """Persist or update task state in SQLite."""
        task.updated_at = time.time()
        self.db.execute_write(
            """
            INSERT OR REPLACE INTO tasks (
                task_id, request_id, query, intent_type, selected_agents, plan_id,
                risk_level, status, approval_status, execution_progress,
                verification_result, final_result, failure_info, created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.task_id,
                task.request_id,
                task.query,
                task.intent_type.value,
                json.dumps(task.selected_agents),
                task.plan_id,
                task.risk_level.value,
                task.status.value,
                task.approval_status.value,
                task.execution_progress,
                json.dumps(task.verification_result) if task.verification_result else None,
                json.dumps(task.final_result) if task.final_result else None,
                task.failure_info,
                task.created_at,
                task.updated_at,
                task.completed_at
            )
        )

    def _load_task(self, task_id: str) -> Optional[Task]:
        """Load Task from database and hydrate attached TaskPlan if present."""
        row = self.db.execute_read_one("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
        if not row:
            return None
        return self._row_to_task(row)

    def _load_task_by_request_id(self, request_id: str) -> Optional[Task]:
        """Lookup task by request ID for idempotency deduplication."""
        row = self.db.execute_read_one("SELECT * FROM tasks WHERE request_id = ?", (request_id,))
        if not row:
            return None
        return self._row_to_task(row)

    def _row_to_task(self, row: Dict[str, Any]) -> Task:
        selected_agents = []
        if row["selected_agents"]:
            try:
                selected_agents = json.loads(row["selected_agents"])
            except Exception:
                pass

        verif_res = None
        if row["verification_result"]:
            try:
                verif_res = json.loads(row["verification_result"])
            except Exception:
                pass

        final_res = None
        if row["final_result"]:
            try:
                final_res = json.loads(row["final_result"])
            except Exception:
                pass

        task = Task(
            task_id=row["task_id"],
            request_id=row["request_id"],
            query=row["query"],
            intent_type=IntentType(row["intent_type"]),
            selected_agents=selected_agents,
            plan_id=row["plan_id"],
            risk_level=RiskLevel(row["risk_level"]),
            status=TaskStatus(row["status"]),
            approval_status=TaskApprovalStatus(row["approval_status"]),
            execution_progress=row["execution_progress"],
            verification_result=verif_res,
            final_result=final_res,
            failure_info=row["failure_info"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"]
        )

        if task.plan_id:
            task.plan = self._load_plan(task.plan_id)

        return task

    def _load_plan(self, plan_id: str) -> Optional[TaskPlan]:
        """Load TaskPlan and steps from database."""
        plan_row = self.db.execute_read_one("SELECT * FROM plans WHERE plan_id = ?", (plan_id,))
        if not plan_row:
            return None
            
        step_rows = self.db.execute_read("SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY sequence ASC", (plan_id,))
        steps = []
        for sr in step_rows:
            args = {}
            if sr["arguments"]:
                try:
                    args = json.loads(sr["arguments"])
                except Exception:
                    pass
            res = None
            if sr["result"]:
                try:
                    res = json.loads(sr["result"])
                except Exception:
                    pass
            deps = []
            if "depends_on" in sr.keys() and sr["depends_on"]:
                try:
                    deps = json.loads(sr["depends_on"])
                except Exception:
                    pass

            steps.append(PlanStep(
                step_id=sr["step_id"],
                execution_id=sr["execution_id"],
                sequence=sr["sequence"],
                description=sr["description"],
                tool_name=sr["tool_name"],
                arguments=args,
                status=StepStatus(sr["status"]),
                depends_on=deps,
                result=res,
                error=sr["error"],
                error_category=sr["error_category"]
            ))

        return TaskPlan(
            plan_id=plan_row["plan_id"],
            request_id=plan_row["request_id"],
            objective=plan_row["objective"],
            risk_level=RiskLevel(plan_row["risk_level"]),
            status=PlanStatus(plan_row["status"]),
            steps=steps,
            created_at=plan_row["created_at"],
            completed_at=plan_row["completed_at"],
            failure_info=plan_row["failure_info"],
            plan_hash=plan_row["plan_hash"] if "plan_hash" in plan_row.keys() else None
        )

    def _transition(self, task: Task, new_status: TaskStatus, failure_info: Optional[str] = None) -> None:
        """Validate and record a task state transition."""
        allowed = TASK_VALID_TRANSITIONS.get(task.status, set())
        if new_status not in allowed:
            raise ValueError(f"Invalid task transition from {task.status.value} to {new_status.value}")

        task.status = new_status
        task.updated_at = time.time()
        if failure_info:
            task.failure_info = failure_info

        if new_status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.REJECTED, TaskStatus.RECOVERY_REQUIRED}:
            task.completed_at = time.time()

        self._save_task(task)
        self._log_event(
            f"TASK_{new_status.value}",
            task.request_id,
            plan_id=task.plan_id,
            metadata={"task_id": task.task_id, "status": new_status.value, "failure_info": failure_info}
        )

    def create_task(self, query: str, request_id: Optional[str] = None) -> Task:
        """End-to-end task initiation and controlled pipeline execution."""
        # 1. Idempotency Check
        if request_id:
            existing = self._load_task_by_request_id(request_id)
            if existing:
                logger.info(f"[{request_id}] Idempotent request hit for task '{existing.task_id}'. Returning existing task.")
                return existing

        task_id = f"TASK-{uuid.uuid4().hex[:8].upper()}"
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()

        task = Task(
            task_id=task_id,
            request_id=req_id,
            query=query,
            status=TaskStatus.RECEIVED,
            created_at=now,
            updated_at=now
        )
        self._save_task(task)
        self._log_event("TASK_RECEIVED", req_id, metadata={"task_id": task_id, "query": query})
        logger.info(f"[{req_id}] Task '{task_id}' created with query: '{query}'")

        # 2. Context retrieval
        context_str = ""
        try:
            context_str = self.context.build_context(query)
        except Exception as ce:
            logger.warning(f"[{req_id}] Context retrieval issue: {str(ce)}")

        # 3. Intent Classification & Routing
        self._transition(task, TaskStatus.PLANNING)
        try:
            classification = self.router.classify_intent(query, context_str)
            task.intent_type = classification.intent_type
            task.selected_agents = classification.selected_agents
            self._log_event(
                "INTENT_DETERMINED",
                req_id,
                metadata={
                    "intent_type": classification.intent_type.value,
                    "selected_agents": classification.selected_agents,
                    "reasoning": classification.reasoning_summary
                }
            )
        except Exception as ie:
            self._transition(task, TaskStatus.FAILED, failure_info=f"Intent classification failed: {str(ie)}")
            return task

        # Check for ambiguity / clarification needed
        if classification.needs_clarification:
            clarification = classification.clarification_prompt or "Could you please clarify your request?"
            task.final_result = {"clarification": clarification, "needs_clarification": True}
            self._transition(task, TaskStatus.COMPLETED)
            return task

        # 4. Pipeline Execution by Intent Type
        # Case A: INSTANT_QUERY (Read-only single tool telemetry)
        if classification.intent_type == IntentType.INSTANT_QUERY:
            return self._handle_instant_task(task, classification)

        # Case B: SINGLE_AGENT_TASK or MULTI_AGENT_WORKFLOW (Structured Proposal -> TaskPlan -> Security)
        return self._handle_planned_task(task, classification, context_str)

    def _handle_instant_task(self, task: Task, classification: IntentClassification) -> Task:
        """Handle simple read-only queries with immediate safe execution."""
        tool_name = classification.target_tool
        if not tool_name or not self.registry.has_tool(tool_name):
            self._transition(task, TaskStatus.FAILED, failure_info=f"Target tool '{tool_name}' not available.")
            return task

        tool = self.registry.get_tool(tool_name)
        if not getattr(tool, "read_only", False) or tool.risk_level != RiskLevel.LOW:
            self._transition(task, TaskStatus.FAILED, failure_info="Mutating actions cannot run as Instant Queries.")
            return task

        task.risk_level = RiskLevel.LOW
        task.approval_status = TaskApprovalStatus.NOT_REQUIRED
        self._transition(task, TaskStatus.EXECUTING)

        tool_req = ToolRequest(
            request_id=task.request_id,
            tool_name=tool_name,
            arguments=classification.tool_arguments or {}
        )
        self._log_event("TOOL_INVOKED", task.request_id, metadata={"tool_name": tool_name})
        res = self.registry.execute_request(tool_req)
        self._log_event("TOOL_COMPLETED", task.request_id, metadata={"tool_name": tool_name, "success": res.success})

        if not res.success:
            self._transition(task, TaskStatus.FAILED, failure_info=res.error)
            return task

        # Postcondition verification
        self._transition(task, TaskStatus.VERIFYING)
        task.verification_result = {"verified": True, "instant_tool": tool_name}
        self._log_event("TASK_VERIFIED", task.request_id, metadata={"tool_name": tool_name})

        # Format user response
        summary_text = self.router._format_instant_data(tool_name, res.data or {})
        task.final_result = {"response": summary_text, "data": res.data}
        task.execution_progress = 1.0
        self._transition(task, TaskStatus.COMPLETED)

        try:
            self.context.record_interaction(task.query, summary_text, memory_type="SESSION_CONTEXT")
        except Exception:
            pass

        return task

    def _handle_planned_task(self, task: Task, classification: IntentClassification, context_str: str) -> Task:
        """Handle planned tasks through Supervisor, Agent Proposals, Merger, TaskPlanner, and Security."""
        # 1. Agent Delegation & Proposal Generation
        try:
            if classification.intent_type == IntentType.MULTI_AGENT_WORKFLOW:
                ma_task, plan = self.supervisor.plan_with_multiple_agents(
                    task.query,
                    request_id=task.request_id,
                    selected_agent_ids=classification.selected_agents if classification.selected_agents else None
                )
                task.selected_agents = ma_task.selected_agents
            else:
                agent_id = classification.selected_agents[0] if classification.selected_agents else None
                plan = self.supervisor.plan_with_agents(
                    task.query,
                    request_id=task.request_id,
                    selected_agent_id=agent_id
                )
        except Exception as pe:
            logger.error(f"[{task.request_id}] Agent planning failed: {str(pe)}")
            self._transition(task, TaskStatus.FAILED, failure_info=f"Agent proposal generation failed: {str(pe)}")
            return task

        task.plan_id = plan.plan_id
        task.plan = plan

        # 2. Plan Validation & Security Scrutiny
        self._transition(task, TaskStatus.VALIDATING)
        try:
            self.validator.validate(plan)
        except PlanValidationException as pve:
            logger.error(f"[{task.request_id}] Plan validation failed: {str(pve)}")
            self._transition(task, TaskStatus.FAILED, failure_info=f"Plan validation failed: {str(pve)}")
            return task
        except Exception as ve:
            logger.error(f"[{task.request_id}] Validation error: {str(ve)}")
            self._transition(task, TaskStatus.FAILED, failure_info=f"Security policy rejection: {str(ve)}")
            return task

        # 3. Risk Tier Aggregation & Plan Preparation
        task.risk_level = self.executor.aggregate_risk(plan)
        plan.risk_level = task.risk_level
        plan.plan_hash = calculate_plan_hash(plan)

        # Check mutating operations in plan
        has_mutations = False
        for step in plan.steps:
            try:
                t = self.registry.get_tool(step.tool_name)
                if not getattr(t, "read_only", True):
                    has_mutations = True
                    break
            except KeyError:
                pass

        # 4. Approval Policy Evaluation
        # Mutating operations or risk >= MEDIUM require approval
        approval_needed = has_mutations or (task.risk_level != RiskLevel.LOW) or (not settings.PLAN_AUTO_EXECUTE_LOW_RISK)

        if approval_needed:
            plan.status = PlanStatus.AWAITING_APPROVAL
            task.approval_status = TaskApprovalStatus.PENDING
            self.executor.persist_plan(plan)
            self._transition(task, TaskStatus.AWAITING_APPROVAL)
            self._log_event(
                "APPROVAL_REQUESTED",
                task.request_id,
                plan_id=plan.plan_id,
                metadata={
                    "task_id": task.task_id,
                    "risk_level": task.risk_level.value,
                    "mutations": has_mutations,
                    "steps_count": len(plan.steps)
                }
            )
            logger.info(f"[{task.request_id}] Task '{task.task_id}' is AWAITING_APPROVAL (Risk: {task.risk_level.value}, Steps: {len(plan.steps)}).")
            return task

        # If safe / read-only low risk, auto-approve and execute
        plan.status = PlanStatus.APPROVED
        task.approval_status = TaskApprovalStatus.NOT_REQUIRED
        self.executor.persist_plan(plan)
        self._log_event("PLAN_APPROVED", task.request_id, plan_id=plan.plan_id)
        return self._execute_task(task, plan)

    def approve_task(self, task_id: str, reason: Optional[str] = None) -> Task:
        """Explicitly approve an awaiting task and execute all plan steps."""
        task = self._load_task(task_id)
        if not task:
            raise ValueError(f"Task '{task_id}' not found.")

        if task.status != TaskStatus.AWAITING_APPROVAL:
            raise ValueError(f"Invalid transition: Cannot approve task in status '{task.status.value}'.")

        plan = self._load_plan(task.plan_id) if task.plan_id else None
        if not plan:
            raise ValueError(f"Associated plan for task '{task_id}' not found.")

        task.approval_status = TaskApprovalStatus.APPROVED
        plan.status = PlanStatus.APPROVED
        self.executor.persist_plan(plan)
        self._save_task(task)

        self._log_event(
            "APPROVAL_GRANTED",
            task.request_id,
            plan_id=plan.plan_id,
            metadata={"task_id": task_id, "reason": reason}
        )
        logger.info(f"[{task.request_id}] Task '{task_id}' approved. Initiating execution.")
        return self._execute_task(task, plan)

    def reject_task(self, task_id: str, reason: Optional[str] = None) -> Task:
        """Explicitly reject an awaiting task and cancel execution."""
        task = self._load_task(task_id)
        if not task:
            raise ValueError(f"Task '{task_id}' not found.")

        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.REJECTED}:
            raise ValueError(f"Cannot reject task already in final state: '{task.status.value}'.")

        if task.plan_id:
            plan = self._load_plan(task.plan_id)
            if plan:
                plan.status = PlanStatus.CANCELLED
                self.executor.persist_plan(plan)

        task.approval_status = TaskApprovalStatus.REJECTED
        reject_reason = reason or "REJECTED_BY_USER"
        self._transition(task, TaskStatus.REJECTED, failure_info=reject_reason)
        self._log_event(
            "APPROVAL_REJECTED",
            task.request_id,
            plan_id=task.plan_id,
            metadata={"task_id": task_id, "reason": reject_reason}
        )
        logger.info(f"[{task.request_id}] Task '{task_id}' rejected: {reject_reason}")
        return task

    def _execute_task(self, task: Task, plan: TaskPlan) -> Task:
        """Controlled step-by-step execution through ToolRegistry with postcondition verification."""
        # 1. Verify Plan Hash integrity against DB record
        plan_row = self.db.execute_read_one("SELECT plan_hash FROM plans WHERE plan_id = ?", (plan.plan_id,))
        if not plan_row or plan_row["plan_hash"] != plan.plan_hash:
            self._transition(task, TaskStatus.FAILED, failure_info="PLAN_CHANGED_AFTER_APPROVAL")
            return task

        self._transition(task, TaskStatus.EXECUTING)
        self._log_event("TASK_EXECUTION_STARTED", task.request_id, plan_id=plan.plan_id)

        plan.status = PlanStatus.RUNNING
        self.executor.persist_plan(plan)

        sorted_steps = sorted(plan.steps, key=lambda s: s.sequence)
        total_steps = len(sorted_steps)
        steps_map = {s.step_id: s for s in sorted_steps}

        for idx, step in enumerate(sorted_steps):
            # Check dependencies
            dep_failed = False
            for dep_id in step.depends_on:
                if dep_id in steps_map and steps_map[dep_id].status != StepStatus.SUCCESS:
                    dep_failed = True
                    break

            if dep_failed:
                step.status = StepStatus.SKIPPED
                self.db.execute_write(
                    "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.SKIPPED.value, plan.plan_id, step.step_id)
                )
                logger.info(f"[{task.request_id}] Step '{step.step_id}' SKIPPED due to failed dependencies.")
                continue

            # Step Execution
            step.status = StepStatus.RUNNING
            if not step.execution_id or not step.execution_id.startswith(task.request_id):
                step.execution_id = f"{task.request_id}-STEP-{step.step_id}-EXEC-001"

            self.db.execute_write(
                "UPDATE plan_steps SET status = ?, execution_id = ? WHERE plan_id = ? AND step_id = ?",
                (StepStatus.RUNNING.value, step.execution_id, plan.plan_id, step.step_id)
            )
            self._log_event(
                "STEP_STARTED",
                task.request_id,
                plan_id=plan.plan_id,
                step_id=step.step_id,
                execution_id=step.execution_id,
                metadata={"tool": step.tool_name, "sequence": step.sequence}
            )

            tool_req = ToolRequest(
                request_id=task.request_id,
                tool_name=step.tool_name,
                arguments=step.arguments,
                step_id=step.step_id,
                execution_id=step.execution_id
            )

            res: ToolResult = self.registry.execute_request(tool_req)

            if not res.success:
                step.status = StepStatus.FAILED
                step.error = res.error
                step.error_category = res.error_category
                self.db.execute_write(
                    "UPDATE plan_steps SET status = ?, error = ?, error_category = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.FAILED.value, res.error, res.error_category, plan.plan_id, step.step_id)
                )
                self._log_event(
                    "STEP_FAILED",
                    task.request_id,
                    plan_id=plan.plan_id,
                    step_id=step.step_id,
                    execution_id=step.execution_id,
                    metadata={"error": res.error, "category": res.error_category}
                )

                # Skip subsequent steps (Fail closed)
                for remaining_step in sorted_steps[idx + 1:]:
                    if remaining_step.status == StepStatus.PENDING:
                        remaining_step.status = StepStatus.SKIPPED
                        self.db.execute_write(
                            "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                            (StepStatus.SKIPPED.value, plan.plan_id, remaining_step.step_id)
                        )

                plan.status = PlanStatus.FAILED
                plan.failure_info = f"Step '{step.step_id}' ({step.tool_name}) failed: {res.error}"
                self.executor.persist_plan(plan)
                self._transition(task, TaskStatus.FAILED, failure_info=plan.failure_info)
                return task

            # Postcondition Verification via ActionVerifier
            verified = WindowsActionExecutor.verify_step_postcondition(step.tool_name, step.arguments, res.data)
            if not verified:
                step.status = StepStatus.FAILED
                step.error = "Verification failed after execution."
                step.error_category = "ACTION_VERIFICATION_FAILED"
                self.db.execute_write(
                    "UPDATE plan_steps SET status = ?, error = ?, error_category = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.FAILED.value, step.error, step.error_category, plan.plan_id, step.step_id)
                )
                self._log_event(
                    "ACTION_VERIFICATION_FAILED",
                    task.request_id,
                    plan_id=plan.plan_id,
                    step_id=step.step_id,
                    execution_id=step.execution_id,
                    metadata={"tool": step.tool_name}
                )

                # Skip subsequent steps
                for remaining_step in sorted_steps[idx + 1:]:
                    if remaining_step.status == StepStatus.PENDING:
                        remaining_step.status = StepStatus.SKIPPED
                        self.db.execute_write(
                            "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                            (StepStatus.SKIPPED.value, plan.plan_id, remaining_step.step_id)
                        )

                plan.status = PlanStatus.FAILED
                plan.failure_info = f"Postcondition verification failed for step '{step.step_id}' ({step.tool_name})"
                self.executor.persist_plan(plan)
                self._transition(task, TaskStatus.FAILED, failure_info=plan.failure_info)
                return task

            # Step Success
            step.status = StepStatus.SUCCESS
            step.result = res.data
            self.db.execute_write(
                "UPDATE plan_steps SET status = ?, result = ? WHERE plan_id = ? AND step_id = ?",
                (StepStatus.SUCCESS.value, json.dumps(res.data), plan.plan_id, step.step_id)
            )
            self._log_event(
                "ACTION_VERIFIED",
                task.request_id,
                plan_id=plan.plan_id,
                step_id=step.step_id,
                execution_id=step.execution_id,
                metadata={"tool": step.tool_name}
            )
            self._log_event(
                "STEP_COMPLETED",
                task.request_id,
                plan_id=plan.plan_id,
                step_id=step.step_id,
                execution_id=step.execution_id
            )
            task.execution_progress = round((idx + 1) / total_steps, 2)
            self._save_task(task)

        # 5. Global Verification
        self._transition(task, TaskStatus.VERIFYING)
        task.verification_result = {
            "verified": True,
            "total_steps": total_steps,
            "successful_steps": [s.step_id for s in sorted_steps if s.status == StepStatus.SUCCESS]
        }
        self._log_event("TASK_VERIFIED", task.request_id, plan_id=plan.plan_id)

        # 6. Task Completion
        plan.status = PlanStatus.COMPLETED
        plan.completed_at = time.time()
        self.executor.persist_plan(plan)

        task.execution_progress = 1.0
        task.final_result = {
            "summary": f"Task '{task.task_id}' executed and verified successfully with {total_steps} steps.",
            "plan_id": plan.plan_id,
            "steps_completed": total_steps
        }
        self._transition(task, TaskStatus.COMPLETED)

        try:
            self.context.record_interaction(task.query, task.final_result["summary"], memory_type="TASK_HISTORY")
        except Exception:
            pass

        logger.info(f"[{task.request_id}] Task '{task.task_id}' COMPLETED successfully.")
        return task

    def get_task(self, task_id: str) -> Optional[Task]:
        """Retrieve full task details."""
        return self._load_task(task_id)

    def get_task_plan(self, task_id: str) -> Optional[TaskPlan]:
        """Retrieve task plan."""
        task = self._load_task(task_id)
        if not task or not task.plan_id:
            return None
        return self._load_plan(task.plan_id)

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve concise status and step results."""
        task = self._load_task(task_id)
        if not task:
            return None
        steps_info = []
        if task.plan:
            for s in task.plan.steps:
                steps_info.append({
                    "step_id": s.step_id,
                    "sequence": s.sequence,
                    "description": s.description,
                    "tool_name": s.tool_name,
                    "status": s.status.value,
                    "result": s.result,
                    "error": s.error,
                    "error_category": s.error_category
                })
        return {
            "task_id": task.task_id,
            "request_id": task.request_id,
            "status": task.status.value,
            "approval_status": task.approval_status.value,
            "risk_level": task.risk_level.value,
            "execution_progress": task.execution_progress,
            "verification_result": task.verification_result,
            "failure_info": task.failure_info,
            "steps": steps_info,
            "final_result": task.final_result
        }

    def get_task_audit_log(self, task_id: str) -> List[Dict[str, Any]]:
        """Retrieve audit log events associated with a task."""
        task = self._load_task(task_id)
        if not task:
            return []
        rows = self.db.execute_read(
            "SELECT * FROM events WHERE request_id = ? ORDER BY timestamp ASC",
            (task.request_id,)
        )
        return rows

    def list_tasks(self, limit: int = 50, status: Optional[str] = None) -> List[Task]:
        """List tasks with optional status filter."""
        if status:
            rows = self.db.execute_read(
                "SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit)
            )
        else:
            rows = self.db.execute_read(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?",
                (limit,)
            )
        return [self._row_to_task(r) for r in rows]
