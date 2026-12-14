# AIOS (AI-Native Windows Operating Environment v0.9.0) — System Summary

## 1. Executive Summary

**AIOS** is a research-grade, AI-native operating layer designed for Windows 11. It bridges natural language user intent and Windows system execution through an authoritative, security-first runtime. 

Unlike conventional AI agent frameworks that give language models unrestricted shell, command prompt, or script execution access, AIOS operates on the fundamental invariant:

> **"LLM Proposes, Security Decides"**

Language models and autonomous agents are treated as **untrusted proposal generators**. All actual planning, validation, path bounding, authorization, tool invocation, postcondition verification, and persistence are enforced deterministically by hard-coded, zero-bypass Python security components.

---

## 2. Core Architectural Pipeline

```
[ User Input / CLI / Web UI / REST API ]
                   │
                   ▼
       [ IntentEngine & Unified Router ]
                   │
                   ▼
          [ Supervisor Agent ]
         ┌─────────┴─────────┐
         ▼                   ▼
  [ Specialized Agents: Coding / System / Research ]
         └─────────┬─────────┘
                   ▼
           [ Proposal Merger ]
                   │
                   ▼
      [ Task Planner & Plan Validator ]
                   │
                   ▼
   [ Security Engine (Path Jailing, ACL, Risk Tiers) ]
                   │
                   ├─── (If Mutating / Elevated Risk) ───► [ AWAITING_APPROVAL Gate ]
                   │                                              │ (Approved by User)
                   ▼                                              ▼
   [ Plan Executor & Hardened Tool Registry ] ◄───────────────────┘
                   │
                   ▼
      [ Windows Intelligence & Windows Actions ]
                   │
                   ▼
         [ ActionVerifier (Postcondition Checks) ]
                   │
                   ▼
  [ SQLite WAL Persistence & Tamper-Evident Event Logging ]
```

---

## 3. System Components & Module Organization

| Subsystem | Primary Location | Core Responsibilities |
| :--- | :--- | :--- |
| **API & Interfaces** | `src/api/` | REST API (`server.py`), Web Dashboard (`templates/index.html`), Developer CLI (`cli.py`). |
| **Task Lifecycle** | `src/core/task/` | Unified `TaskService` handling end-to-end task creation, approval, execution, recovery, and audit logs. |
| **Intent Engine** | `src/intent/` | Natural language classification, parameter parsing, and routing (`engine.py`, `router.py`). |
| **Multi-Agent Layer**| `src/agents/` | `SupervisorAgent`, `CodingAgent`, `SystemAgent`, `ResearchAgent`, and deterministic `ProposalMerger`. |
| **Planning Engine** | `src/planner/` | `TaskPlanner` for structured step synthesis, `PlanValidator` for pre-execution sanity, and `PlanExecutor`. |
| **Security Engine** | `src/security/` | `SecurityEngine` for path jailing (`APPROVED_WORKSPACE_DIR`), Risk Levels (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), and audit trail. |
| **Tool Layer** | `src/tools/` | `ToolRegistry` with strictly typed tools: filesystem, processes, services, application control. Zero raw shell access. |
| **Windows Intelligence** | `src/windows_intelligence/` | Read-only hardware, process, network, service, and system health queries with data redaction. |
| **Windows Actions** | `src/windows_actions/` | Controlled OS mutation handlers and `ActionVerifier` for state postcondition assertion. |
| **Memory & Context** | `src/memory/` | Working memory buffer and long-term SQLite persistent facts store (`context.py`, `service.py`). |
| **AI / LLM Layer** | `src/ai/llm/` | Model providers (`gemini.py`, `openai.py`, `anthropic.py`, `local.py`, `mock.py`) with fallback support. |
| **Storage & Persistence**| `src/core/database/`| SQLite WAL mode database engine (`db.py`) storing tasks, plans, steps, idempotency executions, and events. |

---

## 4. Key Security Invariants & Defenses

1. **Zero Raw Shell Access**: Neither LLMs nor agents can run arbitrary shell, PowerShell, or command-line strings. Every operation is mapped to a strictly typed, schema-validated Python tool function.
2. **Authoritative Path Jailing**: Filesystem access is strictly sandboxed inside `APPROVED_WORKSPACE_DIR`. Path traversal tricks (`../`, absolute paths, junctions, symlinks) are caught and rejected by `SecurityEngine`.
3. **Approval Gating**: Mutating actions and non-`LOW` risk operations transition into `AWAITING_APPROVAL`. Execution pauses until explicitly authorized by the user via CLI prompt or `POST /tasks/{id}/approve`.
4. **Postcondition Verification**: Every mutating operation executed by `WindowsActionExecutor` is checked against real OS and filesystem state by `ActionVerifier`.
5. **TOCTOU & Concurrency Protection**: Execution state transitions use thread-safe locks (`threading.Lock()`), preventing double execution and race conditions.
6. **XSS Hardening**: The Web Dashboard manipulates the DOM exclusively via standard browser `textContent` and node creation; dynamic `innerHTML` insertion is forbidden.
7. **Crash Recovery**: Interrupted tasks or plans left in `RUNNING` status after a process restart are automatically transitioned to `FAILED` with category `PROCESS_INTERRUPTED`. Automated retries of mutating actions are disabled to prevent duplicate side effects.
8. **Sensitive Data Sanitization**: Windows intelligence tools redact sensitive network details (MAC addresses, Wi-Fi credentials, internal network topologies) and API keys.

---

## 5. Verification & Test Suite Status

The codebase is backed by a 207-test automated suite spanning unit, integration, end-to-end, and adversarial security tests:

- **Unit Tests (`tests/unit/`)**: Coverage across all tools, agents, router, memory, security engine, and LLM providers.
- **Integration Tests (`tests/integration/`)**: End-to-end task lifecycle, CLI integration, real-world multi-step scenarios, and REST endpoints.
- **Security Tests (`tests/security/`)**: Adversarial intent injections, path traversal attacks, memory injections, unauthorized agent execution attempts, UNC/junction containment remediation, and workflow bypass attempts.
- **E2E Tests (`tests/e2e/`)**: Full multi-agent scenario validation from raw prompt to verified disk state.

**Test Suite Health**: `207 passed, 0 failed` (100% pass rate).

---

## 6. Documentation Directory Map

### Architecture Guides (`docs/architecture/`)
- `agents.md` — Agent roles, capabilities, and constraints
- `ai-layer.md` — LLM abstractions, prompt construction, and providers
- `aios-v0.8.3-system-map.md` — Execution flows and trust boundary topology
- `developer-web-interface.md` — REST API, localhost security, XSS defenses, and concurrency
- `idempotency-and-identity.md` — Execution tokens and deduplication
- `memory.md` — Short-term context and persistent memory
- `multi-agent-orchestration.md` — Agent collaboration and proposal merging
- `persistent-state.md` — SQLite WAL schema, crash recovery, and state transitions
- `task-planner.md` — Decoupled planning, plan validation, and step execution
- `windows-intelligence-design.md` — Read-only telemetry and OS interrogation
- `windows-tool-layer.md` — Tool schema, risk classification, and registry
- `workflow-engine.md` — Workflow coordination and step execution

### Architectural Decision Records (`docs/decisions/`)
- `0001` — Initial Architecture
- `0002` — Security Engine & Path Jailing
- `0003` — Controlled Tool Layer
- `0004` — Hardened Tool Validation
- `0005` — LLM Proposes, Security Decides
- `0006` — Idempotency & Request IDs
- `0007` — Separate Planning and Execution
- `0008` — Concurrency & XSS Hardening
- `0009` — SQLite & Context Management
- `0010` — Crash Recovery State Transitions
- `0011` — Why Agents Cannot Execute Tools
- `0012` — Controlled Multi-Agent Orchestration
- `0013` — Controlled Workflow Engine
- `0014` — Controlled Windows Intelligence
- `0015` — Read-Only Windows Intelligence Tools
- `0016` — Read-Only Service & Application Intelligence
- `0017` — Read-Only Hardware & Network Intelligence
- `0018` — End-to-End Controlled Execution Workflow (v0.9.0)
- `0019` — Filesystem Containment Hardening (UNC, Junctions, and DOS Device Names)

### Security Audits (`docs/audits/`)
- `aios_v0.8.3_full_security_audit.md`
- `agent_security_architecture_audit.md`
- `multi_agent_security_audit.md`
- `workflow_engine_security_audit.md`
- `windows-intelligence-threat-model.md`
