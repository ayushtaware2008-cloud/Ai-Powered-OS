from typing import List
from src.agents.base import BaseAgent
from src.agents.models import AgentProposal
from src.ai.llm.base import BaseLLMClient

class CodingAgent(BaseAgent):
    def __init__(self, llm_client: BaseLLMClient):
        super().__init__(
            agent_id="coding_agent",
            name="Coding Agent",
            description="Specializes in software development, directory structures, and codebase analysis.",
            capabilities=["project_structure", "source_files", "project_analysis"],
            allowed_task_categories=["coding", "refactoring", "documentation"],
            version="1.0.0"
        )
        self.llm = llm_client

    def propose_action(self, objective: str, context: str) -> AgentProposal:
        """Propose directory/file operations using the LLM provider."""
        system_instruction = (
            "You are the AIOS Coding Agent. Your role is to propose project structures or modifications "
            "based on the user's objective and context. You must never execute tasks directly. "
            "You can propose the following mutating actions: "
            "1. 'filesystem.create_directory' (LOW risk, create workspace directory)\n"
            "2. 'filesystem.create_text_file' (LOW risk, write content to a workspace file)\n"
            "3. 'filesystem.delete_file' (MEDIUM risk, quarantine delete a workspace file)\n"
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
            # Ensure properties are anchored to the agent's ID
            proposal.agent_id = self.agent_id
            proposal.objective = objective
            return proposal
        except Exception as e:
            # Fallback proposal on LLM error
            return AgentProposal(
                agent_id=self.agent_id,
                objective=objective,
                reasoning_summary="Fallback coding proposal generated due to generation failure.",
                proposed_action=f"Create a standard structure matching: {objective}",
                context_references=[],
                confidence=0.5
            )
