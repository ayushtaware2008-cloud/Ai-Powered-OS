# Windows Hardware Intelligence Architecture

## 1. Overview
The Hardware Intelligence module queries system hardware stats (CPU, RAM, Disks, and GPU specifications) through safe Python APIs (`psutil` and strict graphics device registry queries) without launching external processes or administrative commands.

## 2. Tools
- `system.get_cpu_info`: Logical/physical core counts, current usage, and frequency metrics.
- `system.get_memory_info`: RAM capacity (total, available, used, percent).
- `system.get_disk_info`: Mounted drive letters and partition space information.
- `system.get_gpu_info`: Inspects safe GPU driver description name/vendor. Fallbacks to `HARDWARE_UNAVAILABLE` on other platforms.
- `system.get_hardware_summary`: Returns a combined view of CPU, memory, disks, and GPU metrics.
