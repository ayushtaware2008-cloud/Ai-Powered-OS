# ADR 0008: Concurrency Synchronization and Frontend XSS Hardening

## Status
Approved

## Context
When web endpoints execute task plans, concurrent execute requests can trigger duplicate system operations due to time-of-check to time-of-use (TOCTOU) race conditions. Furthermore, rendering dynamic planner outputs using `innerHTML` creates DOM XSS vulnerabilities.

## Decision
- Enforce strict thread-safe state synchronization inside `src/api/server.py` using a reentrant global lock (`threading.Lock`).
- Hold `plans_lock` for the duration of execution checks and tool processing. Simultaneous executions block on the lock, and subsequent duplicate execution requests are rejected immediately with a `PLAN_ALREADY_RUNNING` or `PLAN_ALREADY_EXECUTED` HTTP error.
- Enforce strict state machine transitions to block invalid replays (`COMPLETED -> RUNNING`, `FAILED -> RUNNING`, `CANCELLED -> RUNNING`).
- Forbid `innerHTML` inside dashboard scripts. Rebuild all step-card dynamic templates using native `document.createElement` and `textContent` DOM node construction.
- Implement an eviction limit (`MAX_ACTIVE_PLANS` = 50) on plans db, removing terminated plans oldest-first.

## Consequences
- Protects the operating layer from duplicate concurrent executions.
- Eliminates DOM XSS vectors in the web dashboard.
