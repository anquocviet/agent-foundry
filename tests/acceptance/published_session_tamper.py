#!/usr/bin/env python3
"""Exercise public stable conflict continuation with captured published release bytes.

Usage: python3 -B tests/acceptance/published_session_tamper.py FAULT_BASELINE API_JSON METADATA_JSON NATIVE_ASSET
The fault baseline must be older than the release and have a different WORKFLOW
payload. Inputs are captured release assets; HTTP serves them locally and never
changes a remote release. This checks consistency, not signatures or authenticity.
"""
import copy
import difflib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from native_matrix import snapshot


def main():
    baseline, api_path, metadata_path, asset_path = map(lambda p: Path(p).resolve(), sys.argv[1:])
    api_bytes, metadata_bytes, candidate = (p.read_bytes() for p in (api_path, metadata_path, asset_path))
    api, metadata = json.loads(api_bytes), json.loads(metadata_bytes)
    if sys.platform == 'win32':
        platform = 'x86_64-pc-windows-msvc'
    else:
        platform = ('aarch64' if os.uname().machine in ('aarch64', 'arm64') else 'x86_64')
        platform += '-apple-darwin' if sys.platform == 'darwin' else '-unknown-linux-gnu'
    asset = next(a for a in metadata['assets'] if a['platform'] == platform)
    assert api['tag_name'] == metadata['tag'] and not api['draft'] and not api['prerelease']
    assert asset['size'] == len(candidate) and asset['sha256'] == hashlib.sha256(candidate).hexdigest()
    env = {k: v for k, v in os.environ.items() if not k.startswith(('AF_', 'AGENTFOUNDRY_'))}

    def run(binary, root, *args):
        result = subprocess.run([str(binary), *args, '--directory', str(root), '--json'],
                                env=env, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=180)
        return result.returncode, json.loads(result.stdout)

    def run_installed(root, *args):
        if sys.platform == 'win32':
            cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   str(root / 'scripts/agentfoundry.ps1'), *args, '--directory', str(root), '--json']
        else:
            cmd = [str(root / 'scripts/bin/agentfoundry'), *args, '--directory', str(root), '--json']
        result = subprocess.run(cmd, env=env, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=180)
        return result.returncode, json.loads(result.stdout)

    identity = json.loads(subprocess.check_output([str(baseline), '--version', '--json'], env=env))['data']
    assert identity['fault_injection'] and tuple(map(int, identity['version'].split('.'))) < tuple(map(int, metadata['version'].split('.')))
    export = json.loads(subprocess.check_output([str(asset_path), 'distribution', '--json'], env=env))['data']
    assert (export['version'], export['source'], export['payload_digest'], export['binary_digest']) == (
        metadata['version'], metadata['source_commit'], metadata['payload_digest'], asset['sha256'])
    manifest = json.loads(export['manifest'])
    entry = next(e for e in manifest['entries'] if e['target'] == 'docs/agentfoundry/WORKFLOW.md')
    incoming = bytes.fromhex(next(p['bytes'] for p in export['payload'] if p['source'] == entry['source']))
    tag = metadata['tag']
    prefix = '/anquocviet/agent-foundry/releases/download/' + tag + '/'
    routes = {
        '/repos/anquocviet/agent-foundry/releases/latest': api_bytes,
        prefix + 'agentfoundry-release.json': metadata_bytes,
        prefix + asset['name']: candidate,
        prefix + asset['checksum_name']: f"{asset['sha256']}  {asset['name']}\n".encode(),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            body = routes.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.send_header('Content-Length', str(len(body) if body is not None else 0))
            self.end_headers()
            if body is not None:
                self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    env['AGENTFOUNDRY_RELEASE_HTTP_PORT'] = str(server.server_port)
    try:
        with tempfile.TemporaryDirectory(prefix='af-published-session-') as directory:
            root = Path(directory)
            code, result = run(baseline, root, 'install')
            assert code == 0 and result['code'] == 'OK', result
            binary = root / ('scripts/bin/agentfoundry.exe' if sys.platform == 'win32' else 'scripts/bin/agentfoundry')
            workflow = root / entry['target']
            old = workflow.read_bytes().splitlines(keepends=True)
            new = incoming.splitlines(keepends=True)
            changes = [op for op in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
                       if op[0] == 'replace' and op[1] < op[2]]
            assert changes, 'baseline and published candidate need a changed WORKFLOW line'
            _, start, end, _, _ = changes[0]
            workflow.write_bytes(b''.join(old[:start]) + b'Consumer conflict\n' + b''.join(old[end:]))
            code, result = run_installed(root, 'update')
            assert code == 3 and result['code'] == 'CONFLICT_PENDING' and result['mutation'] == 'staged_only', result
            control = root / '.agentfoundry/runtime/resolution.json'
            original = control.read_bytes()
            session = json.loads(original)
            assert session['release'] == metadata and session['target']['binary_digest'] == asset['sha256']
            conflicts = session['conflicts']
            assert conflicts and any(c['target'] == entry['target'] for c in conflicts)
            for index, conflict in enumerate(conflicts):
                resolved = root / '.agentfoundry/runtime/resolutions' / session['id'] / str(index) / 'RESOLVED'
                assert conflict['target'] == entry['target'], conflict
                resolved.write_bytes(b'Consumer resolution\n')
            candidate_object = root / '.agentfoundry/backups' / session['id'] / 'objects' / asset['sha256']
            assert hashlib.sha256(candidate_object.read_bytes()).hexdigest() == asset['sha256']

            before = snapshot(root)
            code, result = run_installed(root, 'update', '--continue', '--dry-run')
            assert code == 0 and result['code'] == 'OK' and result['mutation'] == 'none', result
            assert snapshot(root) == before
            candidate_object.write_bytes(b'tampered published candidate')
            for options in (('--continue', '--dry-run'), ('--continue',)):
                before = snapshot(root)
                code, result = run_installed(root, 'update', *options)
                assert code == 8 and result['code'] == 'RECOVERY_BLOCKED' and result['mutation'] == 'none', result
                assert snapshot(root) == before
            candidate_object.write_bytes(candidate)
            for change in ('missing', 'source', 'payload', 'asset', 'protocol'):
                value = copy.deepcopy(session)
                if change == 'missing':
                    value['release'] = None
                elif change == 'source':
                    value['release']['source_commit'] = '0' * 40
                elif change == 'payload':
                    value['release']['payload_digest'] = '0' * 64
                elif change == 'asset':
                    next(a for a in value['release']['assets'] if a['platform'] == platform)['sha256'] = '0' * 64
                else:
                    value['release']['handoff_protocol'] = 2
                control.write_text(json.dumps(value), encoding='utf-8')
                for options in (('--continue', '--dry-run'), ('--continue',)):
                    before = snapshot(root)
                    code, result = run_installed(root, 'update', *options)
                    assert code == 5 and result['code'] == 'INTEGRITY_FAILURE' and result['mutation'] == 'none', (change, result)
                    assert snapshot(root) == before, change
            control.write_bytes(original)
            code, result = run_installed(root, 'update', '--continue')
            assert code == 0 and result['code'] == 'OK' and result['mutation'] == 'applied', result
            assert not control.exists() and workflow.read_bytes() == b'Consumer resolution\n'
            assert hashlib.sha256(binary.read_bytes()).hexdigest() == asset['sha256']
            state = json.loads((root / '.agentfoundry/state/manifest.json').read_bytes())
            assert (state['version'], state['source'], state['payload_digest'], state['binary_digest']) == (
                metadata['version'], metadata['source_commit'], metadata['payload_digest'], asset['sha256'])
            print('published fixture: stable conflict tampering refused; intact pinned candidate activated')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
