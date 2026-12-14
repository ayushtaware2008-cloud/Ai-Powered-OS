# AIOS Agent Instructions

## Project

AIOS is a Python/FastAPI AI-native Windows operating environment. It is a security-first research project governed by the invariant:

> **LLM proposes; deterministic security decides.**

The repository root is the project workspace. The virtual environment is `.venv/`; use it when possible.

## Required Reading

Before substantial work, read:

- `README.md`
- `docs/SUMMARY.md`
- `docs/architecture/aios-v0.8.3-system-map.md`
- `docs/architecture/windows-tool-layer.md`
- `docs/architecture/task-planner.md`
- `docs/architecture/persistent-state.md`
- Relevant ADR and audit documents under `docs/decisions/` and `docs/audits/`

## Architectural Rules

- Agents and LLMs may produce structured proposals only.
- Agents must not execute tools directly.
- All tool calls must pass through `src/tools/registry.py`.
- Use typed parameters and strict validation.
- No unrestricted shell, CMD, or PowerShell execution interface.
- Filesystem access must remain contained by `APPROVED_WORKSPACE_DIR`.
- Mutating and elevated-risk operations require approval.
- Verify mutating action postconditions with `ActionVerifier`.
- Preserve idempotency and crash-safe task state transitions.
- Preserve SQLite WAL persistence and audit behavior.
- Never weaken security checks to make a test or demo pass.

## Repository Areas

- `src/api/` — FastAPI server, dashboard, and CLI
- `src/core/task/` — task lifecycle and persistence
- `src/intent/` — intent classification and routing
- `src/planner/` — planning, validation, and execution
- `src/security/` — authoritative security engine
- `src/tools/` — controlled typed tools
- `src/windows_actions/` — verified Windows mutations
- `src/windows_intelligence/` — read-only Windows telemetry
- `src/memory/` — context and persistent memory
- `src/agents/` — proposal-generating agents
- `tests/unit/` — component tests
- `tests/integration/` — lifecycle and API tests
- `tests/security/` — adversarial and containment tests
- `tests/e2e/` — complete reference scenarios

## Working Process

1. Inspect Git status before editing.
2. Preserve existing staged, modified, and untracked work.
3. Reproduce the reported problem or run the relevant tests.
4. Trace the actual call path before modifying code.
5. Make a focused, complete change.
6. Add or update only behavior-specific tests.
7. Run targeted tests first.
8. Run the complete suite when the targeted change is stable.
9. Report changed files, validation commands, and remaining risks.

## Validation

Run the full suite from the repository root:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest -q
```

Run a focused test file:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest tests/path/to/test_file.py -q
```

## Git and Environment

- The current branch has no initial commit; do not assume repository history exists.
- Do not run `git reset --hard`, `git checkout --`, or broad destructive cleanup.
- Do not commit unless explicitly asked.
- Do not expose or edit `.env` values.
- Use Windows-style paths and PowerShell commands.
