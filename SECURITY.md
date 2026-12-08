# Security Policy

## Trust & Release Integrity Model

AgentFoundry enforces strict supply-chain, filesystem, and runtime boundaries across bootstrap scripts and the core Rust executable:

1. **Pinned Origin & Transport Security (`release_client.rs`, `install.sh`, `install.ps1`)**
   - Release lookups and downloads are pinned exclusively to `anquocviet/agent-foundry` (`https://api.github.com/repos/anquocviet/agent-foundry/releases/latest` and `https://github.com/anquocviet/agent-foundry/releases/download/...`).
   - Only `https://` on standard port `443` without userinfo, path-traversal segments (`.` / `..`), or unallowlisted hosts is permitted. Redirects are manually bounded (`<= 5`) and allowlisted (`github.com` release download paths and `release-assets.githubusercontent.com`).
   - All network reads are size-bounded (`16 MiB` metadata, `64 KiB` sidecar, `128 MiB` binary) with explicit request/deadline timeouts.

2. **Candidate Verification Before Execution (`release.rs`, `candidate.rs`)**
   - Validates `agentfoundry.release/v1` schema, strict stable semver tag binding, 40-hex `source_commit`, 64-hex `payload_digest`, and exact 11-item release inventory (5 platform binaries + 5 `.sha256` sidecars + `agentfoundry-release.json`).
   - Verifies exact byte size, SHA-256 digest, and sidecar binding before executing the candidate.
   - Executes only non-mutating identity probes (`--version --json` in bootstraps; `distribution --json` in updater) with recursion guards (`AF_INVOCATION_DEPTH=1`, `AF_NO_RECURSIVE=1`) and verifies matching `version`, `source`, `payload_digest`, `binary_digest`, and `fault_injection == false`.
   - Rejects downgrades and immutable same-version identity changes (`source_commit`, `payload_digest`, or asset digests) regardless of flags.

3. **Filesystem & Path Safety (`domain.rs`, `infrastructure.rs`)**
   - Rejects path traversals, backslashes, drive letters, UNC paths, alternate data streams, Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`), and `.git` segments.
   - Enforces symlink, hardlink (`nlink > 1` on Unix), and Windows reparse-point (`FILE_ATTRIBUTE_REPARSE_POINT`) refusal across workspace roots and every intermediate component.
   - Refuses nested Git repositories/submodules and case-folded file/parent path collisions.
   - Binds workspace root identity (`dev:ino:path` on Unix; `BY_HANDLE_FILE_INFORMATION` volume serial + file index + path on Windows) into snapshots, saved plans, journals, and activation records.
   - Creates Unix saved plans (`--plan-out`) and backup/runtime artifacts with restrictive `0600`/`0700` permissions and refuses `--plan-out` inside the target repository.

4. **Zero Telemetry & Explicit-Only Automation**
   - `telemetry.enabled` is pinned to `false` and `updates.automatic` is pinned to `false`.
   - `inspect`, `status` (offline), `doctor`, `--dry-run`, and `migrate harness` (without `--apply`) perform zero consumer writes and zero network calls.
   - Fault-injection hooks compile only behind the explicit `fault-injection` Cargo feature and are rejected by `AF_STABLE_BUILD=1`, `scripts/package-local.py`, CI identity checks, and both bootstrap installers.

## Documented Threat-Model Ceilings

- **Origin-bound checksums**: SHA-256 sidecars and `agentfoundry-release.json` share the GitHub Releases origin; AgentFoundry does not yet perform independent offline cryptographic signature verification (e.g., Sigstore/GPG).
- **Same-account / cooperative concurrency**: `fs2` locking is cooperative; same-account malicious actors or editors performing TOCTOU symlink swaps between preflight check and write are outside the security boundary.
- **No power-loss ACID claim**: Per-file atomic rename and directory/file sync provide crash-recoverable process checkpoints, not hardware power-loss guarantees across arbitrary filesystems or network mounts.

## Reporting a Vulnerability

Do **not** open a public GitHub issue for undisclosed security vulnerabilities. Report vulnerabilities privately to the repository owner (`anquocviet`) via GitHub Private Security Advisory on `anquocviet/agent-foundry` with:
- Affected component/file path and version (`agentfoundry --version --json`).
- Minimal reproduction steps and observed vs. expected behavior.
- Impact assessment within the documented threat model above.
