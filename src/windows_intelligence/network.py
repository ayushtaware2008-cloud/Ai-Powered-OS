import psutil
from typing import List
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.windows_intelligence.sanitization import sanitize_string

# --- Config ---
MAX_NETWORK_INTERFACES_RETURNED = 50
MAX_NETWORK_ADDRESSES_PER_INTERFACE = 10

# --- Models ---

class NetworkInterfaceInfo(BaseModel):
    name: str = Field(..., description="Sanitized name of the network interface")
    is_up: bool = Field(..., description="Whether the interface is up and active")
    speed_mbps: float = Field(..., ge=0.0, description="Interface speed in Mbps")
    ipv4_addresses: List[str] = Field(default_factory=list, description="Associated IPv4 addresses")
    ipv6_addresses: List[str] = Field(default_factory=list, description="Associated IPv6 addresses")

class NetworkStats(BaseModel):
    bytes_sent: int = Field(..., ge=0)
    bytes_received: int = Field(..., ge=0)
    packets_sent: int = Field(..., ge=0)
    packets_received: int = Field(..., ge=0)
    errors: int = Field(..., ge=0)

# --- Schemas ---

class ListInterfacesInput(BaseModel):
    limit: int = Field(default=MAX_NETWORK_INTERFACES_RETURNED, ge=1, le=50)

class ListInterfacesOutput(BaseModel):
    success: bool
    interfaces: List[NetworkInterfaceInfo]

class GetNetworkStatsInput(BaseModel):
    pass

class GetNetworkStatsOutput(BaseModel):
    success: bool
    stats: NetworkStats

# --- Tools ---

class ListNetworkInterfacesTool(BaseTool):
    name = "system.list_network_interfaces"
    description = "Retrieve the list of active host network interfaces and local IP addresses."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = ListInterfacesInput
    output_schema = ListInterfacesOutput

    def execute(self, arguments: ListInterfacesInput) -> ListInterfacesOutput:
        limit = arguments.limit
        interfaces_list = []

        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_if_stats()

            for name, addr_list in addrs.items():
                if len(interfaces_list) >= limit:
                    break

                stat = stats.get(name)
                is_up = stat.isup if stat else False
                speed = stat.speed if stat else 0.0

                ipv4 = []
                ipv6 = []

                for addr in addr_list:
                    # Filter IP addresses, do NOT expose MAC/hardware addresses (which reside in families psutil.AF_LINK or similar)
                    family = getattr(addr, 'family', None)
                    # Check for IPv4 family
                    if family == 2 or str(family).endswith('AF_INET'):
                        ipv4.append(addr.address)
                    # Check for IPv6 family
                    elif family == 23 or str(family).endswith('AF_INET6'):
                        ipv6.append(addr.address)

                interfaces_list.append(NetworkInterfaceInfo(
                    name=sanitize_string(name),
                    is_up=is_up,
                    speed_mbps=float(speed),
                    ipv4_addresses=ipv4[:MAX_NETWORK_ADDRESSES_PER_INTERFACE],
                    ipv6_addresses=ipv6[:MAX_NETWORK_ADDRESSES_PER_INTERFACE]
                ))
        except Exception:
            raise RuntimeError("NETWORK_QUERY_FAILED")

        return ListInterfacesOutput(success=True, interfaces=interfaces_list)

class GetNetworkStatsTool(BaseTool):
    name = "system.get_network_stats"
    description = "Retrieve aggregate host network transmission and packet statistics."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.SYSTEM_INFO
    input_schema = GetNetworkStatsInput
    output_schema = GetNetworkStatsOutput

    def execute(self, arguments: GetNetworkStatsInput) -> GetNetworkStatsOutput:
        try:
            io = psutil.net_io_counters()
            stats = NetworkStats(
                bytes_sent=io.bytes_sent,
                bytes_received=io.bytes_recv,
                packets_sent=io.packets_sent,
                packets_received=io.packets_recv,
                errors=io.errin + io.errout
            )
            return GetNetworkStatsOutput(success=True, stats=stats)
        except Exception:
            raise RuntimeError("NETWORK_QUERY_FAILED")
