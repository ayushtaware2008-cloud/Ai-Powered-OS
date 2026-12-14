from typing import Dict, List, Optional
from src.agents.base import BaseAgent

class AgentRegistry:
    def __init__(self):
        self._agents: Dict[str, BaseAgent] = {}

    def register_agent(self, agent: BaseAgent) -> None:
        """Register an agent in the system registry."""
        if agent.agent_id in self._agents:
            raise ValueError(f"Agent '{agent.agent_id}' is already registered.")
        self._agents[agent.agent_id] = agent

    def get_agent(self, agent_id: str) -> Optional[BaseAgent]:
        """Retrieve agent by unique ID."""
        return self._agents.get(agent_id)

    def list_agents(self) -> List[BaseAgent]:
        """List all registered agents."""
        return list(self._agents.values())

    def select_agents_for_objective(self, objective: str) -> List[BaseAgent]:
        """Select all appropriate agents deterministically based on objective keywords."""
        obj_lower = objective.lower()
        selected = []

        # Coding keywords
        coding_keywords = {"python", "java", "project", "code", "file", "refactor", "src", "tests", "directory", "folder", "script", "readme"}
        # System keywords
        system_keywords = {"system", "performance", "health", "cpu", "memory", "disk", "usage", "diagnostics", "application", "launch", "stat", "process", "service"}
        # Research keywords
        research_keywords = {"analyze", "report", "diagnose", "summary", "investigate", "requirements", "determine", "documentation", "research", "explain", "architect"}

        if any(kw in obj_lower for kw in coding_keywords):
            agent = self.get_agent("coding_agent")
            if agent:
                selected.append(agent)
        if any(kw in obj_lower for kw in system_keywords):
            agent = self.get_agent("system_agent")
            if agent:
                selected.append(agent)
        if any(kw in obj_lower for kw in research_keywords):
            agent = self.get_agent("research_agent")
            if agent:
                selected.append(agent)

        return selected

    def select_agent_for_objective(self, objective: str) -> Optional[BaseAgent]:
        """Select a single appropriate agent deterministically based on objective keywords."""
        agents = self.select_agents_for_objective(objective)
        return agents[0] if agents else None

