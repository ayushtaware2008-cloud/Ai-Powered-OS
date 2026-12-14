from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, ConfigDict

class IntentType(str, Enum):
    INSTANT_QUERY = "INSTANT_QUERY"
    SINGLE_AGENT_TASK = "SINGLE_AGENT_TASK"
    MULTI_AGENT_WORKFLOW = "MULTI_AGENT_WORKFLOW"

class IntentClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent_type: IntentType = Field(..., description="High-level category of the intent")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Routing confidence score")
    selected_agents: List[str] = Field(default_factory=list, description="List of agents chosen for the task")
    target_tool: Optional[str] = Field(default=None, description="For INSTANT_QUERY: registered read-only tool name")
    tool_arguments: Dict[str, Any] = Field(default_factory=dict, description="For INSTANT_QUERY: tool invocation arguments")
    required_capabilities: List[str] = Field(default_factory=list, description="List of required capabilities")
    execution_required: bool = Field(default=False, description="Whether plan or tool execution is needed")
    approval_required: bool = Field(default=False, description="Whether user approval is expected for mutating steps")
    reasoning_summary: str = Field(..., description="Concise operational reason for routing decision without hidden chain-of-thought")
    needs_clarification: bool = Field(default=False, description="Set True if user query is ambiguous or low-confidence")
    clarification_prompt: Optional[str] = Field(default=None, description="Question to ask user if clarification is needed")

class RouterExecutionResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    request_id: str = Field(..., description="Unique request tracing ID")
    user_query: str = Field(..., description="Original user prompt")
    intent_type: IntentType = Field(..., description="Classified intent type")
    classification: IntentClassification = Field(..., description="Routing classification decision")
    instant_result: Optional[Dict[str, Any]] = Field(default=None, description="Output for INSTANT_QUERY")
    plan: Optional[Any] = Field(default=None, description="TaskPlan for SINGLE_AGENT_TASK or MULTI_AGENT_WORKFLOW")
    workflow: Optional[Dict[str, Any]] = Field(default=None, description="Workflow data for MULTI_AGENT_WORKFLOW")
    response_text: str = Field(default="", description="Natural language summary or response to user")
    success: bool = Field(default=True, description="Overall pipeline execution status")
    error: Optional[str] = Field(default=None, description="Error message if processing failed")
    error_category: Optional[str] = Field(default=None, description="Category of error if any")
