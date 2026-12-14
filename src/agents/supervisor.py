import time
import uuid
import json
import concurrent.futures
from typing import Dict, Any, Optional, Tuple, List
from src.core.database.db import DatabaseManager
from src.core.logging.logger import logger
from src.agents.registry import AgentRegistry
from src.agents.models import AgentProposal, MultiAgentTask
from src.agents.merger import ProposalMerger
from src.memory.context import ContextService
from src.intent.engine import IntentEngine
from src.planner.models import TaskPlan
from src.planner.validator import PlanValidator

class AIOSSupervisor:
    def __init__(
        self,
        registry: AgentRegistry,
        context_service: ContextService,
        intent_engine: IntentEngine,
        db_manager: DatabaseManager,
        default_timeout_seconds: float = 15.0
    ):
        self.registry = registry
        self.context = context_service
        self.intent = intent_engine
        self.db = db_manager
        self.default_timeout = default_timeout_seconds

    def log_agent_event(
        self,
        event_type: str,
        request_id: str,
        agent_id: str,
        plan_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Helper to append an entry to the append-only events database."""
        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()
        metadata_str = json.dumps(metadata or {})
        
        self.db.execute_write(
            """
            INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, request_id, plan_id, None, None, event_type, now, metadata_str)
        )

    def plan_with_agents(
        self, 
        objective: str, 
        request_id: Optional[str] = None,
        selected_agent_id: Optional[str] = None
    ) -> TaskPlan:
        """Coordinate agent selection, context compilation, proposal, and planner invocation."""
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        
        # 1. Select Agent
        agent = self.registry.get_agent(selected_agent_id) if selected_agent_id else self.registry.select_agent_for_objective(objective)
        if not agent:
            self.log_agent_event("AGENT_FAILED", req_id, "unknown", metadata={"error": "NO_SUITABLE_AGENT"})
            raise ValueError("NO_SUITABLE_AGENT")
            
        self.log_agent_event("AGENT_SELECTED", req_id, agent.agent_id, metadata={"objective": objective})
        self.log_agent_event("AGENT_STARTED", req_id, agent.agent_id)
        
        # 2. Get Context
        context_str = self.context.build_context(objective)
        
        # 3. Delegate proposal to Selected Agent under timeout bounds
        proposal: Optional[AgentProposal] = None
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(agent.propose_action, objective, context_str)
                proposal = future.result(timeout=self.default_timeout)
        except concurrent.futures.TimeoutError:
            self.log_agent_event("AGENT_TIMEOUT", req_id, agent.agent_id)
            self.log_agent_event("AGENT_FAILED", req_id, agent.agent_id, metadata={"error": "Agent execution timed out."})
            logger.error(f"[{req_id}] Agent '{agent.agent_id}' execution timed out after {self.default_timeout} seconds.")
            raise TimeoutError(f"Agent '{agent.agent_id}' proposal generation timed out.")
        except Exception as e:
            self.log_agent_event("AGENT_FAILED", req_id, agent.agent_id, metadata={"error": str(e)})
            logger.error(f"[{req_id}] Agent '{agent.agent_id}' failed: {str(e)}")
            raise e

        # Validate proposal properties
        if not proposal or not isinstance(proposal, AgentProposal):
            self.log_agent_event("AGENT_FAILED", req_id, agent.agent_id, metadata={"error": "Invalid proposal format."})
            raise ValueError("Invalid proposal returned from agent.")

        proposal.proposal_id = proposal.proposal_id or f"PROP-{uuid.uuid4().hex[:8].upper()}"

        self.log_agent_event(
            "AGENT_PROPOSAL_CREATED",
            req_id,
            agent.agent_id,
            metadata={
                "reasoning_summary": proposal.reasoning_summary,
                "proposed_action": proposal.proposed_action
            }
        )
        self.log_agent_event("AGENT_COMPLETED", req_id, agent.agent_id)
        
        # 4. Feed agent proposal action into existing Planner/IntentEngine
        logger.info(f"[{req_id}] Agent '{agent.agent_id}' proposed action: '{proposal.proposed_action}'")
        
        plan = self.intent.generate_plan(proposal.proposed_action, request_id=req_id, context_str=context_str)
        validator = PlanValidator(self.intent.tool_registry, self.intent.tool_registry.security_engine)
        validator.validate(plan)
        return plan

    def plan_with_multiple_agents(
        self,
        objective: str,
        request_id: Optional[str] = None,
        selected_agent_ids: Optional[List[str]] = None
    ) -> Tuple[MultiAgentTask, TaskPlan]:
        """Orchestrate multiple agents concurrently, merge proposals, and generate a task plan."""
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        self.log_agent_event("MULTI_AGENT_STARTED", req_id, "supervisor", metadata={"objective": objective})

        # Loop prevention and limits
        max_agents = 5
        
        # 1. Select Agents
        agents = []
        if selected_agent_ids:
            for a_id in selected_agent_ids:
                ag = self.registry.get_agent(a_id)
                if ag and ag not in agents:
                    agents.append(ag)
        
        if not agents:
            agents = self.registry.select_agents_for_objective(objective)

        if not agents:
            self.log_agent_event("AGENT_FAILED", req_id, "unknown", metadata={"error": "NO_SUITABLE_AGENT"})
            raise ValueError("NO_SUITABLE_AGENT")

        if len(agents) > max_agents:
            agents = agents[:max_agents]

        selected_agent_ids = [a.agent_id for a in agents]
        for a in agents:
            self.log_agent_event("AGENT_SELECTED", req_id, a.agent_id, metadata={"agent_id": a.agent_id, "objective": objective})

        # 2. Parallel Proposal Generation
        proposals: List[AgentProposal] = []
        context_str = self.context.build_context(objective)

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(agents)) as executor:
            futures = {}
            for a in agents:
                self.log_agent_event("AGENT_STARTED", req_id, a.agent_id)
                futures[executor.submit(a.propose_action, objective, context_str)] = a

            done, not_done = concurrent.futures.wait(futures.keys(), timeout=self.default_timeout)

            if not_done:
                for f in not_done:
                    a = futures[f]
                    self.log_agent_event("AGENT_TIMEOUT", req_id, a.agent_id)
                    self.log_agent_event("AGENT_FAILED", req_id, a.agent_id, metadata={"error": "Timeout"})
                raise TimeoutError("Agent execution timed out.")

            for f in done:
                a = futures[f]
                try:
                    prop = f.result()
                    if prop and isinstance(prop, AgentProposal):
                        prop.proposal_id = prop.proposal_id or f"PROP-{uuid.uuid4().hex[:8].upper()}"
                        proposals.append(prop)
                        self.log_agent_event("AGENT_COMPLETED", req_id, a.agent_id)
                        self.log_agent_event(
                            "PROPOSAL_CREATED",
                            req_id,
                            a.agent_id,
                            metadata={
                                "proposal_id": prop.proposal_id,
                                "proposed_action": prop.proposed_action
                            }
                        )
                    else:
                        self.log_agent_event("AGENT_FAILED", req_id, a.agent_id, metadata={"error": "Invalid proposal format."})
                        raise ValueError("Invalid proposal returned from agent.")
                except Exception as e:
                    self.log_agent_event("AGENT_FAILED", req_id, a.agent_id, metadata={"error": str(e)})
                    raise e

        # 3. Merger Validation & Consolidation
        all_registered_agent_ids = [a.agent_id for a in self.registry.list_agents()]
        merger = ProposalMerger(all_registered_agent_ids)
        try:
            merged_objective = merger.merge_proposals(proposals, req_id)
            self.log_agent_event("PROPOSAL_MERGED", req_id, "merger", metadata={"merged_objective": merged_objective})
        except ValueError as ve:
            if str(ve) == "PROPOSAL_CONFLICT":
                self.log_agent_event("PROPOSAL_CONFLICT", req_id, "merger")
            raise ve

        # 4. Generate Task Plan from merged objective
        plan = self.intent.generate_plan(merged_objective, request_id=req_id, context_str=context_str)
        plan.objective = objective
        validator = PlanValidator(self.intent.tool_registry, self.intent.tool_registry.security_engine)
        validator.validate(plan)
        self.log_agent_event("PLAN_CREATED", req_id, "supervisor", plan_id=plan.plan_id)

        task = MultiAgentTask(
            request_id=req_id,
            objective=objective,
            selected_agents=selected_agent_ids,
            proposals=proposals,
            merged_objective=merged_objective,
            status="COMPLETED"
        )

        return task, plan

