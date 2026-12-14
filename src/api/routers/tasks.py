from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from src.api.auth import require_api_token
from src.api.runtime import (
    context_service,
    plans_lock,
    router as intent_router,
    task_service,
)
from src.core.task import Task, TaskCreateRequest, TaskDecisionRequest
from src.planner.models import TaskPlan

router = APIRouter()


class ChatRequestPayload(BaseModel):
    query: str = Field(..., description="Natural language user request")


@router.post("/api/tasks", response_model=Task, dependencies=[Depends(require_api_token)])
@router.post("/tasks", response_model=Task, dependencies=[Depends(require_api_token)])
def create_task_endpoint(payload: TaskCreateRequest):
    """Create and initiate an end-to-end task workflow."""
    with plans_lock:
        try:
            return task_service.create_task(payload.query, request_id=payload.request_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": str(e), "category": "TASK_CREATION_FAILED"})


@router.get("/api/tasks/{task_id}", response_model=Task)
@router.get("/tasks/{task_id}", response_model=Task)
def get_task_endpoint(task_id: str):
    """Get full task details by task ID."""
    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail={"error": f"Task '{task_id}' not found", "category": "TASK_NOT_FOUND"})
    return task


@router.get("/api/tasks/{task_id}/plan", response_model=TaskPlan)
@router.get("/tasks/{task_id}/plan", response_model=TaskPlan)
def get_task_plan_endpoint(task_id: str):
    """Get associated plan for a task."""
    plan = task_service.get_task_plan(task_id)
    if not plan:
        raise HTTPException(status_code=404, detail={"error": f"Plan for task '{task_id}' not found", "category": "PLAN_NOT_FOUND"})
    return plan


@router.get("/api/tasks/{task_id}/status")
@router.get("/tasks/{task_id}/status")
def get_task_status_endpoint(task_id: str):
    """Get task execution status and progress."""
    status_info = task_service.get_task_status(task_id)
    if not status_info:
        raise HTTPException(status_code=404, detail={"error": f"Task '{task_id}' not found", "category": "TASK_NOT_FOUND"})
    return status_info


@router.post("/api/tasks/{task_id}/approve", response_model=Task, dependencies=[Depends(require_api_token)])
@router.post("/tasks/{task_id}/approve", response_model=Task, dependencies=[Depends(require_api_token)])
def approve_task_endpoint(task_id: str, payload: Optional[TaskDecisionRequest] = None):
    """Approve a task in AWAITING_APPROVAL and execute it."""
    with plans_lock:
        try:
            reason = payload.reason if payload else None
            return task_service.approve_task(task_id, reason=reason)
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"error": str(ve), "category": "INVALID_STATE"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": str(e), "category": "TASK_EXECUTION_FAILED"})


@router.post("/api/tasks/{task_id}/reject", response_model=Task, dependencies=[Depends(require_api_token)])
@router.post("/tasks/{task_id}/reject", response_model=Task, dependencies=[Depends(require_api_token)])
def reject_task_endpoint(task_id: str, payload: Optional[TaskDecisionRequest] = None):
    """Reject and cancel a task."""
    with plans_lock:
        try:
            reason = payload.reason if payload else None
            return task_service.reject_task(task_id, reason=reason)
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"error": str(ve), "category": "INVALID_STATE"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": str(e), "category": "TASK_REJECTION_FAILED"})


@router.get("/api/tasks/{task_id}/audit")
@router.get("/tasks/{task_id}/audit")
def get_task_audit_endpoint(task_id: str):
    """Get audit trail for a task."""
    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail={"error": f"Task '{task_id}' not found", "category": "TASK_NOT_FOUND"})
    return task_service.get_task_audit_log(task_id)


@router.get("/api/tasks", response_model=List[Task])
@router.get("/tasks", response_model=List[Task])
def list_tasks_endpoint(limit: int = 50, status: Optional[str] = None):
    """List recent tasks."""
    return task_service.list_tasks(limit=limit, status=status)


@router.post("/api/chat", dependencies=[Depends(require_api_token)])
def chat_pipeline(payload: ChatRequestPayload):
    """Unified natural-language entrypoint routing into Instant Query, Single Agent Task, or Multi-Agent Workflow."""
    with plans_lock:
        res = intent_router.process_request(payload.query)
        if not res.success and res.error_category == "TOOL_EXECUTION_FAILED":
            raise HTTPException(status_code=500, detail={"error": res.error, "category": res.error_category})
        return res.model_dump()


@router.post("/api/route", dependencies=[Depends(require_api_token)])
def route_intent_only(payload: ChatRequestPayload):
    """Classify user intent without executing actions."""
    ctx_str = context_service.build_context(payload.query)
    classification = intent_router.classify_intent(payload.query, ctx_str)
    return classification.model_dump()
