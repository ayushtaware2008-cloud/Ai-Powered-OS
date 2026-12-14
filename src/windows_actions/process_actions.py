import psutil
from pydantic import BaseModel, Field, field_validator
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool

class TerminateProcessInput(BaseModel):
    pid: int = Field(..., description="PID of the process to terminate")

    @field_validator("pid")
    @classmethod
    def validate_pid(cls, v: int) -> int:
        if v < 1:
            raise ValueError("INVALID_PID")
        return v

class TerminateProcessOutput(BaseModel):
    success: bool
    message: str

class TerminateProcessTool(BaseTool):
    name = "process.terminate"
    description = "Terminate a host process by PID, protecting critical system processes."
    risk_level = RiskLevel.HIGH
    required_permission = PermissionType.SYSTEM_CONTROL
    input_schema = TerminateProcessInput
    output_schema = TerminateProcessOutput
    read_only = False

    def execute(self, arguments: TerminateProcessInput) -> TerminateProcessOutput:
        pid = arguments.pid
        if pid < 1:
            raise ValueError("INVALID_PID")

        # Critical process protection list
        PROTECTED_PROCESSES = {
            "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
            "services.exe", "lsass.exe", "winlogon.exe", "explorer.exe",
            "spoolsv.exe"
        }

        if pid <= 4:
            raise ValueError("PROTECTED_PROCESS")

        try:
            proc = psutil.Process(pid)
            name = proc.name().lower()
            if name in PROTECTED_PROCESSES:
                raise ValueError("PROTECTED_PROCESS")

            # Terminate
            proc.terminate()
            # Wait for it to exit
            try:
                proc.wait(timeout=2.0)
            except psutil.TimeoutExpired:
                # Force kill if needed
                proc.kill()
                proc.wait(timeout=1.0)

            # Verification
            if psutil.pid_exists(pid):
                # Double-check
                try:
                    proc_check = psutil.Process(pid)
                    if proc_check.status() != psutil.STATUS_ZOMBIE:
                        raise RuntimeError("PROCESS_TERMINATION_FAILED")
                except psutil.NoSuchProcess:
                    pass

            return TerminateProcessOutput(
                success=True,
                message=f"Process {pid} ({name}) terminated successfully."
            )
        except psutil.NoSuchProcess:
            raise FileNotFoundError("PROCESS_NOT_FOUND")
        except psutil.AccessDenied:
            from src.core.exceptions.base import PermissionDeniedException
            raise PermissionDeniedException("PROCESS_ACCESS_DENIED")
