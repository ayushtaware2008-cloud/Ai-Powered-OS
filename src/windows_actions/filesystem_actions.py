import os
import shutil
import time
import hashlib
from pathlib import Path
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.core.config.config import settings

class DeleteFileInput(BaseModel):
    path: Path = Field(description="The path of the file to delete inside the workspace.")

class DeleteFileOutput(BaseModel):
    success: bool
    message: str
    quarantine_path: str = ""

class DeleteFileTool(BaseTool):
    name = "filesystem.delete_file"
    description = "Move a file inside the workspace to the quarantine folder."
    risk_level = RiskLevel.MEDIUM
    required_permission = PermissionType.FILESYSTEM_WRITE
    input_schema = DeleteFileInput
    output_schema = DeleteFileOutput
    path_parameters = ["path"]
    read_only = False

    def execute(self, arguments: DeleteFileInput) -> DeleteFileOutput:
        # Authority validation check
        # SecurityEngine validates path via path_parameters auto-containment checks
        target = Path(arguments.path)
        if not target.exists():
            raise FileNotFoundError(f"File '{target}' does not exist.")
        if not target.is_file():
            raise IsADirectoryError(f"Path '{target}' is a directory, not a regular file.")

        # Resolve containment safely
        workspace = settings.resolved_workspace
        quarantine_dir = workspace / ".quarantine"
        quarantine_dir.mkdir(parents=True, exist_ok=True)

        # Hash and move
        content = target.read_bytes()
        file_hash = hashlib.sha256(content).hexdigest()[:12]
        timestamp = int(time.time())
        q_name = f"{file_hash}_{timestamp}_{target.name}"
        q_path = quarantine_dir / q_name

        shutil.move(str(target), str(q_path))

        return DeleteFileOutput(
            success=True,
            message="File deleted and moved to quarantine.",
            quarantine_path=str(q_path)
        )
