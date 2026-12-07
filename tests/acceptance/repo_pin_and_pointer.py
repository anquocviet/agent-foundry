#!/usr/bin/env python3
"""T-044 / T-045 / T-028: repository executable containment and pinned release pointer continuation.

Usage:
  python3 -B tests/acceptance/repo_pin_and_pointer.py \
    FAULT_BASELINE OTHER_FAULT_BINARY \
    API_V010 META_V010 ASSET_V010 \
    API_V011 META_V011 ASSET_V011

Serves captured published release bytes over loopback HTTP via the fault-only port
override; never contacts or alters remote production releases.
"""
import difflib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

sys.dont_write_bytecode = True

from native_matrix import snapshot


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def current_platform() -> str:
    if sys.platform == 'win32':
        return 'x86_64-pc-windows-msvc'
    platform = 'aarch64' if os.uname().machine in ('aarch64', 'arm64') else 'x86_64'
    return platform + ('-apple-darwin' if sys.platform == 'darwin' else '-unknown-linux-gnu')


def clean_env(extra: dict | None = None) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(('AF_', 'AGENTFOUNDRY_'))
    }
    if extra:
        env.update(extra)
    return env


def run_cmd(cmd: list[str], env: dict) -> tuple[int, dict]:
    result = subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=180,
    )
    return result.returncode, json.loads(result.stdout)


def run_installed(root: Path, *args: str, env: dict) -> tuple[int, dict]:
    if sys.platform == 'win32':
        cmd = [
            'powershell.exe',
            '-NoProfile',
            '-ExecutionPolicy',
            'Bypass',
            '-File',
            str(root / 'scripts/agentfoundry.ps1'),
            *args,
            '--directory',
            str(root),
            '--json',
        ]
    else:
        cmd = [
            str(root / 'scripts/bin/agentfoundry'),
            *args,
            '--directory',
            str(root),
            '--json',
        ]
    return run_cmd(cmd, env)


def installed_bin(root: Path) -> Path:
    return root / ('scripts/bin/agentfoundry.exe' if sys.platform == 'win32' else 'scripts/bin/agentfoundry')


def load_release(api_path: Path, meta_path: Path, asset_path: Path, platform: str) -> dict:
    api_bytes = api_path.read_bytes()
    meta_bytes = meta_path.read_bytes()
    asset_bytes = asset_path.read_bytes()
    api = json.loads(api_bytes)
    meta = json.loads(meta_bytes)
    assert api['tag_name'] == meta['tag'] and not api['draft'] and not api['prerelease'], (api, meta)
    asset = next(a for a in meta['assets'] if a['platform'] == platform)
    assert asset['size'] == len(asset_bytes), (asset, len(asset_bytes))
    assert asset['sha256'] == sha256_bytes(asset_bytes), asset

    export_env = clean_env()
    out = subprocess.check_output(
        [str(asset_path), 'distribution', '--json'],
        env=export_env,
        text=True,
        encoding='utf-8',
        timeout=120,
    )
    export = json.loads(out)['data']
    assert (
        export['version'],
        export['source'],
        export['payload_digest'],
        export['binary_digest'],
    ) == (
        meta['version'],
        meta['source_commit'],
        meta['payload_digest'],
        asset['sha256'],
    ), export
    manifest = json.loads(export['manifest'])
    entry = next(e for e in manifest['entries'] if e['target'] == 'docs/agentfoundry/WORKFLOW.md')
    incoming_workflow = bytes.fromhex(
        next(p['bytes'] for p in export['payload'] if p['source'] == entry['source'])
    )
    return {
        'api_bytes': api_bytes,
        'meta_bytes': meta_bytes,
        'asset_bytes': asset_bytes,
        'meta': meta,
        'asset': asset,
        'tag': meta['tag'],
        'workflow_target': entry['target'],
        'incoming_workflow': incoming_workflow,
    }


def make_workflow_conflict(root: Path, workflow_rel: str, incoming: bytes) -> Path:
    workflow = root / workflow_rel
    old = workflow.read_bytes().splitlines(keepends=True)
    new = incoming.splitlines(keepends=True)
    changes = [
        op
        for op in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
        if op[0] == 'replace' and op[1] < op[2]
    ]
    assert changes, 'baseline and candidate need a changed WORKFLOW line'
    _, start, end, _, _ = changes[0]
    workflow.write_bytes(b''.join(old[:start]) + b'Consumer conflict\n' + b''.join(old[end:]))
    return workflow


def main() -> None:
    assert len(sys.argv) == 9, (
        'Usage: python3 -B tests/acceptance/repo_pin_and_pointer.py '
        'FAULT_BASELINE OTHER_FAULT_BINARY API_V010 META_V010 ASSET_V010 '
        'API_V011 META_V011 ASSET_V011'
    )
    (
        baseline_path,
        other_path,
        api_010_path,
        meta_010_path,
        asset_010_path,
        api_011_path,
        meta_011_path,
        asset_011_path,
    ) = map(lambda p: Path(p).resolve(), sys.argv[1:])

    platform = current_platform()
    probe_env = clean_env()
    baseline_id = json.loads(
        subprocess.check_output(
            [str(baseline_path), '--version', '--json'],
            env=probe_env,
            text=True,
            encoding='utf-8',
            timeout=60,
        )
    )['data']
    other_id = json.loads(
        subprocess.check_output(
            [str(other_path), '--version', '--json'],
            env=probe_env,
            text=True,
            encoding='utf-8',
            timeout=60,
        )
    )['data']
    assert baseline_id['fault_injection'] is True, baseline_id
    assert tuple(map(int, baseline_id['version'].split('.'))) < (0, 1, 0), baseline_id
    assert other_id['fault_injection'] is True, other_id
    assert other_id['version'] != baseline_id['version'], (baseline_id, other_id)
    assert sha256_bytes(other_path.read_bytes()) != sha256_bytes(baseline_path.read_bytes())

    rel_010 = load_release(api_010_path, meta_010_path, asset_010_path, platform)
    rel_011 = load_release(api_011_path, meta_011_path, asset_011_path, platform)
    assert rel_010['meta']['version'] == '0.1.0' and rel_011['meta']['version'] == '0.1.1'

    routes = {}
    for rel in (rel_010, rel_011):
        prefix = f"/anquocviet/agent-foundry/releases/download/{rel['tag']}/"
        asset = rel['asset']
        routes[prefix + 'agentfoundry-release.json'] = rel['meta_bytes']
        routes[prefix + asset['name']] = rel['asset_bytes']
        routes[prefix + asset['checksum_name']] = f"{asset['sha256']}  {asset['name']}\n".encode('utf-8')

    current_pointer = {'api': rel_010['api_bytes']}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path == '/repos/anquocviet/agent-foundry/releases/latest':
                body = current_pointer['api']
            else:
                body = routes.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.send_header('Content-Length', str(len(body) if body is not None else 0))
            self.end_headers()
            if body is not None:
                self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    env = clean_env({'AGENTFOUNDRY_RELEASE_HTTP_PORT': str(server.server_port)})
    try:
        # ------------------------------------------------------------------
        # Part A — T-044: Cross-repository executable containment
        # ------------------------------------------------------------------
        with tempfile.TemporaryDirectory(prefix='af-t044-') as tmp:
            base = Path(tmp)
            repo_a = base / 'repo-a'
            repo_b = base / 'repo-b'

            code, res = run_cmd([str(other_path), 'install', '--directory', str(repo_a), '--json'], env)
            assert code == 0 and res['code'] == 'OK', res
            code, res = run_cmd([str(baseline_path), 'install', '--directory', str(repo_b), '--json'], env)
            assert code == 0 and res['code'] == 'OK', res

            bin_a = installed_bin(repo_a)
            bin_b = installed_bin(repo_b)
            snap_a = snapshot(repo_a)
            snap_b = snapshot(repo_b)

            # Offline cross-repository update must refuse without modifying either repo.
            code, res = run_cmd([str(bin_a), 'update', '--offline', '--directory', str(repo_b), '--json'], env)
            assert code == 6 and res['code'] == 'MISSING_CAPABILITY' and res['mutation'] == 'none', res
            assert snapshot(repo_a) == snap_a and snapshot(repo_b) == snap_b

            # Online cross-repository update containment checks.
            if sys.platform == 'win32':
                code, res = run_cmd([str(bin_a), 'update', '--directory', str(repo_b), '--json'], env)
                assert code == 6 and res['code'] == 'MISSING_CAPABILITY' and res['mutation'] == 'none', res
                assert snapshot(repo_a) == snap_a and snapshot(repo_b) == snap_b

                worker_a = base / 'worker_a.exe'
                shutil.copy2(bin_a, worker_a)

                env_sel_a = clean_env({
                    'AGENTFOUNDRY_RELEASE_HTTP_PORT': str(server.server_port),
                    'AF_WORKER': '1',
                    'AF_SELECTED_BINARY': str(bin_a),
                })
                code, res = run_cmd([str(worker_a), 'update', '--directory', str(repo_b), '--json'], env_sel_a)
                assert code == 2 and res['code'] == 'INVALID_ARGUMENT' and res['mutation'] == 'none', res
                assert snapshot(repo_a) == snap_a and snapshot(repo_b) == snap_b

                env_sel_b = clean_env({
                    'AGENTFOUNDRY_RELEASE_HTTP_PORT': str(server.server_port),
                    'AF_WORKER': '1',
                    'AF_SELECTED_BINARY': str(bin_b),
                })
                code, res = run_cmd([str(worker_a), 'update', '--directory', str(repo_b), '--json'], env_sel_b)
                assert code == 5 and res['code'] == 'INTEGRITY_FAILURE' and res['mutation'] == 'none', res
                assert snapshot(repo_a) == snap_a and snapshot(repo_b) == snap_b
            else:
                code, res = run_cmd([str(bin_a), 'update', '--directory', str(repo_b), '--json'], env)
                assert code == 2 and res['code'] == 'INVALID_ARGUMENT' and res['mutation'] == 'none', res
                assert snapshot(repo_a) == snap_a and snapshot(repo_b) == snap_b

            # Stage a real conflict in repo_b against v0.1.0, then continue via repo_a entrypoint.
            workflow_b = make_workflow_conflict(repo_b, rel_010['workflow_target'], rel_010['incoming_workflow'])
            code, res = run_installed(repo_b, 'update', env=env)
            assert code == 3 and res['code'] == 'CONFLICT_PENDING' and res['mutation'] == 'staged_only', res
            control_b = repo_b / '.agentfoundry/runtime/resolution.json'
            session_b = json.loads(control_b.read_bytes())
            for index in range(len(session_b['conflicts'])):
                resolved = repo_b / '.agentfoundry/runtime/resolutions' / session_b['id'] / str(index) / 'RESOLVED'
                resolved.write_bytes(b'Repo B resolved workflow\n')

            if sys.platform == 'win32':
                continue_cmd = [
                    'powershell.exe',
                    '-NoProfile',
                    '-ExecutionPolicy',
                    'Bypass',
                    '-File',
                    str(repo_a / 'scripts/agentfoundry.ps1'),
                    'update',
                    '--continue',
                    '--directory',
                    str(repo_b),
                    '--json',
                ]
            else:
                continue_cmd = [str(bin_a), 'update', '--continue', '--directory', str(repo_b), '--json']
            code, res = run_cmd(continue_cmd, env)
            assert code == 0 and res['code'] == 'OK' and res['mutation'] == 'applied', res
            assert snapshot(repo_a) == snap_a
            assert not control_b.exists()
            assert workflow_b.read_bytes() == b'Repo B resolved workflow\n'
            assert sha256_bytes(bin_b.read_bytes()) == rel_010['asset']['sha256']

        print('T-044: cross-repository containment and pinned continuation passed')

        # ------------------------------------------------------------------
        # Part B — T-045 & T-028: Pinned release pointer transition (0.1.0 -> 0.1.1)
        # ------------------------------------------------------------------
        with tempfile.TemporaryDirectory(prefix='af-t045-') as tmp:
            repo_ptr = Path(tmp) / 'consumer'
            code, res = run_cmd([str(baseline_path), 'install', '--directory', str(repo_ptr), '--json'], env)
            assert code == 0 and res['code'] == 'OK', res

            workflow_ptr = make_workflow_conflict(repo_ptr, rel_010['workflow_target'], rel_010['incoming_workflow'])
            current_pointer['api'] = rel_010['api_bytes']
            code, res = run_installed(repo_ptr, 'update', env=env)
            assert code == 3 and res['code'] == 'CONFLICT_PENDING' and res['mutation'] == 'staged_only', res

            control_ptr = repo_ptr / '.agentfoundry/runtime/resolution.json'
            session_ptr = json.loads(control_ptr.read_bytes())
            assert session_ptr['release']['version'] == '0.1.0'
            assert session_ptr['target']['binary_digest'] == rel_010['asset']['sha256']

            # Flip latest pointer from v0.1.0 to v0.1.1 and verify observation changes.
            current_pointer['api'] = rel_011['api_bytes']
            code, obs = run_installed(repo_ptr, 'status', '--check-updates', env=env)
            assert code == 0 and obs['code'] == 'OK', obs
            assert obs['data']['release_observation']['metadata']['version'] == '0.1.1', obs

            resolved_files = []
            for index in range(len(session_ptr['conflicts'])):
                resolved = repo_ptr / '.agentfoundry/runtime/resolutions' / session_ptr['id'] / str(index) / 'RESOLVED'
                resolved.write_bytes(b'Pinned v0.1.0 resolution\n')
                resolved_files.append(resolved)

            # T-028: normal update while session exists must return SESSION_EXISTS (exit 1) and preserve RESOLVED.
            code, res = run_installed(repo_ptr, 'update', env=env)
            assert code == 1 and res['code'] == 'SESSION_EXISTS' and res['mutation'] == 'none', res
            for resolved in resolved_files:
                assert resolved.read_bytes() == b'Pinned v0.1.0 resolution\n'
            assert json.loads(control_ptr.read_bytes())['release']['version'] == '0.1.0'

            # Dry-run preview must not mutate consumer or session state.
            before_preview = snapshot(repo_ptr)
            code, res = run_installed(repo_ptr, 'update', '--continue', '--dry-run', env=env)
            assert code == 0 and res['code'] == 'OK' and res['mutation'] == 'none', res
            assert snapshot(repo_ptr) == before_preview

            # Continuation with latest pointer at v0.1.1 must activate exact pinned v0.1.0.
            code, res = run_installed(repo_ptr, 'update', '--continue', env=env)
            assert code == 0 and res['code'] == 'OK' and res['mutation'] == 'applied', res
            assert not control_ptr.exists()
            assert workflow_ptr.read_bytes() == b'Pinned v0.1.0 resolution\n'

            ptr_bin = installed_bin(repo_ptr)
            assert sha256_bytes(ptr_bin.read_bytes()) == rel_010['asset']['sha256']
            activated = json.loads(
                subprocess.check_output(
                    [str(ptr_bin), '--version', '--json'],
                    env=probe_env,
                    text=True,
                    encoding='utf-8',
                    timeout=60,
                )
            )['data']
            assert (
                activated['version'],
                activated['distribution'],
                activated['fault_injection'],
            ) == ('0.1.0', 'stable', False), activated

            for cmd in (('status',), ('doctor',)):
                code, res = run_installed(repo_ptr, *cmd, env=env)
                assert code == 0 and res['code'] == 'OK', (cmd, res)
            for _ in range(2):
                code, res = run_installed(repo_ptr, 'recover', env=env)
                assert code == 0 and res['data']['recovery'] == 'not_needed', res

        print('T-045 / T-028: pinned release pointer transition and SESSION_EXISTS passed')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
