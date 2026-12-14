from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from src.security.models import RiskLevel

class PlanStatus(str, Enum):
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"

class StepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"

class PlanStep(BaseModel):
    model_config = {"extra": "forbid"}

    step_id: str = Field(description="Unique identifier for the step within the plan")
    execution_id: Optional[str] = Field(default=None, description="Unique execution attempt ID")
    sequence: int = Field(description="Sequence/order number of the step")
    description: str = Field(description="Description of what this step does")
    tool_name: str = Field(description="Target tool name to invoke")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Arguments for the tool")
    status: StepStatus = Field(default=StepStatus.PENDING, description="Current execution status of the step")
    depends_on: List[str] = Field(default_factory=list, description="List of step_ids that this step depends on")
    result: Optional[Dict[str, Any]] = Field(default=None, description="Output data from tool execution")
    error: Optional[str] = Field(default=None, description="Error message if execution failed")
    error_category: Optional[str] = Field(default=None, description="Error category if execution failed")

class TaskPlan(BaseModel):
    model_config = {"extra": "forbid"}

    plan_id: str = Field(description="Unique identifier for the task plan")
    request_id: str = Field(description="Associated request ID")
    objective: str = Field(description="High-level goal or objective")
    steps: List[PlanStep] = Field(default_factory=list, description="List of planned steps")
    status: PlanStatus = Field(default=PlanStatus.DRAFT, description="Current status of the plan")
    created_at: float = Field(description="Creation epoch timestamp")
    completed_at: Optional[float] = Field(default=None, description="Completion epoch timestamp")
    failure_info: Optional[str] = Field(default=None, description="Global plan failure details")
    risk_level: RiskLevel = Field(default=RiskLevel.LOW, description="Aggregated risk level of the plan")
    plan_hash: Optional[str] = Field(default=None, description="SHA-256 fingerprint hash of the plan structure")
