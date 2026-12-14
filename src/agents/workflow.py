import time
import uuid
import json
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field
from src.core.database.db import DatabaseManager
from src.core.logging.logger import logger
from src.agents.models import AgentProposal, MultiAgentTask
from src.planner.models import TaskPlan, PlanStatus
from src.security.models import RiskLevel

VALID_TRANSITIONS = {
    "CREATED": {"ANALYZING", "CANCELLED"},
    "ANALYZING": {"PLANNING", "FAILED", "CANCELLED", "TIMEOUT"},
    "PLANNING": {"AWAITING_APPROVAL", "FAILED", "CANCELLED", "TIMEOUT"},
    "AWAITING_APPROVAL": {"EXECUTING", "FAILED", "CANCELLED"},
    "EXECUTING": {"COMPLETED", "FAILED", "CANCELLED"},
    "COMPLETED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
    "TIMEOUT": set()
}

class WorkflowBudget(BaseModel):
    max_rounds: int = 3
    max_agents: int = 5
    max_proposals: int = 10
    max_time_seconds: float = 300.0
    max_context_items: int = 10
    max_proposal_size: int = 5000

class WorkflowState(BaseModel):
    workflow_id: str
    request_id: str
    objective: str
    selected_agents: List[str] = Field(default_factory=list)
    agent_proposals: List[Dict[str, Any]] = Field(default_factory=list)
    merged_proposal: Optional[str] = None
    plan_id: Optional[str] = None
    current_stage: str = "CREATED"
    status: str = "CREATED"
    created_at: float
    updated_at: float
    completed_at: Optional[float] = None
    failure_info: Optional[str] = None

class WorkflowEngine:
    def __init__(self, db: DatabaseManager, budget: Optional[WorkflowBudget] = None):
        self.db = db
        self.budget = budget or WorkflowBudget()

    def create_workflow(self, objective: str, request_id: Optional[str] = None) -> WorkflowState:
        wf_id = f"WF-{uuid.uuid4().hex[:8].upper()}"
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()
        
        state = WorkflowState(
            workflow_id=wf_id,
            request_id=req_id,
            objective=objective,
            created_at=now,
            updated_at=now
        )
        self.save_workflow(state)
        self.log_workflow_event("WORKFLOW_CREATED", state)
        return state

    def save_workflow(self, state: WorkflowState) -> None:
        state.updated_at = time.time()
        self.db.execute_write(
            """
            INSERT INTO workflows (workflow_id, request_id, objective, selected_agents, agent_proposals, merged_proposal, plan_id, status, current_stage, created_at, updated_at, completed_at, failure_info)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(workflow_id) DO UPDATE SET
                selected_agents=excluded.selected_agents,
                agent_proposals=excluded.agent_proposals,
                merged_proposal=excluded.merged_proposal,
                plan_id=excluded.plan_id,
                status=excluded.status,
                current_stage=excluded.current_stage,
                updated_at=excluded.updated_at,
                completed_at=excluded.completed_at,
                failure_info=excluded.failure_info
            """,
            (
                state.workflow_id,
                state.request_id,
                state.objective,
                json.dumps(state.selected_agents),
                json.dumps(state.agent_proposals),
                state.merged_proposal,
                state.plan_id,
                state.status,
                state.current_stage,
                state.created_at,
                state.updated_at,
                state.completed_at,
                state.failure_info
            )
        )

    def load_workflow(self, workflow_id: str) -> Optional[WorkflowState]:
        row = self.db.execute_read_one("SELECT * FROM workflows WHERE workflow_id = ?", (workflow_id,))
        if not row:
            return None
        return WorkflowState(
            workflow_id=row["workflow_id"],
            request_id=row["request_id"],
            objective=row["objective"],
            selected_agents=json.loads(row["selected_agents"]),
            agent_proposals=json.loads(row["agent_proposals"]) if row["agent_proposals"] else [],
            merged_proposal=row["merged_proposal"],
            plan_id=row["plan_id"],
            current_stage=row["current_stage"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
            failure_info=row["failure_info"]
        )

    def transition_to(self, state: WorkflowState, new_stage: str, failure_info: Optional[str] = None) -> None:
        current = state.current_stage
        if new_stage not in VALID_TRANSITIONS.get(current, set()):
            raise ValueError(f"Invalid workflow state transition from {current} to {new_stage}")
        
        state.current_stage = new_stage
        state.status = new_stage
        if failure_info:
            state.failure_info = failure_info
        if new_stage in {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"}:
            state.completed_at = time.time()
            
        self.save_workflow(state)
        
        # Log event mapping
        event_map = {
            "ANALYZING": "WORKFLOW_ANALYSIS_STARTED",
            "PLANNING": "WORKFLOW_PLANNING_STARTED",
            "AWAITING_APPROVAL": "WORKFLOW_APPROVAL_REQUIRED",
            "EXECUTING": "WORKFLOW_EXECUTION_STARTED",
            "COMPLETED": "WORKFLOW_COMPLETED",
            "FAILED": "WORKFLOW_FAILED",
            "CANCELLED": "WORKFLOW_CANCELLED"
        }
        event_type = event_map.get(new_stage, "WORKFLOW_STATE_CHANGED")
        self.log_workflow_event(event_type, state, metadata={"failure_info": failure_info} if failure_info else None)

    def log_workflow_event(self, event_type: str, state: WorkflowState, metadata: Optional[Dict[str, Any]] = None) -> None:
        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        meta = metadata or {}
        meta.update({
            "workflow_id": state.workflow_id,
            "current_stage": state.current_stage,
            "status": state.status
        })
        self.db.execute_write(
            """
            INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
            VALUES (?, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (event_id, state.request_id, state.plan_id, event_type, time.time(), json.dumps(meta))
        )

    def recover_active_workflows(self) -> None:
        """Mark EXECUTING workflows on crash as FAILED_RECOVERY_REQUIRED."""
        rows = self.db.execute_read("SELECT workflow_id FROM workflows WHERE status = 'EXECUTING'")
        for row in rows:
            wf = self.load_workflow(row["workflow_id"])
            if wf:
                wf.current_stage = "FAILED"
                wf.status = "FAILED"
                wf.failure_info = "FAILED_RECOVERY_REQUIRED"
                wf.completed_at = time.time()
                self.save_workflow(wf)
                self.log_workflow_event("WORKFLOW_FAILED", wf, metadata={"failure_info": "FAILED_RECOVERY_REQUIRED"})

    def cancel_workflow(self, workflow_id: str) -> WorkflowState:
        wf = self.load_workflow(workflow_id)
        if not wf:
            raise ValueError("UNKNOWN_WORKFLOW_ID")
        
        # Check transition validation
        try:
            self.transition_to(wf, "CANCELLED")
        except ValueError as ve:
            raise ValueError(f"Transition error: {str(ve)}")
            
        return wf

    def execute_workflow(self, workflow_id: str, executor: Any) -> WorkflowState:
        wf = self.load_workflow(workflow_id)
        if not wf:
            raise ValueError("UNKNOWN_WORKFLOW_ID")
        
        # Load the plan
        if not wf.plan_id:
            raise ValueError("No plan associated with workflow")
            
        plan_row = self.db.execute_read_one("SELECT * FROM plans WHERE plan_id = ?", (wf.plan_id,))
        if not plan_row:
            raise ValueError("Plan not found")
            
        if plan_row["status"] != PlanStatus.APPROVED.value:
            raise ValueError("Plan not approved")

        self.transition_to(wf, "EXECUTING")

        # Mark plan as RUNNING
        self.db.execute_write("UPDATE plans SET status = ?, updated_at = ? WHERE plan_id = ?", (PlanStatus.RUNNING.value, time.time(), wf.plan_id))
        
        from src.planner.models import TaskPlan, PlanStep, StepStatus
        executor.log_event(TaskPlan(plan_id=wf.plan_id, request_id=wf.request_id, objective=wf.objective, risk_level=RiskLevel(plan_row["risk_level"]), steps=[], created_at=time.time(), status=PlanStatus.RUNNING), "PLAN_STARTED", metadata={"plan_id": wf.plan_id})

        # Fetch steps
        steps_rows = self.db.execute_read("SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY sequence ASC", (wf.plan_id,))
        steps = []
        for r in steps_rows:
            steps.append(PlanStep(
                step_id=r["step_id"],
                sequence=r["sequence"],
                description=r["description"],
                tool_name=r["tool_name"],
                arguments=json.loads(r["arguments"]) if r["arguments"] else {},
                status=StepStatus(r["status"]),
                result=json.loads(r["result"]) if r["result"] else None,
                error=r["error"],
                error_category=r["error_category"],
                depends_on=[]
            ))

        # Execute each step with controlled retry (max 2 retries, i.e., 3 attempts max)
        for step in steps:
            # Check status of dependency: since we execute sequentially, if any previous step failed, we skip
            any_failed = any(s.status == StepStatus.FAILED for s in steps)
            if any_failed:
                step.status = StepStatus.SKIPPED
                self.db.execute_write(
                    "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.SKIPPED.value, wf.plan_id, step.step_id)
                )
                continue

            max_attempts = 3
            attempt = 0
            success = False
            
            while attempt < max_attempts and not success:
                attempt += 1
                step.status = StepStatus.RUNNING
                step.execution_id = f"{wf.request_id}-STEP-{step.step_id}-EXEC-00{attempt}"
                
                # Write running state to DB
                self.db.execute_write(
                    "UPDATE plan_steps SET status = ?, execution_id = ? WHERE plan_id = ? AND step_id = ?",
                    (StepStatus.RUNNING.value, step.execution_id, wf.plan_id, step.step_id)
                )
                
                tp = TaskPlan(
                    plan_id=wf.plan_id,
                    request_id=wf.request_id,
                    objective=wf.objective,
                    risk_level=RiskLevel(plan_row["risk_level"]),
                    steps=[],
                    created_at=time.time(),
                    status=PlanStatus.RUNNING
                )
                executor.log_event(tp, "STEP_STARTED", step_id=step.step_id, execution_id=step.execution_id)
                
                from src.tools.base import ToolRequest
                tool_req = ToolRequest(
                    request_id=wf.request_id,
                    tool_name=step.tool_name,
                    arguments=step.arguments,
                    step_id=step.step_id,
                    execution_id=step.execution_id
                )
                
                res = executor.registry.execute_request(tool_req)
                
                if res.success:
                    success = True
                    step.status = StepStatus.SUCCESS
                    step.result = res.data
                    self.db.execute_write(
                        "UPDATE plan_steps SET status = ?, result = ? WHERE plan_id = ? AND step_id = ?",
                        (StepStatus.SUCCESS.value, json.dumps(res.data), wf.plan_id, step.step_id)
                    )
                    executor.log_event(tp, "STEP_COMPLETED", step_id=step.step_id, execution_id=step.execution_id)
                else:
                    step.error = res.error
                    step.error_category = res.error_category
                    self.db.execute_write(
                        "UPDATE plan_steps SET status = ?, error = ?, error_category = ? WHERE plan_id = ? AND step_id = ?",
                        (StepStatus.FAILED.value, res.error, res.error_category, wf.plan_id, step.step_id)
                    )
                    executor.log_event(tp, "STEP_FAILED", step_id=step.step_id, execution_id=step.execution_id, metadata={"error": res.error})
                    
            if not success:
                step.status = StepStatus.FAILED
                for s in steps:
                    if s.sequence > step.sequence:
                        s.status = StepStatus.SKIPPED
                        self.db.execute_write(
                            "UPDATE plan_steps SET status = ? WHERE plan_id = ? AND step_id = ?",
                            (StepStatus.SKIPPED.value, wf.plan_id, s.step_id)
                        )
                self.db.execute_write(
                    "UPDATE plans SET status = ?, updated_at = ?, completed_at = ?, failure_info = ? WHERE plan_id = ?",
                    (PlanStatus.FAILED.value, time.time(), time.time(), f"Step '{step.step_id}' failed after {max_attempts} attempts", wf.plan_id)
                )
                self.transition_to(wf, "FAILED", failure_info=f"Step '{step.step_id}' failed")
                return wf
                
        self.db.execute_write(
            "UPDATE plans SET status = ?, updated_at = ?, completed_at = ? WHERE plan_id = ?",
            (PlanStatus.COMPLETED.value, time.time(), time.time(), wf.plan_id)
        )
        self.transition_to(wf, "COMPLETED")
        return wf
