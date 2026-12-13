# AF-018 Release Readiness Review

> **Status**: Published **`v1.0.0`** ([GitHub Release](https://github.com/anquocviet/agent-foundry/releases/tag/v1.0.0), release ID `474621643`, commit `e02b6e3bf9fea6afdf57ee03e3b6fdbccdfb854b`) following five-host GitHub Actions CI verification ([CI 48063242141](https://github.com/anquocviet/agent-foundry/actions/runs/48063242141)) and explicit owner sign-off.
> **Release claim**: Immutable `v1.0.0` stable release published with 11 verified assets (`draft: false`, `prerelease: false`) via `stable-candidate.yml` ([48070692976](https://github.com/anquocviet/agent-foundry/actions/runs/48070692976)) → `draft-release.yml` ([48217579596](https://github.com/anquocviet/agent-foundry/actions/runs/48217579596)) → two-step `scripts/promote-release.py`. Release controller draft-lookup fix landed on `main` in commit `0ee5459655e3e01f7a4879503eb5750a6a29a67c` ([CI 48216040491](https://github.com/anquocviet/agent-foundry/actions/runs/48216040491)).

---

## 1. Executive Summary & Milestone Coverage

The core AgentFoundry implementation, five-platform native CI verification, bootstrap installers, conflict-session lifecycle, transaction recovery, Harness migration, evidence tooling, and release promotion pipeline are implemented and verified across all five hosted native platforms (`Linux x64`, `Linux arm64`, `macOS x64`, `macOS arm64`, `Windows x64`).

- **Parity matrix (`docs/parity-matrix.md`)**: **23/23** parity rows are `implemented` (documented ceilings in §4 remain explicit).
- **Acceptance matrix (`docs/test-mapping.md`)**: Covers `T-001` through `T-060`; remaining `in_progress` items reflect documented scope boundaries (e.g., power-loss durability, disk-full, live-endpoint negative provenance, Windows compiled-probe negative transport, full standalone binary-failure matrix) rather than missing core commands.
- **Production releases (`v0.1.0`, `v0.1.1`, `v1.0.0`)**: Published only after explicit owner approval (`v0.1.0` commit `1e36498dfacf81a586c4c99675776f7425e90a9f`, `v0.1.1` commit `b9395577fabcc22ccde9c2c6b4be5691e92f7239`, `v1.0.0` commit `e02b6e3bf9fea6afdf57ee03e3b6fdbccdfb854b`). Live HTTPS bootstrap and cross-version `v0.1.0` → `v0.1.1` upgrade have been verified across all five native platforms.

### Key Five-Host CI & Acceptance Evidence

| Scope | Verification | Outcome |
| --- | --- | --- |
| Five-host packaged artifact matrix (`T-060`) | [CI 45108364019](https://github.com/anquocviet/agent-foundry/actions/runs/45108364019), [CI 45970045256](https://github.com/anquocviet/agent-foundry/actions/runs/45970045256) | Passed 5/5 hosts (8 artifact groups × 5 platforms) |
| Live HTTPS `v0.1.0`→`v0.1.1` upgrade (`PAR-20`) | Linux/Windows (`published_upgrade.py`), macOS arm64 ([CI 46107503244](https://github.com/anquocviet/agent-foundry/actions/runs/46107503244)), macOS x64 + Linux arm64 + macOS arm64 rerun ([CI 46130126223](https://github.com/anquocviet/agent-foundry/actions/runs/46130126223)) | Passed 5/5 platforms |
| Migration baselines + 7 process-crash checkpoints (`T-056`) | [CI 46140902449](https://github.com/anquocviet/agent-foundry/actions/runs/46140902449) | Passed 5/5 hosts |
| Embedded `THIRD_PARTY_NOTICES.md` payload check | [CI 46143364701](https://github.com/anquocviet/agent-foundry/actions/runs/46143364701) | Passed 5/5 hosts |
| Standalone offline activation repair (`T-038`) | [CI 46147942255](https://github.com/anquocviet/agent-foundry/actions/runs/46147942255) (macOS x64/arm64, Linux arm64), [CI 47590315344](https://github.com/anquocviet/agent-foundry/actions/runs/47590315344) | Passed 5/5 hosts on `47590315344` |
| Windows PowerShell bootstrap override crash & sharing-denial (`PAR-20` / `T-007`) | [CI 47604094308](https://github.com/anquocviet/agent-foundry/actions/runs/47604094308) (Windows x64), [CI 47607716265](https://github.com/anquocviet/agent-foundry/actions/runs/47607716265) | Passed 5/5 hosts (`windows_bootstrap_crash.py` 3 scenarios) |
| Negative release HTTP/probe (`T-042`/`T-046`, 4 POSIX hosts), published session tamper (`PAR-16`), `T-044`/`T-045`/`T-028` (5 hosts) | [CI 47735172521](https://github.com/anquocviet/agent-foundry/actions/runs/47735172521), [CI 47739619017](https://github.com/anquocviet/agent-foundry/actions/runs/47739619017) | Passed 5/5 hosts |
| Independent audit modes (`T-054`) | `tests/evidence/check.py` + independent auditor runs (`ctx_e48bda590664`) | Scoped acceptance passed on synthetic fixtures |
| Release promotion & approval safety (`T-058`) | `tests/acceptance/release_promotion.py` (11), `promote_release.py` (11 + read-only approval) | Passed 5/5 hosts in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324) (local shim; no live remote mutation) |
| Full `v1.0.0` readiness sweep (`AF-001`..`AF-018` parity, 33 negative release scenarios + Windows `rustc` probe, `clean_activation.py`, `schemas.py`, `onboarding_pilot.py`, Win32 file-ID binding) | [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324) (commit `f8aa3baf0a7ddbbaf5fbd3988997c8b8370b19df`) | Passed 5/5 native hosts (`Linux x64`, `Linux arm64`, `macOS x64`, `macOS arm64`, `Windows x64`) |
| `v1.0.0` release verification, packaging, draft & promotion (`release_id: 474621643`, 11 assets) | [CI 48063242141](https://github.com/anquocviet/agent-foundry/actions/runs/48063242141) (`e02b6e3`), [stable-candidate 48070692976](https://github.com/anquocviet/agent-foundry/actions/runs/48070692976), [draft-release 48217579596](https://github.com/anquocviet/agent-foundry/actions/runs/48217579596), [CI 48216040491](https://github.com/anquocviet/agent-foundry/actions/runs/48216040491) (`0ee5459`) | Passed; live [v1.0.0 GitHub Release](https://github.com/anquocviet/agent-foundry/releases/tag/v1.0.0) published (`draft: false`, `prerelease: false`) |

---

## 2. AF-001 / AF-002 Architecture, Model & Schema Contracts

- **All 12 Draft 2020-12 JSON schemas** under `schemas/` are validated positively and negatively by `tests/acceptance/schemas.py` (`config.json`, `command-result.json`, `distribution.json`, `installation.json`, `snapshot.json`, `plan.json`, `stored-plan.json`, `journal.json`, `release.json`, `resolution.json`, `pending-resolution.json`, `activation.json`).
- **Strict Rust DTO wire alignment**:
  - Control DTOs (`Distribution`, `Entry`, `InstallationState`, `WorkspaceSnapshot`, `SnapshotEntry`, `Journal`, `StoredPlan`, `Plan`, `ReleaseMetadata`, `ReleaseAsset`, `activation::Record`, `session::Session`, `session::Conflict`, `update::CandidateIdentity`) enforce `#[serde(deny_unknown_fields)]` and explicit required nullable fields (`root_identity`, `snapshot`, `config_digest`, `state_digest`, `release`).
  - `activation::load_record` and `session::load` validate non-empty `target.version` and `target.source` before reading backup or plan objects.
- **Release-mode metadata & capability probes**: `install` (`development_distribution`) and `status` (`platform_verification`) now bind directly to `AF_DISTRIBUTION`; `help` and `update` reflect online cross-release capability; `doctor` validates minimum supported tool versions (`git >= 2.0.0` -> `Observed`/`Unsupported`/`Unknown`, `python >= 3.10.0` -> `Observed`/`Unsupported`/`Unknown`) without failing offline maintenance.
- **Bootstrap & negative release gates**: `scripts/install.sh` and `scripts/install.ps1` harden malformed JSON errors, recursion-guard environment scrubbing, and async candidate-probe timeouts; `tests/acceptance/release_negative.py` now validates 33 scenarios including `T-043` downgrade/same-version identity rejection, `command-result.json` envelope validation, and a compiled `rustc` Windows probe path wired into all 5 hosts in `.github/workflows/ci.yml`.
- **Standalone activation & onboarding pilot**: `tests/acceptance/clean_activation.py` exercises the standalone binary-failure matrix (foreign bytes, `0o644` non-executable mode, tampered/missing retained candidate, interrupted repair crash) across all 5 CI hosts; `tests/acceptance/onboarding_pilot.py` and consumer/security/contributor docs (`docs/quickstart.md`, `docs/compatibility.md`, `SECURITY.md`, `CONTRIBUTING.md`, updated `README.md`) complete `AF-017`.
- **Remaining architectural boundaries**:
  - **ADR-002 test style**: Business workflows (`application`, `update`, `session`, `activation`, `migration`, `release_client`) are primarily verified against real filesystem/Git/HTTP loopback adapters in Rust integration tests and Python acceptance suites alongside pure policy/model unit tests (`domain`, `models`, `release`, `interface`, `lib`).
  - **Root identity**: Unix binds `dev:ino:canonical_path`; Windows binds Win32 `BY_HANDLE_FILE_INFORMATION` (`volume:index_high:index_low:canonical_path`, verified across Windows x64 in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324)).

---

## 3. License & Third-Party Notice Review

- **Project license**: `LICENSE` (MIT).
- **Upstream attribution (`THIRD_PARTY_NOTICES.md`)**:
  - Source: `hoangnb24/repository-harness` at commit `485fd4062be1c71b27c1c9e5585ac4cd2faa7e06` (MIT License, `Copyright (c) 2025 Hoang Nguyen`).
  - Installed payload inclusion: `THIRD_PARTY_NOTICES.md` is embedded in `payload/manifest.json` (`docs/agentfoundry/THIRD_PARTY_NOTICES.md`) and verified byte-for-byte across all five native platforms (`CI 46143364701`+).
- **Resolved Rust dependency license audit** (`cargo metadata --locked --offline --filter-platform x86_64-unknown-linux-gnu`):
  - **44 external crates**, **zero** copyleft (`GPL`/`AGPL`/`LGPL`) or source-available licenses:
    - `MIT OR Apache-2.0` / `MIT/Apache-2.0`: 32 crates (`serde`, `serde_json`, `sha2`, `fs2`, `ureq`, `http`, `httparse`, `getrandom`, `cc`, `libc`, `digest`, `once_cell`, `percent-encoding`, etc.)
    - `MIT`: 3 crates (`bytes`, `generic-array`, `zmij`)
    - `Unlicense OR MIT`: 1 crate (`memchr`)
    - `ISC`: 2 crates (`rustls-webpki`, `untrusted`)
    - `Apache-2.0 OR MIT`: 1 crate (`zeroize`)
    - `Apache-2.0 OR ISC OR MIT`: 1 crate (`rustls`)
    - `Apache-2.0 AND ISC`: 1 crate (`ring`)
    - `BSD-3-Clause`: 1 crate (`subtle`)
    - `CDLA-Permissive-2.0`: 1 crate (`webpki-roots`)
    - `(MIT OR Apache-2.0) AND Unicode-3.0`: 1 crate (`unicode-ident`)
  - **Multi-platform dependency license inventory (`scripts/audit-licenses.py --all-targets`)**: Verified across all five supported release targets (`x86_64-unknown-linux-gnu`, `aarch64-unknown-linux-gnu`, `x86_64-apple-darwin`, `aarch64-apple-darwin`, `x86_64-pc-windows-msvc`) with **zero** copyleft (`GPL`/`AGPL`/`LGPL`) or unapproved licenses:
    - `x86_64-unknown-linux-gnu`, `aarch64-unknown-linux-gnu`, `x86_64-apple-darwin`, `aarch64-apple-darwin`: identical resolved set of **44 external crates** (including `libc`).
    - `x86_64-pc-windows-msvc`: **44 external crates**, replacing `libc` (`MIT OR Apache-2.0`) with `winapi 0.3.9` (`MIT/Apache-2.0`); no extra native TLS crates are pulled because `ureq` uses `rustls`.
    - Continuous automation: per-host license verification in `.github/workflows/ci.yml`, weekly cross-target license + `cargo audit` checks in `.github/workflows/dependency-audit.yml`, and grouped dependency updates in `.github/dependabot.yml`.
- **Python runtime scripts**: Use Python standard library only in installed consumer skills and acceptance runners (`jsonschema` + `referencing` are development/CI schema-test prerequisites only).

---

## 4. Explicit Known Limitations & Risks for Sign-Off

Every item below is a documented ceiling (see `docs/implementation-status.md` and `docs/recovery.md`) rather than silent omission. Publishing a release requires explicitly accepting these boundaries or choosing specific items to close first:

1. **Crash & OS durability ceiling**: Process-exit checkpoints (`exit 86`) and modeled recovery are proven; power-loss durability (`fsync` hardware guarantees), arbitrary external `SIGKILL`, POSIX ACLs/special bits, Windows ADS/ACL inheritance, and directory preimages are not claimed.
2. **Cooperative concurrency & symlink isolation**: File locking (`fs2`) is cooperative; an uncooperative concurrent writer or TOCTOU symlink-swap between check and write is outside the guarantee.
3. **Saved-plan size limit**: `--plan-out` / `--apply-plan` are inline JSON bounded at 16 MiB (external large-plan storage is not implemented).
4. **Windows self-replacement & root identity**: Production Windows activation uses Rust `fs::rename` via the external `scripts/agentfoundry.ps1` worker launcher (real Win32 sharing-denial rollback and retry are verified). Constructed `ReplaceFileW` 1175/1176/1177 layouts pass recovery tests, whereas OS-induced 1176/1177 outcomes are not claimed. Win32 `BY_HANDLE_FILE_INFORMATION` root binding is verified in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324).
5. **Release provenance & GitHub API limits**:
   - Release verification checks HTTPS origin pinning, exact 11-asset inventory, SHA-256 sidecars, and candidate identity probes (`--version --json`, `distribution --json`); checksums share origin with GitHub Releases (consistency/integrity check, not independent cryptographic signing).
   - GitHub Releases promotion (`T-058`) requires freezing other tag/release writers because GitHub provides no cross-call compare-and-swap.
   - `release_negative.py` (33 scenarios, including a compiled `rustc` probe path on Windows x64) passed across all 5 hosts in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324); live-endpoint negative provenance and pointer-transition timing remain documented ceilings.
6. **Onboarding pilot (`AF-017`) & audit determinism (`T-054`)**: Independent audit workflows (`full`/`patch`/`reissue`) pass on authenticated synthetic fixtures and `tests/acceptance/onboarding_pilot.py` passes across all 5 hosts in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324); deterministic LLM compliance on arbitrary external repositories is not claimed.

---

## 5. Owner Sign-Off & Publication Authorization Checklist

- [x] **Remote 5-host CI green on readiness commit**: All 5 hosted native jobs (`Linux x64`, `Linux arm64`, `macOS x64`, `macOS arm64`, `Windows x64`) passed `.github/workflows/ci.yml` in [CI 48032817324](https://github.com/anquocviet/agent-foundry/actions/runs/48032817324); final `1.0.0` commit will be re-verified on 5-host CI prior to tagging `v1.0.0`.
- [x] **Limitations accepted**: Owner accepts the documented ceilings in §4 for `v1.0.0`.
- [x] **Licenses & notices confirmed**: Owner confirms `LICENSE`, `THIRD_PARTY_NOTICES.md` (including embedded payload notice), and dependency license inventory (§3).
- [x] **Release target & publication authorized**: Owner explicitly authorized promoting to `v1.0.0` (bump `crates/agentfoundry/Cargo.toml` & `Cargo.lock` to `1.0.0`, verify 5-host CI on the release commit, then tag `v1.0.0` and run `stable-candidate.yml` → `draft-release.yml` → `promote-release.py`).
