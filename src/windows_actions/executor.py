import os
import shutil
import hashlib
import json
from pathlib import Path
from typing import Dict, Any, Optional, Union
from src.core.config.config import settings
from src.planner.models import TaskPlan
from src.windows_actions.models import ActionRollback
from src.windows_actions.verification import (
    verify_create_directory,
    verify_create_text_file,
    verify_delete_file,
    verify_terminate_process,
    verify_restart_service
)

def calculate_plan_hash(plan: TaskPlan) -> str:
    steps_data = []
    for step in sorted(plan.steps, key=lambda s: s.sequence):
        steps_data.append({
            "step_id": step.step_id,
            "tool_name": step.tool_name,
            "arguments": step.arguments,
            "sequence": step.sequence
        })
    raw = {
        "plan_id": plan.plan_id,
        "objective": plan.objective,
        "steps": steps_data
    }
    dump = json.dumps(raw, sort_keys=True)
    return hashlib.sha256(dump.encode("utf-8")).hexdigest()

class WindowsActionExecutor:
    @staticmethod
    def _reject_unsafe_raw_path(path_str: str) -> None:
        if "\0" in path_str:
            raise ValueError("Access Denied: Null bytes in paths are forbidden.")
        norm_slashes = path_str.replace("/", "\\")
        if norm_slashes.startswith("\\\\"):
            raise ValueError("Access Denied: UNC and network share paths are forbidden.")
        if (
            norm_slashes.startswith("\\??\\")
            or "\\?\\" in norm_slashes
            or "\\.\\" in norm_slashes
            or norm_slashes.startswith("\\.")
        ):
            raise ValueError("Access Denied: Device namespace paths are forbidden.")

    @staticmethod
    def _resolve_safe_path(path_val: Union[str, Path], allow_root: bool = True) -> Path:
        if path_val is None or not str(path_val).strip():
            raise ValueError("Access Denied: Path cannot be empty.")
        path_str = str(path_val).strip()
        WindowsActionExecutor._reject_unsafe_raw_path(path_str)

        workspace = settings.resolved_workspace
        p = Path(path_str)
        if not p.is_absolute():
            p = workspace / p
        resolved = p.resolve()
        norm_resolved = Path(os.path.normcase(str(resolved)))
        norm_workspace = Path(os.path.normcase(str(workspace)))
        try:
            norm_resolved.relative_to(norm_workspace)
        except ValueError:
            raise ValueError(f"Access Denied: Path '{path_val}' escapes approved workspace '{workspace}'.")
        if not allow_root and norm_resolved == norm_workspace:
            raise ValueError("Access Denied: Cannot perform destructive operation on workspace root.")
        return resolved

    @staticmethod
    def _resolve_safe_quarantine_path(q_path_val: Union[str, Path]) -> Path:
        if q_path_val is None or not str(q_path_val).strip():
            raise ValueError("Access Denied: Quarantine path cannot be empty.")
        q_str = str(q_path_val).strip()
        WindowsActionExecutor._reject_unsafe_raw_path(q_str)

        quarantine_dir = (settings.resolved_workspace / ".quarantine").resolve()
        q_resolved = Path(q_str).resolve()
        norm_q = Path(os.path.normcase(str(q_resolved)))
        norm_q_dir = Path(os.path.normcase(str(quarantine_dir)))
        try:
            norm_q.relative_to(norm_q_dir)
        except ValueError:
            raise ValueError(f"Access Denied: Quarantine path '{q_path_val}' escapes '{quarantine_dir}'.")
        if norm_q == norm_q_dir:
            raise ValueError("Access Denied: Quarantine path cannot be the quarantine directory itself.")
        return q_resolved

    @staticmethod
    def verify_step_postcondition(tool_name: str, arguments: Dict[str, Any], result_data: Optional[Dict[str, Any]]) -> bool:
        try:
            if tool_name == "filesystem.create_directory":
                path = WindowsActionExecutor._resolve_safe_path(arguments["path"])
                return verify_create_directory(path)
            elif tool_name == "filesystem.create_text_file":
                path = WindowsActionExecutor._resolve_safe_path(arguments["path"])
                expected_size = result_data.get("written_bytes", 0) if result_data else 0
                return verify_create_text_file(path, expected_size)
            elif tool_name == "filesystem.delete_file":
                path = WindowsActionExecutor._resolve_safe_path(arguments["path"], allow_root=False)
                q_path_str = result_data.get("quarantine_path", "") if result_data else ""
                validated_q = str(WindowsActionExecutor._resolve_safe_quarantine_path(q_path_str)) if q_path_str else ""
                return verify_delete_file(path, validated_q)
            elif tool_name == "process.terminate":
                pid = int(arguments["pid"])
                return verify_terminate_process(pid)
            elif tool_name == "service.restart":
                name = arguments["name"]
                return verify_restart_service(name)
        except Exception:
            return False
        return True

    @staticmethod
    def rollback_step(tool_name: str, arguments: Dict[str, Any], result_data: Optional[Dict[str, Any]]) -> ActionRollback:
        try:
            if tool_name == "filesystem.create_directory":
                path = WindowsActionExecutor._resolve_safe_path(arguments["path"], allow_root=False)
                if path.exists() and path.is_dir():
                    try:
                        # Remove only if empty so pre-existing directory contents are never destroyed.
                        path.rmdir()
                        return ActionRollback(available=True, operation="DELETE_DIR", status="COMPLETED")
                    except Exception:
                        return ActionRollback(available=True, operation="DELETE_DIR", status="FAILED")
                return ActionRollback(available=True, operation="DELETE_DIR", status="COMPLETED")

            elif tool_name == "filesystem.create_text_file":
                path = WindowsActionExecutor._resolve_safe_path(arguments["path"], allow_root=False)
                if path.exists() and path.is_file():
                    try:
                        path.unlink()
                        return ActionRollback(available=True, operation="UNLINK_FILE", status="COMPLETED")
                    except Exception:
                        return ActionRollback(available=True, operation="UNLINK_FILE", status="FAILED")
                return ActionRollback(available=True, operation="UNLINK_FILE", status="COMPLETED")

            elif tool_name == "filesystem.delete_file":
                original_path = WindowsActionExecutor._resolve_safe_path(arguments["path"], allow_root=False)
                q_path_str = result_data.get("quarantine_path", "") if result_data else ""
                if q_path_str:
                    q_path = WindowsActionExecutor._resolve_safe_quarantine_path(q_path_str)
                    if q_path.exists() and q_path.is_file():
                        try:
                            original_path.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(q_path), str(original_path))
                            return ActionRollback(available=True, operation="RESTORE_QUARANTINE", status="COMPLETED")
                        except Exception:
                            return ActionRollback(available=True, operation="RESTORE_QUARANTINE", status="FAILED")
                return ActionRollback(available=True, operation="RESTORE_QUARANTINE", status="FAILED")
        except Exception:
            return ActionRollback(available=False, status="FAILED")

        return ActionRollback(available=False)
