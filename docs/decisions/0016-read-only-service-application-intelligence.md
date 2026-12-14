# ADR 0016: Read-Only Service and Application Intelligence Tools

## Status
Approved

## Context
AIOS needs safe access to running services and installed applications to detect system conflicts without allowing mutations, shell executions, or generic registry queries.

## Decision
We implemented read-only tools (`system.list_services`, `system.get_service`, `system.list_applications`, `system.get_application`) that interact with psutil and specific, allowlisted registry paths. Generic registry access tools are forbidden.

## Consequences
- Agents can query service states and installed app lists safely.
- No privilege escalation or registry path traversal is possible.
