# Windows Process Intelligence Architecture

## 1. Overview
The Process Intelligence module exposes safe tools to list and query running processes on the host machine.

## 2. Tools
- `system.list_processes`: Lists active running processes sorted by CPU descending up to `MAX_PROCESSES_RETURNED` (default: 100).
- `system.get_process`: Inspects a specific process by PID.

## 3. Security Limits
- Exposes no passwords, keys, or process command line arguments.
- Returns only safe metadata (PID, name, memory, CPU percent, status, create time).
- Sanitizes names using `sanitize_string` to defang prompt injection keywords.
