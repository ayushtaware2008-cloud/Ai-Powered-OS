# ADR 0011: Why Agents Cannot Directly Execute Tools

## Status
Approved

## Context
Autonomous agents designed to manage operating system capabilities represent a significant security hazard if they can execute system tools directly without validation or approval boundaries.

## Decision
- Agents are strictly decoupled from execution layers.
- Agents operate exclusively at the **proposal layer**, outputting proposals using the structured `AgentProposal` schema.
- All actions proposed by agents must be compiled into plans by the `TaskPlanner` and pass through `PlanValidator` and `SecurityEngine` checks, keeping execution boundaries centralized, validated, and approved.

## Consequences
- Prevents agents from bypassing permission allowances.
- Ensures a clear audit log trail is maintained.
