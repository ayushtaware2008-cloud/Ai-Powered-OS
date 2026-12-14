import pytest
from fastapi.testclient import TestClient
from src.api.server import app, db_manager

client = TestClient(app)

PAGES = [
    "/",
    "/agents",
    "/memory",
    "/plans",
    "/activity",
    "/security",
    "/settings/appearance"
]

def test_all_seven_page_routes_accessible():
    """Verify all 7 separate page routes are directly accessible and return 200 OK without 404."""
    for route in PAGES:
        res = client.get(route)
        assert res.status_code == 200, f"Route {route} returned status {res.status_code}"
        html = res.text
        assert "<!DOCTYPE html>" in html
        assert "AIOS — Developer Web Dashboard" in html

def test_multipage_html_contains_all_page_views():
    """Verify HTML contains all 7 dedicated page sections and sidebar links."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text

    # 7 page views
    expected_views = [
        "page-overview",
        "page-agents",
        "page-memory",
        "page-plans",
        "page-activity",
        "page-security",
        "page-settings-appearance"
    ]
    for view_id in expected_views:
        assert f'id="{view_id}"' in html, f"Missing page view: {view_id}"

    # Sidebar data-page attributes
    for route in PAGES:
        assert f'data-page="{route}"' in html, f"Missing sidebar item for {route}"

def test_backend_api_agents():
    """Verify /api/agents provides valid registered agents for the Agents page."""
    res = client.get("/api/agents")
    assert res.status_code == 200
    agents = res.json()
    assert isinstance(agents, list)
    assert len(agents) >= 3
    agent_ids = [a["agent_id"] for a in agents]
    assert "coding_agent" in agent_ids
    assert "system_agent" in agent_ids
    assert "research_agent" in agent_ids

    # Agent details endpoint
    res_detail = client.get("/api/agent/coding_agent")
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert detail["agent_id"] == "coding_agent"
    assert "capabilities" in detail

def test_backend_api_memory_lifecycle():
    """Verify memory browsing, creation, and deletion endpoints for the Memory page."""
    # Create memory item
    create_payload = {
        "memory_type": "PROJECT_CONTEXT",
        "content": "Test context memory entry for multipage verification",
        "source": "USER_PROVIDED"
    }
    res_create = client.post("/api/memory", json=create_payload)
    assert res_create.status_code == 200
    created = res_create.json()
    memory_id = created["memory_id"]

    # Retrieve memory items
    res_list = client.get("/api/memory")
    assert res_list.status_code == 200
    items = res_list.json()
    assert any(m["memory_id"] == memory_id for m in items)

    # Search memory
    res_search = client.get("/api/memory/search?query=multipage")
    assert res_search.status_code == 200

    # Delete memory item
    res_del = client.delete(f"/api/memory/{memory_id}")
    assert res_del.status_code == 200

def test_backend_api_plans_and_filtering():
    """Verify /api/plans endpoint supports retrieval and status filtering for the Plans page."""
    res_all = client.get("/api/plans")
    assert res_all.status_code == 200
    plans = res_all.json()
    assert isinstance(plans, list)

    # Test filtering by status
    res_awaiting = client.get("/api/plans?status=AWAITING_APPROVAL")
    assert res_awaiting.status_code == 200
    filtered = res_awaiting.json()
    assert isinstance(filtered, list)
    for p in filtered:
        assert p["status"] == "AWAITING_APPROVAL"

def test_backend_api_events_and_filtering():
    """Verify /api/events endpoint supports limit and event_type filtering for the Activity page."""
    res = client.get("/api/events?limit=10")
    assert res.status_code == 200
    events = res.json()
    assert isinstance(events, list)

    res_filtered = client.get("/api/events?event_type=AGENT_SELECTED")
    assert res_filtered.status_code == 200

def test_backend_api_security_status():
    """Verify /api/security/status delivers security policy without leaking sensitive secrets."""
    res = client.get("/api/security/status")
    assert res.status_code == 200
    sec = res.json()
    assert sec["status"] == "ACTIVE"
    assert "max_allowed_risk" in sec
    assert sec["require_user_approval"] is True
    assert "allowed_permissions" in sec
    assert "tools" in sec
    assert sec["monitored_tools_count"] > 0
    assert "recent_security_events" in sec

    # Ensure no secrets or API keys leaked (match sk- at word boundary so task-xxxx IDs don't false-positive)
    import re
    text_data = str(sec).lower()
    assert not re.search(r"\bsk-", text_data)
    for secret_key in ("bearer", "password", "api_key", "secret_key"):
        assert secret_key not in text_data

    # Mutating LOW-risk filesystem tools must accurately report read_only=False and requires_approval=True
    tools_by_name = {t["name"]: t for t in sec["tools"]}
    for mut_tool in ("filesystem.create_directory", "filesystem.create_text_file"):
        assert tools_by_name[mut_tool]["read_only"] is False
        assert tools_by_name[mut_tool]["requires_approval"] is True

def test_overview_telemetry_and_result_markup():
    """Verify Overview HTML includes inline task result panel and correct health metric unwrapping."""
    html = client.get("/").text
    assert 'id="overview-task-result"' in html
    assert "metrics.cpu_percent" in html
    assert "m.updated_at || m.created_at" in html
    assert "startTelemetryAutoRefresh" in html
    assert 'id="nav-system-status-text"' in html
    assert ".hidden {\n            display: none !important;\n        }" in html or ".hidden { display: none !important; }" in html
    assert 'id="drawer-execution-live"' in html
    assert "formatStepOutcome" in html
    assert "skip-link" in html
    assert "focus-visible" in html
    assert "prefers-reduced-motion: reduce" in html
    assert "tabular-nums" in html
    assert "openModalDialog" in html
    assert 'aria-label="Close plan details"' in html
    assert 'id="toast-container" role="status"' in html

def test_theme_switcher_persists_across_pages():
    """Verify that all 5 themes can be selected and persist consistently across all pages."""
    themes = ["classic", "futuristic", "minimal", "command-center", "workspace"]
    for tpl in themes:
        # Set preference
        p_res = client.post("/api/preferences", json={"template": tpl})
        assert p_res.status_code == 200
        assert p_res.json()["template"] == tpl

        # Query preference
        g_res = client.get("/api/preferences")
        assert g_res.status_code == 200
        assert g_res.json()["template"] == tpl

        # Every page returns the shell that applies body.tpl-{tpl}
        for page in ["/", "/agents", "/plans", "/settings/appearance"]:
            page_res = client.get(page)
            assert page_res.status_code == 200
            assert f"body.tpl-{tpl}" in page_res.text
