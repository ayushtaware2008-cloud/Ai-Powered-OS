import pytest
from fastapi.testclient import TestClient
from src.api.server import app, registry
from src.windows_intelligence.hardware import (
    CPUInfo, MemoryInfo, DiskInfo, GPUInfo,
    GetCpuInfoTool, GetMemoryInfoTool, GetDiskInfoTool, GetGpuInfoTool, GetHardwareSummaryTool
)
from src.windows_intelligence.network import (
    NetworkInterfaceInfo, NetworkStats,
    ListNetworkInterfacesTool, GetNetworkStatsTool
)
from src.security.models import RiskLevel

client = TestClient(app)

# 1-6. Models validation
def test_hardware_network_models():
    cpu = CPUInfo(logical_cpu_count=8, physical_cpu_count=4, current_usage_percent=42.5, frequency_mhz=3200.0)
    assert cpu.logical_cpu_count == 8
    
    mem = MemoryInfo(total_bytes=16000000000, available_bytes=8000000000, used_bytes=8000000000, usage_percent=50.0)
    assert mem.total_bytes == 16000000000
    
    disk = DiskInfo(drive="C:", total_bytes=500000000000, used_bytes=250000000000, free_bytes=250000000000, usage_percent=50.0)
    assert disk.drive == "C:"
    
    gpu = GPUInfo(name="NVIDIA GeForce RTX 4090", vendor="NVIDIA", memory_bytes=25769803776)
    assert gpu.name == "NVIDIA GeForce RTX 4090"
    
    net = NetworkInterfaceInfo(name="Ethernet", is_up=True, speed_mbps=1000.0, ipv4_addresses=["192.168.1.10"])
    assert net.name == "Ethernet"
    
    stats = NetworkStats(bytes_sent=100, bytes_received=200, packets_sent=5, packets_received=6, errors=0)
    assert stats.bytes_sent == 100

# 7-13. Range checks and tool metadata
def test_hardware_tools_metadata():
    t_cpu = registry.get_tool("system.get_cpu_info")
    t_mem = registry.get_tool("system.get_memory_info")
    t_disk = registry.get_tool("system.get_disk_info")
    t_gpu = registry.get_tool("system.get_gpu_info")
    t_sum = registry.get_tool("system.get_hardware_summary")
    t_net = registry.get_tool("system.list_network_interfaces")
    t_stats = registry.get_tool("system.get_network_stats")
    
    for tool in (t_cpu, t_mem, t_disk, t_gpu, t_sum, t_net, t_stats):
        assert tool.risk_level == RiskLevel.LOW

# 10. Maximum network interfaces limit
def test_network_interfaces_limits():
    res = client.get("/api/system/network/interfaces?limit=5")
    assert res.status_code == 200
    assert len(res.json()["interfaces"]) <= 5

# 17. No subprocesses used
def test_hardware_network_no_subprocess():
    import inspect
    
    for tool in (GetCpuInfoTool, GetMemoryInfoTool, GetDiskInfoTool, GetGpuInfoTool, GetHardwareSummaryTool, ListNetworkInterfacesTool, GetNetworkStatsTool):
        src = inspect.getsource(tool.execute)
        assert "subprocess" not in src
        assert "os.system" not in src
        assert "powershell" not in src.lower()
        assert "cmd.exe" not in src.lower()

# 20. Privacy: MAC address and credentials are not returned/exposed
def test_privacy_exclusions():
    res = client.get("/api/system/network/interfaces")
    assert res.status_code == 200
    for interface in res.json()["interfaces"]:
        # Verify no MAC addresses are present
        assert "mac" not in interface
        assert "physical_address" not in interface
        # Verify no keys or passwords fields exist
        assert "password" not in interface
        assert "key" not in interface
