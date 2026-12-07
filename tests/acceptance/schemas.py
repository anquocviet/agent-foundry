#!/usr/bin/env python3
"""Development prerequisite: jsonschema; validates semantic boundaries, not wording."""
import copy
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

root = Path(__file__).resolve().parents[2]
schema_docs = {
    path.name: json.loads(path.read_text(encoding='utf-8'))
    for path in sorted((root / 'schemas').glob('*.json'))
}
for name, doc in schema_docs.items():
    Draft202012Validator.check_schema(doc)
registry = Registry().with_resources(
    (name, Resource.from_contents(doc)) for name, doc in schema_docs.items()
)


def make_validator(name):
    return Draft202012Validator(schema_docs[name], registry=registry)


validator = make_validator('config.json')
valid = {'schema': 'agentfoundry.config/v1', 'adapters': ['agents-md'], 'addons': [],
         'paths': {'docs': 'docs/agentfoundry', 'skills': '.agents/skills'},
         'updates': {'channel': 'stable', 'automatic': False}, 'telemetry': {'enabled': False}}
validator.validate(valid)
for key, value in [('schema', 'agentfoundry.config/v99'), ('adapters', ['agents-md', 'agents-md']),
                   ('addons', ['untrusted-code'])]:
    bad = copy.deepcopy(valid)
    bad[key] = value
    assert list(validator.iter_errors(bad)), key
bad = copy.deepcopy(valid)
bad['updates']['endpoint'] = 'https://untrusted.example'
assert list(validator.iter_errors(bad))
bad = copy.deepcopy(valid)
bad['telemetry']['enabled'] = True
assert list(validator.iter_errors(bad))

plan_validator = Draft202012Validator(json.loads((root / 'schemas/plan.json').read_text()))
plan = {'schema': 'agentfoundry.plan/v1', 'root': '/fixture', 'payload_digest': 'a' * 64,
        'root_identity': None,
        'snapshot': None,
        'operations': [{'target': 'AGENTS.md', 'before': None, 'after': '6162', 'mode': 420}],
        'choices': {key: False for key in ('merge', 'replace', 'refresh', 'wisdom', 'claude')}}
plan_validator.validate(plan)
for value in ['abc', 'gg', [1, 2], {'bytes': '00'}]:
    bad = copy.deepcopy(plan)
    bad['operations'][0]['after'] = value
    assert list(plan_validator.iter_errors(bad)), value
distribution_validator = Draft202012Validator(json.loads((root / 'schemas/distribution.json').read_text()))
distribution = json.loads((root / 'payload/manifest.json').read_text())
distribution_validator.validate(distribution)
for key, value in [('logical_id', ''), ('target', ''), ('addon', True), ('adapter', 'unknown')]:
    bad = copy.deepcopy(distribution)
    bad['entries'][0][key] = value
    assert list(distribution_validator.iter_errors(bad)), key
installation_validator = Draft202012Validator(json.loads((root / 'schemas/installation.json').read_text()))
installation = {'schema': 'agentfoundry.installation/v1', 'generation': 1, 'version': '0.1.0-dev.1',
                'source': 'fixture', 'payload_digest': 'a' * 64, 'binary_digest': 'b' * 64, 'entries': []}
installation_validator.validate(installation)
for field in ('version', 'source'):
    bad = copy.deepcopy(installation)
    bad[field] = ''
    assert list(installation_validator.iter_errors(bad)), field
snapshot_validator = Draft202012Validator(json.loads((root / 'schemas/snapshot.json').read_text()))
snapshot = {'schema': 'agentfoundry.snapshot/v1', 'root_identity': '/fixture', 'generation': 0,
            'config_digest': None, 'state_digest': None,
            'entries': [{'path': 'missing.md', 'presence': {'kind': 'absent'}},
                        {'path': 'local.md', 'presence': {'kind': 'file', 'digest': 'a' * 64, 'mode': 420}}]}
snapshot['entries'].extend({'path': path, 'presence': {'kind': 'absent'}} for path in
                          ('.agentfoundry/config.json', '.agentfoundry/state/manifest.json'))
snapshot_validator.validate(snapshot)
bad = copy.deepcopy(snapshot)
bad['generation'] = 1
assert list(snapshot_validator.iter_errors(bad)), 'generation without state'
present = copy.deepcopy(snapshot)
present['generation'] = 1
present['state_digest'] = 'b' * 64
present['entries'][-1]['presence'] = {'kind': 'file', 'digest': 'b' * 64, 'mode': 420}
snapshot_validator.validate(present)
bad_gen = copy.deepcopy(present)
bad_gen['generation'] = 0
assert list(snapshot_validator.iter_errors(bad_gen)), 'state without generation'
for control in ('.agentfoundry/config.json', '.agentfoundry/state/manifest.json'):
    bad = copy.deepcopy(snapshot)
    bad['entries'] = [entry for entry in bad['entries'] if entry['path'] != control]
    assert list(snapshot_validator.iter_errors(bad)), control
for field, value in [('state_digest', 'invalid'), ('schema', 'agentfoundry.snapshot/v99')]:
    bad = copy.deepcopy(snapshot)
    bad[field] = value
    assert list(snapshot_validator.iter_errors(bad)), field
for presence in [{'kind': 'symlink'}, {'kind': 'absent', 'digest': 'a' * 64},
                 {'kind': 'file', 'digest': 'a' * 64, 'mode': 4095}]:
    bad = copy.deepcopy(snapshot)
    bad['entries'][0]['presence'] = presence
    assert list(snapshot_validator.iter_errors(bad)), presence
stored_plan_validator = make_validator('stored-plan.json')
stored_plan = {
    'schema': 'agentfoundry.stored-plan/v1',
    'root': '/fixture',
    'root_identity': '1:2:/fixture',
    'payload_digest': 'a' * 64,
    'choices': {key: False for key in ('merge', 'replace', 'refresh', 'wisdom', 'claude')},
    'operations': [{'target': 'AGENTS.md', 'before': None, 'after': 'b' * 64, 'mode': 420}],
}
stored_plan_validator.validate(stored_plan)
for mut in (
    lambda d: d.__setitem__('root_identity', ''),
    lambda d: d.__setitem__('extra', True),
    lambda d: d['operations'][0].__setitem__('after', 'invalid'),
    lambda d: d['operations'][0].__setitem__('mode', 512),
):
    bad = copy.deepcopy(stored_plan)
    mut(bad)
    assert list(stored_plan_validator.iter_errors(bad)), 'stored-plan negative failed'

journal_validator = make_validator('journal.json')
journal = {
    'schema': 'agentfoundry.journal/v1',
    'id': 'abc123',
    'root': '/fixture',
    'plan_hash': 'c' * 64,
    'phase': 'Prepared',
    'plan': stored_plan,
}
for phase in ('Prepared', 'Applying', 'RollingBack', 'Recovered', 'CoreCommitted', 'Complete'):
    ok = copy.deepcopy(journal)
    ok['phase'] = phase
    journal_validator.validate(ok)
for mut in (
    lambda d: d.__setitem__('phase', 'UnknownPhase'),
    lambda d: d.__setitem__('plan_hash', 'short'),
    lambda d: d.__setitem__('extra', 1),
):
    bad = copy.deepcopy(journal)
    mut(bad)
    assert list(journal_validator.iter_errors(bad)), 'journal negative failed'

release_validator = make_validator('release.json')
platforms = (
    'aarch64-apple-darwin',
    'x86_64-apple-darwin',
    'x86_64-unknown-linux-gnu',
    'aarch64-unknown-linux-gnu',
    'x86_64-pc-windows-msvc',
)
release_doc = {
    'schema': 'agentfoundry.release/v1',
    'version': '0.1.1',
    'tag': 'v0.1.1',
    'source_commit': 'a' * 40,
    'payload_digest': 'b' * 64,
    'state_schema_min': 1,
    'state_schema_max': 1,
    'handoff_protocol': 1,
    'assets': [
        {
            'platform': p,
            'name': f'agentfoundry-{p}',
            'size': 1024,
            'sha256': 'c' * 64,
            'checksum_name': f'agentfoundry-{p}.sha256',
        }
        for p in platforms
    ],
}
release_validator.validate(release_doc)
for mut in (
    lambda d: d['assets'][0].__setitem__('name', 'binary#frag'),
    lambda d: d['assets'][0].__setitem__('name', '../bin'),
    lambda d: d.__setitem__('assets', d['assets'][:4]),
    lambda d: d.__setitem__('handoff_protocol', 2),
    lambda d: d.__setitem__('extra', True),
):
    bad = copy.deepcopy(release_doc)
    mut(bad)
    assert list(release_validator.iter_errors(bad)), 'release negative failed'

activation_validator = make_validator('activation.json')
activation = {
    'schema': 'agentfoundry.activation/v1',
    'id': 'abc123',
    'root_identity': '1:2:/fixture',
    'before_state': 'a' * 64,
    'after_state': 'b' * 64,
    'before_binary': 'c' * 64,
    'target': {
        'version': '0.1.1',
        'source': 'a' * 40,
        'payload_digest': 'b' * 64,
        'binary_digest': 'c' * 64,
    },
    'release': None,
    'mode': 493,
}
activation_validator.validate(activation)
activation_with_rel = copy.deepcopy(activation)
activation_with_rel['release'] = release_doc
activation_validator.validate(activation_with_rel)
for mut in (
    lambda d: d.pop('release'),
    lambda d: d.__setitem__('root_identity', ''),
    lambda d: d['target'].__setitem__('version', ''),
    lambda d: d['target'].__setitem__('source', ''),
    lambda d: d['target'].__setitem__('extra', True),
    lambda d: d.__setitem__('extra', True),
):
    bad = copy.deepcopy(activation)
    mut(bad)
    assert list(activation_validator.iter_errors(bad)), 'activation negative failed'

resolution_validator = make_validator('resolution.json')
resolution = {
    'schema': 'agentfoundry.resolution/v1',
    'id': 'abc123',
    'from_generation': 1,
    'to_payload_digest': 'a' * 64,
    'plan_digest': 'b' * 64,
    'frozen': present,
    'conflicts': [{'path': 'docs/agentfoundry/WORKFLOW.md', 'base': 'a' * 64, 'local': 'b' * 64, 'upstream': 'c' * 64}],
}
resolution_validator.validate(resolution)
for mut in (
    lambda d: d.__setitem__('conflicts', []),
    lambda d: d['frozen'].__setitem__('generation', 0),
):
    bad = copy.deepcopy(resolution)
    mut(bad)
    assert list(resolution_validator.iter_errors(bad)), 'resolution negative failed'

pending_resolution_validator = make_validator('pending-resolution.json')
pending_resolution = {
    'schema': 'agentfoundry.pending-resolution/v1',
    'id': 'abc123',
    'plan_digest': 'b' * 64,
    'frozen': present,
    'target': {
        'version': '0.1.1',
        'source': 'a' * 40,
        'payload_digest': 'b' * 64,
        'binary_digest': 'c' * 64,
    },
    'release': None,
    'conflicts': [{'target': 'docs/agentfoundry/WORKFLOW.md', 'base': 'a' * 64, 'local': 'b' * 64, 'upstream': 'c' * 64}],
}
pending_resolution_validator.validate(pending_resolution)
pending_with_rel = copy.deepcopy(pending_resolution)
pending_with_rel['release'] = release_doc
pending_resolution_validator.validate(pending_with_rel)
for mut in (
    lambda d: d.pop('release'),
    lambda d: d.__setitem__('conflicts', []),
    lambda d: d['target'].__setitem__('version', ''),
    lambda d: d['target'].__setitem__('extra', True),
    lambda d: d['conflicts'][0].__setitem__('extra', 1),
    lambda d: d['conflicts'][0].__setitem__('base', 'bad'),
):
    bad = copy.deepcopy(pending_resolution)
    mut(bad)
    assert list(pending_resolution_validator.iter_errors(bad)), 'pending-resolution negative failed'

import subprocess
output_validator = make_validator('command-result.json')
if len(sys.argv) < 2:
    raise SystemExit('usage: schemas.py BINARY')
binary = Path(sys.argv[1])
for args, expected_exit in [(['--version', '--json'], 0), (['--unsupported-flag', '--json'], 2)]:
    result = subprocess.run([str(binary), *args], capture_output=True, text=True)
    assert result.returncode == expected_exit
    output_validator.validate(json.loads(result.stdout))
print(f'schema validation: {len(schema_docs)} schemas and negative boundaries passed')
