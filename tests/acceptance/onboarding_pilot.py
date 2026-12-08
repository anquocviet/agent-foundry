#!/usr/bin/env python3
"""AF-017 brownfield onboarding pilot and baseline/rerun improvement verification.

Usage: python3 -B tests/acceptance/onboarding_pilot.py BINARY_PATH
Exercises realistic brownfield onboarding without network access or consumer writes
during read-only inspect, dry-run install, and evidence capsule authentication.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True


def snapshot(root: Path) -> dict:
    return {
        p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode)
        for p in root.rglob('*')
        if p.is_file()
    }


def run_cli(binary: Path, root: Path, *args: str, expected_exit: int = 0) -> dict:
    proc = subprocess.run(
        [str(binary), *args, '--directory', str(root), '--json'],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=120,
    )
    assert proc.returncode == expected_exit, (args, proc.returncode, proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def main() -> None:
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix='af-onboarding-pilot-') as tmp:
        root = Path(tmp) / 'brownfield app'
        root.mkdir()
        (root / 'src').mkdir()
        (root / 'docs').mkdir()

        readme_bytes = b'# Sample Brownfield Service\n\nExisting project overview.\n'
        agents_bytes = b'Team policy:\r\n- Always run unit tests before commit.\r\n'
        arch_bytes = b'# Consumer Architecture\n\nExisting system boundary.\n'
        pkg_bytes = json.dumps({
            'name': 'brownfield-app',
            'scripts': {
                'test': 'python3 -m unittest',
                'lint': 'python3 -m py_compile src/app.py',
            },
        }, indent=2).encode('utf-8') + b'\n'
        app_bytes = (
            b'import sys\n'
            b'def main():\n'
            b'    if "--profile=prod" not in sys.argv[1:]:\n'
            b'        return 2\n'
            b'    print("service-ready")\n'
            b'    return 0\n'
            b'if __name__ == "__main__":\n'
            b'    raise SystemExit(main())\n'
        )
        env_secret = b'API_SECRET=do-not-expose\n'

        (root / 'README.md').write_bytes(readme_bytes)
        (root / 'AGENTS.md').write_bytes(agents_bytes)
        (root / 'docs/ARCHITECTURE.md').write_bytes(arch_bytes)
        (root / 'package.json').write_bytes(pkg_bytes)
        (root / 'src/app.py').write_bytes(app_bytes)
        (root / '.gitignore').write_bytes(b'.env\n')
        (root / '.env').write_bytes(env_secret)

        # 1. Read-only inspect reports declared scripts and excludes .env without mutating.
        before_inspect = snapshot(root)
        inspected = run_cli(binary, root, 'inspect')['data']
        assert inspected['commands_executed'] is False and inspected['network'] is False
        sources = {row['path']: row for row in inspected['sources']}
        assert 'package.json' in sources
        assert sources['package.json']['declared_commands'] == {
            'test': 'python3 -m unittest',
            'lint': 'python3 -m py_compile src/app.py',
        }
        assert '.env' not in sources
        assert snapshot(root) == before_inspect

        # 2. Dry-run merge install with refresh, claude, and wisdom creates nothing.
        install_flags = (
            'install', '--merge', '--refresh-agent-shim', '--claude', '--with-engineering-wisdom'
        )
        preview = run_cli(binary, root, *install_flags, '--dry-run')['data']
        assert preview['no_op'] is False
        assert snapshot(root) == before_inspect

        # 3. Actual install integrates AGENTS.md preserving CRLF outer bytes, preserves ARCHITECTURE.md.
        applied = run_cli(binary, root, *install_flags)
        assert applied['mutation'] == 'applied'
        installed_agents = (root / 'AGENTS.md').read_bytes()
        assert installed_agents.startswith(b'Team policy:\r\n- Always run unit tests before commit.\r\n')
        assert installed_agents.count(b'<!-- AGENTFOUNDRY:BEGIN -->') == 1
        assert (root / 'docs/ARCHITECTURE.md').read_bytes() == arch_bytes
        assert (root / 'README.md').read_bytes() == readme_bytes
        assert (root / 'CLAUDE.md').read_text(encoding='utf-8').count('@AGENTS.md') == 1
        assert (root / '.env').read_bytes() == env_secret

        manifest = json.loads((root / '.agentfoundry/state/manifest.json').read_text(encoding='utf-8'))
        owned_targets = {entry['target'] for entry in manifest['entries']}
        assert 'docs/ARCHITECTURE.md' not in owned_targets
        assert 'README.md' not in owned_targets
        assert any(t.endswith('agentfoundry-engineering-wisdom/SKILL.md') for t in owned_targets)

        # 4. Status and doctor succeed with observed capabilities and no false corruption.
        status = run_cli(binary, root, 'status')['data']
        assert status['installed'] is True
        assert status['entrypoint_integrated'] is True
        assert set(status['adapters']) == {'agents-md', 'claude'}
        assert status['addons'] == ['engineering-wisdom']
        assert status['local_modifications'] == []

        doctor = run_cli(binary, root, 'doctor')['data']
        checks = {c['capability']: c for c in doctor['checks']}
        assert checks['git']['result'] == 'Observed' and checks['python']['result'] == 'Observed'

        # 5. Pin git revision and run installed read-only evidence capsule + audit validation.
        git_env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0'}
        for cmd in (
            ['git', 'init', '--quiet', '--initial-branch=main'],
            ['git', 'add', '.'],
            ['git', '-c', 'user.name=Pilot', '-c', 'user.email=pilot@example.test',
             'commit', '--quiet', '-m', 'Baseline brownfield pilot'],
        ):
            subprocess.run(cmd, cwd=root, env=git_env, check=True, capture_output=True)
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()

        emitter = root / '.agents/skills/agentfoundry-onboard/scripts/emit_evidence_bundle.py'
        validator = root / '.agents/skills/agentfoundry-audit/scripts/validate_evidence_capsule.py'
        boundary_digest = hashlib.sha256(b'pilot-boundary-check').hexdigest()
        after_agents = (root / 'AGENTS.md').read_bytes().decode('utf-8') + '\nSee [app entrypoint](src/app.py).\n'
        spec = {
            'boundary': [
                {
                    'id': f'B{idx}',
                    'kind': kind,
                    'initial_evidence_sha256': boundary_digest,
                    'final_evidence_sha256': boundary_digest,
                    'result': 'Pass',
                    'notes': [],
                }
                for idx, kind in enumerate(('git', 'ignored_or_managed', 'runtime', 'temporary_paths'), 1)
            ],
            'claims': [
                {
                    'id': 'C1',
                    'hunk_id': 'H1',
                    'text': 'Application entry checks the --profile=prod flag in src/app.py.',
                    'classification': 'Observed',
                    'sources': [
                        {'path': 'src/app.py', 'start_line': 2, 'end_line': 6, 'role': 'implementation'}
                    ],
                }
            ],
            'hunks': [
                {
                    'id': 'H1',
                    'destination': 'AGENTS.md',
                    'unknowns': [],
                    'after_text': after_agents,
                }
            ],
            'limitations': ['Pilot exercised on synthetic brownfield repository fixture.'],
        }

        before_evidence = snapshot(root)
        emitted = subprocess.run(
            [sys.executable, '-B', str(emitter), '--repository', str(root),
             '--revision', revision, '--branch', 'main'],
            input=json.dumps(spec).encode('utf-8'),
            capture_output=True,
        )
        assert emitted.returncode == 0, (emitted.returncode, emitted.stdout, emitted.stderr)
        validated = subprocess.run(
            [sys.executable, '-B', str(validator), '--repository', str(root)],
            input=emitted.stdout,
            capture_output=True,
        )
        assert validated.returncode == 0, (validated.returncode, validated.stdout, validated.stderr)
        verdict = json.loads(validated.stdout.decode('utf-8'))
        assert verdict['valid'] is True and verdict['hunk_count'] == 1 and verdict['claim_count'] == 1
        assert snapshot(root) == before_evidence
        assert not list(root.rglob('__pycache__'))

        # 6. Improvement baseline failure -> single targeted intervention -> fresh rerun verification.
        baseline_run = subprocess.run([sys.executable, '-I', '-B', str(root / 'src/app.py')],
                                      capture_output=True, text=True)
        assert baseline_run.returncode == 2
        runner = root / 'run_check.py'
        runner.write_text(
            'import pathlib, subprocess, sys\n'
            'out = subprocess.check_output([sys.executable, "-I", "-B", "src/app.py", "--profile=prod"], text=True)\n'
            'pathlib.Path("artifact.txt").write_text(out, encoding="utf-8", newline="\\n")\n',
            encoding='utf-8',
        )
        fresh_run = subprocess.run([sys.executable, '-I', '-B', str(runner)],
                                   cwd=root, capture_output=True, text=True)
        assert fresh_run.returncode == 0
        expected_artifact_hash = hashlib.sha256(b'service-ready\n').hexdigest()
        actual_artifact_hash = hashlib.sha256((root / 'artifact.txt').read_bytes()).hexdigest()
        assert actual_artifact_hash == expected_artifact_hash

    print('onboarding pilot: brownfield inspect, merge install, evidence capsule, and baseline/rerun passed')


if __name__ == '__main__':
    main()
