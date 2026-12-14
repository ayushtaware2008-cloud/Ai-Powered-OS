import json
from typing import Any, Dict, Optional, Tuple
from fastapi import APIRouter, HTTPException
from src.api.runtime import db_manager, registry
from src.tools.base import ToolRequest

router = APIRouter()


def _execute_system_tool(
    request_id: str,
    tool_name: str,
    arguments: Dict[str, Any],
    default_error: str,
    default_category: str,
    error_map: Optional[Dict[str, Tuple[int, str]]] = None,
):
    req = ToolRequest(request_id=request_id, tool_name=tool_name, arguments=arguments)
    res = registry.execute_request(req)
    if not res.success:
        status_code = 500
        category = res.error_category or default_category
        if error_map and res.error_category in error_map:
            status_code, category = error_map[res.error_category]
        raise HTTPException(status_code=status_code, detail={"error": res.error or default_error, "category": category})
    return res.data


@router.get("/api/system/metrics")
def get_system_metrics():
    """Retrieve system CPU, Memory, and Disk usage."""
    import psutil
    try:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage('/').percent

        wf_metrics = {}
        try:
            total = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows")["count"] or 0
            success = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE status = 'COMPLETED'")["count"] or 0
            failed = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE status = 'FAILED'")["count"] or 0
            cancelled = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE status = 'CANCELLED'")["count"] or 0

            duration_row = db_manager.execute_read_one("SELECT AVG(completed_at - created_at) as avg_dur FROM workflows WHERE completed_at IS NOT NULL")
            avg_dur = round(duration_row["avg_dur"], 2) if duration_row and duration_row["avg_dur"] else 0.0

            agents_rows = db_manager.execute_read("SELECT selected_agents FROM workflows")
            agent_counts = []
            for r in agents_rows:
                try:
                    agent_counts.append(len(json.loads(r["selected_agents"])))
                except Exception:
                    pass
            avg_agents = round(sum(agent_counts) / len(agent_counts), 2) if agent_counts else 0.0

            proposals_rows = db_manager.execute_read("SELECT agent_proposals FROM workflows")
            proposal_counts = []
            for r in proposals_rows:
                try:
                    proposal_counts.append(len(json.loads(r["agent_proposals"])))
                except Exception:
                    pass
            avg_proposals = round(sum(proposal_counts) / len(proposal_counts), 2) if proposal_counts else 0.0

            conflict_count = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE failure_info = 'PROPOSAL_CONFLICT'")["count"] or 0
            conflict_rate = round(conflict_count / total * 100, 2) if total > 0 else 0.0

            timeout_count = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE status = 'TIMEOUT'")["count"] or 0
            timeout_rate = round(timeout_count / total * 100, 2) if total > 0 else 0.0

            approved_count = db_manager.execute_read_one("SELECT COUNT(*) as count FROM workflows WHERE status IN ('EXECUTING', 'COMPLETED')")["count"] or 0
            approval_rate = round(approved_count / total * 100, 2) if total > 0 else 0.0

            wf_metrics = {
                "total_workflows": total,
                "successful_workflows": success,
                "failed_workflows": failed,
                "cancelled_workflows": cancelled,
                "average_workflow_duration": avg_dur,
                "average_agent_count": avg_agents,
                "average_proposal_count": avg_proposals,
                "conflict_rate": conflict_rate,
                "timeout_rate": timeout_rate,
                "approval_rate": approval_rate,
            }
        except Exception:
            pass

        return {
            "success": True,
            "cpu": f"{cpu}%",
            "memory": f"{mem}%",
            "disk": f"{disk}%",
            "workflows": wf_metrics,
        }
    except Exception:
        return {
            "success": False,
            "cpu": "Unavailable",
            "memory": "Unavailable",
            "disk": "Unavailable",
            "workflows": {},
        }


@router.get("/api/system/health")
def get_system_health():
    return _execute_system_tool("API-HEALTH-QUERY", "system.get_health", {}, "Failed to query system health", "SYSTEM_METRICS_UNAVAILABLE")


@router.get("/api/system/processes")
def get_system_processes(limit: int = 100):
    return _execute_system_tool("API-PROCESS-LIST", "system.list_processes", {"limit": limit}, "Failed to query processes", "PROCESS_QUERY_FAILED")


@router.get("/api/system/process/{pid}")
def get_system_process(pid: int):
    if pid < 1:
        raise HTTPException(status_code=400, detail={"error": "PID must be a positive integer", "category": "INVALID_PID"})
    return _execute_system_tool(
        f"API-PROCESS-{pid}",
        "system.get_process",
        {"pid": pid},
        "Failed to query process",
        "PROCESS_QUERY_FAILED",
        error_map={"FILE_NOT_FOUND": (404, "PROCESS_NOT_FOUND"), "PERMISSION_DENIED": (403, "PROCESS_ACCESS_DENIED")},
    )


@router.get("/api/system/services")
def get_system_services(limit: int = 100):
    return _execute_system_tool(
        "API-SERVICE-LIST",
        "system.list_services",
        {"limit": limit},
        "Failed to query services",
        "SERVICE_QUERY_FAILED",
        error_map={"PERMISSION_DENIED": (403, "SERVICE_ACCESS_DENIED")},
    )


@router.get("/api/system/service/{name}")
def get_system_service(name: str):
    return _execute_system_tool(
        f"API-SERVICE-{name}",
        "system.get_service",
        {"name": name},
        "Failed to query service",
        "SERVICE_QUERY_FAILED",
        error_map={"FILE_NOT_FOUND": (404, "SERVICE_NOT_FOUND"), "PERMISSION_DENIED": (403, "SERVICE_ACCESS_DENIED")},
    )


@router.get("/api/system/applications")
def get_system_applications(limit: int = 100):
    return _execute_system_tool("API-APPLICATION-LIST", "system.list_applications", {"limit": limit}, "Failed to query applications", "APPLICATION_QUERY_FAILED")


@router.get("/api/system/application/{name}")
def get_system_application(name: str):
    return _execute_system_tool(
        f"API-APPLICATION-{name}",
        "system.get_application",
        {"name": name},
        "Failed to query application",
        "APPLICATION_QUERY_FAILED",
        error_map={"FILE_NOT_FOUND": (404, "APPLICATION_NOT_FOUND")},
    )


@router.get("/api/system/hardware")
def get_system_hardware():
    return _execute_system_tool("API-HW-SUMMARY", "system.get_hardware_summary", {}, "Failed to query hardware summary", "HARDWARE_QUERY_FAILED")


@router.get("/api/system/cpu")
def get_system_cpu():
    return _execute_system_tool("API-CPU-INFO", "system.get_cpu_info", {}, "Failed to query CPU info", "CPU_QUERY_FAILED")


@router.get("/api/system/memory")
def get_system_memory():
    return _execute_system_tool("API-MEM-INFO", "system.get_memory_info", {}, "Failed to query memory info", "MEMORY_QUERY_FAILED")


@router.get("/api/system/disks")
def get_system_disks():
    return _execute_system_tool("API-DISK-INFO", "system.get_disk_info", {}, "Failed to query disk info", "DISK_QUERY_FAILED")


@router.get("/api/system/gpu")
def get_system_gpu():
    return _execute_system_tool("API-GPU-INFO", "system.get_gpu_info", {}, "Failed to query GPU info", "GPU_QUERY_FAILED")


@router.get("/api/system/network/interfaces")
def get_system_network_interfaces(limit: int = 50):
    return _execute_system_tool("API-NET-INTERFACES", "system.list_network_interfaces", {"limit": limit}, "Failed to query network interfaces", "NETWORK_QUERY_FAILED")


@router.get("/api/system/network/stats")
def get_system_network_stats():
    return _execute_system_tool("API-NET-STATS", "system.get_network_stats", {}, "Failed to query network stats", "NETWORK_QUERY_FAILED")
