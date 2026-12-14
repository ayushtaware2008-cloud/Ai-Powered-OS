import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from src.api.auth import require_api_token
from src.api.runtime import (
    context_service,
    db_manager,
    evict_terminated_plan_if_needed,
    executor,
    intent_engine,
    load_plan_from_db,
    plans_lock,
    policy,
    registry,
)
from src.core.config.config import settings
from src.planner.models import PlanStatus, StepStatus, TaskPlan
from src.planner.validator import PlanValidationException
from src.security.models import RiskLevel
from src.windows_actions import WindowsActionExecutor

router = APIRouter()


class PlanRequestPayload(BaseModel):
    query: str = Field(..., description="Natural language user request")


class ActionPlanPayload(BaseModel):
    query: str


@router.get("/api/plans")
def list_plans_endpoint(limit: int = 50, status: Optional[str] = None):
    """Retrieve saved task plans with optional status filtering."""
    query = "SELECT plan_id, request_id, objective, risk_level, status, created_at, completed_at, failure_info FROM plans"
    params = []
    if status and status.upper() != "ALL":
        query += " WHERE status = ?"
        params.append(status.upper())
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    return db_manager.execute_read(query, tuple(params))


@router.get("/api/security/status")
def get_security_status_endpoint():
    """Retrieve current security posture, permission policy, and audit trail events."""
    sec_events = db_manager.execute_read(
        "SELECT event_id, event_type, timestamp, sanitized_metadata FROM events WHERE event_type LIKE '%SECURITY%' OR event_type LIKE '%PERMISSION%' OR event_type LIKE '%APPROVAL%' OR event_type LIKE '%DENIED%' ORDER BY timestamp DESC LIMIT 25"
    )
    return {
        "status": "ACTIVE",
        "max_allowed_risk": policy.max_allowed_risk.value,
        "require_user_approval": policy.require_user_approval,
        "allowed_permissions": [p.value for p in policy.allowed_permissions],
        "workspace_name": settings.resolved_workspace.name,
        "monitored_tools_count": len(registry.list_tools()),
        "tools": [
            {
                "name": t.name,
                "risk_level": t.risk_level.value,
                "read_only": t.read_only,
                "requires_approval": (
                    t.risk_level in (RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL)
                    or not t.read_only
                    or not settings.PLAN_AUTO_EXECUTE_LOW_RISK
                ),
            }
            for t in registry.list_tools()
        ],
        "recent_security_events": sec_events,
    }


@router.get("/api/events")
def get_events(limit: int = 15, event_type: Optional[str] = None):
    """List recent event logs with optional event_type filtering."""
    if event_type and event_type.upper() != "ALL":
        return db_manager.execute_read(
            "SELECT event_id, event_type, timestamp, sanitized_metadata FROM events WHERE event_type = ? ORDER BY timestamp DESC LIMIT ?",
            (event_type.upper(), limit),
        )
    return db_manager.execute_read(
        "SELECT event_id, event_type, timestamp, sanitized_metadata FROM events ORDER BY timestamp DESC LIMIT ?",
        (limit,),
    )


@router.post("/api/plan", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def generate_plan(payload: PlanRequestPayload):
    """Generate a task plan from a natural-language query with memory context."""
    with plans_lock:
        evict_terminated_plan_if_needed()
        try:
            ctx_str = context_service.build_context(payload.query)
            plan = intent_engine.generate_plan(payload.query, context_str=ctx_str)
            executor.prepare_plan(plan)
            return plan
        except PlanValidationException as pve:
            raise HTTPException(status_code=400, detail={"error": str(pve), "category": "PLAN_VALIDATION_FAILED"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": f"Failed to generate plan: {str(e)}", "category": "PLANNER_ERROR"})


@router.get("/api/plan/{plan_id}", response_model=TaskPlan)
def get_plan(plan_id: str):
    """Retrieve details of a plan from the database."""
    return load_plan_from_db(plan_id)


@router.post("/api/plan/{plan_id}/approve", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def approve_plan(plan_id: str):
    """Approve a plan awaiting approval."""
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        if plan.status != PlanStatus.AWAITING_APPROVAL:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": f"Invalid transition: Cannot approve plan in status '{plan.status.value}'",
                    "category": "INVALID_STATE",
                },
            )
        try:
            executor.approve_plan(plan)
            return plan
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"error": str(ve), "category": "INVALID_STATE"})


@router.post("/api/plan/{plan_id}/reject", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def reject_plan(plan_id: str):
    """Reject a plan."""
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        if plan.status not in (PlanStatus.AWAITING_APPROVAL, PlanStatus.APPROVED):
            raise HTTPException(
                status_code=400,
                detail={
                    "error": f"Invalid transition: Cannot reject plan in status '{plan.status.value}'",
                    "category": "INVALID_STATE",
                },
            )
        executor.reject_plan(plan)
        return plan


@router.post("/api/plan/{plan_id}/execute", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def execute_plan(plan_id: str):
    """Execute an approved plan with thread-safe locking and database state updates."""
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        if plan.status == PlanStatus.RUNNING:
            raise HTTPException(status_code=400, detail={"error": "Plan is already running.", "category": "PLAN_ALREADY_RUNNING"})
        if plan.status in (PlanStatus.COMPLETED, PlanStatus.FAILED):
            raise HTTPException(status_code=400, detail={"error": "Plan has already been executed.", "category": "PLAN_ALREADY_EXECUTED"})
        if plan.status == PlanStatus.CANCELLED:
            raise HTTPException(status_code=400, detail={"error": "Cannot execute a cancelled plan.", "category": "INVALID_STATE"})
        if plan.status != PlanStatus.APPROVED:
            raise HTTPException(status_code=403, detail={"error": "Cannot execute plan without approval.", "category": "APPROVAL_REQUIRED"})
        try:
            executor.execute_plan(plan)
            return plan
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": f"Execution failed: {str(e)}", "category": "TOOL_EXECUTION_FAILED"})


@router.get("/api/plan/{plan_id}/status")
def get_plan_status(plan_id: str):
    """Retrieve detailed status of plan and steps from DB."""
    plan = load_plan_from_db(plan_id)
    return {
        "plan_status": plan.status,
        "steps": [
            {
                "step_id": s.step_id,
                "status": s.status,
                "result": s.result,
                "error": s.error,
                "error_category": s.error_category,
            }
            for s in plan.steps
        ],
        "failure_info": plan.failure_info,
    }


@router.get("/api/plan/{plan_id}/agent")
def get_plan_agent(plan_id: str):
    """Retrieve the selected agent for a plan from database events."""
    plan_row = db_manager.execute_read_one("SELECT request_id FROM plans WHERE plan_id = ?", (plan_id,))
    if plan_row:
        req_id = plan_row["request_id"]
        multi_row = db_manager.execute_read_one("SELECT event_id FROM events WHERE request_id = ? AND event_type = 'MULTI_AGENT_STARTED'", (req_id,))
        if multi_row:
            selected_rows = db_manager.execute_read("SELECT sanitized_metadata FROM events WHERE request_id = ? AND event_type = 'AGENT_SELECTED'", (req_id,))
            names = []
            for r in selected_rows:
                try:
                    meta = json.loads(r["sanitized_metadata"])
                    a_id = meta.get("agent_id", "unknown")
                except Exception:
                    a_id = "unknown"
                name = "Coding Agent" if a_id == "coding_agent" else "System Agent" if a_id == "system_agent" else "Research Agent" if a_id == "research_agent" else "Unknown"
                if name not in names:
                    names.append(name)
            return {"agent_id": "multi_agent", "name": " + ".join(names) if names else "Multi-Agent"}

    row = db_manager.execute_read_one("SELECT sanitized_metadata FROM events WHERE plan_id = ? AND event_type = 'AGENT_SELECTED'", (plan_id,))
    if row and row["sanitized_metadata"]:
        try:
            meta = json.loads(row["sanitized_metadata"])
            a_id = meta.get("agent_id", "unknown")
            return {"agent_id": a_id, "name": "Coding Agent" if a_id == "coding_agent" else "System Agent" if a_id == "system_agent" else "Research Agent" if a_id == "research_agent" else "None"}
        except Exception:
            pass
    plan_row = db_manager.execute_read_one("SELECT plan_id FROM plans WHERE plan_id = ?", (plan_id,))
    if plan_row:
        return {"agent_id": "direct_planner", "name": "Direct Planner"}
    return {"agent_id": "unknown", "name": "None"}


@router.post("/api/action/plan", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def create_action_plan(payload: ActionPlanPayload):
    with plans_lock:
        try:
            plan = intent_engine.generate_plan(payload.query)
            executor.prepare_plan(plan)
            return plan
        except PlanValidationException as pve:
            raise HTTPException(status_code=400, detail={"error": str(pve), "category": "PLAN_VALIDATION_FAILED"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": f"Failed to generate action plan: {str(e)}", "category": "PLANNER_ERROR"})


@router.get("/api/action/plan/{plan_id}", response_model=TaskPlan)
def get_action_plan(plan_id: str):
    return load_plan_from_db(plan_id)


@router.post("/api/action/plan/{plan_id}/approve", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def approve_action_plan(plan_id: str):
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        if plan.status != PlanStatus.AWAITING_APPROVAL:
            raise HTTPException(status_code=400, detail={"error": f"Cannot approve plan in status {plan.status.value}", "category": "INVALID_STATE"})
        executor.approve_plan(plan)
        return plan


@router.post("/api/action/plan/{plan_id}/reject", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def reject_action_plan(plan_id: str):
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        executor.reject_plan(plan)
        return plan


@router.post("/api/action/plan/{plan_id}/execute", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def execute_action_plan(plan_id: str):
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        try:
            return executor.execute_plan(plan)
        except ValueError as ve:
            if str(ve) == "PLAN_CHANGED_AFTER_APPROVAL":
                raise HTTPException(status_code=400, detail={"error": "Plan was modified after approval", "category": "PLAN_CHANGED_AFTER_APPROVAL"})
            raise HTTPException(status_code=400, detail={"error": str(ve), "category": "EXECUTION_ERROR"})


@router.api_route("/api/action/plan/{plan_id}/rollback", methods=["GET", "POST"], dependencies=[Depends(require_api_token)])
def rollback_action_plan(plan_id: str):
    with plans_lock:
        plan = load_plan_from_db(plan_id)
        rollbacks = []
        for step in sorted(plan.steps, key=lambda s: s.sequence, reverse=True):
            if step.status == StepStatus.SUCCESS:
                rb = WindowsActionExecutor.rollback_step(step.tool_name, step.arguments, step.result)
                rollbacks.append({
                    "step_id": step.step_id,
                    "tool_name": step.tool_name,
                    "rollback": rb.model_dump(),
                })
        return {"plan_id": plan_id, "rollbacks": rollbacks}
