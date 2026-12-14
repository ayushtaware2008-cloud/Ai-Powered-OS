# AIOS — AI-Native Windows Operating Environment (v0.9.0)

AIOS is a research-level AI-native operating layer for Windows 11. It allows users to express their intent in natural language, which AIOS safely plans, executes, verifies, and explains using structured tools.

## Architecture

```
USER / DASHBOARD / CLI / API
  ↓
IntentEngine & Unified Router
  ↓
Supervisor Agent
  ↓
Specialized Agents (Coding, System, Research)
  ↓
Proposal Merger
  ↓
Task Planner (Decoupled Planning)
  ↓
Plan Validator ↔ Security Engine (Path Jailing, ACL, Risk Tiers)
  ↓
Approval Decision (Pauses on mutating/high-risk tasks)
  ↓
Plan Executor
  ↓
Tool Registry (Typed Tools / Zero Raw Shell Access)
  ↓
Windows Actions & ActionVerifier (Postcondition State Checks)
  ↓
Audit Logging & SQLite Persistence / Context Memory
  ↓
Final Structured User Response
```

## Security Principles

Security is a core design constraint of AIOS ("LLM Proposes, Security Decides"):
- **No Direct Shell Access**: The LLM cannot execute arbitrary shell/CMD/PowerShell commands.
- **Structured Tools**: Every capability is encapsulated as a structured Python tool with validation rules.
- **Risk Levels**: Tools are classified into risk tiers (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`).
- **Approved Workspace**: Operations are restricted to the configured `APPROVED_WORKSPACE_DIR` to prevent unauthorized access.
- **Action Verification**: All mutating filesystem and OS changes are verified post-execution with `ActionVerifier`.

## API Endpoints

The complete task lifecycle is exposed via REST API:
- `POST /tasks` (or `/api/tasks`): Create and initiate a task.
- `GET /tasks/{task_id}` (or `/api/tasks/{task_id}`): Retrieve task details and status.
- `GET /tasks/{task_id}/plan` (or `/api/tasks/{task_id}/plan`): Retrieve the generated task plan.
- `GET /tasks/{task_id}/status` (or `/api/tasks/{task_id}/status`): Retrieve execution progress and step statuses.
- `POST /tasks/{task_id}/approve` (or `/api/tasks/{task_id}/approve`): Approve and execute an awaiting task.
- `POST /tasks/{task_id}/reject` (or `/api/tasks/{task_id}/reject`): Reject and cancel an awaiting task.
- `GET /tasks/{task_id}/audit` (or `/api/tasks/{task_id}/audit`): Inspect the tamper-evident audit event log.

## Quick Start

### Installation

1. Create a Python virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

3. Run Developer CLI:
   ```powershell
   python -m src.api.cli
   ```

4. Run FastAPI Server & Dashboard:
   ```powershell
   python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
   ```

5. Run complete test suite:
   ```powershell
   $env:PYTHONPATH="."; .\.venv\Scripts\pytest
   ```

