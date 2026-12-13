#!/usr/bin/env bash
# Local Linux gate; native matrix and release promotion remain separate requirements.
set -euo pipefail
root="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$root"
cargo fmt --all --check
cargo test --workspace --all-features --locked
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
python3 scripts/audit-licenses.py --offline --target x86_64-unknown-linux-gnu
python3 -B tests/acceptance/audit_licenses.py
python3 -B tests/acceptance/install_sh.py
python3 scripts/package-local.py
version=$(./target/release/agentfoundry --version --json | python3 -c "import json, sys; print(json.load(sys.stdin)['data']['version'])")
binary="artifacts/$version/agentfoundry-linux-x64"
python3 tests/acceptance/payload.py "$binary"
python3 tests/acceptance/no_bypass.py "$binary"
python3 tests/acceptance/activation_mutation.py "$binary" --validate-schema
python3 tests/acceptance/saved_plan.py "$binary"
python3 tests/acceptance/inventory.py "$binary"
python3 tests/acceptance/doctor.py "$binary"
python3 tests/acceptance/schemas.py "$binary"
python3 tests/acceptance/package_stable.py
python3 tests/acceptance/lock.py "$binary"
python3 tests/acceptance/interactive.py "$binary"
python3 -B tests/acceptance/release_promotion.py
python3 -B tests/acceptance/promote_release.py
python3 -B tests/acceptance/onboarding_pilot.py "$binary"
python3 -B tests/acceptance/workflow_examples.py
python3 -m unittest discover -s tests/evidence -p check.py -v
cargo build --release --locked --features fault-injection --target-dir target/fault-injection
fault_binary="target/fault-injection/release/agentfoundry"
python3 tests/acceptance/crashes.py "$fault_binary"
python3 -B tests/acceptance/release_negative.py "$fault_binary"

session_tmp="$(mktemp -d)"
trap 'rm -rf "$session_tmp"' EXIT
cargo build --release --locked --example check-session
cargo build --release --locked --features fault-injection --example check-session --target-dir target/fault-injection
candidate="$session_tmp/session-candidate"
python3 - "$candidate" <<'PY'
import hashlib, json, shutil, sys
from pathlib import Path

candidate = Path(sys.argv[1])
shutil.copytree('.', candidate, ignore=shutil.ignore_patterns('.git', 'target', 'dist', 'artifacts'))
manifest_path = candidate / 'payload/manifest.json'
manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
changes = {
    'AGENTS.md': ('## AgentFoundry', '## AgentFoundry upstream'),
    'docs/agentfoundry/WORKFLOW.md': ('# Repository Understanding', '# Repository Understanding upstream'),
}
for entry in manifest['entries']:
    if entry['target'] in changes:
        path = candidate / entry['source']
        before, after = changes.pop(entry['target'])
        content = path.read_text(encoding='utf-8')
        assert content.count(before) == 1
        content = content.replace(before, after, 1)
        path.write_text(content, encoding='utf-8', newline='\n')
        entry['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
assert not changes, changes
manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
PY
cargo build --release --locked --manifest-path "$candidate/Cargo.toml"
target/release/examples/check-session "$binary" "$candidate/target/release/agentfoundry" "$session_tmp/consumer-file"
AF_CHECK_BLOCK=1 target/release/examples/check-session "$binary" "$candidate/target/release/agentfoundry" "$session_tmp/consumer-block"
python3 -B tests/acceptance/clean_activation.py \
  target/fault-injection/release/examples/check-session \
  "$binary" \
  "$candidate/target/release/agentfoundry" \
  "$fault_binary"
