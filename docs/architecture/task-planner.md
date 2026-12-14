# Task Planner Architecture

This document describes the design, schema validation, dependency ordering, risk calculation, and executor loop of the Task Planner.

## Execution Flow

```
   User Natural Language
             ↓
        IntentEngine
             ↓
    TaskPlan Generation (LLM)
             ↓
       PlanValidator (Structural & security dry-run checks)
             ↓
       Aggregated Risk Check (LOW = auto execution / MEDIUM+ = Awaiting Approval)
             ↓
       PlanExecutor.execute_plan()
             ↓
       Execute Step 1 -> ToolRegistry -> SecurityEngine (Real-time checks) -> Exec
             ↓
       Execute Step 2 -> ToolRegistry -> SecurityEngine -> Exec
```

## Plan Validation Checks

Before any step is run:
1. **Schema Check**: Valid Pydantic `TaskPlan` object containing no extra fields.
2. **Step Count**: Steps count is <= `settings.MAX_PLAN_STEPS` (default 20).
3. **Identifier Uniqueness**: Step IDs and Execution IDs are unique.
4. **Dependency Resolution**: Topological sorting verifies the dependency graph. Circular and self-dependencies are rejected.
5. **Security Policy**: Every step dry-runs validation against `SecurityEngine` permission rules and path boundaries. If a single step violates the policy, the entire plan is aborted.

## Risk Aggregation

Plan risk is calculated dynamically as the maximum risk level among all planned steps:
- If a plan contains low-risk steps and one high-risk step, the plan risk is marked **HIGH**.
- Plans with risk > `LOW` default to `AWAITING_APPROVAL` status and require developer/programmatic approval before running.

## Partial Failure

If a step fails during execution:
1. The step's status becomes `FAILED`.
2. The global plan status is updated to `FAILED`, recording failure logs.
3. All remaining pending steps are marked `SKIPPED` and skipped immediately.
4. Rollback capability is not implemented in this prototype (to be added in future versions).
