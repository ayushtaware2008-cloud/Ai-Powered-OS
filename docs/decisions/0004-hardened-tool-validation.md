# ADR 0004: Hardened Tool Validation, ADS Protection, and Storage Quotas

## Status
Approved

## Context
Initial security review highlighted potential weak points:
- Implicit path detection based on field names (`path`, `*_path`) could be bypassed by parameters named differently (e.g. `destination_dir`).
- NTFS Alternate Data Streams (ADS) could allow writing hidden streams.
- Lack of total workspace storage quota allowed potential disk exhaustion.
- Application allowlist relied on relative paths, risking hijacking.

## Decision
- Enforce explicit `path_parameters` metadata lists on every filesystem tool.
- Automatically reject any field that contains path-like parameter names if it has not been declared in the tool's `path_parameters` metadata.
- Block Alternate Data Stream (ADS) syntaxes (colons after Windows drive prefixes) in the `SecurityEngine.validate_path`.
- Enforce a central storage quota limit (`MAX_WORKSPACE_BYTES`) checked before any file write tool is executed.
- Configure safe applications via absolute canonical system executable paths (e.g., `C:\Windows\System32\notepad.exe`) and verify their identity upon launch.

## Consequences
- Bypassing path checks is prevented.
- Resource exhaustions and hijacking are blocked at registry level.
