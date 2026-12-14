import pytest
from pathlib import Path
from src.core.config.config import settings
from src.core.exceptions.base import PermissionDeniedException, InvalidPathException
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine

@pytest.fixture
def base_policy():
    return PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.SYSTEM_INFO],
        max_allowed_risk=RiskLevel.MEDIUM,
        require_user_approval=True
    )

def test_path_validation_inside_workspace(base_policy):
    engine = SecurityEngine(base_policy)
    workspace = settings.resolved_workspace
    
    test_path = workspace / "test_folder"
    validated = engine.validate_path(test_path)
    assert validated.name == "test_folder"

def test_path_validation_traversal_denied(base_policy):
    engine = SecurityEngine(base_policy)
    workspace = settings.resolved_workspace
    
    # Traversal out of workspace
    bad_path = workspace / "../unsafe_folder"
    with pytest.raises(InvalidPathException):
        engine.validate_path(bad_path)

def test_check_permission_allowed(base_policy):
    engine = SecurityEngine(base_policy)
    # LOW risk and FILESYSTEM_READ are allowed
    engine.check_permission(PermissionType.FILESYSTEM_READ, RiskLevel.LOW)

def test_check_permission_denied_by_risk(base_policy):
    engine = SecurityEngine(base_policy)
    # HIGH risk exceeds max_allowed_risk (MEDIUM)
    with pytest.raises(PermissionDeniedException):
        engine.check_permission(PermissionType.FILESYSTEM_READ, RiskLevel.HIGH)

def test_check_permission_denied_by_type(base_policy):
    engine = SecurityEngine(base_policy)
    # FILESYSTEM_WRITE is not in allowed_permissions
    with pytest.raises(PermissionDeniedException):
        engine.check_permission(PermissionType.FILESYSTEM_WRITE, RiskLevel.LOW)
