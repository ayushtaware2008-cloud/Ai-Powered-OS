# AIOS Workflow Engine Architecture

## Overview
The Workflow Engine manages complete multi-stage, state-bounded execution cycles in the Advanced Intelligent Operating System (AIOS). It ensures that all objectives go through isolated multi-agent analysis, structured merging, strict plan validation, user approval, and safe sequential execution with rollback capabilities.

## Architecture Pipeline
```
User Request
 ↓
[WorkflowEngine: CREATED]
 ↓
[WorkflowEngine: ANALYZING] (Multi-Agent Selection & Proposal Generation)
 ↓
[WorkflowEngine: PLANNING] (Proposal Merger & Plan Validation)
 ↓
[WorkflowEngine: AWAITING_APPROVAL] (Risk Assessment & User Signature Gate)
 ↓
[WorkflowEngine: EXECUTING] (Idempotent Step Execution & Retry Tracker)
 ↓
[WorkflowEngine: COMPLETED / FAILED]
```

## Security Design Principles
1. **Isolated Analysis**: Agents cannot directly invoke tools. They submit structured proposals which are formally merged and validated.
2. **Explicit User Signature Gate**: Execution is blocked until explicit human approval is received. Bypass attempts are intercepted.
3. **Strict State Isolation**: State transitions follow a strict directed acyclic graph. Terminal states cannot be mutated.
4. **Resiliency & Recovery**: Active workflows captured in `EXECUTING` state during a crash are marked as `FAILED_RECOVERY_REQUIRED` on startup. No auto-replay occurs.
5. **Budget Controls**: Limits on max agents, rounds, proposals, contexts, size, and duration prevent abuse.
