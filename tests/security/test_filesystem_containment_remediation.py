import pytest
import os
import tempfile
from pathlib import Path
from src.core.config.config import settings
from src.core.exceptions.base import InvalidPathException
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine

@pytest.fixture
def sec_engine(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path
    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.HIGH
    )
    engine = SecurityEngine(policy)
    yield engine, tmp_path
    settings.APPROVED_WORKSPACE_DIR = old_workspace

def test_unc_path_rejection(sec_engine):
    engine, _ = sec_engine
    
    # Standard UNC paths
    with pytest.raises(InvalidPathException, match="UNC|forbidden|outside"):
        engine.validate_path(r"\\attacker-server\share\file.txt")
        
    # Forward slash UNC paths
    with pytest.raises(InvalidPathException, match="UNC|forbidden|outside"):
        engine.validate_path("//attacker-server/share/file.txt")

def test_device_namespace_path_rejection(sec_engine):
    engine, _ = sec_engine
    
    with pytest.raises(InvalidPathException, match="Device|forbidden|outside"):
        engine.validate_path(r"\\.\PhysicalDrive0")
        
    with pytest.raises(InvalidPathException, match="Device|forbidden|outside"):
        engine.validate_path(r"\\?\C:\Windows\System32\cmd.exe")

def test_reserved_dos_device_names_rejection(sec_engine):
    engine, _ = sec_engine
    
    for dev in ["CON", "PRN", "AUX", "NUL", "COM1", "LPT1", "con.txt", "sub/nul.dat"]:
        with pytest.raises(InvalidPathException, match="reserved device|outside|forbidden"):
            engine.validate_path(dev)

def test_drive_relative_path_rejection(sec_engine):
    engine, _ = sec_engine
    
    with pytest.raises(InvalidPathException, match="Drive-relative|forbidden|outside"):
        engine.validate_path("C:file.txt")
        
    with pytest.raises(InvalidPathException, match="Drive-relative|forbidden|outside"):
        engine.validate_path("D:file.txt")

def test_broken_junction_traversal_rejection(sec_engine):
    engine, tmp_path = sec_engine
    
    # Create a junction pointing to a non-existent directory outside the workspace
    import _winapi
    outside_dir = tmp_path.parent / f"outside_target_{os.getpid()}"
    outside_dir.mkdir(parents=True, exist_ok=True)
    
    junc_path = tmp_path / "junc_link"
    try:
        try:
            _winapi.CreateJunction(str(outside_dir), str(junc_path))
        except PermissionError:
            pytest.skip("CreateJunction is not permitted in this environment")
        # Remove target directory so the junction becomes a broken junction pointing outside
        outside_dir.rmdir()
        
        # An attempt to access a file through the broken junction must be rejected
        with pytest.raises(InvalidPathException):
            engine.validate_path("junc_link/payload.txt")
    finally:
        try:
            os.rmdir(junc_path)
        except OSError:
            pass
        try:
            if outside_dir.exists():
                outside_dir.rmdir()
        except OSError:
            pass

def test_resolved_symlink_escape_rejection_unit(sec_engine, monkeypatch):
    engine, tmp_path = sec_engine
    outside_target = tmp_path.parent / "outside_escape" / "payload.txt"

    orig_resolve = Path.resolve

    def fake_resolve(self, strict=False):
        if "junc_link" in str(self):
            return outside_target
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)

    with pytest.raises(InvalidPathException, match="outside"):
        engine.validate_path("junc_link/payload.txt")
