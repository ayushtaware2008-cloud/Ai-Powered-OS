from abc import ABC, abstractmethod
from typing import List
from src.agents.models import AgentProposal

class BaseAgent(ABC):
    def __init__(
        self,
        agent_id: str,
        name: str,
        description: str,
        capabilities: List[str],
        allowed_task_categories: List[str],
        version: str = "1.0.0"
    ):
        self.agent_id = agent_id
        self.name = name
        self.description = description
        self.capabilities = capabilities
        self.allowed_task_categories = allowed_task_categories
        self.version = version

    @abstractmethod
    def propose_action(self, objective: str, context: str) -> AgentProposal:
        """Analyze context and objective to generate a structured action proposal."""
        pass
