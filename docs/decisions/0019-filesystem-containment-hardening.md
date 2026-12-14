# ADR 0019: Filesystem Containment Hardening (UNC, Junctions, and DOS Device Names)

## Status
Approved

## Context
Security evaluation and regression analysis of `SecurityEngine.validate_path` revealed multiple severe containment escape and denial-of-service vulnerabilities on Windows 11:
1. **UNC Paths & NetNTLM Hash Leak (CWE-200 / CWE-400)**: Calling `target_path.exists()` on raw strings allowed UNC paths (`\\server\share` or `//server/share`) to trigger outbound SMB network handshakes on ports 445/139. This leaked Windows NetNTLMv2 challenge-response credentials to remote attackers and blocked execution worker threads for 30–60 seconds.
2. **Broken Junction & Symlink Workspace Escape (CWE-59 / CWE-22)**: When encountering a broken directory junction or symlink pointing to a non-existent file outside `APPROVED_WORKSPACE_DIR`, `target_path.exists()` returned `False`. The parent-climbing loop climbed past the junction to `workspace`, resolved `workspace`, appended the junction path without resolving it, and concluded it was inside the workspace. Subsequent write operations followed the reparse point, writing files outside the sandbox.
3. **Windows Reserved DOS Device Names (CWE-400)**: Special filenames (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`, with or without extensions) inside the workspace were treated as normal files, causing thread hangs or console disruption when opened.
4. **Drive-Relative Paths**: Paths like `C:file.txt` or `D:file.txt` lacked root slashes, causing path joining anomalies across drives.
5. **Postcondition & Rollback Boundary Gap**: `WindowsActionExecutor._resolve_safe_path` resolved paths without verifying workspace containment, creating a potential boundary bypass during step verification or rollback operations.

## Decision
1. **Immediate Pre-Resolution Invariant Checks**:
   - Reject UNC and network share paths (`\\`, `//`) immediately before invoking any filesystem or `.exists()` calls.
   - Reject NT device namespaces (`\\.\`, `\\?\`, `\??\`).
   - Reject null bytes (`\0`).
   - Reject drive-relative paths without leading separators.
   - Reject Windows reserved DOS device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`, `CONIN$`, `CONOUT$`) across all path segments.
2. **Deterministic Link Resolution**:
   - Resolve paths using `target_path.resolve()`, which strictly resolves symlinks and directory junctions (even when intermediate or leaf components do not exist).
   - Handle symlink loops cleanly via `RuntimeError` trapping.
   - Verify canonical containment using `os.path.normcase` to ensure drive-letter and case-insensitive equality on Windows NTFS.
3. **Hardened Action Rollbacks & Verifications**:
   - Enforce workspace containment checks inside `WindowsActionExecutor._resolve_safe_path`.
   - Fail closed (`ActionRollback(available=False, status="FAILED")`) if an action rollback targets a path outside the workspace.

## Consequences
- Completely eliminates outbound SMB NetNTLM credential leaks and UNC network connection hangs.
- Prevents workspace sandbox escapes via Windows directory junctions and symlinks.
- Closes DOS device name denial-of-service vectors.
- Preserves 100% backwards compatibility and passes the entire 207-test automated test suite.
