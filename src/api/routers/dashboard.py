import time
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from src.api.auth import require_api_token
from src.api.runtime import db_manager

router = APIRouter()

ALLOWED_TEMPLATES = {"classic", "futuristic", "minimal", "command-center", "workspace"}


class DashboardPreference(BaseModel):
    template: str = Field(..., description="Active dashboard template: classic, futuristic, minimal, command-center, workspace")


@router.get("/", response_class=HTMLResponse)
@router.get("/agents", response_class=HTMLResponse)
@router.get("/memory", response_class=HTMLResponse)
@router.get("/plans", response_class=HTMLResponse)
@router.get("/activity", response_class=HTMLResponse)
@router.get("/security", response_class=HTMLResponse)
@router.get("/settings/appearance", response_class=HTMLResponse)
def get_dashboard():
    """Serve the static HTML developer dashboard across all application pages."""
    templates_dir = Path(__file__).resolve().parents[1] / "templates"
    index_path = templates_dir / "index.html"
    if not index_path.exists():
        return HTMLResponse(content="<h1>AIOS Templates Not Found</h1>", status_code=404)
    return index_path.read_text(encoding="utf-8")


@router.get("/api/preferences", response_model=DashboardPreference)
def get_preferences():
    """Retrieve persisted dashboard appearance and template preferences."""
    row = db_manager.execute_read_one("SELECT value FROM user_preferences WHERE key = 'dashboard_template'")
    if row and row.get("value") in ALLOWED_TEMPLATES:
        return DashboardPreference(template=row["value"])
    return DashboardPreference(template="classic")


@router.post("/api/preferences", response_model=DashboardPreference, dependencies=[Depends(require_api_token)])
def set_preferences(pref: DashboardPreference):
    """Save active dashboard template preference."""
    if pref.template not in ALLOWED_TEMPLATES:
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"Invalid template '{pref.template}'. Allowed templates: {sorted(list(ALLOWED_TEMPLATES))}",
                "category": "INVALID_PREFERENCE",
            },
        )
    now = time.time()
    db_manager.execute_write(
        "INSERT OR REPLACE INTO user_preferences (key, value, updated_at) VALUES ('dashboard_template', ?, ?)",
        (pref.template, now),
    )
    return pref
