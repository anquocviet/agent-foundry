#!/usr/bin/env python3
"""T-042/T-046: public update rejection through the real HTTP/download/probe path.

Usage: python3 -B tests/acceptance/release_negative.py FAULT_BINARY
Local synthetic release only; never contacts or changes production releases.
"""
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

from native_matrix import snapshot

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None

PLATFORMS = ('aarch64-apple-darwin', 'x86_64-apple-darwin',
             'x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu',
             'x86_64-pc-windows-msvc')

ENVELOPE_VALIDATOR = (
    Draft202012Validator(
        json.loads(
            (Path(__file__).resolve().parents[2] / 'schemas/command-result.json').read_text(encoding='utf-8')
        )
    )
    if Draft202012Validator is not None
    else None
)


def cli(binary, root, env, *args, code=0, error='OK', launcher=None):
    if code == 1:
        code = 7 if error in ('NETWORK_ERROR', 'RELEASE_UNAVAILABLE') else 5
    if launcher is not None:
        cmd = [
            'powershell.exe',
            '-NoProfile',
            '-ExecutionPolicy',
            'Bypass',
            '-File',
            str(launcher),
            *args,
            '--directory',
            str(root),
            '--json',
        ]
    else:
        cmd = [str(binary), *args, '--directory', str(root), '--json']
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=100)
    value = json.loads(result.stdout)  # Also rejects multiple envelopes/trailing output.
    assert result.returncode == code, (args, result.returncode, value, result.stderr)
    if ENVELOPE_VALIDATOR is not None:
        ENVELOPE_VALIDATOR.validate(value)
    assert value['command'] == args[0], value
    assert value['schema'] == 'agentfoundry.command-result/v1', value
    assert value['status'] == ('ok' if code == 0 else 'blocked'), value
    assert value['code'] == error, value
    assert value['mutation'] == ('applied' if args[0] == 'install' else 'none'), value
    assert isinstance(value['data'], dict), value
    assert all(isinstance(item, str) for item in value['warnings']), value
    assert all(set(item) == {'message', 'next_action'} and
               all(isinstance(text, str) for text in item.values())
               for item in value['errors']), value
    assert bool(value['errors']) == (code != 0), value
    assert set(value) == {'schema', 'command', 'status', 'code', 'mutation',
                          'data', 'warnings', 'errors'}, value
    return value


def build_probe_pair(work, trace, export_path):
    if sys.platform != 'win32':
        probe = ('#!' + sys.executable + '\n'
                 'import hashlib,json,pathlib,sys\n'
                 f'with open({str(trace)!r}, "a") as log: log.write(json.dumps(sys.argv[1:])+"\\n")\n'
                 'if sys.argv[1:] != ["distribution", "--json"]: sys.exit(97)\n'
                 f'data=json.loads(pathlib.Path({str(export_path)!r}).read_text())\n'
                 'data["binary_digest"]=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()\n'
                 'print(json.dumps(data))\n'
                 '# hash fixture: A\n').encode()
        wrong_hash_probe = probe[:-2] + b'B\n'
        assert len(wrong_hash_probe) == len(probe)
        wrong_hash_path = work / 'wrong-hash-probe'
        wrong_hash_path.write_bytes(wrong_hash_probe)
        wrong_hash_path.chmod(0o755)
        return probe, wrong_hash_probe, wrong_hash_path

    src = work / 'probe.rs'
    trace_lit = json.dumps(str(trace))
    export_lit = json.dumps(str(export_path))
    src.write_text(
        'use std::io::Write;\n'
        'fn main() {\n'
        '    let args: Vec<String> = std::env::args().skip(1).collect();\n'
        f'    let mut f = std::fs::OpenOptions::new().create(true).append(true).open({trace_lit}).unwrap();\n'
        '    let line = format!("[{}]\\n", args.iter().map(|a| format!("{a:?}")).collect::<Vec<_>>().join(", "));\n'
        '    f.write_all(line.as_bytes()).unwrap();\n'
        '    if args != ["distribution", "--json"] { std::process::exit(97); }\n'
        f'    let text = std::fs::read_to_string({export_lit}).unwrap();\n'
        '    print!("{text}");\n'
        '    #[cfg(fixture_b)] { let _ = "B"; }\n'
        '}\n',
        encoding='utf-8',
    )
    probe_a = work / 'probe_a.exe'
    probe_b = work / 'probe_b.exe'
    subprocess.run(['rustc', '-O', str(src), '-o', str(probe_a)], check=True, capture_output=True, text=True)
    subprocess.run(['rustc', '-O', '--cfg', 'fixture_b', str(src), '-o', str(probe_b)], check=True, capture_output=True, text=True)
    probe = probe_a.read_bytes()
    wrong_hash_probe = probe_b.read_bytes()
    assert hashlib.sha256(probe).hexdigest() != hashlib.sha256(wrong_hash_probe).hexdigest()
    return probe, wrong_hash_probe, probe_b


def main():
    binary = Path(sys.argv[1]).resolve()
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('AF_', 'AGENTFOUNDRY_'))
           and key not in ('GITHUB_TOKEN', 'GH_TOKEN')}
    with tempfile.TemporaryDirectory(prefix='af-release-negative-') as temp:
        work = Path(temp)
        root = work / 'consumer'
        root.mkdir()
        (root / 'private.txt').write_text('preserve consumer bytes\n')
        identity = cli(binary, root, env, 'version')['data']
        assert identity['fault_injection'] is True, identity
        exported = cli(binary, root, env, 'distribution')['data']
        cli(binary, root, env, 'install')
        selected = root / ('scripts/bin/agentfoundry.exe' if sys.platform == 'win32' else 'scripts/bin/agentfoundry')
        launcher = (root / 'scripts/agentfoundry.ps1') if sys.platform == 'win32' else None
        if sys.platform == 'win32':
            platform = 'x86_64-pc-windows-msvc'
        else:
            platform = ('aarch64' if os.uname().machine in ('aarch64', 'arm64') else 'x86_64')
            platform += '-apple-darwin' if sys.platform == 'darwin' else '-unknown-linux-gnu'
        version = str(int(identity['version'].split('.')[0]) + 1) + '.0.0'
        tag = 'v' + version
        prefix = '/anquocviet/agent-foundry/releases/download/' + tag + '/'
        latest = '/repos/anquocviet/agent-foundry/releases/latest'
        trace = work / 'launches.jsonl'
        export_path = work / 'export.json'
        probe, wrong_hash_probe, wrong_hash_path = build_probe_pair(work, trace, export_path)
        sha = hashlib.sha256(probe).hexdigest()
        probe_identity = copy.deepcopy(exported)
        probe_identity.update(version=version, source='a' * 40, binary_digest=sha)
        export_path.write_text(json.dumps(probe_identity))
        metadata = dict(schema='agentfoundry.release/v1', version=version, tag=tag,
                        source_commit='a' * 40, payload_digest=exported['payload_digest'],
                        state_schema_min=1, state_schema_max=1, handoff_protocol=1,
                        assets=[dict(platform=p,
                                     name='agentfoundry-' + p + ('.exe' if p.endswith('windows-msvc') else ''),
                                     size=len(probe), sha256=sha,
                                     checksum_name='agentfoundry-' + p + ('.exe' if p.endswith('windows-msvc') else '') + '.sha256')
                                for p in PLATFORMS])
        asset = next(a for a in metadata['assets'] if a['platform'] == platform)
        api = dict(tag_name=tag, draft=False, prerelease=False,
                   assets=[dict(name=name) for name in
                           ['agentfoundry-release.json'] +
                           [a[key] for a in metadata['assets']
                            for key in ('name', 'checksum_name')]])
        routes = {}
        requests = []
        auth_headers = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                requests.append(self.path)
                auth_headers.append((self.path, self.headers.get('Authorization')))
                status, body, headers, delay, truncated = routes.get(
                    self.path, (404, b'', {}, 0, False))
                if status == 0:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.connection.close()
                    return
                self.send_response(status)
                self.send_header('Content-Length', str(len(body) + (100 if truncated else 0)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    if delay:
                        self.wfile.write(body[:1])
                        self.wfile.flush()
                        time.sleep(delay)
                        self.wfile.write(body[1:])
                    else:
                        self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env['AGENTFOUNDRY_RELEASE_HTTP_PORT'] = str(server.server_port)
        count = 0

        def reset(meta=None, pointer=None, candidate=probe, tag_override=None):
            active_tag = tag_override or tag
            active_prefix = '/anquocviet/agent-foundry/releases/download/' + active_tag + '/'
            routes.clear()
            routes[latest] = (200, json.dumps(pointer or api).encode(), {}, 0, False)
            routes[active_prefix + 'agentfoundry-release.json'] = (
                200, json.dumps(meta or metadata).encode(), {}, 0, False)
            routes[active_prefix + asset['name']] = (200, candidate, {}, 0, False)
            routes[active_prefix + asset['checksum_name']] = (
                200, f"{sha}  {asset['name']}\n".encode(), {}, 0, False)
            requests.clear()
            auth_headers.clear()
            trace.unlink(missing_ok=True)

        def check(name, error, launches=0, code=1, message=None, args=('update',)):
            nonlocal count
            before = snapshot(root)
            started = time.monotonic()
            value = cli(selected, root, env, *args, code=code, error=error, launcher=launcher)
            elapsed = time.monotonic() - started
            assert snapshot(root) == before, name
            actual = [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
            assert actual == [['distribution', '--json']] * launches, (name, actual)
            if message:
                assert any(message in e['message'] for e in value['errors']), (name, value)
            count += 1
            print(f'{name}: {error}; probes={launches}; consumer unchanged; {elapsed:.2f}s', flush=True)
            return elapsed

        try:
            reset()
            check('valid release observation', 'OK', code=0, args=('status', '--check-updates'))
            reset()
            check('valid verified probe preview', 'OK', launches=1, code=0, args=('update', '--dry-run'))
            reset()
            before_token = snapshot(root)
            token_env = dict(env, GITHUB_TOKEN='af-test-token-123')
            cli(selected, root, token_env, 'update', '--dry-run', code=0, error='OK', launcher=launcher)
            assert snapshot(root) == before_token, 'GITHUB_TOKEN update dry-run mutated consumer'
            assert (latest, 'Bearer af-test-token-123') in auth_headers, auth_headers
            download_auths = [(p, h) for p, h in auth_headers if p != latest]
            assert download_auths and all(h is None for _, h in download_auths), auth_headers
            count += 1
            print('GITHUB_TOKEN scoped to API only: OK; probes=1; consumer unchanged', flush=True)
            for field, wrong, message in (
                    ('version', '99.0.0', 'candidate version mismatch'),
                    ('source', 'b' * 40, 'candidate source identity mismatch'),
                    ('payload_digest', 'c' * 64, 'candidate payload_digest mismatch')):
                changed = dict(probe_identity, **{field: wrong})
                export_path.write_text(json.dumps(changed))
                reset()
                check('probe ' + field, 'INTEGRITY_FAILURE', launches=1, message=message)
            export_path.write_text(json.dumps(probe_identity))
            trace.unlink(missing_ok=True)
            proof = subprocess.run([str(wrong_hash_path), 'distribution', '--json'],
                                   env=env, capture_output=True, timeout=30)
            assert proof.returncode == 0, proof.stderr
            assert trace.read_text().splitlines() == ['["distribution", "--json"]']
            reset(candidate=wrong_hash_probe)
            check('asset hash mismatch', 'INTEGRITY_FAILURE', message='digest mismatch')
            reset(candidate=probe + b'\x00' if sys.platform == 'win32' else probe[:-1])
            check('asset size mismatch', 'INTEGRITY_FAILURE', message='size mismatch')
            for label, ver_override, message in (
                    ('downgrade rejected', '0.0.1', 'downgrade'),
                    ('same-version identity mismatch', identity['version'], 'immutable same-version')):
                ver_tag = 'v' + ver_override
                ver_meta = dict(metadata, version=ver_override, tag=ver_tag, source_commit='c' * 40)
                ver_api = dict(api, tag_name=ver_tag)
                reset(meta=ver_meta, pointer=ver_api, tag_override=ver_tag)
                check(label, 'INTEGRITY_FAILURE', launches=0, message=message)
            for label, body in (
                    ('sidecar digest', f"{'0' * 64}  {asset['name']}\n".encode()),
                    ('sidecar filename', f'{sha}  wrong-name\n'.encode()),
                    ('sidecar invalid UTF-8', b'\xff')):
                reset()
                routes[prefix + asset['checksum_name']] = (200, body, {}, 0, False)
                check(label, 'INTEGRITY_FAILURE')
            for field, wrong in (('source_commit', 'invalid'), ('payload_digest', 'invalid'),
                                 ('handoff_protocol', 2), ('tag', 'v99.0.0')):
                reset(meta=dict(metadata, **{field: wrong}))
                check('invalid metadata ' + field, 'INTEGRITY_FAILURE')
                assert prefix + asset['name'] not in requests
            for name in ('binary#fragment', 'binary%2fother', '../binary', 'binary\\other'):
                changed = copy.deepcopy(metadata)
                changed_asset = next(a for a in changed['assets'] if a['platform'] == platform)
                changed_asset.update(name=name, checksum_name=name + '.sha256')
                reset(meta=changed)
                check('unsafe asset name ' + name, 'INTEGRITY_FAILURE')
                assert requests == [latest, prefix + 'agentfoundry-release.json'], requests
            changed = copy.deepcopy(metadata)
            changed['assets'][0]['platform'] = changed['assets'][1]['platform']
            reset(meta=changed)
            check('duplicate metadata platform', 'INTEGRITY_FAILURE')
            assert requests == [latest, prefix + 'agentfoundry-release.json'], requests
            pointer = copy.deepcopy(api)
            pointer['assets'][1]['name'] = 'substituted-binary'
            reset(pointer=pointer)
            check('API asset substitution', 'INTEGRITY_FAILURE')
            assert requests == [latest, prefix + 'agentfoundry-release.json'], requests
            pointer = copy.deepcopy(api)
            pointer['assets'][0] = pointer['assets'][1]
            reset(pointer=pointer)
            check('duplicate API asset', 'INTEGRITY_FAILURE')
            pointer = dict(api, tag_name='v99.0.0')
            reset(pointer=pointer)
            routes['/anquocviet/agent-foundry/releases/download/v99.0.0/agentfoundry-release.json'] = routes[prefix + 'agentfoundry-release.json']
            check('pointer metadata tag mismatch', 'INTEGRITY_FAILURE')
            for path, error in ((latest, 'NETWORK_ERROR'),
                                (prefix + 'agentfoundry-release.json', 'INVALID_STATE')):
                reset()
                routes[path] = (200, b'{', {}, 0, False)
                check('malformed JSON ' + path, error)
            for label, response, error in (
                    ('HTTP 404', (404, b'', {}, 0, False), 'RELEASE_UNAVAILABLE'),
                    ('HTTP 503', (503, b'', {}, 0, False), 'NETWORK_ERROR'),
                    ('connection closed', (0, b'', {}, 0, False), 'NETWORK_ERROR'),
                    ('truncated response', (200, b'{', {}, 0, True), 'NETWORK_ERROR'),
                    ('untrusted redirect', (302, b'', {'Location': 'https://example.com/evil'}, 0, False), 'NETWORK_ERROR'),
                    ('redirect loop', (302, b'', {'Location': latest}, 0, False), 'NETWORK_ERROR')):
                reset()
                routes[latest] = response
                check(label, error)
                if label == 'untrusted redirect':
                    assert requests == [latest], requests
            reset()
            routes[latest] = (200, json.dumps(api).encode(), {}, 32, False)
            elapsed = check('slow body deadline', 'NETWORK_ERROR')
            assert 25 <= elapsed < 40, elapsed
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        print(f'release negative acceptance passed: {count} scenarios; local synthetic transport only')


if __name__ == '__main__':
    main()
