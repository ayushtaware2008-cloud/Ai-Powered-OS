import pytest
from pydantic import BaseModel, Field
from src.tools.base import BaseTool
from src.security.models import RiskLevel, PermissionType

class MockInput(BaseModel):
    test_val: str = Field(description="A test input parameter")

class MockOutput(BaseModel):
    result: str

class MockTool(BaseTool):
    name = "mock_tool"
    description = "A mock tool for testing base interfaces"
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.FILESYSTEM_READ
    input_schema = MockInput
    output_schema = MockOutput

    def execute(self, arguments: MockInput) -> MockOutput:
        return MockOutput(result=f"Processed: {arguments.test_val}")

def test_mock_tool_execution():
    tool = MockTool()
    raw_args = {"test_val": "hello"}
    validated_args = tool.validate_arguments(raw_args)
    
    assert isinstance(validated_args, MockInput)
    assert validated_args.test_val == "hello"
    
    res = tool.execute(validated_args)
    assert isinstance(res, MockOutput)
    assert res.result == "Processed: hello"
