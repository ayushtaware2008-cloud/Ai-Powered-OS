# ADR 0010: Crash Recovery State Transitions

## Status
Approved

## Context
When the AIOS process restarts, plans or steps that were running during a previous execution session remain stuck in the `RUNNING` state, blocking any subsequent plan execution attempts.

## Decision
- Implement `CrashRecoveryManager.recover_interrupted_plans()` executing automatically on server startup.
- Transition all plans and steps with status `RUNNING` to `FAILED` with error category `PROCESS_INTERRUPTED` and failure description `Execution interrupted by process termination.`.
- Append `PLAN_RECOVERED_AFTER_CRASH` and `STEP_INTERRUPTED_AFTER_RESTART` events to the append-only event database.
- Automatic retries of plans or steps are forbidden to avoid duplicate side effects on Windows (especially for mutating tasks). Users must explicitly trigger new execution requests.

## Consequences
- Plans do not get stuck indefinitely in active states.
- System startup recovers database state safely and transactionally.
