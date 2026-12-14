import psutil
from typing import List
from pydantic import BaseModel, Field
from src.core.exceptions.base import PermissionDeniedException
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.sanitization import sanitize_string

# --- Config ---
MAX_SERVICES_RETURNED = 100

# --- Schemas ---

class ServiceInfo(BaseModel):
    name: str = Field(..., description="Sanitized service name")
    display_name: str = Field(..., description="Sanitized service display name")
    status: str = Field(..., description="Current running status of the service")
    startup_type: str = Field(..., description="Startup type of the service")
    description: str = Field(default="", description="Sanitized service description")

class ListServicesInput(BaseModel):
    limit: int = Field(default=MAX_SERVICES_RETURNED, ge=1, le=100, description="Max services to return")

class ListServicesOutput(BaseModel):
    success: bool
    services: List[ServiceInfo]

class GetServiceInput(BaseModel):
    name: str = Field(..., min_length=1, description="Exact name of the service to query")

class GetServiceOutput(BaseModel):
    success: bool
    service: ServiceInfo

# --- Tools ---

class ListServicesTool(BaseTool):
    name = "system.list_services"
    description = "Retrieve the list of running Windows services."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = ListServicesInput
    output_schema = ListServicesOutput

    def execute(self, arguments: ListServicesInput) -> ListServicesOutput:
        limit = arguments.limit
        services_list = []
        
        try:
            for s in psutil.win_service_iter():
                try:
                    name_s = sanitize_string(s.name())
                    display_s = sanitize_string(s.display_name())
                    status_s = sanitize_string(s.status())
                    startup_s = sanitize_string(s.start_type())
                    
                    try:
                        desc_s = sanitize_string(s.description())
                    except Exception:
                        desc_s = ""

                    services_list.append(ServiceInfo(
                        name=name_s,
                        display_name=display_s,
                        status=status_s,
                        startup_type=startup_s,
                        description=desc_s
                    ))
                except Exception:
                    continue
        except (PermissionError, psutil.AccessDenied):
            raise PermissionDeniedException("SERVICE_ACCESS_DENIED")
        except Exception:
            raise RuntimeError("SERVICE_QUERY_FAILED")

        # Sort deterministically by display name
        services_list.sort(key=lambda s: s.display_name.lower())
        return ListServicesOutput(success=True, services=services_list[:limit])

class GetServiceTool(BaseTool):
    name = "system.get_service"
    description = "Retrieve safe metadata details for a specific Windows service by name."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetServiceInput
    output_schema = GetServiceOutput

    def execute(self, arguments: GetServiceInput) -> GetServiceOutput:
        name = arguments.name
        # Simple input validation to prevent traversing or path injection
        if not name or "/" in name or "\\" in name or ".." in name:
            raise ValueError("INVALID_SERVICE_NAME")

        try:
            s = psutil.win_service_get(name)
            name_s = sanitize_string(s.name())
            display_s = sanitize_string(s.display_name())
            status_s = sanitize_string(s.status())
            startup_s = sanitize_string(s.start_type())
            
            try:
                desc_s = sanitize_string(s.description())
            except Exception:
                desc_s = ""

            info = ServiceInfo(
                name=name_s,
                display_name=display_s,
                status=status_s,
                startup_type=startup_s,
                description=desc_s
            )
            return GetServiceOutput(success=True, service=info)
        except psutil.NoSuchProcess:
            raise FileNotFoundError("SERVICE_NOT_FOUND")
        except (PermissionError, psutil.AccessDenied):
            raise PermissionDeniedException("SERVICE_ACCESS_DENIED")
        except Exception:
            raise RuntimeError("SERVICE_QUERY_FAILED")
