# AgentFoundry Quickstart

This guide covers verified installation, day-2 maintenance, conflict resolution, crash recovery, and Harness migration.

---

## 1. Prerequisites

| Component | Requirement | Notes |
| --- | --- | --- |
| **Linux / macOS bootstrap (`scripts/install.sh`)** | `bash` (>= 3.2), `curl`, `jq` or `python3`, `sha256sum` or `shasum` | Verifies HTTPS release metadata, 11-asset inventory, SHA-256 checksums, and candidate identity before invoking core `install`. |
| **Windows bootstrap (`scripts/install.ps1`)** | Windows x64, PowerShell 5.1+ | Enforces TLS 1.2, strict URL/redirect rules, SHA-256 verification, and candidate probe before invoking core `install`. |
| **Optional: Merge & evidence** | `git` (>= 2.0.0) | Required for three-way text merges (`update`) and repository-pinned onboarding evidence (`emit_evidence_bundle.py`). |
| **Optional: Evidence helpers** | `python3` / `python` (>= 3.10.0) | Uses Python standard library only; offline CLI maintenance (`install`, `status`, `doctor`, `recover`) does not require Python. |

---

## 2. Bootstrap Installation

Always preview with `--dry-run` first so you can inspect planned changes before any file is written.

### Linux / macOS

```sh
# Preview installation (creates nothing)
bash scripts/install.sh --directory /path/to/repo --dry-run --json

# Install core payload
bash scripts/install.sh --directory /path/to/repo --json

# Install with optional Claude shim and Engineering Wisdom addon
bash scripts/install.sh --directory /path/to/repo --claude --with-engineering-wisdom --json
```

> **Tip**: In CI or shared-NAT environments hitting unauthenticated GitHub API rate limits (HTTP 403), you can optionally export `GITHUB_TOKEN` (or `GH_TOKEN`). Both bootstrap installers and `agentfoundry` send the token only to `api.github.com` and strip it before downloading release assets or following redirects.

### Windows (PowerShell 5.1+)

```powershell
# Preview installation
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 --directory C:\path\to\repo --dry-run --json

# Install core payload with Claude shim
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 --directory C:\path\to\repo --claude --json
```

### Existing Repositories (`--merge`, `--override`, `--refresh-agent-shim`)

If your repository already has `AGENTS.md` or overlapping docs:
- `--merge`: preserves existing consumer-owned files and outer bytes outside AgentFoundry markers.
- `--override` (alias `--force`): replaces conflicting managed targets after writing content-addressed backups.
- `--refresh-agent-shim`: updates only the `<!-- AGENTFOUNDRY:BEGIN --> ... <!-- AGENTFOUNDRY:END -->` block inside `AGENTS.md` (and `AGENTFOUNDRY:CLAUDE` in `CLAUDE.md` when `--claude` is active) while preserving all surrounding consumer text verbatim.
- `--plan-out /outside/plan.json` (with `--dry-run`) and `--apply-plan /outside/plan.json`: freeze an exact snapshot-checked install plan outside the target directory (created `0600` on Unix) and apply it only if the workspace has not drifted.

---

## 3. Day-2 Operations

On POSIX systems, run the installed binary at `<repo>/scripts/bin/agentfoundry`. On Windows, invoke the transactionally managed launcher `<repo>/scripts/agentfoundry.ps1` (which stages a verified worker copy outside the repo when self-updating or repairing):

```sh
# POSIX
/path/to/repo/scripts/bin/agentfoundry status --directory /path/to/repo --json
/path/to/repo/scripts/bin/agentfoundry doctor --directory /path/to/repo --json
```

```powershell
# Windows
powershell -NoProfile -ExecutionPolicy Bypass -File C:\path\to\repo\scripts\agentfoundry.ps1 status --directory C:\path\to\repo --json
powershell -NoProfile -ExecutionPolicy Bypass -File C:\path\to\repo\scripts\agentfoundry.ps1 doctor --directory C:\path\to\repo --json
```

### Command Summary

| Command | Network | Writes | Purpose |
| --- | --- | --- | --- |
| `inspect` | None | None | Read-only discovery of repository config/manifests (`package.json` scripts reported without execution; secret files excluded). |
| `status` | None | None | Reports installed generation, adapters/addons, running executable identity, local edits, and any pending recovery/conflict state. |
| `status --check-updates` | Read-only HTTPS | None | Explicitly checks pinned `anquocviet/agent-foundry` GitHub release metadata without downloading or executing candidates. |
| `doctor` | None | None | Verifies binary digest/permissions, managed baselines, and `git`/`python` minimum-version probes (`>= 2.0.0`, `>= 3.10.0`). |
| `update [--dry-run]` | HTTPS | Transactional | Fetches/verifies the latest stable release, three-way merges local edits, stages conflicts if needed, or activates the candidate. |
| `update --offline` | None | Transactional | Validates exact installed build invariants and preserves local edits; supports `--dry-run`, `--plan-out`, and `--apply-plan`. |
| `recover [--dry-run]` | None | Transactional | Reconciles interrupted transactions or pending binary activation without discarding backup/journal evidence on external drift. |

---

## 4. Resolving Update Conflicts (`--continue` / `--abort`)

When `update` detects conflicting three-way merges, it exits with code `3` (`CONFLICT_PENDING`), `mutation: staged_only`, and writes `BASE`, `LOCAL`, `UPSTREAM`, and `RESOLVED` files under `.agentfoundry/runtime/resolutions/<id>/`:

1. Inspect pending conflict paths via `status --directory <repo> --json`.
2. Edit each `RESOLVED` file until all conflict markers are removed (for managed blocks, keep the `<!-- AGENTFOUNDRY:BEGIN --> ... <!-- AGENTFOUNDRY:END -->` delimiters intact).
3. Preview continuation (read-only):
   ```sh
   /path/to/repo/scripts/bin/agentfoundry update --continue --dry-run --directory /path/to/repo --json
   ```
4. Apply the resolved update:
   ```sh
   /path/to/repo/scripts/bin/agentfoundry update --continue --directory /path/to/repo --json
   ```
5. To cancel the staged session without modifying installed files:
   ```sh
   /path/to/repo/scripts/bin/agentfoundry update --abort --directory /path/to/repo --json
   ```

On Windows, run `update --continue` and `update --abort` through `scripts/agentfoundry.ps1`.

---

## 5. Crash Recovery & Binary Repair

Never delete `.agentfoundry/runtime/transaction.json`, `.agentfoundry/runtime/activation.json`, or `.agentfoundry/backups/` to silence an error.

```sh
# Preview recovery feasibility without modifying any file
/path/to/repo/scripts/bin/agentfoundry recover --dry-run --directory /path/to/repo --json

# Execute recovery
/path/to/repo/scripts/bin/agentfoundry recover --directory /path/to/repo --json
```

If the repo-local executable on Windows is missing during activation repair, `scripts/agentfoundry.ps1` falls back to `$env:AGENTFOUNDRY_BIN`, a sibling launcher binary, or `agentfoundry.exe` on `PATH` to verify and restore the retained candidate. See [Recovery Guide](recovery.md) for full details.

---

## 6. Migrating from `repository-harness` (`migrate harness`)

`migrate harness` inventories legacy `.harness-core` installations without touching legacy state, binaries, or docs:

```sh
# 1. Read-only inventory
agentfoundry migrate harness --directory /path/to/repo --json

# 2. Preview migration and optionally save a frozen plan outside the repo
agentfoundry migrate harness --directory /path/to/repo --dry-run --plan-out /outside/migration.json --json

# 3. Execute migration
agentfoundry migrate harness --directory /path/to/repo --apply --json
# Or apply the saved plan:
agentfoundry migrate harness --directory /path/to/repo --apply-plan /outside/migration.json --json
```

After migration, invoke the new namespaced `agentfoundry-*` skills explicitly; legacy files remain untouched unless you choose to remove them separately.
