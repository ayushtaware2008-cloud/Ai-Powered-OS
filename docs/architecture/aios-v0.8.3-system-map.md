# AIOS v0.8.3 System Map

This map outlines the flow of execution and the trust boundaries of the platform.

```
       [ USER / WEB DASHBOARD ] (Untrusted Input)
                  │
                  ▼
       [ API Endpoints / CLI ] (Trusted Router)
                  │
                  ▼
         [ AIOS Supervisor ] (Trusted Orchestrator)
                  │
         ┌────────┴────────┐
         ▼                 ▼
  [ Coding Agent ]  [ System Agent ] (Untrusted Proposals)
         └────────┬────────┘
                  │
                  ▼
          [ Agent Proposals ]
                  │
                  ▼
          [ Proposal Merger ]
                  │
                  ▼
           [ Task Planner ]
                  │
                  ▼
          [ Plan Validator ] <───> [ Security Engine ] (Authoritative Containment)
                  │
                  ▼
          [ Plan Executor ]
                  │
                  ▼
           [ Tool Registry ] (Mandatory Dispatcher)
                  │
                  ▼
       [ Windows Intelligence ] (Read-only System Access)
                  │
                  ▼
        [ Host Windows OS ]
```

## Security Invariants
1. **No direct Windows access**: Agents can only produce JSON proposals.
2. **Authoritative Containment**: `SecurityEngine` validates all plan steps and parameters.
3. **Registry Containment**: Only explicitly allowlisted keys can be queried.
4. **Exclusions**: No port scanning, packet capture, Wi-Fi keys, or MAC addresses are exposed.
