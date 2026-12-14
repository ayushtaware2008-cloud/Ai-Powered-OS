# AIOS Windows Intelligence Layer Threat Model

## 1. Threat Model & Attack Surface Analysis

| Threat | Attack Surface | Impact | Existing Defense | Required Defense |
|---|---|---|---|---|
| **Prompt Injection via System Data** | Process names, file names, registry keys | LLM hijack / command execution | None | String-literal escaping in ContextService |
| **Information Leakage** | Process list, environment metadata | Leakage of private/user credentials | Workspace boundaries | Redact environment variables, usernames, and active process tokens |
| **Resource Exhaustion** | Disk scan, huge process lists | Denial of Service / thread starvation | Request time-outs | Enforce process bounds (max 200 items), registry cache |
| **Bypass of Executor Gate** | Direct call to intelligence tools | Privilege escalation | PlanValidator layer | Enforce that all intelligence tools map through SecurityEngine |

## 2. LLM Data Boundary
System data (e.g. process names, filenames) are treated as untrusted strings. Context builders must wrap these fields in distinct non-executable tags:
```
<untrusted-system-data>
Process Name: malicious_process_command.exe
</untrusted-system-data>
```
Prompt instructions must strictly warn the LLM against parsing content inside these blocks as commands.
