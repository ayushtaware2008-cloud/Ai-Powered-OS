# ADR 0002: Security Engine and Path Jailing

## Status
Approved

## Context
Operating systems are vulnerable to directory traversal attacks when tools accept path arguments. A malicious or confused agent could pass a path like `C:/Users/Ayush/Desktop/AI Powered OS/workspace/../../../Windows/System32` to read/write system files. We need to prevent this.

## Decision
- Implement a `SecurityEngine` that resolves all path arguments to absolute, canonical forms.
- Utilize `pathlib.Path.relative_to` comparison to ensure path parameters resolve to targets inside the configured workspace boundary `APPROVED_WORKSPACE_DIR`.
- Centralize path check triggers inside the `ToolRegistry` so any input schema fields ending with `_path` or named `path` are automatically validated prior to tool execution.

## Consequences
- Prevents directory traversal vectors at the boundaries of tool execution.
- If a path falls outside the workspace, `InvalidPathException` is raised, terminating execution.
