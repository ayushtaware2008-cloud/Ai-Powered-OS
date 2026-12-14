from abc import ABC, abstractmethod
from typing import Type, Any, Dict, Optional, List
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType

class ToolDefinition(BaseModel):
    name: str
    description: str
    risk_level: RiskLevel
    required_permission: PermissionType
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    path_parameters: List[str] = Field(default_factory=list)
    read_only: bool = True

class ToolContext(BaseModel):
    request_id: str
    user_id: Optional[str] = None
    session_id: Optional[str] = None

class ToolRequest(BaseModel):
    request_id: str
    tool_name: str
    arguments: Dict[str, Any]
    step_id: Optional[str] = None
    execution_id: Optional[str] = None

class ToolResult(BaseModel):
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    error_category: Optional[str] = None
    execution_duration_ms: float = 0.0
    request_id: Optional[str] = None
    step_id: Optional[str] = None
    execution_id: Optional[str] = None

class BaseTool(ABC):
    """Abstract base class for all AIOS tools."""
    
    name: str
    description: str
    risk_level: RiskLevel
    required_permission: PermissionType
    input_schema: Type[BaseModel]
    output_schema: Type[BaseModel]
    path_parameters: List[str] = []  # Declares which inputs are filesystem paths
    read_only: bool = True

    @abstractmethod
    def execute(self, arguments: BaseModel) -> BaseModel:
        """Execute the tool with validated arguments."""
        pass

    def validate_arguments(self, args_dict: Dict[str, Any]) -> BaseModel:
        """Validate input arguments using input_schema."""
        return self.input_schema.model_validate(args_dict)

    def get_definition(self) -> ToolDefinition:
        """Return structured tool metadata definition."""
        return ToolDefinition(
            name=self.name,
            description=self.description,
            risk_level=self.risk_level,
            required_permission=self.required_permission,
            input_schema=self.input_schema.model_json_schema(),
            output_schema=self.output_schema.model_json_schema(),
            path_parameters=self.path_parameters,
            read_only=self.read_only
        )
