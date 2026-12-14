import time
import pytest
from fastapi.testclient import TestClient
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.api.server import app, agent_registry, supervisor, db_manager
from src.agents.models import AgentProposal
from src.agents.coding import CodingAgent
from src.agents.system import SystemAgent

client = TestClient(app)

@pytest.fixture(autouse=True)
def clean_db():
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM executions")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM memory_items")

def test_agent_registry_selection_and_listing():
    # Listing agents
    agents = agent_registry.list_agents()
    assert len(agents) == 3
    
    agent_ids = [a.agent_id for a in agents]
    assert "coding_agent" in agent_ids
    assert "system_agent" in agent_ids
    assert "research_agent" in agent_ids

    # Query matching codingagent
    a_coding = agent_registry.select_agent_for_objective("Create a python src structure")
    assert a_coding is not None
    assert a_coding.agent_id == "coding_agent"

    # Query matching systemagent
    a_system = agent_registry.select_agent_for_objective("Show CPU and memory usage")
    assert a_system is not None
    assert a_system.agent_id == "system_agent"

    # No suitable agent
    a_none = agent_registry.select_agent_for_objective("arbitrary text matching nothing")
    assert a_none is None

def test_agent_proposals_and_schema_validation():
    # Coding agent proposal
    a_coding = agent_registry.get_agent("coding_agent")
    proposal = a_coding.propose_action("Create project", "No context")
    assert isinstance(proposal, AgentProposal)
    assert proposal.agent_id == "coding_agent"
    
    # System agent proposal
    a_system = agent_registry.get_agent("system_agent")
    proposal_sys = a_system.propose_action("Check CPU", "No context")
    assert isinstance(proposal_sys, AgentProposal)
    assert proposal_sys.agent_id == "system_agent"

def test_supervisor_planning_flow_and_events():
    plan = supervisor.plan_with_agents("Create a java project structure")
    assert plan.plan_id is not None
    assert plan.objective == "Create Java project structure"
    
    # Check event logs
    events = db_manager.execute_read("SELECT event_type FROM events")
    event_types = [e["event_type"] for e in events]
    assert "AGENT_SELECTED" in event_types
    assert "AGENT_STARTED" in event_types
    assert "AGENT_PROPOSAL_CREATED" in event_types
    assert "AGENT_COMPLETED" in event_types

def test_supervisor_timeout_handling():
    # Mock propose_action to sleep
    old_propose = agent_registry.get_agent("coding_agent").propose_action
    
    def slow_propose(obj, ctx):
        time.sleep(0.1)
        return old_propose(obj, ctx)
        
    agent_registry.get_agent("coding_agent").propose_action = slow_propose
    
    old_timeout = supervisor.default_timeout
    supervisor.default_timeout = 0.001
    
    try:
        with pytest.raises(TimeoutError, match="timed out"):
            supervisor.plan_with_agents("Create a java project structure")
            
        # Assert AGENT_TIMEOUT event logged
        events = db_manager.execute_read("SELECT event_type FROM events WHERE event_type = 'AGENT_TIMEOUT'")
        assert len(events) > 0
    finally:
        supervisor.default_timeout = old_timeout
        agent_registry.get_agent("coding_agent").propose_action = old_propose

def test_api_endpoints_for_agents():
    # List agents
    res = client.get("/api/agents")
    assert res.status_code == 200
    assert len(res.json()) == 3
    
    # Retrieve single agent
    res_single = client.get("/api/agent/coding_agent")
    assert res_single.status_code == 200
    assert res_single.json()["name"] == "Coding Agent"
    
    # Non-existent agent
    res_none = client.get("/api/agent/admin_agent")
    assert res_none.status_code == 404
    assert res_none.json()["detail"]["category"] == "AGENT_NOT_FOUND"

    # Agent planning route
    res_plan = client.post("/api/agent/plan", json={"query": "Create a java project structure"})
    assert res_plan.status_code == 200
    assert "plan_id" in res_plan.json()

    # No suitable agent planning error
    res_err = client.post("/api/agent/plan", json={"query": "arbitrary query"})
    assert res_err.status_code == 400
    assert res_err.json()["detail"]["category"] == "NO_SUITABLE_AGENT"
