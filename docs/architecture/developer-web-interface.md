# Developer Web Interface Architecture

This document describes the design, endpoints, boundaries, and security model of the local developer web interface in AIOS.

## Architecture Pipeline

```
     Browser (JavaScript Dashboard)
                  ↓
          FastAPI Backend (127.0.0.1:8000)
                  ↓
      IntentEngine & PlanExecutor
                  ↓
       SecurityEngine & Registry
                  ↓
              Windows Tools
```

## REST API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Serves the static single-page HTML interface |
| `/api/plan` | `POST` | Translates user natural language into `TaskPlan`, dry-runs validation, and caches it |
| `/api/plan/{plan_id}` | `GET` | Retrieves full details of the plan |
| `/api/plan/{plan_id}/approve` | `POST` | Authorizes execution of plans awaiting approval |
| `/api/plan/{plan_id}/reject` | `POST` | Rejects/cancels the plan |
| `/api/plan/{plan_id}/execute` | `POST` | Executes an approved plan sequentially |
| `/api/plan/{plan_id}/status` | `GET` | Returns status tracking arrays |

## Security Boundary & Localhost Restriction

- **Untrusted Frontend**: The browser cannot bypass the `SecurityEngine` or change execution status fields directly. The backend state (`plans_db`) acts as the single source of truth.
- **Localhost Jailing**: The server bindings are locked strictly to `127.0.0.1` and `localhost`.
- **API Secret Sanitization**: Stack traces and raw `.env` or LLM credentials are never exposed via API responses.

## Concurrency & XSS Protections

### 1. XSS Hardening
To prevent DOM XSS injection from untrusted plan parameters, the frontend is forbidden from dynamic `innerHTML` insertions. All step description texts, parameters, and execution results are constructed programmatically using the browser's native DOM API node properties (`textContent`).

### 2. Thread-Safe Concurrency Lock
FastAPI runs standard `def` routes in a thread pool. To prevent double execution of task plans (TOCTOU), the server synchronizes all state transitions (`approve`, `reject`, `execute`) using a global thread-safe `plans_lock` (`threading.Lock()`). Any duplicate execution call blocks until the active execution completes, and is rejected immediately when the lock releases.

### 3. State Machine Transitions
Plans only transition in linear sequences: `DRAFT -> VALIDATED -> APPROVED -> RUNNING -> COMPLETED/FAILED`. Replaying completed or cancelled plans to execution states is strictly blocked.

### 4. Cache Capacity Limits
To avoid memory exhaustion, the server limits memory database cache size to `settings.MAX_ACTIVE_PLANS` (default 50). When the limit is reached, completed or failed plans are evicted oldest-first.

