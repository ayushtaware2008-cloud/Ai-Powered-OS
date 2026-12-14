# ADR 0012: Why Multi-Agent Coordination Must Remain Above the Security Boundary

## Status
Approved

## Context
As we extend AIOS to support multi-agent orchestration (v0.6), multiple autonomous agents must collaborate to fulfill user requests. Allowing agents to run tools, write database entries, or execute system commands during their coordination cycle would bypass security controls.

## Decision
All multi-agent selection, proposal generation, communication, and merging must remain strictly **above** the AIOS Security Boundary.

Specifically:
1. **Orchestration Zone**: The `Supervisor` and `ProposalMerger` operate in the untrusted zone. The consolidated output of their coordination is a text-based merged objective.
2. **Unified Planning Zone**: The merged objective is parsed by the `TaskPlanner` and verified by the `PlanValidator`.
3. **Execution Zone**: The plan is checked by the `SecurityEngine` and requires manual user approval before execution.

## Consequences
- **Security Invariant Preserved**: Bypassing validation or approval is mathematically impossible for agents, as they can only submit text proposals.
- **Collusion Proof**: Even if multiple agents collude to generate malicious proposals, the merged plan is subjected to step-by-step verification and approval gates.
- **Simplicity**: No new execution sandboxes are needed for the coordination phase.
