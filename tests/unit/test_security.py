import pytest
from pydantic import ValidationError
from src.security.models import RiskLevel, PermissionType, PermissionPolicy

def test_risk_level_values():
    assert RiskLevel.LOW == "LOW"
    assert RiskLevel.CRITICAL == "CRITICAL"

def test_permission_policy_validation():
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ],
        max_allowed_risk=RiskLevel.MEDIUM,
        require_user_approval=True
    )
    assert policy.max_allowed_risk == RiskLevel.MEDIUM
    assert PermissionType.FILESYSTEM_READ in policy.allowed_permissions

def test_invalid_permission_type():
    with pytest.raises(ValidationError):
        # Trigger validation error with invalid permission string
        PermissionPolicy(
            allowed_permissions=["invalid:permission"],  # type: ignore
            max_allowed_risk=RiskLevel.LOW
        )
