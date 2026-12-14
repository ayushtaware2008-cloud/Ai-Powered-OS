# Windows Application Intelligence Architecture

## 1. Overview
The Application Intelligence module implements safe installed application discovery by reading registry keys.

## 2. Tools
- `system.list_applications`: Enumerate installed applications up to `MAX_APPLICATIONS_RETURNED` (default: 100).
- `system.get_application`: Query metadata for a specific application.

## 3. Registry Allowlist Protection
No generic registry reading tool is exposed. Under the hood, the registry queries are restricted to:
- `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Uninstall`
- `HKEY_LOCAL_MACHINE\Software\Microsoft\Windows\CurrentVersion\Uninstall`
- `HKEY_LOCAL_MACHINE\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall`
Only DisplayName, DisplayVersion, Publisher, and InstallLocation are read.
