import time
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, ConfigDict
from src.security.models import RiskLevel
from src.intent.models import IntentType
from src.planner.models import TaskPlan

class TaskStatus(str, Enum):
    RECEIVED = "RECEIVED"
    PLANNING = "PLANNING"
    VALIDATING = "VALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"

class TaskApprovalStatus(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

class Task(BaseModel):
    model_config = ConfigDict(extra="allow")

    task_id: str = Field(..., description="Unique task identifier, e.g. TASK-XXXX")
    request_id: str = Field(..., description="Unique request tracing ID")
    query: str = Field(..., description="Original user natural language query")
    intent_type: IntentType = Field(default=IntentType.SINGLE_AGENT_TASK, description="Classified intent type")
    selected_agents: List[str] = Field(default_factory=list, description="Agents assigned to task")
    plan_id: Optional[str] = Field(default=None, description="Associated TaskPlan ID")
    plan: Optional[TaskPlan] = Field(default=None, description="Detailed task plan structure if generated")
    risk_level: RiskLevel = Field(default=RiskLevel.LOW, description="Aggregated risk tier of the task")
    status: TaskStatus = Field(default=TaskStatus.RECEIVED, description="Current lifecycle state of the task")
    approval_status: TaskApprovalStatus = Field(default=TaskApprovalStatus.NOT_REQUIRED, description="Approval requirement and decision status")
    execution_progress: float = Field(default=0.0, ge=0.0, le=1.0, description="Execution progress ratio from 0.0 to 1.0")
    verification_result: Optional[Dict[str, Any]] = Field(default=None, description="Verification outcome from ActionVerifier")
    final_result: Optional[Dict[str, Any]] = Field(default=None, description="Final user-facing result or payload")
    failure_info: Optional[str] = Field(default=None, description="Error message or failure reason if failed")
    created_at: float = Field(default_factory=time.time, description="Creation timestamp")
    updated_at: float = Field(default_factory=time.time, description="Last update timestamp")
    completed_at: Optional[float] = Field(default=None, description="Completion timestamp")

class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., description="Natural language user instruction or query")
    request_id: Optional[str] = Field(default=None, description="Optional client-provided idempotency request ID")

class TaskDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Optional[str] = Field(default=None, description="Optional note or reason for the decision")
