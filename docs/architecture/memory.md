# Memory and Context Architecture

This document describes the trust model, sanitization, and context budget parameters of the AIOS memory layer.

## Memory Categories
- `USER_PREFERENCE`: Explicit instructions given by the developer.
- `PROJECT_CONTEXT`: Metadata about folders or workspace technologies.
- `TASK_HISTORY`: Records of previous execution results.
- `FACT`: General user or system-derived facts.
- `SESSION_CONTEXT`: Volatile session metadata.
- `SYSTEM_METADATA`: Hardware or OS configuration attributes.

## Memory Trust Model
Every memory item tracks its verification source:
- `USER_CONFIRMED` (Highest trust)
- `USER_PROVIDED`
- `SYSTEM_DERIVED`
- `LLM_DERIVED`
- `TOOL_DERIVED` (Lowest trust)

The LLM cannot change or elevate its own generated memories to `USER_CONFIRMED`.

## Context Budget & Token Control
The `ContextService` gathers relevant context up to a configurable limit:
- `settings.CONTEXT_BUDGET_ITEMS` (default 10)
- `settings.CONTEXT_BUDGET_CHARS` (default 4000)

## Security Boundaries & Prompt Injection Defense
Memory content is treated as **untrusted data**.
When sent to the LLM, memory content is wrapped in distinct delimiters (`=== CONTEXT DATA BLOCK ===`) separating it from the LLM system prompt instructions.
Memory cannot modify security config, allowed tool manifests, or maximum risk policies.
