# ADR 0017: Read-Only Hardware and Network Intelligence Tools

## Status
Approved

## Context
AIOS needs telemetry on hardware capabilities and local network adapters to diagnose resource constraints or local network endpoints without allowing network mutations, sniffing, or port scanning.

## Decision
We implemented read-only, sanitized hardware and network inspection tools that route safely through `ToolRegistry` and `SecurityEngine`. All private information (like MAC addresses, Wi-Fi keys, or custom VPN scripts) is strictly omitted.

## Consequences
- Agents can query core topology, memory limits, and IP address mappings safely.
- Sniffing and port-scanning actions are blocked at the engine layer.
