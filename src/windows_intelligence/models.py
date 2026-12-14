from pydantic import BaseModel, Field

class SystemHealth(BaseModel):
    timestamp: float = Field(..., description="Observation epoch timestamp")
    cpu_percent: float = Field(..., ge=0.0, le=100.0, description="CPU usage percent")
    memory_percent: float = Field(..., ge=0.0, le=100.0, description="Memory usage percent")
    memory_used_bytes: int = Field(..., ge=0, description="Used RAM bytes")
    memory_available_bytes: int = Field(..., ge=0, description="Available RAM bytes")
    disk_percent: float = Field(..., ge=0.0, le=100.0, description="Disk usage percent")
    disk_used_bytes: int = Field(..., ge=0, description="Used disk bytes")
    disk_free_bytes: int = Field(..., ge=0, description="Free disk bytes")
    process_count: int = Field(..., ge=0, description="Number of running processes")
    uptime_seconds: float = Field(..., ge=0.0, description="System uptime in seconds")

class ProcessInfo(BaseModel):
    pid: int = Field(..., ge=0, description="Process identifier")
    name: str = Field(..., description="Sanitized process name")
    cpu_percent: float = Field(..., ge=0.0, description="Process CPU usage percent")
    memory_percent: float = Field(..., ge=0.0, le=100.0, description="Process memory usage percent")
    memory_bytes: int = Field(..., ge=0, description="Process resident memory in bytes")
    status: str = Field(..., description="Current status of the process")
    create_time: float = Field(..., ge=0.0, description="Process creation epoch timestamp")
