# ADR 0001: Initial Architecture Design for AIOS

## Status
Approved

## Context
AIOS requires a highly modular, secure, and extensible foundation layer to interact with Windows safely. Direct shell control or unvalidated command execution from LLMs poses a high security risk. We need a clear boundary between intent parsing, security rules, and system tools.

## Decision
1. **Language**: Python 3.14 for robustness, type hinting, and excellent Windows API integration libraries.
2. **Configuration**: Use `pydantic-settings` to manage environment settings safely with schema validation.
3. **Security Models**: Enforce explicit `RiskLevel` and `PermissionType` schemas on all tools.
4. **Tool Registry**: Tools must subclass `BaseTool`, define input/output schemas with Pydantic, and register metadata for pre-execution capability verification.

## Consequences
- Every new tool requires explicit schema definitions and permission controls.
- Minimizes risk of injection attacks, unauthorized file access, or system alteration.
- Enables dry-run verification and structured logging of all executed operations.
