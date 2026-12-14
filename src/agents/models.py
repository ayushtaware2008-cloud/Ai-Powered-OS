from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

class AgentProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: Optional[str] = Field(default=None, description="Unique identifier for the proposal")
    agent_id: str = Field(..., description="Unique ID of the agent proposing the action")
    objective: str = Field(..., description="The user's original objective")
    reasoning_summary: str = Field(..., description="A concise operational explanation of the proposed approach")
    proposed_action: str = Field(..., description="Action description targeting the planner engine")
    context_references: List[str] = Field(default_factory=list, description="IDs or keys of relevant context memories referenced")
    confidence: float = Field(default=1.0, description="Agent confidence score (0.0 to 1.0)")

class MultiAgentTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., description="Unique ID for the multi-agent task request")
    objective: str = Field(..., description="The user's original consolidated objective")
    selected_agents: List[str] = Field(..., description="List of agent IDs selected for this task")
    proposals: List[AgentProposal] = Field(..., description="List of proposals collected from selected agents")
    merged_objective: Optional[str] = Field(None, description="The unified merged objective produced by the merger")
    status: str = Field("PENDING", description="Status: PENDING, RUNNING, CONFLICT, COMPLETED, FAILED, TIMEOUT, REJECTED")
