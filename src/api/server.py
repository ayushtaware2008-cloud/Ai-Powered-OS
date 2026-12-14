from fastapi import FastAPI
from src.api.routers import agents, dashboard, plans, system, tasks
from src.api.runtime import (
    agent_registry,
    context_service,
    db_manager,
    evict_terminated_plan_if_needed,
    executor,
    intent_engine,
    llm_client,
    load_plan_from_db,
    memory_service,
    plans_lock,
    policy,
    registry,
    router,
    security_engine,
    supervisor,
    task_service,
    validator,
    workflow_engine,
)

app = FastAPI(title="AIOS Developer Web API")

app.include_router(dashboard.router)
app.include_router(tasks.router)
app.include_router(plans.router)
app.include_router(agents.router)
app.include_router(system.router)

__all__ = [
    "app",
    "agent_registry",
    "context_service",
    "db_manager",
    "evict_terminated_plan_if_needed",
    "executor",
    "intent_engine",
    "llm_client",
    "load_plan_from_db",
    "memory_service",
    "plans_lock",
    "policy",
    "registry",
    "router",
    "security_engine",
    "supervisor",
    "task_service",
    "validator",
    "workflow_engine",
]
