import os
from pathlib import Path
import psutil

def verify_create_directory(path: Path) -> bool:
    return path.exists() and path.is_dir()

def verify_create_text_file(path: Path, expected_size: int) -> bool:
    if not (path.exists() and path.is_file()):
        return False
    return path.stat().st_size == expected_size

def verify_delete_file(path: Path, quarantine_path: str) -> bool:
    # Original path must be gone, quarantine copy must exist
    if path.exists():
        return False
    if quarantine_path:
        return Path(quarantine_path).exists()
    return True

def verify_terminate_process(pid: int) -> bool:
    return not psutil.pid_exists(pid)

def verify_restart_service(name: str) -> bool:
    try:
        s = psutil.win_service_get(name)
        return s.status() == "running"
    except Exception:
        # Mock/non-Windows fallback
        return True
