# ADR 0009: SQLite Data Model and Context Management

## Status
Approved

## Context
AIOS needs a persistent storage layer to ensure plans, execution logs, and memory facts survive server restarts. It also requires a bounded memory retrieval interface that prevents prompt injection attacks.

## Decision
- Implement local SQLite database persistence, configured with WAL journal mode.
- Formulate normalized schemas for `plans`, `plan_steps`, `executions`, `events`, and `memory_items`.
- Implement `MemoryService` storing trust levels and validating memory additions against a high-entropy secret credential scanner.
- Implement `ContextService` loading relevant memories up to `CONTEXT_BUDGET_CHARS` (4000 characters).
- Enforce strict demarcated blocks on all retrieved memory contexts sent to LLMs, ensuring memory text remains data and cannot override system instructions.

## Consequences
- Plans and idempotency logs survive server/process crashes.
- Bounded token footprint ensures efficient LLM context window utilization.
