import json
import uuid
from pathlib import Path
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from src.ai.llm.base import BaseLLMClient
from src.core.logging.logger import logger
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest, ToolResult

class AIOSIntent(BaseModel):
    model_config = {"extra": "forbid"}
    intent: str = Field(description="The matching registered tool name.")
    tool: str = Field(description="The registered tool name to execute.")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="The dictionary of arguments for the tool.")

class IntentEngine:
    def __init__(self, llm_client: BaseLLMClient, tool_registry: ToolRegistry):
        self.llm_client = llm_client
        self.tool_registry = tool_registry
        
        # Load the base system prompt
        prompt_path = Path(__file__).parent.parent / "ai" / "prompts" / "system_prompt.txt"
        self._system_prompt_template = prompt_path.read_text(encoding="utf-8")

    def _get_dynamic_prompt(self) -> str:
        """Serialize registered tools to inject into the system prompt."""
        tools = self.tool_registry.list_tools()
        
        # Format tools description for the system prompt
        tools_list = []
        for t in tools:
            tools_list.append(
                f"- Name: {t.name}\n"
                f"  Description: {t.description}\n"
                f"  Input Schema: {json.dumps(t.input_schema)}\n"
                f"  Path Parameters: {t.path_parameters}"
            )
        
        tools_description = "\n\n".join(tools_list)
        return self._system_prompt_template.replace("{tools_description}", tools_description)

    def process_natural_language(
        self, 
        user_query: str, 
        request_id: Optional[str] = None,
        step_id: Optional[str] = None,
        execution_id: Optional[str] = None,
        context_str: str = ""
    ) -> ToolResult:
        """Process a natural language request, parse it with the LLM, and execute the safe tool."""
        req_id = request_id or f"REQUEST-{uuid.uuid4().hex[:8].upper()}"
        
        logger.info(f"[{req_id}] Received user query: '{user_query}'")
        
        system_prompt = self._get_dynamic_prompt()
        context_block = f"\nRelevant Memory Context:\n{context_str}\n" if context_str else ""
        prompt = f"System Instruction:\n{system_prompt}\n{context_block}\nUser Query: {user_query}"
        
        # 1. Parse structured intent using the LLM client
        try:
            logger.info(f"[{req_id}] Requesting structured intent from LLM...")
            parsed_intent: AIOSIntent = self.llm_client.generate_structured(prompt, AIOSIntent)
            logger.info(f"[{req_id}] LLM proposed intent: '{parsed_intent.tool}' with args: {parsed_intent.arguments}")
        except Exception as e:
            logger.error(f"[{req_id}] LLM structured generation failed: {str(e)}")
            return ToolResult(
                success=False,
                error=f"Failed to parse user intent: {str(e)}",
                error_category="LLM_PARSING_ERROR",
                request_id=req_id,
                step_id=step_id,
                execution_id=execution_id
            )

        # 2. Create ToolRequest
        tool_request = ToolRequest(
            request_id=req_id,
            tool_name=parsed_intent.tool,
            arguments=parsed_intent.arguments,
            step_id=step_id,
            execution_id=execution_id
        )
        
        # 3. Execute via Registry (runs schema, path, permissions validations and audits results)
        logger.info(f"[{req_id}] Passing request to ToolRegistry...")
        result = self.tool_registry.execute_request(tool_request)
        
        logger.info(f"[{req_id}] Pipeline completed. Success: {result.success}")
        return result

    def generate_plan(
        self, 
        user_query: str, 
        request_id: Optional[str] = None,
        context_str: str = ""
    ) -> Any:
        """Parse natural language query to generate a TaskPlan using the LLM client with memory context."""
        import time
        from src.planner.models import TaskPlan
        
        req_id = request_id or f"AIOS-REQ-{uuid.uuid4().hex[:8].upper()}"
        plan_id = f"PLAN-{uuid.uuid4().hex[:8].upper()}"
        
        logger.info(f"[{req_id}] Planning requested for: '{user_query}'")
        system_prompt = self._get_dynamic_prompt()
        context_block = f"\nRelevant Memory Context:\n{context_str}\n" if context_str else ""
        prompt = (
            f"System Instruction:\n{system_prompt}\n{context_block}\n"
            f"You must generate a multi-step TaskPlan conforming to the TaskPlan schema. "
            f"User Query: {user_query}"
        )
        
        try:
            logger.info(f"[{req_id}] Requesting structured TaskPlan from LLM...")
            parsed_plan: TaskPlan = self.llm_client.generate_structured(prompt, TaskPlan)
            # Propagate generated tracing IDs
            parsed_plan.request_id = req_id
            parsed_plan.plan_id = plan_id
            parsed_plan.created_at = time.time()
            logger.info(f"[{req_id}] Generated TaskPlan '{plan_id}' with {len(parsed_plan.steps)} steps.")
            return parsed_plan
        except Exception as e:
            logger.error(f"[{req_id}] LLM structured plan generation failed: {str(e)}")
            raise e
