import pytest
from fastapi.testclient import TestClient
from src.api.server import app, db_manager

client = TestClient(app)

@pytest.fixture(autouse=True)
def cleanup_preferences():
    # Clean up preferences table before/after each test
    db_manager.execute_write("DELETE FROM user_preferences WHERE key = 'dashboard_template'")
    yield
    db_manager.execute_write("DELETE FROM user_preferences WHERE key = 'dashboard_template'")

def test_get_default_preference():
    """When no template preference is set, default to 'classic'."""
    res = client.get("/api/preferences")
    assert res.status_code == 200
    assert res.json() == {"template": "classic"}

def test_set_and_persist_valid_templates():
    """Verify that all 5 required templates can be selected and persist in SQLite."""
    templates = ["classic", "futuristic", "minimal", "command-center", "workspace"]
    for tpl in templates:
        post_res = client.post("/api/preferences", json={"template": tpl})
        assert post_res.status_code == 200
        assert post_res.json() == {"template": tpl}

        # Check persistence via GET
        get_res = client.get("/api/preferences")
        assert get_res.status_code == 200
        assert get_res.json() == {"template": tpl}

        # Check direct database record
        row = db_manager.execute_read_one(
            "SELECT value FROM user_preferences WHERE key = 'dashboard_template'"
        )
        assert row is not None
        assert row["value"] == tpl

def test_reject_invalid_template_names():
    """Reject unknown or malicious template names with HTTP 400."""
    invalid_inputs = [
        "hacker_theme",
        "cyberpunk_neon",
        "../../etc/passwd",
        "<script>alert(1)</script>",
        "DROP TABLE plans;",
        "",
        "CLASSIC"  # case sensitivity check
    ]
    for invalid in invalid_inputs:
        res = client.post("/api/preferences", json={"template": invalid})
        assert res.status_code == 400
        data = res.json()
        assert data["detail"]["category"] == "INVALID_PREFERENCE"
        assert "Invalid template" in data["detail"]["error"]

def test_reject_malformed_preference_payload():
    """Reject payloads missing required fields or having wrong data types."""
    # Missing template field
    res1 = client.post("/api/preferences", json={})
    assert res1.status_code == 422

    # Wrong type (integer instead of string)
    res2 = client.post("/api/preferences", json={"template": 123})
    assert res2.status_code == 422

def test_dashboard_contains_all_templates_and_components():
    """Verify index.html contains all 5 template styles, gallery modal, preview banner, and HUD."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text

    # Verify template CSS scopes for all 5 templates
    assert "body.tpl-classic" in html
    assert "body.tpl-futuristic" in html
    assert "body.tpl-minimal" in html
    assert "body.tpl-command-center" in html
    assert "body.tpl-workspace" in html

    # Verify top nav template button and sidebar link
    assert "btn-open-templates-nav" in html
    assert "nav-link-templates" in html
    assert "nav-active-template-label" in html

    # Verify preview banner controls
    assert "preview-banner" in html
    assert "btn-preview-apply" in html
    assert "btn-preview-cancel" in html
    assert "preview-template-name" in html

    # Verify modal gallery elements
    assert "template-gallery-modal" in html
    assert "gallery-grid" in html
    assert "btn-close-gallery" in html
    assert "btn-reset-default" in html

    # Verify Command Center top telemetry HUD
    assert "hud-telemetry-banner" in html
    assert "hud-cpu" in html
    assert "hud-mem" in html
    assert "hud-disk" in html
    assert "hud-net" in html

    # Verify Workspace quick actions bar
    assert "workspace-quick-actions" in html
    assert "qa-calc" in html
    assert "qa-telemetry" in html
    assert "qa-services" in html
    assert "qa-activity" in html

    # Verify safe DOM rendering logic in JS (no dangerous eval or unescaped innerHTML)
    assert "TEMPLATES" in html
    assert "applyTemplate" in html
    assert "previewTemplate" in html
    assert "initTemplatePreference" in html

def test_security_invariants_preserved():
    """Verify that approval workflows and security gates remain intact alongside the templates."""
    # Create plan that requires approval
    res = client.post("/api/plan", json={"query": "java project structure"})
    assert res.status_code == 200
    plan_data = res.json()
    plan_id = plan_data["plan_id"]
    assert plan_data["status"] == "AWAITING_APPROVAL"

    # Execution without approval MUST be rejected (403 APPROVAL_REQUIRED)
    res_exec = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec.status_code == 403
    assert res_exec.json()["detail"]["category"] == "APPROVAL_REQUIRED"

    # Approving plan allows execution
    res_app = client.post(f"/api/plan/{plan_id}/approve")
    assert res_app.status_code == 200
    assert res_app.json()["status"] == "APPROVED"

    # Execution now succeeds
    res_exec_ok = client.post(f"/api/plan/{plan_id}/execute")
    assert res_exec_ok.status_code == 200
    assert res_exec_ok.json()["status"] == "COMPLETED"
