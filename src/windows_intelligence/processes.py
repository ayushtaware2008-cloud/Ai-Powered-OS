import psutil
from typing import List
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.models import ProcessInfo
from src.windows_intelligence.sanitization import sanitize_string

# --- Config ---
MAX_PROCESSES_RETURNED = 100

# --- Schemas ---

class ListProcessesInput(BaseModel):
    limit: int = Field(default=MAX_PROCESSES_RETURNED, ge=1, le=100, description="Max number of processes to return")

class ListProcessesOutput(BaseModel):
    success: bool
    processes: List[ProcessInfo]

class GetProcessInput(BaseModel):
    pid: int = Field(..., ge=1, description="Positive integer process ID")

class GetProcessOutput(BaseModel):
    success: bool
    process: ProcessInfo

# --- Tools ---

class ListProcessesTool(BaseTool):
    name = "system.list_processes"
    description = "Retrieve the list of running processes on the system sorted by CPU descending."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = ListProcessesInput
    output_schema = ListProcessesOutput

    def execute(self, arguments: ListProcessesInput) -> ListProcessesOutput:
        limit = arguments.limit
        processes_list = []
        
        # Iterate over all running processes
        for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'memory_info', 'status', 'create_time']):
            try:
                # Use default fallback values for any failed fields
                info = proc.info
                mem_bytes = info['memory_info'].rss if info.get('memory_info') else 0
                cpu = info.get('cpu_percent') or 0.0
                mem_pct = info.get('memory_percent') or 0.0
                
                # Sanitize the process name
                name_sanitized = sanitize_string(info.get('name') or "unknown")
                status_sanitized = sanitize_string(info.get('status') or "unknown")
                
                processes_list.append(ProcessInfo(
                    pid=info['pid'],
                    name=name_sanitized,
                    cpu_percent=float(cpu),
                    memory_percent=float(mem_pct),
                    memory_bytes=mem_bytes,
                    status=status_sanitized,
                    create_time=float(info['create_time'] or 0.0)
                ))
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
            except Exception:
                continue

        # Sort by CPU usage descending
        processes_list.sort(key=lambda p: p.cpu_percent, reverse=True)
        return ListProcessesOutput(success=True, processes=processes_list[:limit])

class GetProcessTool(BaseTool):
    name = "system.get_process"
    description = "Retrieve safe metadata details for a specific running process by PID."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetProcessInput
    output_schema = GetProcessOutput

    def execute(self, arguments: GetProcessInput) -> GetProcessOutput:
        pid = arguments.pid
        try:
            proc = psutil.Process(pid)
            # Fetch fields
            with proc.oneshot():
                name_sanitized = sanitize_string(proc.name())
                status_sanitized = sanitize_string(proc.status())
                mem_info = proc.memory_info()
                cpu = proc.cpu_percent()
                mem_pct = proc.memory_percent()
                create_time = proc.create_time()

            info = ProcessInfo(
                pid=pid,
                name=name_sanitized,
                cpu_percent=float(cpu),
                memory_percent=float(mem_pct),
                memory_bytes=mem_info.rss,
                status=status_sanitized,
                create_time=float(create_time)
            )
            return GetProcessOutput(success=True, process=info)
        except psutil.NoSuchProcess:
            raise FileNotFoundError("PROCESS_NOT_FOUND")
        except psutil.AccessDenied:
            from src.core.exceptions.base import PermissionDeniedException
            raise PermissionDeniedException("PROCESS_ACCESS_DENIED")
        except Exception:
            raise RuntimeError("PROCESS_QUERY_FAILED")
