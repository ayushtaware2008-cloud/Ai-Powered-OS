from typing import List
from src.agents.base import BaseAgent
from src.agents.models import AgentProposal
from src.ai.llm.base import BaseLLMClient

class SystemAgent(BaseAgent):
    def __init__(self, llm_client: BaseLLMClient):
        super().__init__(
            agent_id="system_agent",
            name="System Agent",
            description="Specializes in system diagnostic information, CPU/memory stats, and disk audits.",
            capabilities=["system_information", "safe_application_control"],
            allowed_task_categories=["system", "diagnostics", "process_inspection"],
            version="1.0.0"
        )
        self.llm = llm_client

    def propose_action(self, objective: str, context: str) -> AgentProposal:
        """Propose system diagnostic queries using the LLM provider."""
        system_instruction = (
            "You are the AIOS System Agent. Your role is to propose diagnostic query strategies "
            "based on the user's objective and context. You must never execute tasks directly. "
            "You can propose the following read-only system tools: "
            "1. 'system.get_health' (CPU, RAM, Disk, process count, uptime overview)\n"
            "2. 'system.list_processes' (inspect active running processes, returns CPU descending list)\n"
            "3. 'system.get_process' (query metadata for specific positive integer PID)\n"
            "4. 'system.list_services' (retrieve the list of active Windows services)\n"
            "5. 'system.get_service' (inspect safe metadata of a specific service by name)\n"
            "6. 'system.list_applications' (retrieve installed applications list via registry)\n"
            "7. 'system.get_application' (inspect safe metadata for an installed application)\n"
            "8. 'system.get_cpu_info' (retrieve CPU core topology and frequency)\n"
            "9. 'system.get_memory_info' (retrieve total, available, and used RAM stats)\n"
            "10. 'system.get_disk_info' (retrieve disk drive partitions and free space stats)\n"
            "11. 'system.get_gpu_info' (retrieve safe graphics display controller details)\n"
            "12. 'system.get_hardware_summary' (retrieve combined CPU, RAM, disk, and GPU summary)\n"
            "13. 'system.list_network_interfaces' (retrieve active network adapters and IP addresses)\n"
            "14. 'system.get_network_stats' (retrieve aggregate sent/received bandwidth stats)\n"
            "You can also propose the following mutating actions:\n"
            "15. 'process.terminate' (HIGH risk, terminate a running host process by PID)\n"
            "16. 'service.restart' (HIGH risk, restart an allowlisted Windows service)\n"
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
                reasoning_summary="Fallback system proposal generated due to generation failure.",
                proposed_action=f"Inspect system properties matching: {objective}",
                context_references=[],
                confidence=0.5
            )
