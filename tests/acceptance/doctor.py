#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='agentfoundry-doctor-') as directory:
    root = Path(directory) / 'consumer'
    subprocess.run([str(binary), 'install', '--directory', str(root), '--json'], check=True, capture_output=True)
    environment = os.environ.copy()
    empty_path = Path(directory) / 'empty-path'
    empty_path.mkdir()
    environment['PATH'] = str(empty_path)
    result = subprocess.run([str(binary), 'doctor', '--directory', str(root), '--json'], env=environment, capture_output=True, text=True)
    assert result.returncode == 0, (result.stdout, result.stderr)
    checks = {check['capability']: check for check in json.loads(result.stdout)['data']['checks']}
    assert set(checks) == {'git', 'python'}
    assert all(check['result'] == 'Unknown' and 'unavailable' in check['reason'] for check in checks.values())
    assert not list(root.rglob('__pycache__'))
    for arguments in (['doctor', '--check-updates'], ['status', '--check-updates', '--offline']):
        invalid = subprocess.run([str(binary), *arguments, '--directory', str(root), '--json'], capture_output=True, text=True)
        assert invalid.returncode == 2 and json.loads(invalid.stdout)['code'] == 'INVALID_ARGUMENT'
    offline_status = subprocess.run([str(binary), 'status', '--directory', str(root), '--json'], env=environment, capture_output=True, text=True)
    assert offline_status.returncode == 0
    status_data = json.loads(offline_status.stdout)['data']
    assert status_data['latest'] == 'Unknown' and 'release_observation' not in status_data

    normal = subprocess.run([str(binary), 'doctor', '--directory', str(root), '--json'], capture_output=True, text=True)
    assert normal.returncode == 0, (normal.stdout, normal.stderr)
    normal_checks = {check['capability']: check for check in json.loads(normal.stdout)['data']['checks']}
    assert normal_checks['git']['result'] == 'Observed' and normal_checks['git']['minimum_version'] == '2.0.0', normal_checks
    assert normal_checks['python']['result'] == 'Observed' and normal_checks['python']['minimum_version'] == '3.10.0', normal_checks

    if os.name == 'posix':
        old_tools = Path(directory) / 'old-tools'
        old_tools.mkdir()
        for tool, out in (('git', 'git version 1.9.5'), ('python3', 'Python 3.8.10')):
            stub = old_tools / tool
            stub.write_text(f'#!/bin/sh\necho "{out}"\n', encoding='utf-8')
            stub.chmod(0o755)
        old_env = os.environ.copy()
        old_env['PATH'] = str(old_tools)
        unsupported = subprocess.run([str(binary), 'doctor', '--directory', str(root), '--json'], env=old_env, capture_output=True, text=True)
        assert unsupported.returncode == 0, (unsupported.stdout, unsupported.stderr)
        old_checks = {check['capability']: check for check in json.loads(unsupported.stdout)['data']['checks']}
        assert old_checks['git']['result'] == 'Unsupported' and old_checks['git']['minimum_version'] == '2.0.0', old_checks
        assert old_checks['python']['result'] == 'Unsupported' and old_checks['python']['minimum_version'] == '3.10.0', old_checks

print('doctor: missing, observed, and unsupported Git/Python checks verified without failing offline maintenance')
