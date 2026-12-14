# ADR 0013: Controlled Workflow Engine

## Status
Approved

## Context
AIOS needed a centralized orchestration mechanism to support complex multi-stage tasks involving multiple autonomous agents while strictly enforcing security boundaries, idempotency, budget bounds, and recovery rules.

## Decision
We implemented `WorkflowEngine` to enforce state transition validation, step retry limitations, crash recovery, and budget safety bounds.

## Consequences
- Single entrypoint for all multi-agent workflows.
- Rigid state validation prevents state manipulation and replay attacks.
- Robust recovery ensures executing workflows do not run unchecked mutations after a crash.
