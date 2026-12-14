# AI Powered OS (AIOS)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)](src/api/server.py)
[![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D6?logo=windows&logoColor=white)](docs/SUMMARY.md)
[![Persistence](https://img.shields.io/badge/Storage-SQLite%20WAL-003B57?logo=sqlite&logoColor=white)](src/core/database/db.py)
[![Architecture](https://img.shields.io/badge/Invariant-LLM%20Proposes%2C%20Security%20Decides-10B981)](docs/decisions/0005-llm-proposes-security-decides.md)

**AI Powered OS (AIOS v0.9.0)** is a security-first, AI-native Windows operating layer built with Python and FastAPI. It translates natural-language user requests into structured, schema-validated execution plans, enforces deterministic containment and user approval gates before any system mutation occurs, verifies post-execution OS state, and records an append-only audit trail in SQLite.

> **Core Invariant:** *LLM proposes; deterministic security decides.*  
> Language models and autonomous agents are treated as untrusted proposal generators and never receive unrestricted shell, CMD, or PowerShell execution access.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Dashboard Capabilities](#dashboard-capabilities)
- [AI Agent Architecture](#ai-agent-architecture)
- [Memory Management](#memory-management)
- [Task and Plan Management](#task-and-plan-management)
- [Security Features](#security-features)
- [Technology Stack](#technology-stack)
- [Project Architecture](#project-architecture)
- [Project Folder Structure](#project-folder-structure)
- [Installation (Windows)](#installation-windows)
- [Environment Configuration](#environment-configuration)
- [Running the Application](#running-the-application)
- [API Overview](#api-overview)
- [Testing](#testing)
- [Screenshots](#screenshots)
- [Current Limitations](#current-limitations)
- [Future Roadmap](#future-roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Project Overview

Conventional AI agent frameworks frequently grant language models direct shell or script execution, exposing the host operating system to prompt injection, path traversal, unverified side effects, and credential leaks.

AIOS separates **intent understanding and proposal generation** from **validation, authorization, and OS execution**:

1. **Untrusted Proposal Layer:** `UnifiedIntentRouter`, `IntentEngine`, and specialized agents (`CodingAgent`, `SystemAgent`, `ResearchAgent`) classify user intent and generate structured proposals or `TaskPlan` objects.
2. **Deterministic Enforcement Layer:** `PlanValidator` and `SecurityEngine` verify DAG dependencies, risk tiers, workspace path containment (`APPROVED_WORKSPACE_DIR`), and storage quotas.
3. **Human-in-the-Loop Gate:** Plans with mutating actions or elevated risk pause in `AWAITING_APPROVAL` until explicitly approved via the web dashboard, REST API, or developer CLI.
4. **Verified Execution & Audit:** `PlanExecutor` verifies `plan_hash` integrity, dispatches strictly typed tools through `ToolRegistry`, asserts real OS/disk postconditions with `ActionVerifier`, triggers audited rollbacks on step failure, and logs events to SQLite in WAL mode.

---

## Key Features

- **Unified Natural Language Routing:** Classifies prompts into `INSTANT_QUERY` (read-only telemetry), `SINGLE_AGENT_TASK`, or `MULTI_AGENT_WORKFLOW` via [UnifiedIntentRouter](src/intent/router.py).
- **25 Typed, Schema-Validated Tools:** Covers workspace filesystem operations, system health/hardware/network/process/service/application intelligence, and controlled Windows mutations—with zero raw shell execution ([runtime.py](src/api/runtime.py)).
- **Multi-Agent Orchestration & Conflict Detection:** Coordinates `CodingAgent`, `SystemAgent`, and `ResearchAgent` through `AIOSSupervisor` and merges proposals deterministically via `ProposalMerger` ([merger.py](src/agents/merger.py)).
- **Human-Approved Mutations & Postcondition Verification:** Validates plan integrity with SHA-256 `plan_hash` checks and verifies disk/OS changes using `ActionVerifier` ([verification.py](src/windows_actions/verification.py)).
- **Audited Failure Rollback:** Quarantines deleted files (`.quarantine/`), refuses destructive operations on workspace root, and rolls back executed mutating steps on postcondition or step failure ([executor.py](src/windows_actions/executor.py), [executor.py](src/planner/executor.py)).
- **Idempotency & Crash Recovery:** Persists `executions` for mutating tools to prevent duplicate side effects and marks interrupted `RUNNING` plans/steps as `FAILED` (`PROCESS_INTERRUPTED`) on startup ([recovery.py](src/core/database/recovery.py)).
- **Pluggable LLM Backends:** Supports `mock` (default deterministic offline provider), `gemini`, `openai`, `anthropic`, and OpenAI-compatible `local` endpoints (such as Ollama) ([factory.py](src/ai/llm/factory.py)).

---

## Dashboard Capabilities

The FastAPI server serves a multi-page developer web UI from [index.html](src/api/templates/index.html) across seven client-routed views ([dashboard.py](src/api/routers/dashboard.py)):

| Route | View | Implemented Capabilities |
| :--- | :--- | :--- |
| `/` | **Overview** | Natural language prompt submission, inline instant-query response card, pending approvals/recent plans list, live auto-refreshing telemetry (`3s` polling), and server connectivity status (`SYSTEM ONLINE` / `SYSTEM OFFLINE`). |
| `/agents` | **Agents** | Live registry view of `CodingAgent`, `SystemAgent`, and `ResearchAgent` with detail inspector drawer for capabilities and allowed categories. |
| `/memory` | **Memory** | Browse, search (debounced), filter by type (`USER_PREFERENCE`, `PROJECT_CONTEXT`, `TASK_HISTORY`, `FACT`), create, and delete memory items. |
| `/plans` | **Plans** | Filterable plan history (`ALL`, `AWAITING_APPROVAL`, `APPROVED`, `COMPLETED`, `FAILED`, `CANCELLED`) and Plan Inspector modal with live step polling, approval/rejection controls, and verified step output summaries. |
| `/activity` | **Activity** | Chronological SQLite audit event stream with event-type filters (`AGENT_SELECTED`, `STEP_COMPLETED`, `PLAN_CREATED`). |
| `/security` | **Security** | Active permission policy posture (`max_allowed_risk`, `require_user_approval`, workspace jail), all 25 registered tools with risk/mutation metadata, and security audit log. |
| `/settings/appearance` | **Appearance** | 5 switchable themes persisted in SQLite (`classic`, `futuristic`, `minimal`, `command-center`, `workspace`) with live preview mode. |

**UI/UX & Security Engineering Highlights:**
- **XSS-Hardened Rendering:** All dynamic data is rendered exclusively via `textContent` and DOM node construction (`innerHTML` is not used for plan steps or API payloads).
- **Accessibility & Keyboard Support:** Includes a skip-to-main-content link, `:focus-visible` focus rings, modal focus trapping (`Tab`/`Shift+Tab`), `Escape` dismissal with opener focus restoration, `aria-pressed` filter synchronization, `aria-current="page"` nav tracking, `aria-live="polite"` status regions, `tabular-nums` metric alignment, and `@media (prefers-reduced-motion: reduce)` support.

---

## AI Agent Architecture

Agents in [src/agents/](src/agents/) inherit from `BaseAgent` and produce structured `AgentProposal` objects only; they have no direct access to `ToolRegistry` or OS APIs ([ADR 0011](docs/decisions/0011-why-agents-cannot-execute-tools.md)).

| Agent | ID | Capabilities | Allowed Task Categories | Implementation |
| :--- | :--- | :--- | :--- | :--- |
| **Coding Agent** | `coding_agent` | `project_structure`, `source_files`, `project_analysis` | `coding`, `refactoring`, `documentation` | [coding.py](src/agents/coding.py) |
| **System Agent** | `system_agent` | `system_information`, `safe_application_control` | `system`, `diagnostics`, `process_inspection` | [system.py](src/agents/system.py) |
| **Research Agent** | `research_agent` | `context_analysis`, `requirements_gathering`, `documentation_research` | `research`, `analysis`, `documentation` | [research.py](src/agents/research.py) |

- **`AIOSSupervisor` ([supervisor.py](src/agents/supervisor.py)):** Selects eligible agents, supplies bounded memory context, collects proposals concurrently, and passes the merged objective to `IntentEngine`.
- **`ProposalMerger` ([merger.py](src/agents/merger.py)):** Verifies agent identities (`UNKNOWN_AGENT`), deduplicates proposals, and raises `PROPOSAL_CONFLICT` if one agent proposes creating a target while another proposes deleting it.
- **`WorkflowEngine` ([workflow.py](src/agents/workflow.py)):** Manages multi-agent workflow state transitions (`CREATED` → `ANALYZING` → `PLANNING` → `AWAITING_APPROVAL` → `EXECUTING` → `COMPLETED` / `FAILED` / `TIMEOUT` / `CANCELLED`) and enforces execution budgets (`max_agents`, `max_proposals`, `max_proposal_size`, `max_context_items`).

---

## Memory Management

- **Typed Storage ([service.py](src/memory/service.py)):** Stores records in SQLite `memory_items` across 6 validated types (`USER_PREFERENCE`, `PROJECT_CONTEXT`, `TASK_HISTORY`, `FACT`, `SESSION_CONTEXT`, `SYSTEM_METADATA`) and 5 verified sources.
- **Secret Rejection:** `MemoryService.has_sensitive_data()` blocks persistence of API keys, passwords, auth tokens, bearer strings, and high-entropy 32+ character credential tokens (`SensitiveDataException`).
- **Budgeted Context Assembly ([context.py](src/memory/context.py)):** `ContextService.build_context()` combines recent and keyword-matched memories, ranks by importance and recency, re-filters sensitive data, enforces `CONTEXT_BUDGET_ITEMS` (`10`) and `CONTEXT_BUDGET_CHARS` (`4000`), and wraps entries as untrusted `CONTEXT DATA BLOCK` sections before passing them to the LLM.

---

## Task and Plan Management

- **Unified Task Lifecycle ([service.py](src/core/task/service.py), [models.py](src/core/task/models.py)):**
  - `TaskStatus`: `RECEIVED` → `PLANNING` → `VALIDATING` → `AWAITING_APPROVAL` → `EXECUTING` → `VERIFYING` → `COMPLETED` / `FAILED` / `REJECTED` / `RECOVERY_REQUIRED`.
  - `TaskApprovalStatus`: `NOT_REQUIRED`, `PENDING`, `APPROVED`, `REJECTED`.
- **Validation ([validator.py](src/planner/validator.py)):** Enforces strict Pydantic schemas (`extra="forbid"`), `MAX_PLAN_STEPS` (`20`), unique step/execution IDs, topological dependency sorting (rejecting cycles and self-dependencies), and pre-execution `SecurityEngine` dry-runs.
- **Execution & Rollback ([executor.py](src/planner/executor.py)):** Checks `plan_hash` against the persisted DB hash before running, executes steps in dependency order, marks downstream steps `SKIPPED` on failure, and invokes `WindowsActionExecutor.rollback_step()` in reverse order for executed mutating steps.

---

## Security Features

1. **Zero Unrestricted Shell Execution:** No shell, CMD, or PowerShell execution tool exists in `ToolRegistry`; `subprocess` is confined to [application.py](src/tools/application.py) using verified absolute paths from an explicit allowlist (`notepad`, `calculator`, `explorer`).
2. **Hardened Workspace Path Jailing ([engine.py](src/security/engine.py), [ADR 0019](docs/decisions/0019-filesystem-containment-hardening.md)):**
   - Rejects null bytes, UNC/SMB share paths (`\\server\share`, `//server/share`), Windows NT device namespaces (`\\.\`, `\\?\`, `\??\`), environment variable expansion characters (`%`, `$`), NTFS Alternate Data Streams (`:`), drive-relative paths (`C:file.txt`), and Windows reserved DOS device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, `CONIN$`, `CONOUT$`).
   - Resolves symlinks and directory junctions via `Path.resolve()` and validates canonical containment inside `APPROVED_WORKSPACE_DIR` with `os.path.normcase`.
   - `ToolRegistry` enforces explicit `path_parameters` metadata declarations on every tool ([registry.py](src/tools/registry.py)).
3. **Storage & File Quotas:** Enforces `MAX_FILE_SIZE_BYTES` (5 MB default) and `MAX_WORKSPACE_BYTES` (100 MB default).
4. **Controlled Windows Mutations ([src/windows_actions/](src/windows_actions/)):**
   - `filesystem.delete_file` moves files into `workspace/.quarantine/` instead of permanent deletion; verification and rollback enforce strict containment inside `.quarantine/`.
   - `process.terminate` blocks `pid <= 4` and critical OS processes (`system`, `registry`, `smss.exe`, `csrss.exe`, `wininit.exe`, `services.exe`, `lsass.exe`, `winlogon.exe`, `explorer.exe`, `spoolsv.exe`).
   - `service.restart` restricts restarts to an explicit allowlist (`wuauserv`, `spooler`, `wsearch`).
5. **Telemetry Sanitization & Optional API Guard:**
   - Windows intelligence outputs omit MAC addresses and Wi-Fi/license credentials and defang prompt-injection strings via [sanitization.py](src/windows_intelligence/sanitization.py).
   - Optional `AIOS_API_TOKEN` enforces constant-time `hmac.compare_digest` bearer/header authentication on mutating and approval endpoints ([auth.py](src/api/auth.py)).
   - Global `plans_lock` (`threading.Lock()`) serializes plan/task state transitions against TOCTOU races.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Language** | Python 3.10+ (verified on Python 3.14.0) |
| **Web API & Server** | FastAPI, Uvicorn |
| **Validation & Config** | Pydantic v2, `pydantic-settings` |
| **Persistence** | SQLite (WAL mode, `PRAGMA foreign_keys=ON`) |
| **Host Telemetry & OS Actions** | `psutil`, Windows Registry (`winreg` allowlisted read-only keys) |
| **LLM Clients** | `google-genai`, `openai`, `anthropic`, `httpx` (plus built-in `mock` client) |
| **Frontend UI** | Vanilla HTML5, CSS3, ES6 JavaScript (no frontend build step required) |
| **Testing** | `pytest` (unit, integration, security, and end-to-end suites) |

---

## Project Architecture

```mermaid
flowchart TD
    User["User / Web UI / REST API / CLI"] --> Router["UnifiedIntentRouter & IntentEngine"]
    Router -->|INSTANT_QUERY| Registry["ToolRegistry (Typed Read-Only Tools)"]
    Router -->|SINGLE_AGENT_TASK / MULTI_AGENT_WORKFLOW| Sup["AIOSSupervisor & ProposalMerger"]
    Sup --> Agents["CodingAgent / SystemAgent / ResearchAgent (Untrusted Proposals)"]
    Agents --> Sup
    Sup --> Planner["TaskPlanner & PlanValidator"]
    Planner <--> Sec["SecurityEngine (Path Jail, Risk Tiers, Quotas)"]
    Planner -->|Mutating or Elevated Risk| Gate["AWAITING_APPROVAL Gate"]
    Gate -->|User Approves| Exec["PlanExecutor (Plan Hash & Idempotency)"]
    Planner -->|LOW Risk & Read-Only| Exec
    Exec --> Registry
    Registry --> WinInt["Windows Intelligence (Read-Only + Sanitized)"]
    Registry --> WinAct["Windows Actions (Quarantine, Allowlisted Control)"]
    WinAct --> Verifier["ActionVerifier (Postcondition Checks & Rollback)"]
    Exec --> DB["SQLite WAL (tasks, plans, steps, executions, events, memory_items)"]
```

---

## Project Folder Structure

```text
AI Powered OS/
├── .env.example                 # Environment variable template
├── .gitignore                   # Excludes .env, .venv, __pycache__, .aios_data/, *.db
├── ANTIGRAVITY.md               # Antigravity workspace setup and starter prompt
├── GEMINI.md                    # Persistent project and security rules
├── README.md                    # Project documentation
├── requirements.txt             # Python dependencies
├── docs/
│   ├── SUMMARY.md               # System overview and architecture index
│   ├── architecture/            # Component design docs (agents, planner, tool layer, state)
│   ├── audits/                  # Security audits and threat models
│   └── decisions/               # ADRs 0001–0019
├── src/
│   ├── agents/                  # CodingAgent, SystemAgent, ResearchAgent, Supervisor, Merger, WorkflowEngine
│   ├── ai/
│   │   ├── llm/                 # Mock, Gemini, OpenAI, Anthropic, and local LLM clients
│   │   └── prompts/             # Base system prompt
│   ├── api/
│   │   ├── auth.py              # Optional AIOS_API_TOKEN bearer/header guard
│   │   ├── cli.py               # Interactive developer CLI
│   │   ├── runtime.py           # Singleton runtime initialization and tool registration
│   │   ├── server.py            # FastAPI app entrypoint and router mounting
│   │   ├── routers/             # Modular routers: dashboard, tasks, plans, agents, system
│   │   └── templates/           # Multi-page developer web UI (index.html)
│   ├── core/
│   │   ├── config/              # Settings (pydantic-settings, repo-root relative defaults)
│   │   ├── database/            # SQLite WAL DatabaseManager & CrashRecoveryManager
│   │   ├── exceptions/          # Custom security and execution exceptions
│   │   ├── logging/             # Structured JSON logger
│   │   ├── task/                # Unified TaskService and task state models
│   │   └── types/               # Shared core types
│   ├── intent/                  # IntentEngine and UnifiedIntentRouter
│   ├── memory/                  # MemoryService and ContextService
│   ├── planner/                 # PlanValidator, PlanExecutor, and TaskPlan models
│   ├── security/                # SecurityEngine, AuditLogEntry, PermissionPolicy
│   ├── tools/                   # ToolRegistry, BaseTool, filesystem, basic system, application tools
│   ├── windows_actions/         # DeleteFileTool, TerminateProcessTool, RestartServiceTool, ActionVerifier
│   └── windows_intelligence/    # Read-only health, CPU, RAM, disk, GPU, network, process, service, app tools
├── tests/
│   ├── e2e/                     # End-to-end reference scenario tests
│   ├── integration/             # CLI, TaskService, REST API, and real-world validation tests
│   ├── security/                # Adversarial intent/plan, containment, injection, and tool bound tests
│   └── unit/                    # Unit tests for agents, planner, router, server, dashboard, recovery
└── workspace/                   # Approved sandbox workspace (contains CalculatorDemo and RealWorldDemo)
```

---

## Installation (Windows)

Run the following steps in **PowerShell** from a local clone of the repository:

```powershell
git clone https://github.com/ayushtaware2008-cloud/Ai-Powered-OS.git
cd Ai-Powered-OS

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
Copy-Item .env.example .env
```

---

## Environment Configuration

Settings are managed via [src/core/config/config.py](src/core/config/config.py) using `pydantic-settings` and optional `.env` overrides (see [.env.example](.env.example)):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `mock` | LLM backend (`mock`, `gemini`, `openai`, `anthropic`, `local`) |
| `LLM_API_KEY` | `None` | Fallback API key (or use `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) |
| `LLM_MODEL` | `gemini-1.5-flash` | Model name for general/Gemini provider |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | Endpoint for OpenAI-compatible local providers |
| `APPROVED_WORKSPACE_DIR` | `<repo-root>/workspace` | Root directory containing all filesystem tool access |
| `AIOS_DB_PATH` | `<repo-root>/workspace/.aios_data/aios.db` | SQLite WAL persistence path |
| `MAX_PLAN_STEPS` | `20` | Maximum steps permitted per `TaskPlan` |
| `PLAN_AUTO_EXECUTE_LOW_RISK` | `True` | Auto-approve `LOW`-risk, strictly read-only plans |
| `MAX_RISK_LEVEL` | `MEDIUM` | Configured default risk threshold setting |
| `MAX_FILE_SIZE_BYTES` | `5242880` | Max single file read/write size (5 MB) |
| `MAX_WORKSPACE_BYTES` | `104857600` | Max total workspace storage quota (100 MB) |
| `AIOS_API_TOKEN` | `None` | Optional bearer/`X-AIOS-Token` guard for mutating and approval API routes |
| `LOG_LEVEL` | `INFO` | Application log verbosity |

> **Security Note:** Never commit `.env` or API tokens. Leave `LLM_PROVIDER=mock` for offline development and automated tests.

---

## Running the Application

### 1. Start the FastAPI Server & Web Dashboard

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/** in a desktop or mobile browser.

### 2. Start the Developer CLI

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\python -m src.api.cli
```

---

## API Overview

All routes below are implemented across [src/api/routers/](src/api/routers/). Mutating and approval routes enforce `require_api_token` when `AIOS_API_TOKEN` is configured.

### Unified Tasks & Intent Routing ([tasks.py](src/api/routers/tasks.py))

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/tasks` (`/api/tasks`) | Create a task from natural language and run planning/routing |
| `GET` | `/tasks` (`/api/tasks`) | List recent tasks with optional `limit` and `status` filter |
| `GET` | `/tasks/{task_id}` (`/api/tasks/{task_id}`) | Retrieve full task details |
| `GET` | `/tasks/{task_id}/plan` | Retrieve the generated `TaskPlan` for a task |
| `GET` | `/tasks/{task_id}/status` | Retrieve execution progress and step statuses |
| `POST` | `/tasks/{task_id}/approve` | Approve an awaiting task and execute it |
| `POST` | `/tasks/{task_id}/reject` | Reject and cancel an awaiting task |
| `GET` | `/tasks/{task_id}/audit` | Inspect audit events for a task |
| `POST` | `/api/chat` | Unified natural-language router entrypoint |
| `POST` | `/api/route` | Classify user intent without executing actions |

### Plans, Security & Audit ([plans.py](src/api/routers/plans.py))

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/plans` | List persisted plans with optional `status` filter |
| `POST` | `/api/plan` | Generate, validate, and persist a `TaskPlan` |
| `GET` | `/api/plan/{plan_id}` | Retrieve a plan by ID |
| `POST` | `/api/plan/{plan_id}/approve` | Approve a plan in `AWAITING_APPROVAL` |
| `POST` | `/api/plan/{plan_id}/reject` | Reject a plan |
| `POST` | `/api/plan/{plan_id}/execute` | Execute an approved plan sequentially |
| `GET` | `/api/plan/{plan_id}/status` | Poll step and plan execution statuses |
| `GET` | `/api/plan/{plan_id}/agent` | Retrieve agent selection metadata for a plan |
| `POST` | `/api/action/plan` | Generate an action plan (`TaskPlan`) |
| `GET` | `/api/action/plan/{plan_id}` | Retrieve an action plan by ID |
| `POST` | `/api/action/plan/{plan_id}/approve` | Approve an action plan |
| `POST` | `/api/action/plan/{plan_id}/reject` | Reject an action plan |
| `POST` | `/api/action/plan/{plan_id}/execute` | Execute an action plan |
| `GET` / `POST` | `/api/action/plan/{plan_id}/rollback` | Trigger rollback on completed steps in reverse order |
| `GET` | `/api/security/status` | Retrieve policy posture, tool risk metadata, and recent security events |
| `GET` | `/api/events` | Query append-only audit log events |

### Agents, Workflows & Memory ([agents.py](src/api/routers/agents.py))

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/agents` | List registered agents and capabilities |
| `GET` | `/api/agent/{agent_id}` | Get details for a specific agent |
| `POST` | `/api/agent/plan` | Generate a single-agent supervised plan |
| `POST` | `/api/multi-agent/plan` | Coordinate multiple agents and merge proposals |
| `POST` | `/api/workflow` | Create and prepare a tracked multi-agent workflow |
| `GET` | `/api/workflow/{workflow_id}` | Retrieve workflow and associated plan state |
| `POST` | `/api/workflow/{workflow_id}/approve` | Approve workflow execution |
| `POST` | `/api/workflow/{workflow_id}/reject` | Reject a workflow |
| `POST` | `/api/workflow/{workflow_id}/execute` | Execute an approved workflow |
| `POST` | `/api/workflow/{workflow_id}/cancel` | Cancel an active workflow |
| `GET` | `/api/workflow/{workflow_id}/events` | Retrieve workflow audit events |
| `POST` | `/api/memory` | Persist a memory item (rejects sensitive secrets) |
| `GET` | `/api/memory` | List recent memory items |
| `GET` | `/api/memory/search` | Search persisted memories by query, type, or source |
| `DELETE` | `/api/memory/{memory_id}` | Delete a memory item |
| `GET` | `/api/context` | Preview assembled bounded LLM context for a query |

### Windows Intelligence & Dashboard Preferences ([system.py](src/api/routers/system.py), [dashboard.py](src/api/routers/dashboard.py))

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/system/metrics` | Host CPU/RAM/disk summary and workflow aggregate stats |
| `GET` | `/api/system/health` | Full `system.get_health` telemetry payload |
| `GET` | `/api/system/processes`, `/api/system/process/{pid}` | List running processes or inspect a specific PID |
| `GET` | `/api/system/services`, `/api/system/service/{name}` | List Windows services or inspect a specific service (`403` if SCM access denied) |
| `GET` | `/api/system/applications`, `/api/system/application/{name}` | Query allowlisted installed applications from Windows Registry |
| `GET` | `/api/system/hardware`, `/cpu`, `/memory`, `/disks`, `/gpu` | Read-only hardware telemetry endpoints |
| `GET` | `/api/system/network/interfaces`, `/api/system/network/stats` | Read-only network adapters (MACs omitted) and aggregate I/O counters |
| `GET` / `POST` | `/api/preferences` | Read or persist dashboard theme preference |

---

## Testing

Run the full automated test suite from the repository root in PowerShell:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest -q
```

Run a focused test file or directory:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest tests/security/ -q
.\.venv\Scripts\pytest tests/unit/test_multipage_dashboard.py -q
```

> **Note on Host Privileges:** Live Windows Service Control Manager (`psutil.win_service_*`) and `%TEMP%` directory junction (`_winapi.CreateJunction`) tests require standard Windows host permissions; in restricted sandboxes, live SCM/junction checks skip automatically while deterministic mocked unit/security tests still run.

---

## Screenshots

No screenshot image files are currently stored in this repository. Once captured from **http://127.0.0.1:8000/**, add them under a `docs/screenshots/` directory and link them here:

| View | Planned Path | Description |
| :--- | :--- | :--- |
| Overview Dashboard | `docs/screenshots/overview.png` | Natural language task planner, recent plans, and live telemetry |
| Plan Inspector | `docs/screenshots/plan-inspector.png` | Approval controls, live execution progress, and verified output proof |
| Security Posture | `docs/screenshots/security.png` | Policy boundaries, 25 monitored tools, and audit trail |
| Appearance Themes | `docs/screenshots/appearance.png` | 5-theme gallery and live preview banner |

---

## Current Limitations

- **Windows-Targeted Host Layer:** Service, registry, junction containment, and application intelligence rely on Windows 11 APIs (`winreg`, `psutil.win_service_*`, `_winapi`); restricted process tokens return `403 SERVICE_ACCESS_DENIED` on SCM queries.
- **Mock LLM Default:** Out of the box, `LLM_PROVIDER` defaults to `mock` (deterministic demo/test responses); real natural-language synthesis requires configuring a provider API key or local OpenAI-compatible server in `.env`.
- **Single-User Local Auth Model:** `AIOS_API_TOKEN` defaults to `None` for local single-user operation, and the static web dashboard (`index.html`) does not yet prompt for a bearer token when `AIOS_API_TOKEN` is enabled.
- **Tightly Scoped OS Mutations:** `LaunchApplicationTool` only permits `notepad`, `calculator`, and `explorer`, and `RestartServiceTool` only permits `wuauserv`, `spooler`, and `wsearch`.
- **Shared Default Test Database:** Several integration/API tests execute against the configured `AIOS_DB_PATH` (`workspace/.aios_data/aios.db`) rather than isolated temporary SQLite databases.
- **Minor UI Asset Gap:** No `/favicon.ico` asset or route is configured, so browsers log a benign `404` for `/favicon.ico`.

---

## Future Roadmap

Planned enhancements not yet implemented:

- Interactive token prompt / session header support in the web UI when `AIOS_API_TOKEN` is enabled.
- Per-test isolated temporary SQLite database fixtures across all integration and unit API suites.
- Thread-level timeout wrappers for large Windows Registry application sweeps (noted in [aios_v0.8.3_full_security_audit.md](docs/audits/aios_v0.8.3_full_security_audit.md)).
- Additional controlled, allowlisted Windows system-configuration tools gated by user approval and `ActionVerifier`.
- `/favicon.ico` static asset for the web dashboard.

---

## Contributing

Contributions should preserve AIOS's core architectural invariants:

1. **Maintain the security boundary:** Never bypass `ToolRegistry` or `SecurityEngine`, and never introduce raw shell/CMD/PowerShell tools.
2. **Keep mutations verifiable:** Gate mutating tools behind approval and `ActionVerifier` postcondition checks.
3. **Test thoroughly:** Add focused unit/security tests under `tests/` and verify `.\.venv\Scripts\pytest -q` passes before opening a pull request.

See [GEMINI.md](GEMINI.md) and [docs/SUMMARY.md](docs/SUMMARY.md) for detailed architectural rules and design records.

---

## License

No `LICENSE` file is currently included in this repository. All rights are reserved by the repository author until an open-source license is explicitly added.
