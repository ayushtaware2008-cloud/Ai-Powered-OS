import os
from pathlib import Path
from typing import Union, Optional
from src.core.config.config import settings
from src.core.exceptions.base import PermissionDeniedException, InvalidPathException
from src.security.models import RiskLevel, PermissionType, PermissionPolicy

from src.core.database.db import DatabaseManager

RESERVED_DEVICE_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    "CONIN$", "CONOUT$"
}

class SecurityEngine:
    def __init__(self, policy: PermissionPolicy, db_manager: Optional[DatabaseManager] = None):
        self.policy = policy
        self.db = db_manager or DatabaseManager()

    def validate_path(self, path: Union[str, Path]) -> Path:
        """Validate if a path is safe and contained within the approved workspace.
        
        Raises InvalidPathException if the path lies outside the workspace or is invalid.
        """
        if path is None:
            raise InvalidPathException("Access Denied: Path cannot be empty.")
            
        path_str = str(path).strip()
        if not path_str:
            raise InvalidPathException("Access Denied: Path cannot be empty.")

        # Reject null bytes
        if "\0" in path_str:
            raise InvalidPathException("Access Denied: Null bytes in paths are forbidden.")

        # Reject UNC, SMB, and network share paths (e.g. \\server\share or //server/share)
        norm_slashes = path_str.replace("/", "\\")
        if norm_slashes.startswith("\\\\"):
            raise InvalidPathException("Access Denied: UNC and network share paths are forbidden.")

        # Reject Windows NT device namespaces (\\.\, \\?\, \??\)
        if (
            norm_slashes.startswith("\\??\\")
            or "\\?\\" in norm_slashes
            or "\\.\\" in norm_slashes
            or norm_slashes.startswith("\\.")
        ):
            raise InvalidPathException("Access Denied: Device namespace paths are forbidden.")

        # Reject paths with environment variable expansion characters to prevent injections
        if "%" in path_str or "$" in path_str:
            raise InvalidPathException("Access Denied: Environment variable expansion in paths is forbidden.")

        # Reject NTFS Alternate Data Stream (ADS) patterns
        drive, tail = os.path.splitdrive(path_str)
        if ":" in tail:
            raise InvalidPathException("Access Denied: NTFS Alternate Data Streams (ADS) are not supported.")

        # Reject drive-relative paths without leading separator (e.g. C:foo.txt or D:foo.txt)
        if drive and not (tail.startswith("\\") or tail.startswith("/")):
            raise InvalidPathException("Access Denied: Drive-relative paths without root separator are forbidden.")

        # Reject Windows Reserved DOS Device Names in any path segment
        clean_tail = tail if drive else path_str
        segments = [s for s in clean_tail.replace("/", "\\").split("\\") if s]
        for segment in segments:
            base_stem = segment.split(".")[0].strip().upper()
            full_stem = segment.strip().upper()
            if base_stem in RESERVED_DEVICE_NAMES or full_stem in RESERVED_DEVICE_NAMES:
                raise InvalidPathException(
                    f"Access Denied: Path references Windows reserved device name '{segment}'."
                )

        workspace = settings.resolved_workspace
        workspace.mkdir(parents=True, exist_ok=True)

        target_path = Path(path_str)
        if not target_path.is_absolute():
            target_path = workspace / target_path

        # Resolve path strictly: resolves symlinks, junctions, and relative parent (..) segments
        try:
            resolved_path = target_path.resolve()
        except RuntimeError as re:
            raise InvalidPathException(f"Access Denied: Symlink loop detected: {str(re)}")
        except OSError as oe:
            raise InvalidPathException(f"Access Denied: Path resolution error: {str(oe)}")

        # Check containment against workspace with Windows case normalization
        try:
            norm_resolved = Path(os.path.normcase(str(resolved_path)))
            norm_workspace = Path(os.path.normcase(str(workspace)))
            norm_resolved.relative_to(norm_workspace)
        except ValueError:
            if norm_resolved != norm_workspace:
                raise InvalidPathException(
                    f"Access Denied: Path '{path}' resolved to '{resolved_path}' which is outside "
                    f"the approved workspace '{workspace}'."
                )

        return resolved_path

    def check_permission(self, permission: PermissionType, risk_level: RiskLevel) -> None:
        """Verify if the tool's required permission and risk level are allowed by policy."""
        if not settings.SECURITY_ENFORCE_PERMISSIONS:
            return

        # Verify permission type
        if permission not in self.policy.allowed_permissions:
            raise PermissionDeniedException(
                f"Permission Denied: Policy does not allow permission '{permission.value}'."
            )

        # Risk level comparison helper
        risk_hierarchy = {
            RiskLevel.LOW: 0,
            RiskLevel.MEDIUM: 1,
            RiskLevel.HIGH: 2,
            RiskLevel.CRITICAL: 3,
        }

        tool_risk = risk_hierarchy.get(risk_level, 99)
        max_allowed = risk_hierarchy.get(self.policy.max_allowed_risk, 0)

        if tool_risk > max_allowed:
            raise PermissionDeniedException(
                f"Permission Denied: Tool risk '{risk_level.value}' exceeds policy max '{self.policy.max_allowed_risk.value}'."
            )

    def get_workspace_size(self) -> int:
        """Calculate the total size of all files in the approved workspace."""
        workspace = settings.resolved_workspace
        if not workspace.exists():
            return 0
        total_size = 0
        for dirpath, _, filenames in os.walk(workspace):
            for f in filenames:
                fp = Path(dirpath) / f
                try:
                    total_size += fp.stat().st_size
                except OSError:
                    pass
        return total_size

    def check_workspace_quota(self, new_write_bytes: int, overwrite_file_path: Optional[Path] = None) -> None:
        """Verify if writing new_write_bytes would exceed the workspace capacity.
        
        If overwrite_file_path is specified, subtracts its current size from calculations.
        """
        current_size = self.get_workspace_size()
        
        # Deduct overwritten file size if applicable
        if overwrite_file_path and overwrite_file_path.exists():
            try:
                current_size -= overwrite_file_path.stat().st_size
            except OSError:
                pass
                
        projected_size = current_size + new_write_bytes
        if projected_size > settings.MAX_WORKSPACE_BYTES:
            raise PermissionDeniedException(
                f"Storage Limit Exceeded: Write of {new_write_bytes} bytes would push workspace "
                f"total ({projected_size} bytes) over the limit of {settings.MAX_WORKSPACE_BYTES} bytes."
            )
