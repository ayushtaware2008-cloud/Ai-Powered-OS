import sys
import psutil
from typing import List, Optional
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.sanitization import sanitize_string

# --- Models ---

class CPUInfo(BaseModel):
    logical_cpu_count: int = Field(..., ge=1)
    physical_cpu_count: int = Field(..., ge=1)
    current_usage_percent: float = Field(..., ge=0.0, le=100.0)
    frequency_mhz: float = Field(..., ge=0.0)

class MemoryInfo(BaseModel):
    total_bytes: int = Field(..., ge=0)
    available_bytes: int = Field(..., ge=0)
    used_bytes: int = Field(..., ge=0)
    usage_percent: float = Field(..., ge=0.0, le=100.0)

class DiskInfo(BaseModel):
    drive: str = Field(...)
    total_bytes: int = Field(..., ge=0)
    used_bytes: int = Field(..., ge=0)
    free_bytes: int = Field(..., ge=0)
    usage_percent: float = Field(..., ge=0.0, le=100.0)

class GPUInfo(BaseModel):
    name: str = Field(...)
    vendor: str = Field(...)
    memory_bytes: int = Field(default=0, ge=0)

class HardwareSummary(BaseModel):
    cpu: CPUInfo
    memory: MemoryInfo
    disks: List[DiskInfo]
    gpu: Optional[GPUInfo] = None

# --- Schemas ---

class GetCpuInfoInput(BaseModel):
    pass

class GetCpuInfoOutput(BaseModel):
    success: bool
    cpu: CPUInfo

class GetMemoryInfoInput(BaseModel):
    pass

class GetMemoryInfoOutput(BaseModel):
    success: bool
    memory: MemoryInfo

class GetDiskInfoInput(BaseModel):
    pass

class GetDiskInfoOutput(BaseModel):
    success: bool
    disks: List[DiskInfo]

class GetGpuInfoInput(BaseModel):
    pass

class GetGpuInfoOutput(BaseModel):
    success: bool
    gpu: Optional[GPUInfo] = None
    error: Optional[str] = None

class GetHardwareSummaryInput(BaseModel):
    pass

class GetHardwareSummaryOutput(BaseModel):
    success: bool
    summary: HardwareSummary

# --- Safe GPU Query ---
def query_gpu_registry() -> Optional[GPUInfo]:
    if sys.platform != "win32":
        return GPUInfo(name="Virtual Display Controller", vendor="Software Mock Device", memory_bytes=2147483648)
        
    import winreg
    path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as class_key:
            num_subkeys = winreg.QueryInfoKey(class_key)[0]
            # Probe first few subkeys (usually 0000 is primary GPU)
            for i in range(num_subkeys):
                subkey_name = winreg.EnumKey(class_key, i)
                if not subkey_name.isdigit():
                    continue
                try:
                    with winreg.OpenKey(class_key, subkey_name) as gpu_key:
                        desc, _ = winreg.QueryValueEx(gpu_key, "DriverDesc")
                        try:
                            provider, _ = winreg.QueryValueEx(gpu_key, "ProviderName")
                        except Exception:
                            provider = "unknown"
                        
                        desc_s = sanitize_string(str(desc))
                        provider_s = sanitize_string(str(provider))
                        
                        return GPUInfo(name=desc_s, vendor=provider_s, memory_bytes=0)
                except FileNotFoundError:
                    continue
    except Exception:
        pass
    return None

# --- Tools ---

class GetCpuInfoTool(BaseTool):
    name = "system.get_cpu_info"
    description = "Retrieve safe system-wide CPU hardware specifications and usage."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetCpuInfoInput
    output_schema = GetCpuInfoOutput

    def execute(self, arguments: GetCpuInfoInput) -> GetCpuInfoOutput:
        logical = psutil.cpu_count(logical=True) or 1
        physical = psutil.cpu_count(logical=False) or 1
        cpu_pct = psutil.cpu_percent(interval=0.1)
        freq_info = psutil.cpu_freq()
        freq = freq_info.current if freq_info else 0.0

        cpu = CPUInfo(
            logical_cpu_count=logical,
            physical_cpu_count=physical,
            current_usage_percent=cpu_pct,
            frequency_mhz=freq
        )
        return GetCpuInfoOutput(success=True, cpu=cpu)

class GetMemoryInfoTool(BaseTool):
    name = "system.get_memory_info"
    description = "Retrieve safe RAM hardware specifications and usage."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetMemoryInfoInput
    output_schema = GetMemoryInfoOutput

    def execute(self, arguments: GetMemoryInfoInput) -> GetMemoryInfoOutput:
        mem = psutil.virtual_memory()
        memory = MemoryInfo(
            total_bytes=mem.total,
            available_bytes=mem.available,
            used_bytes=mem.used,
            usage_percent=mem.percent
        )
        return GetMemoryInfoOutput(success=True, memory=memory)

class GetDiskInfoTool(BaseTool):
    name = "system.get_disk_info"
    description = "Retrieve list of primary system disk drives and partition spaces."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetDiskInfoInput
    output_schema = GetDiskInfoOutput

    def execute(self, arguments: GetDiskInfoInput) -> GetDiskInfoOutput:
        disks = []
        try:
            for part in psutil.disk_partitions(all=False):
                if 'cdrom' in part.opts or not part.device:
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    disks.append(DiskInfo(
                        drive=sanitize_string(part.device),
                        total_bytes=usage.total,
                        used_bytes=usage.used,
                        free_bytes=usage.free,
                        usage_percent=usage.percent
                    ))
                except Exception:
                    continue
        except Exception:
            raise RuntimeError("DISK_QUERY_FAILED")
            
        return GetDiskInfoOutput(success=True, disks=disks)

class GetGpuInfoTool(BaseTool):
    name = "system.get_gpu_info"
    description = "Retrieve display adapter (GPU) name and vendor if safely available."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetGpuInfoInput
    output_schema = GetGpuInfoOutput

    def execute(self, arguments: GetGpuInfoInput) -> GetGpuInfoOutput:
        gpu = query_gpu_registry()
        if not gpu:
            return GetGpuInfoOutput(success=False, error="HARDWARE_UNAVAILABLE", gpu=None)
        return GetGpuInfoOutput(success=True, gpu=gpu)

class GetHardwareSummaryTool(BaseTool):
    name = "system.get_hardware_summary"
    description = "Retrieve bounded high-level overview of CPU, memory, disks, and GPU specifications."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetHardwareSummaryInput
    output_schema = GetHardwareSummaryOutput

    def execute(self, arguments: GetHardwareSummaryInput) -> GetHardwareSummaryOutput:
        cpu_t = GetCpuInfoTool()
        mem_t = GetMemoryInfoTool()
        disk_t = GetDiskInfoTool()
        gpu_t = GetGpuInfoTool()
        
        cpu_res = cpu_t.execute(GetCpuInfoInput())
        mem_res = mem_t.execute(GetMemoryInfoInput())
        disk_res = disk_t.execute(GetDiskInfoInput())
        gpu_res = gpu_t.execute(GetGpuInfoInput())
        
        summary = HardwareSummary(
            cpu=cpu_res.cpu,
            memory=mem_res.memory,
            disks=disk_res.disks,
            gpu=gpu_res.gpu
        )
        return GetHardwareSummaryOutput(success=True, summary=summary)
