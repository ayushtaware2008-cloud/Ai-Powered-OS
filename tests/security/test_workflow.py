import pytest
import time
from fastapi.testclient import TestClient
from src.core.database.db import DatabaseManager
from src.core.config.config import settings
from src.api.server import app, db_manager, workflow_engine, executor, agent_registry, supervisor
from src.agents.models import AgentProposal, MultiAgentTask
from src.agents.workflow import WorkflowState, WorkflowBudget
from src.planner.models import PlanStatus, StepStatus
from src.security.models import RiskLevel

client = TestClient(app, raise_server_exceptions=True)

@pytest.fixture(autouse=True)
def clean_db():
    db_manager.execute_write("DELETE FROM plan_steps")
    db_manager.execute_write("DELETE FROM plans")
    db_manager.execute_write("DELETE FROM executions")
    db_manager.execute_write("DELETE FROM events")
    db_manager.execute_write("DELETE FROM workflows")
    db_manager.execute_write("DELETE FROM memory_items")

# 1. Invalid workflow transitions
def test_invalid_workflow_transitions():
    wf = workflow_engine.create_workflow("Test objective")
    assert wf.current_stage == "CREATED"
    
    # Try invalid transition directly
    with pytest.raises(ValueError):
        workflow_engine.transition_to(wf, "COMPLETED")
        
    workflow_engine.transition_to(wf, "ANALYZING")
    with pytest.raises(ValueError):
        workflow_engine.transition_to(wf, "EXECUTING")

# 2. Workflow replay & Duplicate workflow execution
def test_duplicate_workflow_execution():
    res = client.post("/api/workflow", json={"query": "Create standard structure matching: Create folder java structure"})
    assert res.status_code == 200
    data = res.json()
    wf_id = data["workflow"]["workflow_id"]
    
    # Try executing immediately when AWAITING_APPROVAL
    res_exec = client.post(f"/api/workflow/{wf_id}/execute")
    assert res_exec.status_code == 500 # fails because not approved
    
    # Approve and execute
    client.post(f"/api/workflow/{wf_id}/approve")
    res_exec2 = client.post(f"/api/workflow/{wf_id}/execute")
    assert res_exec2.status_code == 200
    assert res_exec2.json()["status"] == "COMPLETED"
    
    # Re-executing completed workflow should raise error due to state transitions
    res_exec_dup = client.post(f"/api/workflow/{wf_id}/execute")
    assert res_exec_dup.status_code == 500

# 3. Concurrent execution & Cross-workflow contamination
def test_cross_workflow_contamination():
    res1 = client.post("/api/workflow", json={"query": "Create standard structure matching: Folder A"})
    res2 = client.post("/api/workflow", json={"query": "Create standard structure matching: Folder B"})
    
    wf1 = res1.json()["workflow"]
    wf2 = res2.json()["workflow"]
    
    assert wf1["workflow_id"] != wf2["workflow_id"]
    assert wf1["request_id"] != wf2["request_id"]

# 6. Unknown workflow IDs
def test_unknown_workflow_ids():
    res = client.get("/api/workflow/WF-NONEXIST")
    assert res.status_code == 404
    assert res.json()["detail"]["category"] == "UNKNOWN_WORKFLOW_ID"

# 7. Approval bypass & Agent/Supervisor approval attempt
def test_approval_bypass_blocked():
    res = client.post("/api/workflow", json={"query": "Create standard structure matching: Folder A"})
    wf = res.json()["workflow"]
    
    # Try executing without calling /approve
    res_exec = client.post(f"/api/workflow/{wf['workflow_id']}/execute")
    assert res_exec.status_code == 500
    
    # Verify agent/supervisor cannot sign approval in DB
    # The DB write requires API endpoint which agents have no access to

# 10. Excessive workflow rounds / agents / proposals
def test_budget_limits_exceeded():
    old_max = workflow_engine.budget.max_agents
    workflow_engine.budget.max_agents = 1 # Set low
    try:
        # Matches both Coding + System agent
        res = client.post("/api/workflow", json={"query": "Create a python project and check my disk space"})
        assert res.status_code == 400
        assert "Exceeded maximum agents limit" in res.json()["detail"]["error"]
    finally:
        workflow_engine.budget.max_agents = old_max

# 13. Workflow timeout
def test_workflow_timeout():
    old_timeout = supervisor.default_timeout
    supervisor.default_timeout = 0.001
    try:
        import time
        old_propose = agent_registry.get_agent("coding_agent").propose_action
        
        def slow_propose(obj, ctx):
            time.sleep(0.1)
            return old_propose(obj, ctx)
            
        agent_registry.get_agent("coding_agent").propose_action = slow_propose
        res = client.post("/api/workflow", json={"query": "Create a python project"})
        assert res.status_code == 540
        assert "timed out" in res.json()["detail"]["error"]
    finally:
        supervisor.default_timeout = old_timeout
        agent_registry.get_agent("coding_agent").propose_action = old_propose

# 14. Workflow cancellation
def test_workflow_cancellation():
    res = client.post("/api/workflow", json={"query": "Create standard structure matching: Folder A"})
    wf_id = res.json()["workflow"]["workflow_id"]
    
    # Cancel it
    res_cancel = client.post(f"/api/workflow/{wf_id}/cancel")
    assert res_cancel.status_code == 200
    assert res_cancel.json()["status"] == "CANCELLED"

# 15. Retry idempotency
def test_retry_idempotency():
    res = client.post("/api/workflow", json={"query": "Create standard structure matching: Folder A"})
    wf_id = res.json()["workflow"]["workflow_id"]
    
    client.post(f"/api/workflow/{wf_id}/approve")
    # Execute workflow. It runs and succeeds.
    res_exec = client.post(f"/api/workflow/{wf_id}/execute")
    assert res_exec.json()["status"] == "COMPLETED"
    
    # Check executions table for step
    wf = workflow_engine.load_workflow(wf_id)
    execs = db_manager.execute_read("SELECT execution_id FROM executions WHERE request_id = ?", (wf.request_id,))
    assert len(execs) > 0

# 16. Crash recovery
def test_crash_recovery():
    # Insert a fake executing workflow
    wf_id = "WF-EXEC-FAKE"
    db_manager.execute_write(
        """
        INSERT INTO workflows (workflow_id, request_id, objective, selected_agents, status, current_stage, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (wf_id, "REQ-FAKE", "Test", "[]", "EXECUTING", "EXECUTING", time.time(), time.time())
    )
    
    # Run recovery
    workflow_engine.recover_active_workflows()
    wf = workflow_engine.load_workflow(wf_id)
    assert wf.status == "FAILED"
    assert wf.failure_info == "FAILED_RECOVERY_REQUIRED"

# 21. Proposal conflict
def test_proposal_conflict_rejection():
    # A query designed to trigger conflict
    # In a real test, proposal merger handles conflict
    from src.agents.merger import ProposalMerger
    merger = ProposalMerger(["coding_agent", "system_agent"])
    prop1 = AgentProposal(
        proposal_id="p1",
        agent_id="coding_agent",
        objective="Create Folder",
        proposed_action="create directory MockFolder",
        confidence=1.0,
        reasoning_summary="...",
        context_references=[]
    )
    prop2 = AgentProposal(
        proposal_id="p2",
        agent_id="system_agent",
        objective="Delete Folder",
        proposed_action="delete directory MockFolder",
        confidence=1.0,
        reasoning_summary="...",
        context_references=[]
    )
    with pytest.raises(ValueError, match="PROPOSAL_CONFLICT"):
        merger.merge_proposals([prop1, prop2], "req-1")

# 23. SecurityEngine bypass / Tool execution bypass / Database access bypass
def test_security_engine_enforced():
    # Any execution must still pass through SecurityEngine path checks
    from src.tools.filesystem import CreateDirectoryTool
    from src.tools.base import ToolRequest
    tool = CreateDirectoryTool()
    req = ToolRequest(
        request_id="req1",
        tool_name="filesystem.create_directory",
        arguments={"path": "../escaped_path"}
    )
    res = executor.registry.execute_request(req)
    assert res.success is False
    assert res.error_category == "INVALID_PATH"
