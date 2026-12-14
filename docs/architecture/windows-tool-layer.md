# Windows Tool Layer Architecture

This document describes the design, execution lifecycle, and security boundaries of the Controlled Windows Tool Layer in AIOS.

## Architecture Overview

```
   AI (LLM) or Developer Input
                ↓
           ToolRequest
                ↓
          ToolRegistry
                ↓
    [1] Check Policy Permission
    [2] Validate Pydantic Schema
    [3] Validate Path Jailing (Containment)
    [4] Run Tool Implementation
                ↓
           ToolResult
                ↓
    [5] Log Audit Trail (AuditLogEntry)
```

## Security Mechanisms

### 1. Workspace Isolation & Path Jailing
All file actions are restricted to `APPROVED_WORKSPACE_DIR`. The `SecurityEngine` canonicalizes paths using `Path.resolve()` to eliminate relative operators (`..`), symlinks, and junction points, then asserts that they reside inside the workspace.
- **Explicit Metadata**: Paths are identified by the tool's `path_parameters` metadata rather than parameter name heuristics. If a parameter has a name suggesting it is a path (e.g. contains `dir`, `path`, `folder`) but is not registered, execution is rejected.
- **ADS Rejection**: Alternate Data Stream syntaxes (colons after drive prefixes) are blocked to prevent writing/reading invisible data streams.

### 2. Application Allowlist
The `application.launch` tool only permits launching names declared inside settings (`notepad`, `calculator`, `explorer`). Nicknames map to verified, absolute system paths (e.g. `C:\Windows\System32\notepad.exe`) to prevent search path hijacking. The launcher resolves the binary and asserts it matches the configured path precisely before execution.

### 3. File & Workspace Capacity Constraints
- **File Limits**: Reading or writing files larger than `MAX_FILE_SIZE_BYTES` is blocked.
- **Storage Quota**: Total storage consumed in the workspace directory is tracked and write requests that would push workspace total over `MAX_WORKSPACE_BYTES` are blocked.

### 4. Audit Logging
Every attempt (successful or failed) logs a structured audit trail containing:
- Request ID & Timestamp
- Tool name & Risk Level
- Success status & duration (ms)
- Sanitized parameters (text content truncated, credentials redacted)
- Error category

## Tool Registry & Interface
Every tool is subclassed from `BaseTool` exposing typed models:
- **ToolDefinition**: Serialized metadata (including `path_parameters`).
- **ToolRequest**: Unique ID, target name, and input args dict.
- **ToolResult**: Wrap success/failure, data return, and error category mapping.
