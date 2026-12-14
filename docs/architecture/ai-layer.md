# AI Layer Architecture

This document describes the design, provider abstraction, prompt management, and injection trust boundaries of the AI Layer in AIOS.

## Execution Workflow

```
   User Natural Language
             ↓
        IntentEngine
             ↓
     [1] Fetch Dynamic Tools List (Registry)
     [2] Render System Prompt (prompts/system_prompt.txt)
     [3] Request structured output from LLM (factory client)
             ↓
        AIOSIntent
             ↓
        ToolRequest (Assigned Request ID)
             ↓
        ToolRegistry (Validates schema, path containment, permissions)
             ↓
         Execution
             ↓
        Audit Log
```

## Security & Injection Trust Boundaries

### 1. Separation of Trusted vs. Untrusted
- **Trusted**: System prompts, schema configurations, allowlisted binaries.
- **Untrusted**: User files, LLM-generated strings, external text.
- User files or registry metrics are treated strictly as data. They cannot alter the execution paths or reload prompts dynamically.

### 2. Request Traceability
Every execution is assigned a unique Request ID (e.g. `REQUEST-123`) that correlates LLM generation, tool validation, security checks, and final execution outcomes in the audit log.

### 3. Fail-Safe Parsing
- If the LLM generates output that violates the `AIOSIntent` schema, parsing fails and execution is terminated.
- If the LLM invents tool names, the registry returns `NOT_FOUND`.
