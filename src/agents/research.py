from typing import List
import uuid
from src.agents.base import BaseAgent
from src.agents.models import AgentProposal
from src.ai.llm.base import BaseLLMClient

class ResearchAgent(BaseAgent):
    def __init__(self, llm_client: BaseLLMClient):
        super().__init__(
            agent_id="research_agent",
            name="Research Agent",
            description="Specializes in analyzing project context, requirements, documentation, and logic verification.",
            capabilities=["context_analysis", "requirements_gathering", "documentation_research"],
            allowed_task_categories=["research", "analysis", "documentation"],
            version="1.0.0"
        )
        self.llm = llm_client

    def propose_action(self, objective: str, context: str) -> AgentProposal:
        """Propose research and analysis operations based on requirements and context."""
        system_instruction = (
            "You are the AIOS Research Agent. Your role is to analyze project context, "
            "determine requirements, analyze documentation, and propose plan actions. "
            "You must never execute tasks directly. "
            "Provide your plan proposal structured as an AgentProposal."
        )
        
        prompt = (
            f"System Instruction:\n{system_instruction}\n\n"
            f"Context Data:\n{context}\n\n"
            f"User Objective:\n{objective}\n\n"
            f"Please generate a proposal for the Planner."
        )

        try:
            proposal = self.llm.generate_structured(prompt, AgentProposal)
            proposal.proposal_id = f"PROP-{uuid.uuid4().hex[:8].upper()}"
            proposal.agent_id = self.agent_id
            proposal.objective = objective
            return proposal
        except Exception as e:
            # Fallback proposal on LLM error
            return AgentProposal(
                proposal_id=f"PROP-{uuid.uuid4().hex[:8].upper()}",
                agent_id=self.agent_id,
                objective=objective,
                reasoning_summary="Fallback research proposal generated due to generation failure.",
                proposed_action=f"Analyze requirements for: {objective}",
                context_references=[],
                confidence=0.5
            )
