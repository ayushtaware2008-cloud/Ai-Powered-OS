import uuid
import json
import re
from typing import Dict, Any, Optional, List
from pydantic import BaseModel
from src.core.config.config import settings
from src.core.logging.logger import logger
from src.ai.llm.base import BaseLLMClient
from src.tools.registry import ToolRegistry
from src.tools.base import ToolRequest, ToolResult
from src.security.models import RiskLevel
from src.intent.models import IntentType, IntentClassification, RouterExecutionResult

class UnifiedIntentRouter:
    """Centralized Intent Router for AIOS.
    
    Classifies all incoming requests into:
    1. INSTANT_QUERY: Simple read-only system queries answered directly using a safe tool.
    2. SINGLE_AGENT_TASK: Targeted tasks planned and handled by a single specialized agent.
    3. MULTI_AGENT_WORKFLOW: Multi-faceted requests coordinating multiple agents, proposal merging, and workflows.
    """

    def __init__(
        self,
        llm_client: BaseLLMClient,
        tool_registry: ToolRegistry,
        agent_registry: Optional[Any] = None,
        context_service: Optional[Any] = None,
        supervisor: Optional[Any] = None,
        workflow_engine: Optional[Any] = None,
        plan_executor: Optional[Any] = None,
        intent_engine: Optional[Any] = None
    ):
        self.llm = llm_client
        self.tools = tool_registry
        self.agents = agent_registry
        self.context = context_service
        self.supervisor = supervisor
        self.workflow_engine = workflow_engine
        self.executor = plan_executor
        self.intent_engine = intent_engine

    def _get_read_only_tools_info(self) -> List[Dict[str, Any]]:
        """List registered tools that are strictly read-only and safe for instant queries."""
        read_only_tools = []
        for tool in self.tools.list_tools():
            # A tool is safe for instant query if read_only is True and risk is LOW
            if getattr(tool, "read_only", False) and tool.risk_level == RiskLevel.LOW:
                read_only_tools.append({
                    "name": tool.name,
                    "description": tool.description,
                    "schema": tool.input_schema
                })
        return read_only_tools

    def _build_routing_prompt(self, user_query: str, context_str: str = "") -> str:
        """Construct structured prompt for LLM intent classification."""
        ro_tools = self._get_read_only_tools_info()
        ro_tools_desc = "\n".join([f"- {t['name']}: {t['description']}" for t in ro_tools])
        
        available_agents = []
        if self.agents:
            for a in self.agents.list_agents():
                available_agents.append(f"- {a.agent_id}: {a.description} (Capabilities: {', '.join(a.capabilities)})")
        agents_desc = "\n".join(available_agents) if available_agents else "- coding_agent\n- system_agent\n- research_agent"

        context_block = f"\nRelevant Memory Context:\n{context_str}\n" if context_str else ""

        return (
            f"You are the Unified Intent Router for AIOS (AI-Native Operating Environment for Windows 11).\n"
            f"Classify the user's request into exactly one of three intent types:\n\n"
            f"1. INSTANT_QUERY: Simple, immediate read-only queries about system health, CPU, memory, disk, network, "
            f"processes, services, hardware, applications, or directory listing that can be answered using ONE safe read-only tool.\n"
            f"2. SINGLE_AGENT_TASK: Tasks requiring step planning or workspace actions handled primarily by one specialized agent.\n"
            f"3. MULTI_AGENT_WORKFLOW: Complex requests requiring cross-domain analysis, diagnosis, multi-step reports, or multiple agents.\n\n"
            f"Available Read-Only Tools for INSTANT_QUERY:\n{ro_tools_desc}\n\n"
            f"Available Agents for SINGLE_AGENT_TASK / MULTI_AGENT_WORKFLOW:\n{agents_desc}\n"
            f"{context_block}\n"
            f"Rules:\n"
            f"- If the request is a simple read-only question (e.g. 'What is my CPU usage?', 'How much RAM?', 'Show disk space', 'What services are running?'), "
            f"select INSTANT_QUERY and set target_tool to the exact matching read-only tool name.\n"
            f"- If the request involves mutating files, creating projects, terminating processes, restarting services, or launching apps, "
            f"it must NEVER be INSTANT_QUERY.\n"
            f"- For SINGLE_AGENT_TASK, select the best agent in selected_agents.\n"
            f"- For MULTI_AGENT_WORKFLOW, select all relevant agents in selected_agents.\n"
            f"- reasoning_summary must be concise operational reasoning (e.g. 'Selected SystemAgent because this request requires Windows system information.'). Do NOT include hidden chain of thought.\n"
            f"- If the request is ambiguous or unintelligible, set needs_clarification=True and provide clarification_prompt.\n\n"
            f"User Query: {user_query}"
        )

    def classify_intent(self, user_query: str, context_str: str = "") -> IntentClassification:
        """Classify a user query using LLM structured generation with fallback heuristics."""
        prompt = self._build_routing_prompt(user_query, context_str)
        
        try:
            classification: IntentClassification = self.llm.generate_structured(prompt, IntentClassification)
            
            # Post-validation: If INSTANT_QUERY, verify target_tool validity
            if classification.intent_type == IntentType.INSTANT_QUERY:
                if not classification.target_tool or not self.tools.has_tool(classification.target_tool):
                    logger.warning(f"LLM proposed unregistered tool '{classification.target_tool}' for INSTANT_QUERY. Reclassifying.")
                    # Reclassify to SINGLE_AGENT_TASK safely
                    classification.intent_type = IntentType.SINGLE_AGENT_TASK
                    classification.selected_agents = ["system_agent"]
                    classification.target_tool = None
                else:
                    tool_obj = self.tools.get_tool(classification.target_tool)
                    if not getattr(tool_obj, "read_only", False) or tool_obj.risk_level != RiskLevel.LOW:
                        logger.warning(f"Tool '{classification.target_tool}' is not read-only. Reclassifying away from INSTANT_QUERY.")
                        classification.intent_type = IntentType.SINGLE_AGENT_TASK
                        classification.selected_agents = ["system_agent"]
                        classification.target_tool = None
            
            return classification

        except Exception as e:
            logger.warning(f"Structured intent classification failed: {str(e)}. Using fallback heuristic classifier.")
            return self._fallback_classify(user_query, context_str)

    def _fallback_classify(self, query: str, context_str: str = "") -> IntentClassification:
        """Deterministic heuristic classifier if LLM generation fails or is offline."""
        q = query.lower().strip()
        
        # Check for instant read-only queries
        instant_mappings = [
            (r"\b(cpu|processor)\b", "system.get_cpu_info", "system.get_cpu_usage"),
            (r"\b(ram|memory)\b", "system.get_memory_info", "system.get_memory_usage"),
            (r"\b(disk|storage|drive)\b", "system.get_disk_info", "system.get_disk_usage"),
            (r"\b(gpu|graphics)\b", "system.get_gpu_info", "system.get_gpu_info"),
            (r"\b(health|diagnostics|status)\b", "system.get_health", "system.get_health"),
            (r"\b(processes|process list|running programs)\b", "system.list_processes", "system.list_processes"),
            (r"\b(services|service list)\b", "system.list_services", "system.list_services"),
            (r"\b(applications|installed apps)\b", "system.list_applications", "system.list_applications"),
            (r"\b(network interfaces|ip address)\b", "system.list_network_interfaces", "system.list_network_interfaces"),
            (r"\b(network stats|bandwidth)\b", "system.get_network_stats", "system.get_network_stats"),
            (r"\b(hardware summary|specs)\b", "system.get_hardware_summary", "system.get_hardware_summary"),
        ]

        # Multi-agent keywords
        multi_keywords = ["report", "diagnose", "analyze and", "check and prepare", "slow and", "cleanup plan", "performance report"]
        if any(mk in q for mk in multi_keywords):
            return IntentClassification(
                intent_type=IntentType.MULTI_AGENT_WORKFLOW,
                confidence=0.85,
                selected_agents=["system_agent", "research_agent"],
                required_capabilities=["system_diagnostics", "analysis_and_synthesis"],
                execution_required=True,
                approval_required=True,
                reasoning_summary="Selected multi-agent workflow for comprehensive multi-step analysis."
            )

        # Check for instant queries
        is_query = any(q.startswith(w) for w in ["what", "how", "show", "tell", "display", "get", "list", "is"]) or "?" in q
        if is_query and not any(mut in q for mut in ["create", "delete", "remove", "kill", "terminate", "restart", "launch", "open", "make", "write"]):
            for pattern, tool_primary, tool_fallback in instant_mappings:
                if re.search(pattern, q):
                    chosen_tool = tool_primary if self.tools.has_tool(tool_primary) else tool_fallback
                    if self.tools.has_tool(chosen_tool):
                        return IntentClassification(
                            intent_type=IntentType.INSTANT_QUERY,
                            confidence=0.9,
                            selected_agents=[],
                            target_tool=chosen_tool,
                            tool_arguments={},
                            required_capabilities=["system_telemetry"],
                            execution_required=False,
                            approval_required=False,
                            reasoning_summary=f"Selected instant read-only tool '{chosen_tool}' for telemetry query."
                        )

        # Check for Single Agent Task
        if any(kw in q for kw in ["python", "code", "file", "project", "folder", "directory", "script", "readme", "organize"]):
            return IntentClassification(
                intent_type=IntentType.SINGLE_AGENT_TASK,
                confidence=0.85,
                selected_agents=["coding_agent"],
                required_capabilities=["filesystem_manipulation", "code_generation"],
                execution_required=True,
                approval_required=True,
                reasoning_summary="Selected CodingAgent because request targets workspace or code operations."
            )
        elif any(kw in q for kw in ["kill", "terminate", "process", "service", "restart", "launch", "open", "calculator", "notepad"]):
            return IntentClassification(
                intent_type=IntentType.SINGLE_AGENT_TASK,
                confidence=0.85,
                selected_agents=["system_agent"],
                required_capabilities=["system_control"],
                execution_required=True,
                approval_required=True,
                reasoning_summary="Selected SystemAgent because request targets Windows system control."
            )
        else:
            return IntentClassification(
                intent_type=IntentType.SINGLE_AGENT_TASK,
                confidence=0.7,
                selected_agents=["research_agent"],
                required_capabilities=["general_planning"],
                execution_required=True,
                approval_required=False,
                reasoning_summary="Selected ResearchAgent for general task planning."
            )

    def process_request(
        self,
        user_query: str,
        request_id: Optional[str] = None
    ) -> RouterExecutionResult:
        """End-to-end unified request processing pipeline with memory context injection."""
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        logger.info(f"[{req_id}] Router received query: '{user_query}'")

        # 1. Fetch relevant memory context
        context_str = ""
        if self.context:
            try:
                context_str = self.context.build_context(user_query)
            except Exception as ce:
                logger.warning(f"[{req_id}] Memory context retrieval failed: {str(ce)}")

        # 2. Classify intent
        classification = self.classify_intent(user_query, context_str)
        logger.info(f"[{req_id}] Classified as {classification.intent_type.value}: {classification.reasoning_summary}")

        # 3. Handle Ambiguity / Clarification
        if classification.needs_clarification:
            clarification = classification.clarification_prompt or "Could you please clarify your request?"
            return RouterExecutionResult(
                request_id=req_id,
                user_query=user_query,
                intent_type=classification.intent_type,
                classification=classification,
                response_text=clarification,
                success=True
            )

        # 4. Route by Intent Type
        try:
            if classification.intent_type == IntentType.INSTANT_QUERY:
                return self._handle_instant_query(req_id, user_query, classification)
            elif classification.intent_type == IntentType.SINGLE_AGENT_TASK:
                return self._handle_single_agent_task(req_id, user_query, classification, context_str)
            elif classification.intent_type == IntentType.MULTI_AGENT_WORKFLOW:
                return self._handle_multi_agent_workflow(req_id, user_query, classification, context_str)
            else:
                return RouterExecutionResult(
                    request_id=req_id,
                    user_query=user_query,
                    intent_type=classification.intent_type,
                    classification=classification,
                    success=False,
                    error="Unknown intent type.",
                    error_category="INVALID_INTENT"
                )
        except Exception as e:
            logger.error(f"[{req_id}] Router execution failed: {str(e)}")
            return RouterExecutionResult(
                request_id=req_id,
                user_query=user_query,
                intent_type=classification.intent_type,
                classification=classification,
                success=False,
                error=str(e),
                error_category="ROUTER_EXECUTION_FAILED"
            )

    def _handle_instant_query(
        self,
        request_id: str,
        user_query: str,
        classification: IntentClassification
    ) -> RouterExecutionResult:
        """Handle simple read-only queries with zero unnecessary plan overhead."""
        tool_name = classification.target_tool
        if not tool_name or not self.tools.has_tool(tool_name):
            return RouterExecutionResult(
                request_id=request_id,
                user_query=user_query,
                intent_type=IntentType.INSTANT_QUERY,
                classification=classification,
                success=False,
                error=f"Target tool '{tool_name}' is not available.",
                error_category="TOOL_NOT_FOUND"
            )

        tool_req = ToolRequest(
            request_id=request_id,
            tool_name=tool_name,
            arguments=classification.tool_arguments or {}
        )

        res: ToolResult = self.tools.execute_request(tool_req)
        
        if not res.success:
            return RouterExecutionResult(
                request_id=request_id,
                user_query=user_query,
                intent_type=IntentType.INSTANT_QUERY,
                classification=classification,
                instant_result=None,
                response_text=f"Failed to retrieve data: {res.error}",
                success=False,
                error=res.error,
                error_category=res.error_category
            )

        # Format user friendly response
        data = res.data or {}
        summary_text = self._format_instant_data(tool_name, data)

        # Record to memory
        if self.context:
            self.context.record_interaction(user_query, summary_text, memory_type="SESSION_CONTEXT")

        return RouterExecutionResult(
            request_id=request_id,
            user_query=user_query,
            intent_type=IntentType.INSTANT_QUERY,
            classification=classification,
            instant_result=data,
            response_text=summary_text,
            success=True
        )

    def _format_instant_data(self, tool_name: str, data: Dict[str, Any]) -> str:
        """Format instant read-only tool output into natural language response."""
        if tool_name == "system.get_cpu_usage":
            val = data.get("usage_percent", data.get("cpu_percent", data.get("cpu", "N/A")))
            return f"CPU Usage is currently at {val}%."
        elif tool_name == "system.get_memory_usage":
            val = data.get("usage_percent", data.get("memory_percent", data.get("memory", "N/A")))
            return f"RAM Usage is currently at {val}%."
        elif tool_name == "system.get_disk_usage":
            val = data.get("usage_percent", data.get("disk_percent", data.get("disk", "N/A")))
            return f"Disk Usage is currently at {val}%."
        elif tool_name == "system.get_health":
            health = data.get("data") if isinstance(data.get("data"), dict) else data
            cpu_val = health.get("cpu_percent", health.get("cpu_usage_percent", "N/A"))
            mem_val = health.get("memory_percent", health.get("memory_usage_percent", "N/A"))
            disk_val = health.get("disk_percent", health.get("disk_usage_percent", "N/A"))
            return f"System Health Status: CPU {cpu_val}%, RAM {mem_val}%, Disk {disk_val}%."
        elif tool_name == "system.get_cpu_info":
            return f"CPU: {data.get('brand', 'Processor')} with {data.get('physical_cores')} cores ({data.get('logical_cpus')} threads)."
        elif tool_name == "system.get_memory_info":
            total_gb = data.get('total_gb', round(data.get('total_bytes', 0) / (1024**3), 2))
            avail_gb = data.get('available_gb', round(data.get('available_bytes', 0) / (1024**3), 2))
            return f"Memory: {avail_gb} GB available out of {total_gb} GB total."
        elif tool_name == "system.get_disk_info":
            return f"Disk partitions: {len(data.get('partitions', []))} mounted partitions found."
        elif tool_name == "system.list_processes":
            count = len(data.get('processes', []))
            return f"Retrieved {count} running processes."
        elif tool_name == "system.list_services":
            count = len(data.get('services', []))
            return f"Retrieved {count} Windows services."
        elif tool_name == "system.list_applications":
            count = len(data.get('applications', []))
            return f"Retrieved {count} installed applications."
        elif tool_name == "filesystem.list_directory":
            entries = data.get("items", data.get("entries", []))
            names = [e.get("name", str(e)) if isinstance(e, dict) else str(e) for e in entries[:5]]
            return f"Directory contains {len(entries)} items: {', '.join(names)}{'...' if len(entries) > 5 else ''}"
        else:
            return f"Query completed successfully: {json.dumps(data)}"

    def _handle_single_agent_task(
        self,
        request_id: str,
        user_query: str,
        classification: IntentClassification,
        context_str: str
    ) -> RouterExecutionResult:
        """Handle single-agent planning tasks."""
        if self.supervisor:
            agent_id = classification.selected_agents[0] if classification.selected_agents else None
            plan = self.supervisor.plan_with_agents(user_query, request_id=request_id, selected_agent_id=agent_id)
        elif self.intent_engine:
            plan = self.intent_engine.generate_plan(user_query, request_id=request_id, context_str=context_str)
        else:
            raise RuntimeError("Neither Supervisor nor IntentEngine is configured for Single Agent Task.")

        # Prepare plan (validates against registry, policy, path jail, and calculates plan hash)
        if self.executor:
            self.executor.prepare_plan(plan)

        summary_text = (
            f"Generated TaskPlan '{plan.plan_id}' with {len(plan.steps)} steps (Risk: {plan.risk_level.value}, "
            f"Status: {plan.status.value})."
        )

        if self.context:
            self.context.record_interaction(user_query, summary_text, memory_type="TASK_HISTORY")

        return RouterExecutionResult(
            request_id=request_id,
            user_query=user_query,
            intent_type=IntentType.SINGLE_AGENT_TASK,
            classification=classification,
            plan=plan,
            response_text=summary_text,
            success=True
        )

    def _handle_multi_agent_workflow(
        self,
        request_id: str,
        user_query: str,
        classification: IntentClassification,
        context_str: str
    ) -> RouterExecutionResult:
        """Handle multi-agent workflow orchestration and proposal merging."""
        if not self.supervisor:
            raise RuntimeError("Supervisor is required for Multi-Agent Workflow.")

        task, plan = self.supervisor.plan_with_multiple_agents(
            user_query,
            request_id=request_id,
            selected_agent_ids=classification.selected_agents if classification.selected_agents else None
        )
        
        if self.executor:
            self.executor.prepare_plan(plan)

        summary_text = (
            f"Coordinated {len(task.selected_agents)} agents ({', '.join(task.selected_agents)}) into unified "
            f"TaskPlan '{plan.plan_id}' with {len(plan.steps)} steps (Risk: {plan.risk_level.value}, "
            f"Status: {plan.status.value})."
        )

        if self.context:
            self.context.record_interaction(user_query, summary_text, memory_type="PROJECT_CONTEXT")

        return RouterExecutionResult(
            request_id=request_id,
            user_query=user_query,
            intent_type=IntentType.MULTI_AGENT_WORKFLOW,
            classification=classification,
            plan=plan,
            workflow={
                "selected_agents": task.selected_agents,
                "proposals": [p.model_dump() for p in task.proposals],
                "merged_objective": task.merged_objective
            },
            response_text=summary_text,
            success=True
        )
