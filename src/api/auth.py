import hmac
from typing import Optional
from fastapi import Header, HTTPException
from src.core.config.config import settings


def require_api_token(
    authorization: Optional[str] = Header(default=None),
    x_aios_token: Optional[str] = Header(default=None),
) -> None:
    """Enforce optional bearer/header API token authentication on mutating routes."""
    expected = settings.AIOS_API_TOKEN
    if not expected:
        return

    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    elif x_aios_token:
        provided = x_aios_token.strip()

    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=401,
            detail={
                "error": "Invalid or missing API token.",
                "category": "UNAUTHORIZED",
            },
        )
