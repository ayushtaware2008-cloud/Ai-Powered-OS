# Windows System Health Architecture

## 1. Overview
The System Health module exposes read-only resource telemetry (CPU, Memory, Disk usage, process count, system uptime) using local Python APIs (`psutil`) without shell, cmd, or subprocess execution.

## 2. Tool Interface: `system.get_health`
- **Permissions**: `PermissionType.SYSTEM_INFO`
- **Risk Level**: `RiskLevel.LOW`
- **Output Schema**:
  - `cpu_percent` (0.0 to 100.0)
  - `memory_percent` (0.0 to 100.0)
  - `disk_percent` (0.0 to 100.0)
  - `process_count` (>= 0)
  - `uptime_seconds` (>= 0.0)

## 3. Security & Validation
- Validates all numeric ranges.
- Filters and shields any exception stack traces.
- No direct shell execution is used.
