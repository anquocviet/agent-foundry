#!/usr/bin/env python3
"""Exercise offline activation recovery after a clean-update process exit."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

check, old, candidate = (Path(arg).resolve() for arg in sys.argv[1:4])
fault = Path(sys.argv[4]).resolve() if len(sys.argv) > 4 else None
with tempfile.TemporaryDirectory(prefix='af-clean-activation-') as directory:
    root = Path(directory) / 'consumer'
    env = {**os.environ, 'AF_CHECK_CLEAN': '1', 'AGENTFOUNDRY_TEST_CRASH': 'core-committed-durable'}
    crashed = subprocess.run([str(check), str(old), str(candidate), str(root)], env=env, capture_output=True, text=True)
    assert crashed.returncode == 86, (crashed.returncode, crashed.stdout, crashed.stderr)
    assert not (root / '.agentfoundry/runtime/resolution.json').exists()
    record = root / '.agentfoundry/runtime/activation.json'
    assert record.is_file()
    def snapshot():
        return {p.relative_to(root): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode)
                for p in root.rglob('*') if p.is_file()}
    def recover(*args):
        result = subprocess.run([str(old), 'recover', '--directory', str(root), '--json', *args], capture_output=True, text=True)
        assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
        return json.loads(result.stdout)['data']['recovery']
    def recover_blocked(expected_exit, expected_code, *args):
        snap = snapshot()
        result = subprocess.run([str(old), 'recover', '--directory', str(root), '--json', *args], capture_output=True, text=True)
        assert result.returncode == expected_exit, (result.returncode, result.stdout, result.stderr)
        payload = json.loads(result.stdout)
        assert payload['code'] == expected_code and payload['mutation'] == 'none', payload
        assert snapshot() == snap
    before = snapshot()
    recover('--dry-run')
    assert snapshot() == before
    assert recover() == 'committed'
    assert record.is_file()

    binary_rel = 'scripts/bin/agentfoundry.exe' if sys.platform == 'win32' else 'scripts/bin/agentfoundry'
    binary = root / binary_rel

    # Standalone binary-failure matrix before final repair.
    binary.unlink()
    binary.write_bytes(b'foreign-untrusted-binary')
    recover_blocked(8, 'RECOVERY_BLOCKED', '--dry-run')
    recover_blocked(8, 'RECOVERY_BLOCKED')

    if os.name == 'posix':
        binary.write_bytes(candidate.read_bytes())
        binary.chmod(0o644)
        recover_blocked(8, 'RECOVERY_BLOCKED', '--dry-run')
        recover_blocked(8, 'RECOVERY_BLOCKED')

    binary.unlink()
    record_data = json.loads(record.read_text(encoding='utf-8'))
    cand_obj = root / '.agentfoundry/backups' / record_data['id'] / 'objects' / record_data['target']['binary_digest']
    cand_bytes = cand_obj.read_bytes()
    cand_obj.write_bytes(b'corrupted-candidate-bytes')
    recover_blocked(5, 'INTEGRITY_FAILURE', '--dry-run')
    recover_blocked(5, 'INTEGRITY_FAILURE')

    hidden_cand = Path(directory) / 'cand-backup'
    cand_obj.rename(hidden_cand)
    recover_blocked(8, 'RECOVERY_BLOCKED', '--dry-run')
    recover_blocked(8, 'RECOVERY_BLOCKED')
    hidden_cand.rename(cand_obj)
    cand_obj.write_bytes(cand_bytes)

    before = snapshot()
    recover('--dry-run')
    assert snapshot() == before
    if fault is not None:
        crash_env = {**os.environ, 'AGENTFOUNDRY_TEST_CRASH': f'applied:{binary_rel}'}
        interrupted = subprocess.run([str(fault), 'recover', '--directory', str(root), '--json'], env=crash_env, capture_output=True, text=True)
        assert interrupted.returncode == 86, (interrupted.returncode, interrupted.stdout, interrupted.stderr)
        assert record.is_file()
        assert recover() == 'rolled_back'
        assert record.is_file() and not binary.exists()
    assert recover() == 'activation_repaired'
    assert hashlib.sha256(binary.read_bytes()).digest() == hashlib.sha256(candidate.read_bytes()).digest()
    assert not record.exists() and not (root / '.agentfoundry/runtime/resolution.json').exists()
    assert recover() == 'not_needed'
print('clean standalone offline activation recovery and binary-failure matrix passed')
