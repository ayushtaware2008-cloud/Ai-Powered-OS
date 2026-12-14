# Agent Architecture

This document describes the design, routing mechanisms, lifecycle boundaries, and trust model of the controlled agent architecture in AIOS v0.5.

## Architecture Pipeline

```
       User Objective
             ↓
       AIOSSupervisor (Selection & Context compilation)
             ↓
       Selected Agent (Proposes structured AgentProposal)
             ↓
        TaskPlanner (Compiles Proposal into TaskPlan)
             ↓
       PlanValidator (Performs dependency and topological checks)
             ↓
        Risk/Approval (Recalculates risk dynamically; triggers user prompt if needed)
             ↓
       PlanExecutor
             ↓
       SecurityEngine (Real-time path validation)
             ↓
       ToolRegistry ──> Windows
```

## Agent Implementations
- **CodingAgent**: Specialized in codebase tasks. Proposes structural objectives (directories, code edits).
- **SystemAgent**: Specialized in diagnostic operations (CPU, disk, memory usage metrics).

## Trust Model & Security Boundaries
- **Untrusted Planners**: Agents are treated as untrusted orchestration components. They have **no direct access** to the `ToolRegistry` or OS APIs.
- **Strict Proposals**: Agents must communicate proposals exclusively using the strict `AgentProposal` schema. They cannot bypass the Planner, Risk Aggregator, Validator, or SecurityEngine boundaries.
- **Risk Ignored**: Any security risk levels claimed by agents are ignored. Risk calculations are derived dynamically from the planned tools by the `PlanExecutor`.
- **Memory Boundaries**: Agents only see context provided by `ContextService`. Direct SQLite querying is forbidden.
