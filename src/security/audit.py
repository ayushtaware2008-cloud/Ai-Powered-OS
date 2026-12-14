import json
import logging
from datetime import datetime, UTC
from typing import Any, Dict, Optional
from src.security.models import RiskLevel

# Create a dedicated audit logger
audit_logger = logging.getLogger("aios.audit")
audit_logger.setLevel(logging.INFO)

# Make sure it outputs structured logs
class AuditLogEntry:
    @staticmethod
    def log(
        request_id: str,
        tool_name: str,
        risk_level: RiskLevel,
        success: bool,
        duration_ms: float,
        arguments: Dict[str, Any],
        error_category: Optional[str] = None,
        error_message: Optional[str] = None
    ) -> None:
        # Sanitize arguments: remove full content, passwords, or secrets
        sanitized_args = {}
        for k, v in arguments.items():
            # If it's a content field or long string, sanitize/truncate it
            if k in ("content", "text") and isinstance(v, str):
                sanitized_args[k] = f"<Truncated: {len(v)} chars>"
            elif any(secret in k.lower() for secret in ("password", "key", "token", "secret")):
                sanitized_args[k] = "<Redacted>"
            else:
                sanitized_args[k] = v

        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "request_id": request_id,
            "tool_name": tool_name,
            "risk_level": risk_level.value,
            "success": success,
            "duration_ms": round(duration_ms, 2),
            "sanitized_arguments": sanitized_args,
            "error_category": error_category,
            "error_message": error_message
        }
        # Log via structured format
        audit_logger.info(json.dumps(entry))
