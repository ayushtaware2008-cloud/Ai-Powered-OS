# Google Antigravity Setup

Use this guide when opening AIOS in Google Antigravity.

## Workspace

Open the repository root:

```text
C:\Users\Ayush\Desktop\AI Powered OS
```

Do not open the virtual environment or `workspace/` directory as the workspace root.

## Start in Antigravity

1. Open the repository root in Antigravity.
2. Add `GEMINI.md` to the agent context or open it as the initial project instructions.
3. Start with the implementation prompt below.
4. Use PowerShell 5.1 or PowerShell 7 syntax.
5. Use the existing `.venv` unless a dependency change requires environment migration.

## Initial Agent Prompt

```text
Continue work on the AIOS repository.

Read GEMINI.md and docs/SUMMARY.md first.

Before changing code:
1. Inspect the current Git status and report unrelated or uncommitted work.
2. Run the existing test suite with:
   $env:PYTHONPATH="."
   .\.venv\Scripts\pytest -q
3. Reproduce and summarize any failures.
4. Inspect only the files directly related to those failures.
5. Make the smallest complete implementation or test fix.
6. Rerun the narrowest relevant tests, then rerun the complete suite.
7. Do not reset, clean, or revert unrelated working-tree changes.
8. Do not modify source-controlled secrets or `.env`.
9. Preserve the security invariant: LLMs propose; deterministic security and validation decide.

After the baseline is verified, identify the next repository priority and present it as a short implementation plan before editing.
```

## Recommended Validation Commands

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest -q
```

For focused tests:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest tests/security/test_filesystem_containment_remediation.py -q
.\.venv\Scripts\pytest tests/unit/test_dashboard_templates.py tests/unit/test_multipage_dashboard.py -q
```

## Safety Constraints

- Never add or expose API keys.
- Never implement raw shell or unrestricted command execution.
- Keep all filesystem operations inside `APPROVED_WORKSPACE_DIR`.
- Keep mutating actions behind approval and postcondition verification.
- Preserve typed tool schemas and the tool registry.
- Use existing test patterns; add focused tests only for behavior that changed.
