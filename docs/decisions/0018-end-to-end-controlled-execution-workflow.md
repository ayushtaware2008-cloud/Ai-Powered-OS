# ADR 0018: End-to-End Controlled Execution Workflow (AIOS v0.9.0)

## Status
Approved

## Context
Prior iterations of AIOS established core security bounds (path jailing, risk tiering, tool registries, decoupled planning, and multi-agent coordination). However, operating real end-to-end tasks from user requests down to actual verified filesystem and OS state changes required a unified, stateful workflow service that connects every stage without bypassing security invariants.

## Decision
We implemented the unified `TaskService` orchestrator driving the entire lifecycle:
1. **User Request Intake**: Validates and classifies intent via `IntentEngine` and `UnifiedIntentRouter`.
2. **Multi-Agent Coordination & Structured Proposals**: Specialized agents (`CodingAgent`, `SystemAgent`, `ResearchAgent`) propose strictly typed `AgentProposal` models merged deterministically by `ProposalMerger`.
3. **Decoupled Planning**: Converts proposals into structured `TaskPlan` instances with dependencies and dry-run validation via `PlanValidator`.
4. **Authoritative Security Decision**: Evaluates risk tiers (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) and path bounds. If mutating steps or elevated risks are present, execution is paused at `AWAITING_APPROVAL`.
5. **Approval Workflow**: Explicit external authorization (`POST /tasks/{id}/approve` or CLI confirmation) resumes execution; rejection (`POST /tasks/{id}/reject`) halts and cancels the task.
6. **Execution Gateway**: Steps execute sequentially strictly via `ToolRegistry` with zero direct shell access.
7. **Postcondition Verification**: Every mutating step is verified immediately by `ActionVerifier` (`WindowsActionExecutor`).
8. **Tamper-Evident Audit Logging**: Every stage emits structured events to the immutable `events` table.
9. **Persistence & Crash Recovery**: Tasks and plans are persisted in SQLite, with crash recovery transitioning interrupted states to `FAILED`.

## Consequences
- Single unified task lifecycle shared identically by FastAPI REST API, developer CLI, and web dashboard.
- Zero possibility of LLMs executing arbitrary shell commands or escaping workspace path bounds.
- Deterministic fail-closed behavior with step rollback hooks and postcondition validation.
