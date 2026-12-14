<div align="center">

# AI Powered OS (AIOS)

**A security-first, AI-native Windows operating layer where LLMs propose structured plans and deterministic Python security decides.**

[![Python](https://img.shields.io/badge/Python-3.10%2B%20(3.14%20verified)-3776AB?logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)](src/api/server.py)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?logo=windows&logoColor=white)](docs/SUMMARY.md)
[![Pytest](https://img.shields.io/badge/Tests-227%20passed%20(3%20sandbox--skipped)-22C55E?logo=pytest&logoColor=white)](tests)
[![Security](https://img.shields.io/badge/Security-Zero%20Raw%20Shell%20%E2%80%A2%20Audited%20Rollback-10B981)](docs/decisions/0005-llm-proposes-security-decides.md)

[Why AIOS?](#why-aios) • [Architecture](#architecture) • [Security Matrix](#security-matrix) • [Web Dashboard](#web-dashboard--accessibility) • [Quick Start](#quick-start-windows) • [REST API](#rest-api-reference) • [Testing](#verification--testing) • [Roadmap](#roadmap)

</div>

---

## Why AIOS?

Conventional AI agent frameworks frequently hand language models unrestricted shell, CMD, or PowerShell execution, exposing the host OS to prompt injection, path escapes, and irreversible side effects. **AIOS (v0.9.0)** enforces the invariant:

> **LLM proposes; deterministic security decides.**

- **Zero-Trust Execution & Approval Gates:** Agents and LLMs produce untrusted JSON proposals only. `PlanValidator` and `SecurityEngine` verify schemas, DAG dependencies, risk tiers, and `read_only` vs. `mutating` flags—automatically pausing mutating or elevated-risk plans at `AWAITING_APPROVAL` before execution.
- **`.quarantine/` Atomic Rollbacks:** File deletions move targets into `workspace/.quarantine/` rather than destroying data. On step execution or `ActionVerifier` postcondition failure, `PlanExecutor._rollback_executed_steps` invokes `WindowsActionExecutor.rollback_step` in reverse order and logs `STEP_ROLLED_BACK` / `STEP_ROLLBACK_FAILED` events.
- **Instant Read-Only Query Routing:** Read-only system queries (health, CPU, memory, disk, processes, services, hardware, network) route via `UnifiedIntentRouter` (`INSTANT_QUERY`) directly through `ToolRegistry` without spinning up multi-step mutating plans.
- **WCAG-Accessible Live Telemetry Dashboard:** A zero-build HTML5/CSS3/ES6 multi-page console featuring 3-second telemetry polling, live Plan Inspector progress/artifact proof, 5 persistent themes, XSS-safe `textContent` rendering, modal focus trapping, and responsive layouts verified across desktop, tablet, and mobile viewports.

---

## Architecture

```mermaid
flowchart TB
    subgraph Client["Client Layer"]
        UI["Web Dashboard<br/>src/api/templates/index.html"]
        CLI["Developer CLI & REST Clients<br/>src/api/cli.py"]
    end

    subgraph Gateway["API & Security Gateway"]
        Auth["Optional Token Guard<br/>src/api/auth.py (AIOS_API_TOKEN)"]
        Routers["Modular FastAPI Routers<br/>src/api/routers/{dashboard,tasks,plans,agents,system}.py"]
        Server["FastAPI Entrypoint & Runtime<br/>src/api/server.py • src/api/runtime.py"]
    end

    subgraph Planning["Intent & Planning Engine"]
        Router["UnifiedIntentRouter & IntentEngine<br/>src/intent/router.py • src/intent/engine.py"]
        Agents["AIOSSupervisor • ProposalMerger<br/>Coding / System / Research Agents"]
        Planner["PlanValidator & PlanExecutor<br/>src/planner/validator.py • src/planner/executor.py"]
        Sec["SecurityEngine (Path Jail, Quotas, Policy)<br/>src/security/engine.py"]
    end

    subgraph Execution["Windows Execution & Intelligence"]
        Registry["ToolRegistry (25 Typed Tools)<br/>src/tools/registry.py"]
        WinAct["WindowsActionExecutor & ActionVerifier<br/>src/windows_actions/executor.py"]
        WinInt["Windows Intelligence (Read-Only + Sanitized)<br/>src/windows_intelligence/services.py"]
    end

    subgraph Storage["Persistent SQLite WAL Store"]
        DB["workspace/.aios_data/aios.db<br/>tasks • plans • plan_steps • executions • events • memory_items • user_preferences"]
    end

    UI --> Server
    CLI --> Router
    Server --> Auth --> Routers
    Routers --> Router
    Router -->|INSTANT_QUERY| Registry
    Router -->|SINGLE_AGENT_TASK / MULTI_AGENT_WORKFLOW| Agents --> Planner
    Planner <--> Sec
    Planner -->|Approved Plan + SHA-256 plan_hash| Registry
    Registry --> WinInt
    Registry --> WinAct
    WinAct -->|Postcondition Failure| Planner
    Routers --> DB
    Planner --> DB
    Registry --> DB
```

---

## Security Matrix

All security checks execute deterministically in Python outside LLM control:

| Control | Mechanism | Implementation |
| :--- | :--- | :--- |
| **Path Containment** | Canonical `Path.resolve()` + `os.path.normcase` containment inside `APPROVED_WORKSPACE_DIR`; blocks `..`, UNC/SMB shares (`\\`, `//`), NT device namespaces (`\\.\`, `\\?\`, `\??\`), null bytes, `%`/`$` env expansion, NTFS ADS (`:`), drive-relative paths (`C:file.txt`), Windows DOS device names (`CON`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`), and broken junction/symlink escapes. | [engine.py](src/security/engine.py), [executor.py](src/windows_actions/executor.py), [ADR 0019](docs/decisions/0019-filesystem-containment-hardening.md) |
| **Quarantine Isolation** | `filesystem.delete_file` moves files to `workspace/.quarantine/<hash>_<ts>_<name>`; `_resolve_safe_quarantine_path` verifies `quarantine_path` resolves strictly inside `.quarantine/` during both postcondition verification and rollback. | [filesystem_actions.py](src/windows_actions/filesystem_actions.py), [executor.py](src/windows_actions/executor.py) |
| **Reversible Mutations** | `PlanExecutor._fail_plan_at_step` invokes `_rollback_executed_steps` in reverse order (`UNLINK_FILE`, `DELETE_DIR`, `RESTORE_QUARANTINE`) when a step or `ActionVerifier` check fails, recording `STEP_ROLLED_BACK` / `STEP_ROLLBACK_FAILED`. | [executor.py](src/planner/executor.py), [executor.py](src/windows_actions/executor.py) |
| **Safe Directory Cleanup** | `allow_root=False` forbids destructive operations on `APPROVED_WORKSPACE_DIR` itself; `filesystem.create_directory` rollback uses empty-directory-only `path.rmdir()` instead of recursive `rmtree` so pre-existing files cannot be wiped. | [executor.py](src/windows_actions/executor.py) |
| **SCM `403` Error Mapping** | `ListServicesTool` and `GetServiceTool` catch `(PermissionError, psutil.AccessDenied)` from Windows Service Control Manager and raise `PermissionDeniedException("SERVICE_ACCESS_DENIED")`, mapped to HTTP `403` (instead of `500`). | [services.py](src/windows_intelligence/services.py), [system.py](src/api/routers/system.py) |
| **Constant-Time API Auth** | When `AIOS_API_TOKEN` is set, mutating, approval, rollback, and memory-write routes enforce `hmac.compare_digest` checks on `Authorization: Bearer <token>` or `X-AIOS-Token` (`401 UNAUTHORIZED`). | [auth.py](src/api/auth.py) |
| **Zero Raw Shell & Allowlists** | No shell/CMD/PowerShell tool exists; `LaunchApplicationTool` restricts binaries to `notepad`, `calculator`, `explorer`; `TerminateProcessTool` protects `pid <= 4` and critical OS processes; `RestartServiceTool` allows only `wuauserv`, `spooler`, `wsearch`. | [application.py](src/tools/application.py), [process_actions.py](src/windows_actions/process_actions.py), [service_actions.py](src/windows_actions/service_actions.py) |
| **Memory & Telemetry Hygiene** | `MemoryService.has_sensitive_data()` rejects API keys, passwords, bearer strings, and high-entropy 32+ char tokens; Windows intelligence omits MAC addresses/credentials and defangs prompt injections (`sanitize_string`). | [service.py](src/memory/service.py), [sanitization.py](src/windows_intelligence/sanitization.py) |

---

## AI Agents & Memory Management

- **Specialized Proposal Agents ([src/agents/](src/agents/)):**
  - `CodingAgent` (`coding_agent`): workspace project structure and file proposals (`coding`, `refactoring`, `documentation`).
  - `SystemAgent` (`system_agent`): read-only telemetry diagnostics and allowlisted process/service control proposals (`system`, `diagnostics`, `process_inspection`).
  - `ResearchAgent` (`research_agent`): requirements, context, and documentation analysis (`research`, `analysis`, `documentation`).
- **Supervision & Conflict Merging:** `AIOSSupervisor` ([supervisor.py](src/agents/supervisor.py)) dispatches eligible agents and `ProposalMerger` ([merger.py](src/agents/merger.py)) deduplicates proposals, validates agent IDs (`UNKNOWN_AGENT`), and rejects create/delete target conflicts (`PROPOSAL_CONFLICT`). `WorkflowEngine` ([workflow.py](src/agents/workflow.py)) enforces multi-agent budgets (`max_agents`, `max_proposals`, `max_proposal_size`, `max_context_items`).
- **Bounded Context Memory:** `ContextService` ([context.py](src/memory/context.py)) ranks SQLite `memory_items` by importance and recency within `CONTEXT_BUDGET_ITEMS` (`10`) and `CONTEXT_BUDGET_CHARS` (`4000`), wraps entries in untrusted `CONTEXT DATA BLOCK` delimiters, and strips sensitive strings.

---

## Web Dashboard & Accessibility

Served from [src/api/templates/index.html](src/api/templates/index.html) across 7 routes (`/`, `/agents`, `/memory`, `/plans`, `/activity`, `/security`, `/settings/appearance`) with 5 SQLite-persisted themes (`classic`, `futuristic`, `minimal`, `command-center`, `workspace`):

- **3-Second Live Telemetry & Connectivity Status:** `startTelemetryAutoRefresh()` polls `/api/system/health` every `3000 ms` (with an overlap guard and `document.hidden` pause), updating Overview cards, the Command Center HUD, and the `#nav-system-status-pill` (`SYSTEM ONLINE` / `SYSTEM OFFLINE`).
- **Live Plan Inspector Execution Proof:** Clicking **Execute Plan** polls `/api/plan/{plan_id}/status` every `350 ms`, updates step badges in real time (`PENDING` → `RUNNING` → `SUCCESS`), renders a `✅ Verified & Performed` summary in `#drawer-execution-live`, and displays each step's verified disk outcome (`.step-result`: `created_path`, `written_bytes`, `quarantine_path`).
- **Keyboard & WCAG Accessibility:**
  - `.skip-link` jumps straight to `<main id="app-main">`; `:focus-visible` renders high-contrast `2px` outlines; `tabular-nums` prevents horizontal jitter on live numeric metrics; `@media (prefers-reduced-motion: reduce)` suppresses non-essential animations.
  - Shared `openModalDialog` / `closeModalDialog` controller traps `Tab` / `Shift+Tab` inside dialogs, closes on `Escape` or backdrop click, and restores focus to the triggering element.
  - Synchronizes `aria-current="page"` on active navigation links, `aria-pressed` across `/memory`, `/plans`, and `/activity` filter pills, and `role="status"` / `aria-live="polite"` across live status and toast regions.
- **Verified Responsive Breakpoints:** Layout and zero-horizontal-overflow (`scrollWidth <= innerWidth`) verified via headless Chromium CDP across **Desktop (`1280×800`)**, **Tablet (`768×1024`)**, and **Mobile (`375×812`)** on all 7 routes.

---

## Quick Start (Windows)

Run in **PowerShell** from a local clone of the repository (verified on Python `3.14.0`):

```powershell
git clone https://github.com/ayushtaware2008-cloud/Ai-Powered-OS.git
cd Ai-Powered-OS

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
Copy-Item .env.example .env
```

### Start the Web Server & Dashboard

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/** in your browser.

### Start the Developer CLI

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\python -m src.api.cli
```

### Environment Configuration

Configured in [src/core/config/config.py](src/core/config/config.py) via `pydantic-settings` and optional `.env` overrides ([.env.example](.env.example)):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `mock` | LLM backend (`mock`, `gemini`, `openai`, `anthropic`, `local`) |
| `LLM_API_KEY` | `None` | Fallback API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` also supported) |
| `LLM_MODEL` | `gemini-1.5-flash` | Model identifier (`OPENAI_MODEL`, `ANTHROPIC_MODEL`, `LOCAL_MODEL` per provider) |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | Base URL for local OpenAI-compatible servers (e.g., Ollama) |
| `APPROVED_WORKSPACE_DIR` | `<repo-root>/workspace` | Sandboxed root directory for all filesystem operations |
| `AIOS_DB_PATH` | `<repo-root>/workspace/.aios_data/aios.db` | SQLite WAL database file path |
| `MAX_PLAN_STEPS` | `20` | Maximum steps permitted in a single `TaskPlan` |
| `PLAN_AUTO_EXECUTE_LOW_RISK` | `True` | Auto-approve `LOW`-risk, strictly read-only plans |
| `MAX_FILE_SIZE_BYTES` / `MAX_WORKSPACE_BYTES` | `5242880` / `104857600` | File read/write cap (`5 MB`) and workspace storage quota (`100 MB`) |
| `AIOS_API_TOKEN` | `None` | Optional bearer/`X-AIOS-Token` guard for mutating and approval endpoints |

---

## REST API Reference

Mutating, approval, rollback, and memory-write routes enforce `Depends(require_api_token)` when `AIOS_API_TOKEN` is configured.

### System Telemetry & Intelligence ([system.py](src/api/routers/system.py))

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/system/metrics` | Host CPU/RAM/disk percentages and workflow aggregate counts |
| `GET` | `/api/system/health` | Full `system.get_health` payload (`cpu_percent`, `memory_percent`, `disk_percent`, uptime) |
| `GET` | `/api/system/processes`, `/api/system/process/{pid}` | List active processes or inspect a positive integer PID (`403`/`404` mapped) |
| `GET` | `/api/system/services`, `/api/system/service/{name}` | List Windows services or inspect by name (`403 SERVICE_ACCESS_DENIED` / `404 SERVICE_NOT_FOUND`) |
| `GET` | `/api/system/applications`, `/api/system/application/{name}` | Query allowlisted installed applications from Windows Registry |
| `GET` | `/api/system/hardware`, `/cpu`, `/memory`, `/disks`, `/gpu` | Read-only hardware topology and usage endpoints |
| `GET` | `/api/system/network/interfaces`, `/api/system/network/stats` | Read-only adapters (MAC addresses omitted) and aggregate I/O stats |

### Unified Tasks & Intent Routing ([tasks.py](src/api/routers/tasks.py))

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/tasks` (`/api/tasks`) | Token | Create task from natural language and route/plan it |
| `GET` | `/tasks` (`/api/tasks`) | — | List recent tasks (`limit`, optional `status`) |
| `GET` | `/tasks/{task_id}` (`/api/tasks/{task_id}`) | — | Retrieve full task details |
| `GET` | `/tasks/{task_id}/plan` (`/api/tasks/{task_id}/plan`) | — | Retrieve associated `TaskPlan` |
| `GET` | `/tasks/{task_id}/status` (`/api/tasks/{task_id}/status`) | — | Retrieve progress ratio and step statuses |
| `POST` | `/tasks/{task_id}/approve` (`/api/tasks/{task_id}/approve`) | Token | Approve and execute an `AWAITING_APPROVAL` task |
| `POST` | `/tasks/{task_id}/reject` (`/api/tasks/{task_id}/reject`) | Token | Reject and cancel a task |
| `GET` | `/tasks/{task_id}/audit` (`/api/tasks/{task_id}/audit`) | — | Retrieve audit events correlated to a task |
| `POST` | `/api/chat` | Token | Execute unified intent router pipeline |
| `POST` | `/api/route` | Token | Classify intent without executing tools |

### Plans, Action Rollback & Security Posture ([plans.py](src/api/routers/plans.py))

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/plans` | — | List saved plans with optional `status` filter |
| `POST` | `/api/plan` | Token | Generate, validate, and persist a `TaskPlan` |
| `GET` | `/api/plan/{plan_id}` | — | Retrieve plan and step details from SQLite |
| `POST` | `/api/plan/{plan_id}/approve` | Token | Approve a plan awaiting approval |
| `POST` | `/api/plan/{plan_id}/reject` | Token | Reject a plan |
| `POST` | `/api/plan/{plan_id}/execute` | Token | Execute an approved plan (checks `plan_hash` & locks via `plans_lock`) |
| `GET` | `/api/plan/{plan_id}/status` | — | Poll plan and step statuses |
| `GET` | `/api/plan/{plan_id}/agent` | — | Retrieve selected agent metadata for a plan |
| `POST` / `GET` | `/api/action/plan`, `/api/action/plan/{plan_id}` | Token / — | Create or fetch an action plan |
| `POST` | `/api/action/plan/{plan_id}/approve`, `/reject`, `/execute` | Token | Approve, reject, or execute an action plan |
| `GET` / `POST` | `/api/action/plan/{plan_id}/rollback` | Token | Roll back completed steps in reverse order |
| `GET` | `/api/security/status` | — | Policy posture, all 25 tool definitions (`read_only`, `requires_approval`), and security events |
| `GET` | `/api/events` | — | Query append-only audit events (`limit`, `event_type`) |

### Agents, Workflows & Memory ([agents.py](src/api/routers/agents.py))

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/agents`, `/api/agent/{agent_id}` | — | List registered agents or inspect agent capabilities |
| `POST` | `/api/agent/plan`, `/api/multi-agent/plan` | Token | Generate single-agent or merged multi-agent plan |
| `POST` | `/api/workflow` | Token | Create and prepare a tracked multi-agent workflow |
| `GET` | `/api/workflow/{workflow_id}`, `.../events` | — | Inspect workflow state, plan, and events |
| `POST` | `/api/workflow/{workflow_id}/approve`, `/reject`, `/execute`, `/cancel` | Token | Control workflow approval and execution lifecycle |
| `POST` | `/api/memory` | Token | Store a typed memory item (blocks sensitive credentials) |
| `GET` | `/api/memory`, `/api/memory/search` | — | List or search memory items |
| `DELETE` | `/api/memory/{memory_id}` | Token | Delete a memory item |
| `GET` | `/api/context` | — | Preview assembled bounded context for a query |

### Dashboard & Theme Preferences ([dashboard.py](src/api/routers/dashboard.py))

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/`, `/agents`, `/memory`, `/plans`, `/activity`, `/security`, `/settings/appearance` | — | Serve the multi-page dashboard UI (`index.html`) |
| `GET` / `POST` | `/api/preferences` | — / Token | Read or persist active dashboard theme (`classic`, `futuristic`, `minimal`, `command-center`, `workspace`) |

---

## Project Structure

```text
AI Powered OS/
├── .env.example                 # Environment variable template
├── .gitignore                   # Ignores .env, .venv/, __pycache__, .aios_data/, *.db
├── ANTIGRAVITY.md               # Antigravity workspace setup and starter prompt
├── GEMINI.md                    # Persistent architectural and security invariants
├── README.md                    # Project documentation
├── requirements.txt             # Python dependencies
├── docs/
│   ├── SUMMARY.md               # System summary and architecture index
│   ├── architecture/            # Component design guides
│   ├── audits/                  # Threat models and security audit reports
│   └── decisions/               # Architectural Decision Records (0001–0019)
├── src/
│   ├── agents/                  # CodingAgent, SystemAgent, ResearchAgent, Supervisor, Merger, WorkflowEngine
│   ├── ai/                      # LLM provider factory (mock, gemini, openai, anthropic, local) & system prompt
│   ├── api/
│   │   ├── auth.py              # Optional AIOS_API_TOKEN guard
│   │   ├── cli.py               # Interactive developer CLI
│   │   ├── runtime.py           # Shared runtime initialization and 25-tool registration
│   │   ├── server.py            # FastAPI entrypoint mounting modular routers
│   │   ├── routers/             # agents.py, dashboard.py, plans.py, system.py, tasks.py
│   │   └── templates/           # index.html (7-page accessible web dashboard)
│   ├── core/                    # config, SQLite WAL db & crash recovery, exceptions, logging, task service
│   ├── intent/                  # IntentEngine & UnifiedIntentRouter
│   ├── memory/                  # MemoryService & ContextService
│   ├── planner/                 # PlanValidator, PlanExecutor, TaskPlan models
│   ├── security/                # SecurityEngine, AuditLogEntry, PermissionPolicy
│   ├── tools/                   # ToolRegistry, BaseTool, filesystem, basic system, application launcher
│   ├── windows_actions/         # DeleteFileTool, TerminateProcessTool, RestartServiceTool, ActionVerifier
│   └── windows_intelligence/    # Read-only health, hardware, network, process, service, app telemetry
├── tests/
│   ├── e2e/                     # End-to-end reference scenarios
│   ├── integration/             # CLI, TaskService, REST API, and real-world validation suites
│   ├── security/                # Containment, adversarial intent/plan, injection, and tool bound tests
│   └── unit/                    # Agents, planner, router, server, dashboard, recovery, LLM providers
└── workspace/                   # Approved sandbox workspace (CalculatorDemo, RealWorldDemo)
```

---

## Verification & Testing

Run the full automated test suite from the repository root in PowerShell:

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest -q
```

Run targeted suites (for example security containment or dashboard routes):

```powershell
$env:PYTHONPATH="."
.\.venv\Scripts\pytest tests/security/ -q
.\.venv\Scripts\pytest tests/unit/test_multipage_dashboard.py -q
```

- **Test Coverage:** Includes unit, integration, adversarial security, and end-to-end tests (`227 passed, 3 skipped` inside restricted sandboxes where Windows SCM and `%TEMP%` `CreateJunction` access are denied; `15 passed, 0 skipped` on those two host-privileged security test files when executed outside the sandbox).
- **Dashboard & Accessibility Verification:** Validated in headless Chromium CDP across `1280×800`, `768×1024`, and `375×812` viewports with `0` horizontal overflow, `0` JavaScript runtime errors, verified `Tab`/`Shift+Tab`/`Enter`/`Escape` focus trapping and restoration, `aria-pressed` / `aria-current` state sync, and `prefers-reduced-motion` support.

---

## Roadmap

- **UI Token Prompt:** Add an interactive API token sign-in modal in [index.html](src/api/templates/index.html) when `AIOS_API_TOKEN` is enabled.
- **Isolated Test Database Fixtures:** Migrate remaining integration/API tests off the default `AIOS_DB_PATH` onto per-test temporary SQLite files.
- **Registry Sweep Timeouts:** Add thread-level timeout wrappers for large Windows Registry application queries (per [aios_v0.8.3_full_security_audit.md](docs/audits/aios_v0.8.3_full_security_audit.md)).
- **Expanded Allowlisted Controls & Static Favicon:** Add approved Windows configuration tools gated by `ActionVerifier` and serve a `/favicon.ico` asset.

---

## License

No `LICENSE` file is currently included in this repository. All rights are reserved by the repository author until a license is added.
