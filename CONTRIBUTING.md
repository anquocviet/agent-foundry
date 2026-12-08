# Contributing to AgentFoundry

## 1. Local Toolchain & Setup

- **Rust**: `1.90.0` (pinned in [`rust-toolchain.toml`](rust-toolchain.toml) and [`Cargo.lock`](Cargo.lock)), edition `2024`.
- **Python**: `3.10+` (`jsonschema` and `referencing` are required only for `tests/acceptance/schemas.py`).
- **Git**: `2.0+` (used by merge tests and evidence verification).

Note: On Windows, use a fresh checkout with `.gitattributes` applied so files under `payload/` keep `LF` line endings matching `payload/manifest.json`.

---

## 2. Running Local Verification Gates

Run the complete Linux pre-merge gate before pushing:

```sh
bash scripts/validate-premerge.sh
```

Individual checks:

```sh
cargo fmt --all --check
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
cargo test --workspace --all-features --locked
python3 scripts/package-local.py
cargo build --locked --features fault-injection --target-dir target/fault-injection
python3 tests/acceptance/crashes.py target/fault-injection/debug/agentfoundry --all-files
```

---

## 3. Architecture & Code Invariants

Read [`docs/architecture-decisions.md`](docs/architecture-decisions.md) before modifying core modules:

- **Source identity (`crates/agentfoundry/build.rs`)**: If you add or rename any `.rs` file under `crates/agentfoundry/src/`, you **must** add it to the tracked source list in `crates/agentfoundry/build.rs` so `AF_SOURCE_ID` reflects every source change.
- **Payload manifest (`payload/manifest.json`)**: Embedded payloads are validated and hashed at build time (`PAYLOAD_DIGEST`). Run `python3 tests/acceptance/payload.py` after any payload change.
- **Transaction boundary (`application.rs`, `domain.rs`)**: Every repository write must flow through `application::apply` / `apply_locked` with `validate_transaction_target` allowlist checks. Never mutate consumer files directly from CLI handlers or bootstrap scripts.
- **Wire schemas (`schemas/`)**: Keep Rust DTOs (`#[serde(deny_unknown_fields)]`) strictly synchronized with the 12 JSON schemas and validate changes with `tests/acceptance/schemas.py`.
- **No test bypasses in release builds**: Any fault-injection hook must be gated by `#[cfg(feature = "fault-injection")]` and verified absent via `tests/acceptance/no_bypass.py`.

---

## 4. Release & Promotion Workflow (ADR-012)

Releases are strictly gated and require explicit owner sign-off on [`docs/release-readiness-review.md`](docs/release-readiness-review.md):

1. All 5 native CI jobs in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) pass on the target commit (`Linux x64`, `Linux arm64`, `macOS x64`, `macOS arm64`, `Windows x64`).
2. Tag the verified commit matching `crates/agentfoundry/Cargo.toml` (`vX.Y.Z`) and run [`.github/workflows/stable-candidate.yml`](.github/workflows/stable-candidate.yml) (`AF_STABLE_BUILD=1`) to produce and verify the 11-asset bundle.
3. Run [`.github/workflows/draft-release.yml`](.github/workflows/draft-release.yml) from the default branch to create an un-published draft release and verify uploaded asset bytes.
4. Obtain owner approval and run `scripts/promote-release.py OWNER/REPO TAG COMMIT` followed by `--approval TOKEN` with other release writers frozen.
