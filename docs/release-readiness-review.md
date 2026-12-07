# AF-018 Release Readiness Review

> **Status**: Drafted for owner review (`main` baseline `85acabe`, development build `0.1.1`).
> **Release claim**: **Not v1 / not authorized for publication.** Per ADR-012 and `docs/implementation-status.md`, no release tag, draft, or publication is authorized without explicit owner sign-off on the checklist below.

---

## 1. Executive Summary & Milestone Coverage

The core AgentFoundry implementation, five-platform native CI verification, bootstrap installers, conflict-session lifecycle, transaction recovery, Harness migration, evidence tooling, and release promotion pipeline are implemented and verified across all five hosted native platforms (`Linux x64`, `Linux arm64`, `macOS x64`, `macOS arm64`, `Windows x64`).

- **Parity matrix (`docs/parity-matrix.md`)**: **19/23** parity rows are `implemented`; **4/23** remain `in_progress` with explicit scope bounds (`PAR-16`, `PAR-18`, `PAR-20`, `PAR-21`).
- **Acceptance matrix (`docs/test-mapping.md`)**: Covers `T-001` through `T-060`; remaining `in_progress` items reflect documented scope boundaries (e.g., power-loss durability, disk-full, live-endpoint negative provenance, Windows compiled-probe negative transport, full standalone binary-failure matrix) rather than missing core commands.
- **Production releases (`v0.1.0`, `v0.1.1`)**: Both were previously published only after explicit owner approval (`v0.1.0` commit `1e36498dfacf81a586c4c99675776f7425e90a9f`, `v0.1.1` commit `b9395577fabcc22ccde9c2c6b4be5691e92f7239`). Live HTTPS bootstrap and cross-version `v0.1.0` → `v0.1.1` upgrade have now been verified across all five native platforms.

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
| Release promotion & approval safety (`T-058`) | `tests/acceptance/release_promotion.py` (11), `promote_release.py` (11 + read-only approval) | Passed locally (no remote mutation) |

---

## 2. AF-001 / AF-002 Architecture, Model & Schema Contracts

- **All 12 Draft 2020-12 JSON schemas** under `schemas/` are validated positively and negatively by `tests/acceptance/schemas.py` (`config.json`, `command-result.json`, `distribution.json`, `installation.json`, `snapshot.json`, `plan.json`, `stored-plan.json`, `journal.json`, `release.json`, `resolution.json`, `pending-resolution.json`, `activation.json`).
- **Strict Rust DTO wire alignment**:
  - Control DTOs (`Distribution`, `Entry`, `InstallationState`, `WorkspaceSnapshot`, `SnapshotEntry`, `Journal`, `StoredPlan`, `Plan`, `ReleaseMetadata`, `ReleaseAsset`, `activation::Record`, `session::Session`, `session::Conflict`, `update::CandidateIdentity`) enforce `#[serde(deny_unknown_fields)]` and explicit required nullable fields (`root_identity`, `snapshot`, `config_digest`, `state_digest`, `release`).
  - `activation::load_record` and `session::load` validate non-empty `target.version` and `target.source` before reading backup or plan objects.
- **Remaining architectural differences / documented design boundaries**:
  - **ADR-002 test style**: Business workflows (`application`, `update`, `session`, `activation`, `migration`, `release_client`) are primarily verified against real filesystem/Git/HTTP loopback adapters in Rust integration tests and Python acceptance suites rather than an exhaustive in-memory fake-port unit test suite.
  - **Root identity on Windows**: Unix binds `dev:ino:canonical_path`; Windows binds canonical path (`\\?\...`) rather than Win32 `BY_HANDLE_FILE_INFORMATION` file IDs (`docs/recovery.md`).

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
  - *Note*: Platform-specific Windows/macOS crates (`windows-sys`/`winapi` transitive targets) were not enumerated separately in the Linux offline `cargo metadata` run.
- **Python runtime scripts**: Use Python standard library only in installed consumer skills and acceptance runners (`jsonschema` + `referencing` are development/CI schema-test prerequisites only).

---

## 4. Explicit Known Limitations & Risks for Sign-Off

Every item below is a documented ceiling (see `docs/implementation-status.md` and `docs/recovery.md`) rather than silent omission. Publishing a release requires explicitly accepting these boundaries or choosing specific items to close first:

1. **Crash & OS durability ceiling**: Process-exit checkpoints (`exit 86`) and modeled recovery are proven; power-loss durability (`fsync` hardware guarantees), arbitrary external `SIGKILL`, POSIX ACLs/special bits, Windows ADS/ACL inheritance, and directory preimages are not claimed.
2. **Cooperative concurrency & symlink isolation**: File locking (`fs2`) is cooperative; an uncooperative concurrent writer or TOCTOU symlink-swap between check and write is outside the guarantee.
3. **Saved-plan size limit**: `--plan-out` / `--apply-plan` are inline JSON bounded at 16 MiB (external large-plan storage is not implemented).
4. **Windows self-replacement & root identity**: Production Windows activation uses Rust `fs::rename` via the external `scripts/agentfoundry.ps1` worker launcher (real Win32 sharing-denial rollback and retry are verified). Constructed `ReplaceFileW` 1175/1176/1177 layouts pass recovery tests, whereas OS-induced 1176/1177 outcomes and native Win32 file-ID root bindings are not implemented.
5. **Release provenance & GitHub API limits**:
   - Release verification checks HTTPS origin pinning, exact 11-asset inventory, SHA-256 sidecars, and candidate identity probes (`--version --json`, `distribution --json`); checksums share origin with GitHub Releases (consistency/integrity check, not independent cryptographic signing).
   - GitHub Releases promotion (`T-058`) requires freezing other tag/release writers because GitHub provides no cross-call compare-and-swap.
   - `release_negative.py` (31 scenarios) runs across all 4 POSIX hosts over loopback HTTP; a compiled Windows negative probe executable and live-endpoint negative/pointer-transition timing remain unverified.
6. **Onboarding pilot (`AF-017`) & audit determinism (`T-054`)**: Independent audit workflows (`full`/`patch`/`reissue`) pass on authenticated synthetic fixtures; real-world brownfield repository onboarding pilot with baseline/rerun (`AF-017`) and deterministic LLM compliance are not claimed.

---

## 5. Owner Sign-Off & Publication Authorization Checklist

- [ ] **Limitations accepted**: Owner accepts the documented ceilings in §4 for the target release, or specifies which items must be closed first.
- [ ] **Licenses & notices confirmed**: Owner confirms `LICENSE`, `THIRD_PARTY_NOTICES.md` (including embedded payload notice), and dependency license inventory (§3).
- [ ] **Release target & publication authorized**: Owner explicitly authorizes whether to:
  - keep as development build (no release),
  - cut another pre-v1 verification tag (e.g., `v0.1.2`) via `stable-candidate.yml` → `draft-release.yml` → `promote-release.py`, or
  - promote to `v1.0.0` (requires updating `Cargo.toml` / `Cargo.lock` version and explicit tag approval per ADR-012).
