# Windows Network Intelligence Architecture

## 1. Overview
The Network Intelligence module retrieves host network adapter metadata and network usage statistics.

## 2. Tools
- `system.list_network_interfaces`: Enumerates active adapters, network names, up status, speed, and IP addresses.
- `system.get_network_stats`: Aggregate network transmission rates (bytes sent/recv, packet rates).

## 3. Privacy & Security
- MAC addresses are fully excluded from interface outputs to prevent network identification.
- Wi-Fi keys, VPN credentials, and packet sniffing tools are strictly forbidden. No port scanning tools are registered.
