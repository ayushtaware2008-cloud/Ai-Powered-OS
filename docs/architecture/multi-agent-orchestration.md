# Controlled Advanced Multi-Agent Orchestration Architecture

This document details the multi-agent design introduced in AIOS v0.6.

## Architecture Overview
The multi-agent pipeline coordinates multiple specialized agents (Coding, System, and Research) to analyze user requests concurrently, produce structured proposals, and merge them into a single objective.

```
       User Query
           │
           ▼
    AIOS Supervisor ── (Orchestration Loop Limits)
      │          │
      ▼          ▼
CodingAgent  SystemAgent  ResearchAgent (Concurrently)
      │          │               │
      └──────────┼───────────────┘
                 ▼
       Multiple AgentProposals
                 │
                 ▼
          ProposalMerger ── (Duplicate & Conflict Detection)
                 │
                 ▼
          Merged Objective
                 │
                 ▼
            TaskPlanner ── (TaskPlan compiled)
                 │
                 ▼
            PlanValidator ── (Plan checked step-by-step)
                 │
                 ▼
          PlanExecutor & SecurityEngine (Final execution gate)
```

## Supervisor Routing
The `AIOSSupervisor` matches user objectives to agents based on keyword routing:
- **CodingAgent**: matched by coding constructs (python, directory, project, refactor).
- **SystemAgent**: matched by system diagnostic words (cpu, memory, disk, launch).
- **ResearchAgent**: matched by analysis/research keywords (analyze, documentation, requirements).

Multiple agents can be selected concurrently for a single composite query.

## Proposal Merger
The `ProposalMerger` consolidates proposals while keeping full provenance metadata:
- **Duplicate Detection**: Deduplicates identical actions (e.g. creating the same directory).
- **Conflict Rejection**: Identifies conflicting operations (e.g. creating vs deleting the same folder name) and halts with `PROPOSAL_CONFLICT`.
- **Identity Enforcement**: Verifies each agent ID against the trusted registry to reject spoofing attempts.

## Security Controls & Invariants
1. **Coordination Above the Security Gate**: The multi-agent pipeline runs completely above the `PlanValidator` and `SecurityEngine`. No agent has direct Windows access.
2. **Untrusted Inputs**: Agent proposals are treated as untrusted text inputs. The resulting plan risk is calculated independently from the plan steps, and user approval remains strictly mandatory.
3. **No Direct SQLite Access**: Agents only query ContextService; they do not have direct connection access to SQLite.
