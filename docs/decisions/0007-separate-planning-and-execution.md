# ADR 0007: Decouple Plan Generation from Plan Execution

## Status
Approved

## Context
In agentic OS systems, letting the planner directly invoke system tools creates substantial security vulnerabilities. An adversarial query or a planner hallucination could execute dangerous steps before the client has inspected the plan or before the SecurityEngine has run full structural policy checks on subsequent steps.

## Decision
- Decouple Plan Generation, Plan Validation, and Plan Execution.
- The Planner client is restricted: it only parses user objectives and outputs a static, declarative `TaskPlan` schema.
- Before execution:
  1. The `PlanValidator` analyzes structural bounds, schema constraints, step IDs, unique execution IDs, and topological dependency acyclicity.
  2. It performs a dry-run check of every planned step against `SecurityEngine` bounds and permissions.
- During execution:
  - The `PlanExecutor` traverses steps in topological sequence order, evaluating safety and executing them strictly one-by-one via the `ToolRegistry`.
  - The `SecurityEngine` validates each step *again* at runtime to catch race conditions (TOCTOU).

## Consequences
- Prevents dangerous mixed plans (e.g. step 1: create safe dir, step 2: run powerShell) from running step 1 first. If step 2 is invalid, the entire plan is rejected before any step is run.
- Ensures clean, programmatic user approvals before execution.
