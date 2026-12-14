# Request Identity & Idempotency Cache

This document details the identity propagation and local idempotency execution safeguards.

## Identity Concepts

1. **Request ID**: Tracks the high-level user request (e.g. `AIOS-REQ-000001`).
2. **Step ID**: Tracks an atomic instruction in a multi-step plan (e.g. `AIOS-REQ-000001-STEP-001`).
3. **Execution ID**: Tracks a specific invocation attempt of a step (e.g. `AIOS-REQ-000001-EXEC-001`).

All three identifiers propagate through the intent engine, request models, registry, and audit logs.

## Idempotency Cache Design

The `ToolRegistry` contains a memory-based dictionary `_idempotency_cache`.

```
           Mutating ToolRequest (with Execution ID)
                             ↓
              In registry idempotency cache?
                         /       \
                      YES         NO
                      /             \
       [Return Cached Result]    [Validate & Run Tool]
                                     ↓
                               [Cache result under Execution ID]
```

### Risk Level Partitioning
- **LOW Risk**: Read-only operations. Cache is bypassed (idempotency checks skipped).
- **MEDIUM, HIGH, CRITICAL Risk**: Mutating operations. Cache is checked and loaded.

## Limitations

- **Volatile Cache**: The cache is stored in memory. A process crash clears the cache, risking execution replays if a client re-submits old Execution IDs.
- **Concurreny & Race Conditions**: The system does not lock underlying OS filesystem resources. A separate process could delete or modify a file after validation, causing race conditions (TOCTOU).
- **No Global Transaction Rollback**: This local prototype does not implement distributed transactions or rollback protocols.
