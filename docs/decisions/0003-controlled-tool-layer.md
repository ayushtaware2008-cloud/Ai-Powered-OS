# ADR 0003: Use of Controlled Windows Tool Layer Instead of Direct Command Execution

## Status
Approved

## Context
AI agents that interact with operating systems often request arbitrary shell execution (e.g. running CMD, PowerShell, bash) to achieve goals. However, giving an LLM direct terminal access poses severe security threats (accidental system destruction, privilege escalation, data theft, and prompt-injection-driven remote code execution). 

## Decision
- Enforce a strict boundary: The AI must never be allowed to execute arbitrary terminal commands or run arbitrary code.
- Implement a **Controlled Windows Tool Layer** where every capability is structured as a Python tool subclassing `BaseTool`.
- Parameters are validated using `Pydantic` schemas.
- Path parameters are jailed inside the workspace by resolving them canonicaly and checking relative nesting.
- Application launching is limited to a pre-defined allowlist of safe applications executed using `subprocess.Popen` without shell invocation.

## Consequences
- Protects the underlying Windows system from compromise.
- Provides predictable execution paths, standardized error mapping, and automatic structured audit logging.
