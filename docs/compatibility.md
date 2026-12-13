# Compatibility & Platform Support

## 1. Supported Platforms

AgentFoundry builds and targets five native release platforms:

| Platform Target | Asset Name | Status & Notes |
| --- | --- | --- |
| `x86_64-unknown-linux-gnu` | `agentfoundry-x86_64-unknown-linux-gnu` | Primary Linux x64 target; POSIX `dev:ino:path` root binding. |
| `aarch64-unknown-linux-gnu` | `agentfoundry-aarch64-unknown-linux-gnu` | Linux arm64 target; POSIX `dev:ino:path` root binding. |
| `x86_64-apple-darwin` | `agentfoundry-x86_64-apple-darwin` | macOS Intel target; POSIX `dev:ino:path` root binding. |
| `aarch64-apple-darwin` | `agentfoundry-aarch64-apple-darwin` | macOS Apple Silicon target; POSIX `dev:ino:path` root binding. |
| `x86_64-pc-windows-msvc` | `agentfoundry-x86_64-pc-windows-msvc.exe` | Windows x64 target; Win32 `BY_HANDLE_FILE_INFORMATION` (`volume:index_high:index_low:path`) root binding; uses `scripts/agentfoundry.ps1` launcher for self-replacement. |

---

## 2. Build & Runtime Prerequisites

| Dependency | Minimum Version | Scope |
| --- | --- | --- |
| **Rust toolchain** | `1.90.0` (Edition `2024`, pinned in `rust-toolchain.toml` and `Cargo.lock`) | Building from source only; consumer repos run the prebuilt native binary. |
| **Git** | `2.0.0` (`git merge-file`, `git show`, `git rev-parse`) | Optional for `install`/`status`/`doctor`/`recover`; required for three-way `update` merges and v2 onboarding evidence authentication. |
| **Python** | `3.10.0` (stdlib only in installed skills) | Optional for CLI maintenance; required for installed onboarding/audit evidence helpers (`python3 -I -B`). Development/CI schema checks (`tests/acceptance/schemas.py`) additionally require `jsonschema` and `referencing`. |
| **Bash bootstrap** | Bash `3.2+`, `curl`, `jq` or `python3`, `sha256sum` or `shasum` | Running `scripts/install.sh` on Linux/macOS. |
| **PowerShell bootstrap & launcher** | Windows PowerShell `5.1+` | Running `scripts/install.ps1` and `scripts/agentfoundry.ps1` on Windows. |

---

## 3. Versioned Wire & Storage Schemas

All structured control files and CLI responses use explicit Draft 2020-12 JSON schemas under [`schemas/`](../schemas/) with `deny_unknown_fields` / `additionalProperties: false` enforcement:

| File | Schema Identifier | Purpose |
| --- | --- | --- |
| [`command-result.json`](../schemas/command-result.json) | `agentfoundry.command-result/v1` | CLI `--json` stdout envelope (`status`, `code`, `mutation`, `data`, `warnings`, `errors`). |
| [`config.json`](../schemas/config.json) | `agentfoundry.config/v1` | Installed adapters, addons, fixed paths, update channel (`stable`), telemetry (`false`). |
| [`distribution.json`](../schemas/distribution.json) | `agentfoundry.distribution/v1` | Canonical embedded payload manifest (`payload/manifest.json`). |
| [`installation.json`](../schemas/installation.json) | `agentfoundry.installation/v1` | Installed state manifest (`.agentfoundry/state/manifest.json`). |
| [`snapshot.json`](../schemas/snapshot.json) | `agentfoundry.snapshot/v1` | Frozen workspace input snapshot (paths, presence, digests, modes, root identity). |
| [`plan.json`](../schemas/plan.json) | `agentfoundry.plan/v1` | Saved `--plan-out` / `--apply-plan` inline plan (max 16 MiB). |
| [`stored-plan.json`](../schemas/stored-plan.json) | `agentfoundry.stored-plan/v1` | Content-addressed transaction plan referencing backup object digests. |
| [`journal.json`](../schemas/journal.json) | `agentfoundry.journal/v1` | Active transaction journal (`.agentfoundry/runtime/transaction.json`). |
| [`release.json`](../schemas/release.json) | `agentfoundry.release/v1` | Five-platform release manifest (`agentfoundry-release.json`). |
| [`resolution.json`](../schemas/resolution.json) | `agentfoundry.resolution/v1` | Pure conflict-resolution session contract. |
| [`pending-resolution.json`](../schemas/pending-resolution.json) | `agentfoundry.pending-resolution/v1` | Persisted conflict-session state (`.agentfoundry/runtime/resolution.json`). |
| [`activation.json`](../schemas/activation.json) | `agentfoundry.activation/v1` | Pending executable activation record (`.agentfoundry/runtime/activation.json`). |

---

## 4. Exit Codes

| Exit Code | Error Code(s) | Meaning |
| --- | --- | --- |
| `0` | `OK` | Operation succeeded (or read-only dry-run/status/doctor completed cleanly). |
| `1` | `IO_ERROR` | Filesystem or unexpected I/O failure. |
| `2` | `INVALID_ARGUMENT` | Invalid CLI flags, conflicting options, or non-interactive prompt failure. |
| `3` | `CONFLICT_PENDING` | Three-way update conflict staged (or unresolved markers remain on `--continue`). |
| `4` | `WORKSPACE_DRIFT` | Workspace changed between plan preview and apply (or replaced root directory). |
| `5` | `UNSAFE_PATH`, `INVALID_STATE`, `INTEGRITY_FAILURE`, `INPUT_LIMIT_EXCEEDED`, `OUTPUT_INSIDE_TARGET` | Security/path boundary rejection, malformed state, candidate/hash mismatch, or >8/16/128 MiB limit. |
| `6` | `MISSING_CAPABILITY` | Required external capability missing (e.g., `git` for merge, unsupported OS/arch, direct Windows self-replace without launcher). |
| `7` | `NETWORK_ERROR`, `RELEASE_UNAVAILABLE` | HTTPS transport error, redirect violation, timeout, or HTTP 404. |
| `8` | `RECOVERY_REQUIRED`, `RECOVERY_BLOCKED` | Pending transaction/activation must be recovered, or external drift blocks safe rollback. |
| `9` | `LOCK_BUSY` | Another AgentFoundry process holds the cooperative repository lock. |

---

## 5. Documented Boundaries & Unsupported Environments

- **Network filesystems & cross-OS mounts**: NFS, SMB, and WSL-mounted Windows paths (`/mnt/c/...`) are unsupported for atomic transactional guarantees.
- **Custom payload target paths**: `.agentfoundry/config.json` enforces `docs/agentfoundry` and `.agents/skills` and fails closed with `MISSING_CAPABILITY` if modified.
- **Saved plan size cap**: Inline `--plan-out` / `--apply-plan` JSON is bounded at 16 MiB (text inputs 8 MiB, control JSON 16 MiB, executables 128 MiB).
- **Cooperative locking & permissions**: File locking (`fs2`) is advisory/cooperative; POSIX ACLs/special bits and Windows ACL inheritance/alternate data streams are not modeled.
- **Same-origin checksums**: Release integrity verification pins `anquocviet/agent-foundry` HTTPS origins and checks SHA-256 digests and candidate identity probes, which provide consistency verification rather than independent offline code signing.
