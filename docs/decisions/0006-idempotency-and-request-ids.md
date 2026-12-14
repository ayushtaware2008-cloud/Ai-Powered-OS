# ADR 0006: request, Step, and Execution Identity and Idempotency Protection

## Status
Approved

## Context
Multi-step task plans run sequentially. If a network blip occurs or the system retries execution of a plan step, AIOS must guarantee that mutating operations (e.g. creating files, folders, or launching apps) are not executed twice. We need unique Request IDs, Step IDs, and Execution IDs, and an idempotency cache.

## Decision
- Define distinct identifiers:
  - **Request ID**: Tracks the high-level user request (e.g. `AIOS-REQ-01`).
  - **Step ID**: Tracks a specific planner instruction within a plan (e.g. `AIOS-STEP-01`).
  - **Execution ID**: Identifies a unique execution attempt of a step (e.g. `AIOS-EXEC-01`).
- Implement a local memory-based `_idempotency_cache` inside `ToolRegistry`.
- Mutating tools (MEDIUM/HIGH/CRITICAL risk) must check and cache results by `execution_id`. If the registry receives a mutating request with a previously cached `execution_id`, it returns the cached result without executing.
- Read-only tools (LOW risk) are not cached and can be repeated.

## Consequences
- Deduplicates mutated operations safely.
- Prepares the architecture for the multi-step Task Planner.
