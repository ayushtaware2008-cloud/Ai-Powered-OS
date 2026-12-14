import json
import time
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from src.api.auth import require_api_token
from src.api.runtime import (
    agent_registry,
    context_service,
    db_manager,
    evict_terminated_plan_if_needed,
    executor,
    memory_service,
    plans_lock,
    supervisor,
    workflow_engine,
)
from src.core.config.config import settings
from src.memory.service import SensitiveDataException
from src.planner.models import TaskPlan

router = APIRouter()


class MemoryCreatePayload(BaseModel):
    memory_type: str = Field(..., description="USER_PREFERENCE, PROJECT_CONTEXT, etc.")
    content: str = Field(..., description="Text content to remember")
    source: str = Field(..., description="Source of verification")
    importance: int = Field(default=1)
    metadata: Optional[Dict[str, Any]] = Field(default=None)


class AgentPlanPayload(BaseModel):
    query: str = Field(..., description="Objective for the Agent Supervisor")


class MultiAgentPlanRequest(BaseModel):
    query: str = Field(..., description="Objective for multi-agent coordination")


class WorkflowCreateRequest(BaseModel):
    query: str = Field(..., description="The objective of the workflow")


@router.post("/api/memory", dependencies=[Depends(require_api_token)])
def create_memory(payload: MemoryCreatePayload):
    """Create a new memory item."""
    try:
        return memory_service.create_memory(
            memory_type=payload.memory_type,
            content=payload.content,
            source=payload.source,
            importance=payload.importance,
            metadata=payload.metadata,
        )
    except SensitiveDataException as sde:
        raise HTTPException(status_code=400, detail={"error": str(sde), "category": "SENSITIVE_DATA_REJECTED"})
    except ValueError as ve:
        raise HTTPException(status_code=400, detail={"error": str(ve), "category": "INVALID_INPUT"})


@router.get("/api/memory")
def list_memories(limit: int = 20):
    """List recent memories."""
    return memory_service.search_memory(query="", limit=limit)


@router.get("/api/memory/search")
def search_memories(
    query: str = "",
    memory_type: Optional[str] = None,
    source: Optional[str] = None,
    limit: int = 10,
):
    """Search persisted memory items."""
    return memory_service.search_memory(query=query, memory_type=memory_type, source=source, limit=limit)


@router.delete("/api/memory/{memory_id}", dependencies=[Depends(require_api_token)])
def delete_memory(memory_id: str):
    """Delete a memory item."""
    try:
        memory_service.delete_memory(memory_id)
        return {"success": True, "message": f"Memory '{memory_id}' deleted."}
    except KeyError:
        raise HTTPException(status_code=404, detail={"error": "Memory not found", "category": "MEMORY_NOT_FOUND"})


@router.get("/api/context")
def get_context(query: str, project_id: Optional[str] = None):
    """Assemble context for the LLM based on user query."""
    ctx_string = context_service.build_context(query, project_id=project_id)
    return {"context": ctx_string}


@router.post("/api/agent/plan", response_model=TaskPlan, dependencies=[Depends(require_api_token)])
def generate_agent_plan(payload: AgentPlanPayload):
    """Select suitable agent, construct proposal objective, and run Task Planner."""
    with plans_lock:
        evict_terminated_plan_if_needed()
        try:
            plan = supervisor.plan_with_agents(payload.query)
            executor.prepare_plan(plan)
            return plan
        except ValueError as ve:
            if str(ve) == "NO_SUITABLE_AGENT":
                raise HTTPException(status_code=400, detail={"error": "No suitable agent found for this objective.", "category": "NO_SUITABLE_AGENT"})
            raise HTTPException(status_code=400, detail={"error": str(ve), "category": "INVALID_INPUT"})
        except TimeoutError as te:
            raise HTTPException(status_code=540, detail={"error": str(te), "category": "AGENT_TIMEOUT"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": f"Agent planning failed: {str(e)}", "category": "AGENT_PLANNING_FAILED"})


@router.get("/api/agents")
def list_agents():
    """List registered agents and capabilities."""
    return [
        {
            "agent_id": a.agent_id,
            "name": a.name,
            "description": a.description,
            "capabilities": a.capabilities,
            "allowed_task_categories": a.allowed_task_categories,
            "version": a.version,
        }
        for a in agent_registry.list_agents()
    ]


@router.get("/api/agent/{agent_id}")
def get_agent_details(agent_id: str):
    """Retrieve details for a specific agent."""
    a = agent_registry.get_agent(agent_id)
    if not a:
        raise HTTPException(status_code=404, detail={"error": "Agent not found", "category": "AGENT_NOT_FOUND"})
    return {
        "agent_id": a.agent_id,
        "name": a.name,
        "description": a.description,
        "capabilities": a.capabilities,
        "allowed_task_categories": a.allowed_task_categories,
        "version": a.version,
    }


@router.post("/api/multi-agent/plan", dependencies=[Depends(require_api_token)])
def generate_multi_agent_plan(payload: MultiAgentPlanRequest):
    """Orchestrate multiple agents, merge proposals, and generate plan."""
    with plans_lock:
        evict_terminated_plan_if_needed()
        try:
            task, plan = supervisor.plan_with_multiple_agents(payload.query)
            executor.prepare_plan(plan)
            return {
                "selected_agents": task.selected_agents,
                "proposals": [p.model_dump() for p in task.proposals],
                "merged_objective": task.merged_objective,
                "plan": plan,
                "risk": plan.risk_level.value,
                "approval_state": plan.status.value,
            }
        except ValueError as ve:
            err_str = str(ve)
            if err_str == "NO_SUITABLE_AGENT":
                raise HTTPException(status_code=400, detail={"error": "No suitable agent found for this objective.", "category": "NO_SUITABLE_AGENT"})
            elif err_str == "PROPOSAL_CONFLICT":
                raise HTTPException(status_code=400, detail={"error": "Conflict detected between agent proposals.", "category": "PROPOSAL_CONFLICT"})
            elif err_str == "UNKNOWN_AGENT":
                raise HTTPException(status_code=400, detail={"error": "Unknown agent identity claimed.", "category": "UNKNOWN_AGENT"})
            raise HTTPException(status_code=400, detail={"error": err_str, "category": "INVALID_INPUT"})
        except TimeoutError as te:
            raise HTTPException(status_code=540, detail={"error": str(te), "category": "AGENT_TIMEOUT"})
        except Exception as e:
            raise HTTPException(status_code=500, detail={"error": f"Multi-agent planning failed: {str(e)}", "category": "AGENT_PLANNING_FAILED"})


@router.post("/api/workflow", dependencies=[Depends(require_api_token)])
def create_workflow(payload: WorkflowCreateRequest):
    """Create a workflow, select agents, collect and merge proposals, generate plan."""
    with plans_lock:
        wf = workflow_engine.create_workflow(payload.query)
        try:
            workflow_engine.transition_to(wf, "ANALYZING")
            agents = agent_registry.select_agents_for_objective(payload.query)
            if not agents:
                workflow_engine.transition_to(wf, "FAILED", failure_info="NO_SUITABLE_AGENT")
                raise HTTPException(status_code=400, detail={"error": "No suitable agent found for this objective.", "category": "NO_SUITABLE_AGENT"})

            if len(agents) > workflow_engine.budget.max_agents:
                workflow_engine.transition_to(wf, "FAILED", failure_info="EXCESSIVE_AGENTS")
                raise HTTPException(status_code=400, detail={"error": "Exceeded maximum agents limit.", "category": "EXCESSIVE_AGENTS"})

            wf.selected_agents = [a.agent_id for a in agents]
            workflow_engine.save_workflow(wf)

            context_items = context_service.memory.search_memory(query="", limit=settings.CONTEXT_BUDGET_ITEMS)
            if len(context_items) > workflow_engine.budget.max_context_items:
                workflow_engine.transition_to(wf, "FAILED", failure_info="EXCESSIVE_CONTEXT")
                raise HTTPException(status_code=400, detail={"error": "Exceeded maximum context items limit.", "category": "EXCESSIVE_CONTEXT"})

            task, plan = supervisor.plan_with_multiple_agents(payload.query, request_id=wf.request_id)
            wf.agent_proposals = [p.model_dump() for p in task.proposals]

            if len(wf.agent_proposals) > workflow_engine.budget.max_proposals:
                workflow_engine.transition_to(wf, "FAILED", failure_info="EXCESSIVE_PROPOSALS")
                raise HTTPException(status_code=400, detail={"error": "Exceeded maximum proposals count limit.", "category": "EXCESSIVE_PROPOSALS"})
            for prop in wf.agent_proposals:
                if len(prop.get("proposed_action", "")) > workflow_engine.budget.max_proposal_size:
                    workflow_engine.transition_to(wf, "FAILED", failure_info="EXCESSIVE_PROPOSAL_SIZE")
                    raise HTTPException(status_code=400, detail={"error": "Exceeded maximum proposal size limit.", "category": "EXCESSIVE_PROPOSAL_SIZE"})

            workflow_engine.transition_to(wf, "PLANNING")
            wf.plan_id = plan.plan_id
            wf.merged_proposal = task.merged_objective
            executor.prepare_plan(plan)

            workflow_engine.transition_to(wf, "AWAITING_APPROVAL")
            return {
                "workflow": wf.model_dump(),
                "plan": plan.model_dump(),
                "risk": plan.risk_level.value,
                "approval_state": plan.status.value,
            }
        except HTTPException:
            raise
        except ValueError as ve:
            err_str = str(ve)
            category = "INVALID_INPUT"
            if err_str in ("NO_SUITABLE_AGENT", "PROPOSAL_CONFLICT", "UNKNOWN_AGENT"):
                category = err_str
            if wf.status not in {"FAILED", "CANCELLED", "TIMEOUT"}:
                workflow_engine.transition_to(wf, "FAILED", failure_info=err_str)
            raise HTTPException(status_code=400, detail={"error": err_str, "category": category})
        except TimeoutError:
            if wf.status not in {"FAILED", "CANCELLED", "TIMEOUT"}:
                workflow_engine.transition_to(wf, "TIMEOUT", failure_info="WORKFLOW_TIMEOUT")
            raise HTTPException(status_code=540, detail={"error": "Agent execution timed out.", "category": "AGENT_TIMEOUT"})
        except Exception as e:
            if wf.status not in {"FAILED", "CANCELLED", "TIMEOUT"}:
                workflow_engine.transition_to(wf, "FAILED", failure_info=str(e))
            raise HTTPException(status_code=500, detail={"error": str(e), "category": "AGENT_PLANNING_FAILED"})


@router.get("/api/workflow/{workflow_id}")
def get_workflow(workflow_id: str):
    wf = workflow_engine.load_workflow(workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})

    plan = None
    if wf.plan_id:
        plan_row = db_manager.execute_read_one("SELECT * FROM plans WHERE plan_id = ?", (wf.plan_id,))
        if plan_row:
            steps_rows = db_manager.execute_read("SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY sequence ASC", (wf.plan_id,))
            steps = [
                {
                    "step_id": s["step_id"],
                    "sequence": s["sequence"],
                    "description": s["description"],
                    "tool_name": s["tool_name"],
                    "arguments": json.loads(s["arguments"]) if s["arguments"] else {},
                    "status": s["status"],
                    "result": json.loads(s["result"]) if s["result"] else None,
                    "error": s["error"],
                    "error_category": s["error_category"],
                }
                for s in steps_rows
            ]
            plan = {
                "plan_id": plan_row["plan_id"],
                "request_id": plan_row["request_id"],
                "objective": plan_row["objective"],
                "risk_level": plan_row["risk_level"],
                "status": plan_row["status"],
                "steps": steps,
            }
    return {"workflow": wf.model_dump(), "plan": plan}


@router.post("/api/workflow/{workflow_id}/approve", dependencies=[Depends(require_api_token)])
def approve_workflow(workflow_id: str):
    wf = workflow_engine.load_workflow(workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})
    if not wf.plan_id:
        raise HTTPException(status_code=400, detail={"error": "Workflow has no associated plan.", "category": "INVALID_STATE"})

    db_manager.execute_write("UPDATE plans SET status = 'APPROVED', updated_at = ? WHERE plan_id = ?", (time.time(), wf.plan_id))
    workflow_engine.log_workflow_event("WORKFLOW_APPROVED", wf)
    return {"status": "APPROVED", "plan_id": wf.plan_id}


@router.post("/api/workflow/{workflow_id}/reject", dependencies=[Depends(require_api_token)])
def reject_workflow(workflow_id: str):
    wf = workflow_engine.load_workflow(workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})

    wf.current_stage = "FAILED"
    wf.status = "FAILED"
    wf.failure_info = "REJECTED"
    wf.completed_at = time.time()
    workflow_engine.save_workflow(wf)
    if wf.plan_id:
        db_manager.execute_write("UPDATE plans SET status = 'CANCELLED', updated_at = ? WHERE plan_id = ?", (time.time(), wf.plan_id))
    workflow_engine.log_workflow_event("WORKFLOW_REJECTED", wf)
    return {"status": "FAILED", "failure_info": "REJECTED"}


@router.post("/api/workflow/{workflow_id}/execute", dependencies=[Depends(require_api_token)])
def execute_workflow(workflow_id: str):
    wf = workflow_engine.load_workflow(workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})

    try:
        updated_wf = workflow_engine.execute_workflow(workflow_id, executor)
        return updated_wf.model_dump()
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": str(e), "category": "EXECUTION_FAILED"})


@router.post("/api/workflow/{workflow_id}/cancel", dependencies=[Depends(require_api_token)])
def cancel_workflow(workflow_id: str):
    try:
        wf = workflow_engine.cancel_workflow(workflow_id)
        if wf.plan_id:
            db_manager.execute_write("UPDATE plans SET status = 'CANCELLED', updated_at = ? WHERE plan_id = ?", (time.time(), wf.plan_id))
        return wf.model_dump()
    except ValueError as ve:
        err_str = str(ve)
        if err_str == "UNKNOWN_WORKFLOW_ID":
            raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})
        raise HTTPException(status_code=400, detail={"error": err_str, "category": "INVALID_STATE"})


@router.get("/api/workflow/{workflow_id}/events")
def get_workflow_events(workflow_id: str):
    wf = workflow_engine.load_workflow(workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail={"error": "Workflow not found.", "category": "UNKNOWN_WORKFLOW_ID"})
    return db_manager.execute_read("SELECT * FROM events WHERE request_id = ? ORDER BY timestamp ASC", (wf.request_id,))
