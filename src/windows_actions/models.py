from typing import Dict, Any, Optional
from pydantic import BaseModel, Field, ConfigDict
from src.security.models import RiskLevel

class WindowsAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(...)
    action_type: str = Field(...)
    target: str = Field(...)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    risk_level: RiskLevel = Field(...)
    reversible: bool = Field(default=False)
    requires_approval: bool = Field(default=True)

class ActionRollback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool = Field(default=False)
    operation: Optional[str] = Field(default=None)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    status: str = Field(default="PENDING") # PENDING, COMPLETED, FAILED
