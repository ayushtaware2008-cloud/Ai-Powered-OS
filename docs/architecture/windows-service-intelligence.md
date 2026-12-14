# Windows Service Intelligence Architecture

## 1. Overview
The Service Intelligence module exposes read-only Windows services telemetry (running state, display name, startup type, description) using `psutil.win_service_iter()` without invoking shell scripts.

## 2. Tools
- `system.list_services`: Lists active services up to `MAX_SERVICES_RETURNED` (default: 100), sorted by display name.
- `system.get_service`: Retrieves metadata for a specific service name.
