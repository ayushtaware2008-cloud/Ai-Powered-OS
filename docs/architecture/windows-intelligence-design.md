# AIOS Windows Intelligence Layer Design

## 1. Design Overview
The Windows Intelligence Layer provides read-only inspection capabilities to enable agents to query system state (processes, services, hardware, applications, and system health) without administrative privilege escalation.

```
Windows Intelligence (Read-only API wrapper)
        │
        ▼
Read-only Windows Tools
        │
        ▼
ToolRegistry
        │
        ▼
SecurityEngine
```

## 2. Intelligence Specifications
### Process Intelligence
- **Tools**: `process.list_running`, `process.get_resource_usage`, `process.get_metadata`.
- **Exclusion**: No process termination (`kill`) or manipulation APIs.
- **Filtering**: Redact user session tokens, usernames, and arguments containing password patterns.

### Service Intelligence
- **Tools**: `service.list_all`, `service.get_state`, `service.get_metadata`.
- **Exclusion**: No start, stop, pause, deletion, or creation capabilities.

### Application Intelligence
- **Tools**: `application.list_installed`.
- **Data Source**: Read-only registry keys (`HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall` and `HKLM` counterparts).

### Hardware Intelligence
- **Tools**: `hardware.get_specifications`.
- **Data Source**: Safe read-only Win32 API calls for CPU, RAM, disks, network adapters, and GPU.

### Filesystem Intelligence
- **Tools**: `filesystem.get_statistics`.
- **Constraints**: Confined entirely to the user's workspace directory. No external directory traversal.

### Network Intelligence
- **Tools**: `network.get_interfaces`, `network.get_connection_metadata`.
- **Exclusion**: No packet capturing, socket listening, or port scanning.

## 3. System Snapshot & Health Model
```python
class WindowsSystemSnapshot(BaseModel):
    snapshot_id: str
    timestamp: float
    cpu_usage_pct: float
    memory_available_bytes: int
    disk_free_bytes: int
    running_processes: List[Dict[str, Any]]
    active_services: List[Dict[str, Any]]
```
A **Change Detector** computes diffs between `Snapshot A` and `Snapshot B` to detect:
- CPU usage spikes.
- Newly spawned processes.
- Memory consumption increases.

## 4. Performance & Caching
All expensive telemetry collection operations are cached (TTL = 5 seconds) to prevent Denial of Service on system components.
