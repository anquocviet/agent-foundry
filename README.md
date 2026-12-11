# AgentFoundry

Transactional agent-harness distribution, conflict-safe cross-release updater, crash recovery engine, and evidence-authenticated repository onboarding toolkit.

> **Release status**: Published `v1.0.0` ([GitHub Release](https://github.com/anquocviet/agent-foundry/releases/tag/v1.0.0), commit `e02b6e3bf9fea6afdf57ee03e3b6fdbccdfb854b`) after five-host native CI verification ([CI 48063242141](https://github.com/anquocviet/agent-foundry/actions/runs/48063242141)), stable-candidate packaging ([48070692976](https://github.com/anquocviet/agent-foundry/actions/runs/48070692976)), and verified draft/promotion ([48217579596](https://github.com/anquocviet/agent-foundry/actions/runs/48217579596)). See [Release Readiness Review](docs/release-readiness-review.md).

---

## Documentation

| Guide | Purpose |
| --- | --- |
| [Quickstart](docs/quickstart.md) | Verified bootstrap installation, day-2 CLI commands, conflict resolution, and Harness migration. |
| [Compatibility](docs/compatibility.md) | Supported platforms, prerequisites, exit codes, 12 versioned JSON schemas, and documented ceilings. |
| [Recovery Guide](docs/recovery.md) | Transaction phases, crash recovery (`recover`), activation repair, and durability boundaries. |
| [Security Policy](SECURITY.md) | Pinned origin, candidate identity checks, path/symlink safety, and vulnerability reporting. |
| [Contributing](CONTRIBUTING.md) | Toolchain setup, local pre-merge gates, architectural invariants, and release promotion flow. |
| [Release Readiness Review](docs/release-readiness-review.md) | Milestone evidence, dependency license audit, known ceilings, and owner sign-off checklist. |

Reference records: [Parity Matrix](docs/parity-matrix.md) · [Test Mapping](docs/test-mapping.md) · [Implementation Status](docs/implementation-status.md) · [Architecture Decisions](docs/architecture-decisions.md) · [Notices](THIRD_PARTY_NOTICES.md)

---

## Quick Bootstrap

Always preview with `--dry-run` before mutating a target repository:

```sh
# Linux / macOS (requires bash, curl, jq, sha256sum or shasum)
bash scripts/install.sh --directory /path/to/repo --dry-run --json
bash scripts/install.sh --directory /path/to/repo --claude --with-engineering-wisdom --json
```

```powershell
# Windows PowerShell 5.1+
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 --directory C:\path\to\repo --dry-run --json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install.ps1 --directory C:\path\to\repo --claude --with-engineering-wisdom --json
```

On Windows, installed repositories include the transactionally managed `scripts/agentfoundry.ps1` launcher so self-updating (`update`, `update --continue`, `recover`) safely stages a digest-verified worker outside the target repository.

---

## Implemented Capabilities

- **Read-only inspection & diagnostics**: `inspect` (reports declared `package.json` commands without executing them; excludes secrets), `status` (generation, adapters/addons, running identity, pending state), `status --check-updates` (explicit read-only HTTPS observation of `anquocviet/agent-foundry`), and `doctor` (binary integrity/permissions, baseline verification, and `git >= 2.0.0` / `python >= 3.10.0` capability checks).
- **Transactional install & adoption**: `--dry-run`, `--merge`, `--override`/`--force`, `--refresh-agent-shim`, optional `--claude` shim (`@AGENTS.md`) and `--with-engineering-wisdom`, plus outside-target `--plan-out` / `--apply-plan` with full workspace snapshot and root-identity binding (`dev:ino:path` on Unix; Win32 `BY_HANDLE_FILE_INFORMATION` on Windows).
- **Cross-release updater & conflict sessions**: Pinned HTTPS release discovery, 11-asset inventory + SHA-256 + candidate identity verification, Git three-way merges, persisted conflict staging (`update --continue [--dry-run]`, `update --abort`), anti-downgrade and immutable same-version enforcement, and standalone binary activation repair.
- **Crash recovery**: Content-addressed backup objects and typed-phase transaction journal (`Prepared`, `Applying`, `CoreCommitted`, `Complete`, `RollingBack`, `Recovered`) with idempotent `recover [--dry-run]`.
- **Harness migration**: `migrate harness` read-only inventory, `--dry-run`, `--plan-out`, `--apply-plan`, and `--apply` for pinned `repository-harness` baselines while retaining legacy state untouched.
- **Evidence-authenticated skills & workflows**: Installed `agentfoundry-*` skills and stdlib Python v2 evidence capsule emit/render/validate helpers with strict no-write guarantees.

---

## Local Development & Verification

Toolchain: Rust `1.90.0` (edition `2024`, pinned in [`rust-toolchain.toml`](rust-toolchain.toml) and [`Cargo.lock`](Cargo.lock)), Python `3.10+` (`jsonschema` + `referencing` for schema acceptance only), Git `2.0+`.

```sh
# Complete Linux pre-merge verification gate
bash scripts/validate-premerge.sh

# Exhaustive fresh-install process-crash sweep (--all-files)
cargo build --locked --features fault-injection --target-dir target/fault-injection
python3 tests/acceptance/crashes.py target/fault-injection/debug/agentfoundry --all-files
```

Individual commands (replace `1.0.0` if `Cargo.toml` version changes):

```sh
cargo test --workspace --all-features --locked
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
python3 scripts/package-local.py
python3 tests/acceptance/check.py artifacts/1.0.0/agentfoundry-linux-x64
python3 -m unittest discover -s tests/evidence -p check.py -v
python3 tests/acceptance/payload.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/no_bypass.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/saved_plan.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/inventory.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/doctor.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/schemas.py artifacts/1.0.0/agentfoundry-linux-x64
python3 tests/acceptance/onboarding_pilot.py artifacts/1.0.0/agentfoundry-linux-x64
python3 -B examples/workflow_examples.py
python3 -B tests/acceptance/workflow_examples.py
```

Windows native verification (PowerShell, fresh checkout with `.gitattributes` applied for `LF` payload bytes):

```powershell
cargo test --workspace --all-features --locked
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
python scripts/package-local.py
python tests/acceptance/check.py artifacts/1.0.0/agentfoundry-windows-x64.exe
python tests/acceptance/payload.py artifacts/1.0.0/agentfoundry-windows-x64.exe
cargo build --locked --features fault-injection --target-dir target/fault-injection
python tests/acceptance/crashes.py target/fault-injection/debug/agentfoundry.exe
python -B tests/acceptance/release_negative.py target/fault-injection/debug/agentfoundry.exe
```

---

## Synthetic Consumer Example

Use a disposable target outside this source repository:

```sh
artifacts/1.0.0/agentfoundry-linux-x64 install --directory /tmp/af-example --dry-run --json
artifacts/1.0.0/agentfoundry-linux-x64 install --directory /tmp/af-example --json
/tmp/af-example/scripts/bin/agentfoundry status --directory /tmp/af-example --json
```

---

## Gated Release Pipeline

1. **CI Matrix** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): Five hosted native runners (`macOS x64`, `macOS arm64`, `Linux x64`, `Linux arm64`, `Windows x64`).
2. **Stable Candidate** ([`.github/workflows/stable-candidate.yml`](.github/workflows/stable-candidate.yml)): Builds `AF_STABLE_BUILD=1` from a clean matching version tag (`fault_injection: false`, 40-hex commit identity) and produces the 11-asset bundle.
3. **Draft Release** ([`.github/workflows/draft-release.yml`](.github/workflows/draft-release.yml)): Runs from the default branch using [`scripts/prepare-draft-release.py`](scripts/prepare-draft-release.py), retains interrupted drafts as evidence, and verifies uploaded asset bytes.
4. **Owner Promotion** ([`scripts/promote-release.py`](scripts/promote-release.py)): Prints an identity/bytes-bound approval token first and publishes only on explicit repeat invocation with `--approval TOKEN` while other release writers are frozen.
