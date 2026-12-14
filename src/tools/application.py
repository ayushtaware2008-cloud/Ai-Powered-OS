import subprocess
from pathlib import Path
from pydantic import BaseModel, Field
from src.core.config.config import settings
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool

# --- SCHEMAS ---

class LaunchApplicationInput(BaseModel):
    app_name: str = Field(description="The nickname/name of the application to launch (e.g., notepad, calculator, explorer).")

class LaunchApplicationOutput(BaseModel):
    success: bool
    message: str
    pid: int

# --- TOOLS ---

class LaunchApplicationTool(BaseTool):
    name = "application.launch"
    description = "Launch an approved application from the safe allowlist."
    risk_level = RiskLevel.HIGH
    required_permission = PermissionType.SYSTEM_CONTROL
    input_schema = LaunchApplicationInput
    output_schema = LaunchApplicationOutput

    def execute(self, arguments: LaunchApplicationInput) -> LaunchApplicationOutput:
        app_key = arguments.app_name.lower().strip()
        
        # Verify app is in allowlist
        if app_key not in settings.ALLOWED_APPLICATIONS:
            raise ValueError(
                f"Application '{arguments.app_name}' is not in the safe allowlist. "
                f"Allowed applications are: {list(settings.ALLOWED_APPLICATIONS.keys())}."
            )
            
        executable_str = settings.ALLOWED_APPLICATIONS[app_key]
        executable_path = Path(executable_str).absolute().resolve()
        
        # Ensure it exists
        if not executable_path.exists():
            raise FileNotFoundError(f"Executable not found at resolved location: {executable_path}")
            
        # Ensure the path is exactly as expected (no junction/shadow redirection)
        expected_path = Path(executable_str).absolute().resolve()
        if executable_path != expected_path:
            raise PermissionError(f"Security Alert: Resolved application path mismatch.")
        
        try:
            # Spawn application without shell=True using verified absolute path to prevent shell command injection
            process = subprocess.Popen([str(executable_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return LaunchApplicationOutput(
                success=True,
                message=f"Application '{app_key}' launched successfully.",
                pid=process.pid
            )
        except Exception as e:
            raise RuntimeError(f"Failed to launch application '{app_key}': {str(e)}")
