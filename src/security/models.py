from enum import Enum
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

class RiskLevel(str, Enum):
    LOW = "LOW"            # Read-only operations.
    MEDIUM = "MEDIUM"      # Creating or modifying user data.
    HIGH = "HIGH"          # Deleting data, executing programs, modifying configuration.
    CRITICAL = "CRITICAL"  # System-level modifications, credential access, destructive actions.

class PermissionType(str, Enum):
    FILESYSTEM_READ = "filesystem:read"
    FILESYSTEM_WRITE = "filesystem:write"
    SYSTEM_INFO = "system:info"
    SYSTEM_CONTROL = "system:control"  # E.g. high/critical level command execution (disabled for now)

class PermissionPolicy(BaseModel):
    """Defines what permissions and maximum risk levels are allowed."""
    allowed_permissions: List[PermissionType] = Field(default_factory=list)
    max_allowed_risk: RiskLevel = RiskLevel.LOW
    require_user_approval: bool = True
