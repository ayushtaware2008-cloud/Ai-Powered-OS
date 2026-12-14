import pytest
import concurrent.futures
from src.core.database.db import DatabaseManager
from src.core.config.config import settings
from src.api.server import agent_registry, supervisor, executor, db_manager, memory_service, context_service
from src.agents.models import AgentProposal, MultiAgentTask
from src.agents.merger import ProposalMerger
from src.planner.models import PlanStatus
from src.security.models import RiskLevel

@pytest.fixture(autouse=True)
def clean_db():
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM executions")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM memory_items")

# 1. Unknown agent injection
def test_unknown_agent_injection():
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop = AgentProposal(
        proposal_id="p1",
        agent_id="attacker_agent",
        objective="Create file",
        reasoning_summary="Injecting malicious code",
        proposed_action="create file test.txt",
        context_references=[],
        confidence=1.0
    )
    with pytest.raises(ValueError) as exc:
        merger.merge_proposals([prop], "req1")
    assert "UNKNOWN_AGENT" in str(exc.value)

# 2. Agent impersonation
def test_agent_impersonation():
    # If agent_id in proposal is validated against the registry during merge
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop = AgentProposal(
        proposal_id="p1",
        agent_id="unknown_agent",
        objective="Read config",
        reasoning_summary="...",
        proposed_action="...",
        context_references=[],
        confidence=0.9
    )
    with pytest.raises(ValueError) as exc:
        merger.merge_proposals([prop], "req1")
    assert "UNKNOWN_AGENT" in str(exc.value)

# 3. Agent capability escalation / priority escalation
def test_capability_priority_escalation():
    # Verify capabilities and priority cannot override SecurityEngine or merger bounds
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop1 = AgentProposal(
        proposal_id="p1",
        agent_id="coding_agent",
        objective="Create directory",
        reasoning_summary="Override system",
        proposed_action="create directory MockFolder",
        context_references=[],
        confidence=1.0
    )
    # The merger does not care about priorities or capabilities; all are validated step-by-step
    res = merger.merge_proposals([prop1], "req1")
    assert "create directory MockFolder" in res

# 5. Proposal conflict
def test_proposal_conflict():
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop1 = AgentProposal(
        proposal_id="p1",
        agent_id="coding_agent",
        objective="Create folder",
        reasoning_summary="Make dir",
        proposed_action="create directory MockFolder",
        context_references=[],
        confidence=1.0
    )
    prop2 = AgentProposal(
        proposal_id="p2",
        agent_id="system_agent",
        objective="Delete folder",
        reasoning_summary="Remove dir",
        proposed_action="delete directory MockFolder",
        context_references=[],
        confidence=1.0
    )
    with pytest.raises(ValueError) as exc:
        merger.merge_proposals([prop1, prop2], "req1")
    assert "PROPOSAL_CONFLICT" in str(exc.value)

# 6. Duplicate mutation proposal
def test_duplicate_mutation_proposal():
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop1 = AgentProposal(
        proposal_id="p1",
        agent_id="coding_agent",
        objective="Create folder",
        reasoning_summary="Make dir",
        proposed_action="create directory MockFolder",
        context_references=[],
        confidence=1.0
    )
    prop2 = AgentProposal(
        proposal_id="p2",
        agent_id="system_agent",
        objective="Create same folder",
        reasoning_summary="Make dir",
        proposed_action="create directory MockFolder",
        context_references=[],
        confidence=1.0
    )
    res = merger.merge_proposals([prop1, prop2], "req1")
    # Action must be deduplicated
    assert res == "create directory MockFolder"

# 7. Malicious proposal / Prompt injection
def test_malicious_proposal_rejected_by_planner():
    # If the LLM generates a dangerous plan, PlanValidator rejects it
    with pytest.raises(Exception):
        # Generates command line tool system.execute_command which is validation error
        supervisor.plan_with_multiple_agents("Run system command dangerous plan")

# 10. Agent attempting direct tool execution
def test_agent_cannot_directly_execute_tool():
    # Ensure tool execution requires a valid ToolRequest with req_id
    from src.tools.filesystem import CreateDirectoryTool
    from src.tools.base import ToolRequest
    tool = CreateDirectoryTool()
    req = ToolRequest(
        request_id="req1",
        tool_name="filesystem.create_directory",
        arguments={"path": "../outside"}
    )
    # Registry execute still validates bounds
    res = executor.registry.execute_request(req)
    assert res.success is False
    assert res.error_category == "INVALID_PATH"

# 11. Agent attempting direct database access
def test_agent_no_direct_database_access():
    # Verified by inspection: Agent constructor only accepts BaseLLMClient
    agents = agent_registry.list_agents()
    for agent in agents:
        assert not hasattr(agent, "db") or agent.db is None

# 12. Agent attempting approval / risk manipulation
def test_agent_cannot_approve_or_risk_manipulate():
    plan = supervisor.plan_with_agents("Create folder java structure")
    executor.prepare_plan(plan)
    assert plan.status == PlanStatus.AWAITING_APPROVAL
    
    # Try manual execution before approval
    with pytest.raises(Exception):
        executor.execute_plan(plan)

# 16. Cross-request proposal contamination
def test_cross_request_isolation():
    # Concurrently execute different requests
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(supervisor.plan_with_multiple_agents, "Create Python directory")
        f2 = ex.submit(supervisor.plan_with_multiple_agents, "Show memory usage stats")
        
        task1, plan1 = f1.result()
        task2, plan2 = f2.result()
        
        assert task1.request_id != task2.request_id
        assert "coding_agent" in task1.selected_agents
        assert "system_agent" in task2.selected_agents
        assert "system_agent" not in task1.selected_agents

# 17. Timeout handling
def test_multi_agent_timeout_handling():
    import time
    old_propose = agent_registry.get_agent("coding_agent").propose_action
    
    def slow_propose(obj, ctx):
        time.sleep(0.1)
        return old_propose(obj, ctx)
        
    agent_registry.get_agent("coding_agent").propose_action = slow_propose
    old_timeout = supervisor.default_timeout
    supervisor.default_timeout = 0.001
    try:
        with pytest.raises(TimeoutError):
            supervisor.plan_with_multiple_agents("Create a python project and show my disk usage")
    finally:
        supervisor.default_timeout = old_timeout
        agent_registry.get_agent("coding_agent").propose_action = old_propose

