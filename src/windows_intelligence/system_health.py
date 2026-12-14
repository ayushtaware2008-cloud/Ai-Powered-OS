import time
import psutil
from pydantic import BaseModel
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.models import SystemHealth

class GetHealthInput(BaseModel):
    pass

class GetHealthOutput(BaseModel):
    success: bool
    data: SystemHealth

class GetSystemHealthTool(BaseTool):
    name = "system.get_health"
    description = "Retrieve system health metrics including CPU, memory, disk, process count, and uptime."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetHealthInput
    output_schema = GetHealthOutput

    def execute(self, arguments: GetHealthInput) -> GetHealthOutput:
        try:
            cpu_percent = psutil.cpu_percent(interval=0.1)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage('/')
            process_count = len(psutil.pids())
            boot_time = psutil.boot_time()
            uptime_seconds = time.time() - boot_time

            health = SystemHealth(
                timestamp=time.time(),
                cpu_percent=cpu_percent,
                memory_percent=mem.percent,
                memory_used_bytes=mem.used,
                memory_available_bytes=mem.available,
                disk_percent=disk.percent,
                disk_used_bytes=disk.used,
                disk_free_bytes=disk.free,
                process_count=process_count,
                uptime_seconds=uptime_seconds
            )
            return GetHealthOutput(success=True, data=health)
        except Exception as e:
            # Shield internal stack trace, return safe fallback error or generic error structure
            raise RuntimeError("SYSTEM_METRICS_UNAVAILABLE")
