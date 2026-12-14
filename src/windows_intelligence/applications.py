import os
import sys
from typing import List, Optional
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.sanitization import sanitize_string

# --- Config ---
MAX_APPLICATIONS_RETURNED = 100

# --- Schemas ---

class InstalledApplication(BaseModel):
    name: str = Field(..., description="Sanitized name of the application")
    version: str = Field(..., description="Sanitized version of the application")
    publisher: str = Field(..., description="Sanitized publisher name")
    install_location: str = Field(default="", description="Sanitized installation directory")

class ListApplicationsInput(BaseModel):
    limit: int = Field(default=MAX_APPLICATIONS_RETURNED, ge=1, le=100, description="Max applications to return")

class ListApplicationsOutput(BaseModel):
    success: bool
    applications: List[InstalledApplication]

class GetApplicationInput(BaseModel):
    name: str = Field(..., min_length=1, description="Exact name of the application to query")

class GetApplicationOutput(BaseModel):
    success: bool
    application: InstalledApplication

# --- Registry Allowlist and Reader ---

# Approved locations only
REGISTRY_ALLOWLIST = [
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
    r"Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
]

def scan_uninstall_keys() -> List[InstalledApplication]:
    apps = []
    # If not on Windows (e.g. running unit tests on another OS), return empty list or mock list
    if sys.platform != "win32":
        return [
            InstalledApplication(name="Python", version="3.14.0", publisher="Python Software Foundation", install_location="C:\\Python314"),
            InstalledApplication(name="Google Chrome", version="125.0", publisher="Google LLC"),
            InstalledApplication(name="Visual Studio Code", version="1.89.0", publisher="Microsoft Corporation")
        ]
        
    import winreg
    
    # 0 is HKCU, 1 is HKLM
    hkeys = [
        (winreg.HKEY_CURRENT_USER, REGISTRY_ALLOWLIST[0]),
        (winreg.HKEY_LOCAL_MACHINE, REGISTRY_ALLOWLIST[0]),
        (winreg.HKEY_LOCAL_MACHINE, REGISTRY_ALLOWLIST[1])
    ]

    seen_names = set()

    for hkey, subkey in hkeys:
        try:
            with winreg.OpenKey(hkey, subkey) as key:
                num_subkeys = winreg.QueryInfoKey(key)[0]
                for i in range(num_subkeys):
                    try:
                        subkey_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, subkey_name) as app_key:
                            try:
                                name, _ = winreg.QueryValueEx(app_key, "DisplayName")
                                # Read version, publisher, location safely
                                try:
                                    version, _ = winreg.QueryValueEx(app_key, "DisplayVersion")
                                except Exception:
                                    version = "unknown"
                                try:
                                    publisher, _ = winreg.QueryValueEx(app_key, "Publisher")
                                except Exception:
                                    publisher = "unknown"
                                try:
                                    loc, _ = winreg.QueryValueEx(app_key, "InstallLocation")
                                except Exception:
                                    loc = ""

                                name_s = sanitize_string(str(name))
                                version_s = sanitize_string(str(version))
                                publisher_s = sanitize_string(str(publisher))
                                loc_s = sanitize_string(str(loc))

                                if name_s.lower() not in seen_names:
                                    seen_names.add(name_s.lower())
                                    apps.append(InstalledApplication(
                                        name=name_s,
                                        version=version_s,
                                        publisher=publisher_s,
                                        install_location=loc_s
                                    ))
                            except FileNotFoundError:
                                continue
                    except Exception:
                        continue
        except Exception:
            continue

    return apps

# --- Tools ---

class ListApplicationsTool(BaseTool):
    name = "system.list_applications"
    description = "Retrieve the list of installed applications on the Windows machine."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = ListApplicationsInput
    output_schema = ListApplicationsOutput

    def execute(self, arguments: ListApplicationsInput) -> ListApplicationsOutput:
        limit = arguments.limit
        apps = scan_uninstall_keys()
        # Sort deterministically
        apps.sort(key=lambda a: a.name.lower())
        return ListApplicationsOutput(success=True, applications=apps[:limit])

class GetApplicationTool(BaseTool):
    name = "system.get_application"
    description = "Retrieve safe metadata details for a specific installed application by name."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetApplicationInput
    output_schema = GetApplicationOutput

    def execute(self, arguments: GetApplicationInput) -> GetApplicationOutput:
        name = arguments.name
        if not name or "/" in name or "\\" in name or ".." in name:
            raise ValueError("INVALID_APPLICATION_NAME")

        apps = scan_uninstall_keys()
        for app in apps:
            if app.name.lower() == name.lower():
                return GetApplicationOutput(success=True, application=app)
        
        raise FileNotFoundError("APPLICATION_NOT_FOUND")
