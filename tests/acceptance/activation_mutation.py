#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())
digest = lambda data: hashlib.sha256(data).hexdigest()
with tempfile.TemporaryDirectory(prefix='af-activation-mutation-') as directory:
    root = Path(directory).resolve() / 'consumer'
    def run(*args):
        result = subprocess.run([binary, *args, '--directory', str(root), '--json'], capture_output=True, text=True)
        return result, json.loads(result.stdout)
    result, _ = run('install')
    assert result.returncode == 0
    plan_probe = Path(directory) / 'plan-probe.json'
    probe_res, _ = run('install', '--dry-run', '--plan-out', str(plan_probe))
    assert probe_res.returncode == 0, probe_res
    root_identity = json.loads(plan_probe.read_bytes())['root_identity']
    state_path = root / '.agentfoundry/state/manifest.json'
    state = json.loads(state_path.read_bytes())
    original = state_path.read_bytes()
    bin_name = 'scripts/bin/agentfoundry.exe' if sys.platform == 'win32' else 'scripts/bin/agentfoundry'
    target = root / bin_name
    old_binary = target.read_bytes()
    candidate = b'#!/bin/sh\necho invalid-json\n'
    candidate_hash = digest(candidate)
    state['binary_digest'] = candidate_hash
    target_state = json.dumps(state, indent=2).encode()
    state_path.write_bytes(target_state)
    object_path = root / '.agentfoundry/backups/abc/objects' / candidate_hash
    object_path.parent.mkdir(parents=True)
    object_path.write_bytes(candidate)
    record = {'schema': 'agentfoundry.activation/v1', 'id': 'abc',
              'root_identity': root_identity,
              'before_state': digest(original), 'after_state': digest(target_state),
              'before_binary': digest(old_binary),
              'target': {'version': state['version'], 'source': state['source'],
                         'payload_digest': state['payload_digest'], 'binary_digest': candidate_hash},
              'release': None, 'mode': 0o755}
    if '--validate-schema' in sys.argv:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        schemas = Path(__file__).resolve().parents[2] / 'schemas'
        release_schema = json.loads((schemas / 'release.json').read_text())
        registry = Registry().with_resource('release.json', Resource.from_contents(release_schema))
        validator = Draft202012Validator(json.loads((schemas / 'activation.json').read_text()), registry=registry)
        validator.validate(record)
        for key, value in [('schema', 'agentfoundry.activation/v2'), ('id', '../escape'),
                           ('before_binary', 'invalid'), ('mode', 512), ('release', {})]:
            invalid = {**record, key: value}
            assert not validator.is_valid(invalid), key
        assert not validator.is_valid({**record, 'unknown': True})
    record_path = root / '.agentfoundry/runtime/activation.json'
    record_path.write_text(json.dumps(record))
    omitted = dict(record)
    del omitted['release']
    record_path.write_text(json.dumps(omitted))
    rejected, response = run('recover')
    assert rejected.returncode != 0 and response['mutation'] == 'none', response
    assert json.loads(record_path.read_text()) == omitted
    if '--validate-schema' in sys.argv:
        assert not validator.is_valid(omitted)
    record_path.write_text(json.dumps(record))
    # A pre-commit cancellation must not discard the only recovery witness if
    # the installed executable is absent, foreign, or has changed permissions.
    state_path.write_bytes(original)
    for replacement in (None, b'foreign executable'):
        if target.exists():
            target.unlink()
        if replacement is not None:
            target.write_bytes(replacement)
            target.chmod(0o755)
        for args in (('recover', '--dry-run'), ('recover',)):
            result, response = run(*args)
            assert result.returncode != 0 and response['mutation'] == 'none', response
            assert record_path.exists() and state_path.read_bytes() == original
            assert (target.read_bytes() if target.exists() else None) == replacement
    target.write_bytes(old_binary)
    target.chmod(0o755)
    if sys.platform != 'win32':
        target.chmod(0o700)
        result, response = run('recover')
        assert result.returncode != 0 and response['mutation'] == 'none', response
        assert record_path.exists() and target.read_bytes() == old_binary
        target.chmod(0o755)
    # Pre-activation cancellation does not require a retained candidate.
    object_path.unlink()
    result, response = run('recover', '--dry-run')
    assert result.returncode == 0 and record_path.exists(), response
    result, response = run('recover')
    assert result.returncode == 0 and not record_path.exists(), response
    object_path.write_bytes(candidate)
    state_path.write_bytes(target_state)
    record_path.write_text(json.dumps(record))
    # Once state is committed, missing candidate bytes must retain all evidence.
    object_path.unlink()
    for args in (('recover', '--dry-run'), ('recover',)):
        result, response = run(*args)
        assert result.returncode != 0 and response['mutation'] == 'none', response
        assert record_path.exists() and target.read_bytes() == old_binary
        assert state_path.read_bytes() == target_state and not object_path.exists()
    object_path.write_bytes(candidate)
    target.unlink()
    result, response = run('recover')
    assert result.returncode != 0 and response['mutation'] == 'applied', response
    assert target.read_bytes() == candidate and record_path.exists()
    result, response = run('recover')
    assert result.returncode != 0 and response['mutation'] == 'none', response
    assert target.read_bytes() == candidate and record_path.exists()
    if sys.platform != 'win32':
        # Identity output must not clear the witness if the executable changes.
        identity = json.dumps({'data': {'version': state['version'], 'source': state['source'],
                                        'payload_digest': state['payload_digest']}})
        candidate = ("#!/bin/sh\nprintf 'foreign' > \"$0.tmp\"\nmv \"$0.tmp\" \"$0\"\nprintf '%s\\n' '" + identity + "'\n").encode()
        candidate_hash = digest(candidate)
        state['binary_digest'] = candidate_hash
        target_state = json.dumps(state, indent=2).encode()
        state_path.write_bytes(target_state)
        object_path = object_path.parent / candidate_hash
        object_path.write_bytes(candidate)
        record['after_state'] = digest(target_state)
        record['target']['binary_digest'] = candidate_hash
        record_path.write_text(json.dumps(record))
        target.write_bytes(candidate)
        target.chmod(0o755)
        result, response = run('recover')
        assert result.returncode != 0 and response['mutation'] == 'none', response
        assert target.read_bytes() == b'foreign' and record_path.exists()
print('activation identity failure reports applied only when binary was replaced')
