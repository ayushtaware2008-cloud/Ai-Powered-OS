import psutil
from datetime import datetime, UTC
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool

# --- SCHEMAS ---

class GetCpuInput(BaseModel):
    pass

class GetCpuOutput(BaseModel):
    success: bool
    usage_percent: float
    timestamp: str

class GetMemoryInput(BaseModel):
    pass

class GetMemoryOutput(BaseModel):
    success: bool
    total_bytes: int
    available_bytes: int
    used_bytes: int
    usage_percent: float
    timestamp: str

class GetDiskInput(BaseModel):
    pass

class GetDiskOutput(BaseModel):
    success: bool
    total_bytes: int
    used_bytes: int
    free_bytes: int
    usage_percent: float
    timestamp: str

# --- TOOLS ---

class GetCpuUsageTool(BaseTool):
    name = "system.get_cpu_usage"
    description = "Retrieve the current system-wide CPU usage percentage."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetCpuInput
    output_schema = GetCpuOutput

    def execute(self, arguments: GetCpuInput) -> GetCpuOutput:
        cpu = psutil.cpu_percent(interval=0.1)
        return GetCpuOutput(
            success=True,
            usage_percent=cpu,
            timestamp=datetime.now(UTC).isoformat()
        )

class GetMemoryUsageTool(BaseTool):
    name = "system.get_memory_usage"
    description = "Retrieve detailed RAM usage statistics."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetMemoryInput
    output_schema = GetMemoryOutput

    def execute(self, arguments: GetMemoryInput) -> GetMemoryOutput:
        mem = psutil.virtual_memory()
        return GetMemoryOutput(
            success=True,
            total_bytes=mem.total,
            available_bytes=mem.available,
            used_bytes=mem.used,
            usage_percent=mem.percent,
            timestamp=datetime.now(UTC).isoformat()
        )

class GetDiskUsageTool(BaseTool):
    name = "system.get_disk_usage"
    description = "Retrieve primary partition disk usage statistics."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetDiskInput
    output_schema = GetDiskOutput

    def execute(self, arguments: GetDiskInput) -> GetDiskOutput:
        disk = psutil.disk_usage('/')
        return GetDiskOutput(
            success=True,
            total_bytes=disk.total,
            used_bytes=disk.used,
            free_bytes=disk.free,
            usage_percent=disk.percent,
            timestamp=datetime.now(UTC).isoformat()
        )
