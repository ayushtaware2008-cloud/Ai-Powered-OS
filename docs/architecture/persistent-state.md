# Persistent State Architecture

This document describes the design of the persistent data layer in AIOS v0.4.

## SQLite Persistence
AIOS uses SQLite as its primary local storage engine.
- **Location**: Configured via the `AIOS_DB_PATH` setting, by default targeting `workspace/.aios_data/aios.db`.
- **Concurrency Mode**: Configured with Write-Ahead Logging (WAL) enabled (`PRAGMA journal_mode=WAL;`), allowing safe concurrent read operations while a write transaction is occurring.

## Database Schema

```
   plans ── (1:N) ── plan_steps ── (1:1) ── executions
                             └── events
```

- **`plans`**: Tracks plan status transitions and execution outcomes.
- **`plan_steps`**: Stores individual execution sequence inputs and tools.
- **`executions`**: Tracks unique execution outcomes for idempotency enforcement.
- **`events`**: Append-only log of system lifecycle notifications.
- **`memory_items`**: Persisted facts and context properties.

## Idempotency Persistence Guarantee
Mutating operations (non-LOW risk tool calls) check the `executions` table before executing. If a matching `execution_id` is found, the system skips tool invocation and returns the cached result, ensuring idempotency survives process restarts.

## Crash Startup Recovery
If the server process crashes while a plan or step is running, the state in SQLite remains `RUNNING`.
To prevent tasks from being locked indefinitely:
- On startup, the server runs a transactional check scanning for active `RUNNING` records.
- Interrupted plans/steps are transitioned to `FAILED` with error category `PROCESS_INTERRUPTED` and failure message `Execution interrupted by process termination.`.
- Append-only events (`PLAN_RECOVERED_AFTER_CRASH` and `STEP_INTERRUPTED_AFTER_RESTART`) are recorded.
- Automated retries of mutating tools are forbidden to avoid duplicate side effects. Users must explicitly recreate or re-execute the plan.

