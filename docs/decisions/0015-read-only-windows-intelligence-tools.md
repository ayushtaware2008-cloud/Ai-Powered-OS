# ADR 0015: Read-Only Windows Intelligence Tools

## Status
Approved

## Context
AIOS agents need deep system inspection capabilities (such as diagnosing process resource spikes) without invoking dangerous shell commands or escalating privileges.

## Decision
We implemented a set of read-only, sanitized system inspection tools (`system.get_health`, `system.list_processes`, and `system.get_process`) that resolve through `ToolRegistry` and `SecurityEngine`.

## Consequences
- Agents can query system status and process lists safely.
- Shell and subprocess invocations are completely avoided.
- Output values (e.g. process names) are sanitized to prevent prompt injections.
