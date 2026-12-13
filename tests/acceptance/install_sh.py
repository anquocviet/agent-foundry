#!/usr/bin/env python3
"""Acceptance tests for scripts/install.sh (jq fallback, API token scoping, retry/backoff, and guards).

Usage: python3 -B tests/acceptance/install_sh.py
Exercises unmodified scripts/install.sh with a mock curl binary in a controlled PATH.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

PLATFORMS = (
    'aarch64-apple-darwin',
    'x86_64-apple-darwin',
    'x86_64-unknown-linux-gnu',
    'aarch64-unknown-linux-gnu',
    'x86_64-pc-windows-msvc',
)

POSIX_TOOLS = (
    'awk',
    'bash',
    'cat',
    'chmod',
    'cp',
    'dirname',
    'env',
    'head',
    'mktemp',
    'mv',
    'rm',
    'sed',
    'sleep',
    'sort',
    'tail',
    'tr',
    'uname',
    'uniq',
    'wc',
)


def current_posix_platform() -> str:
    machine = os.uname().machine
    arch = 'aarch64' if machine in ('aarch64', 'arm64') else 'x86_64'
    if sys.platform == 'darwin':
        return f'{arch}-apple-darwin'
    if sys.platform.startswith('linux'):
        return f'{arch}-unknown-linux-gnu'
    raise RuntimeError(f'Unsupported POSIX platform for install_sh.py: {sys.platform}')


def build_restricted_path(bin_dir: Path, mock_curl_src: Path, include_jq: bool, include_python3: bool) -> str:
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in POSIX_TOOLS:
        resolved = shutil.which(tool)
        assert resolved is not None, f'Required POSIX tool missing on host: {tool}'
        dst = bin_dir / tool
        if not dst.exists():
            dst.symlink_to(resolved)

    hash_tool = shutil.which('sha256sum') or shutil.which('shasum')
    assert hash_tool is not None, 'sha256sum or shasum required'
    hash_dst = bin_dir / Path(hash_tool).name
    if not hash_dst.exists():
        hash_dst.symlink_to(hash_tool)

    curl_dst = bin_dir / 'curl'
    shutil.copy2(mock_curl_src, curl_dst)
    curl_dst.chmod(0o755)

    if include_python3:
        py_dst = bin_dir / 'python3'
        if not py_dst.exists():
            py_dst.symlink_to(sys.executable)

    if include_jq:
        jq_bin = shutil.which('jq')
        assert jq_bin is not None
        jq_dst = bin_dir / 'jq'
        if not jq_dst.exists():
            jq_dst.symlink_to(jq_bin)

    return str(bin_dir)


def write_mock_curl(path: Path) -> None:
    # Use a #!/bin/sh wrapper executing sys.executable so mock curl works even when python3 is absent from PATH.
    impl_path = path.with_suffix('.py')
    impl_path.write_text(
        '''import json, os, re, sys
from pathlib import Path

args = sys.argv[1:]
headers_out = None
config_files = []
url = None
i = 0
while i < len(args):
    a = args[i]
    if a == '-D':
        headers_out = args[i + 1]
        i += 2
    elif a == '-K':
        config_files.append(args[i + 1])
        i += 2
    elif a in ('-H', '--proto', '--connect-timeout', '--max-time'):
        i += 2
    elif a.startswith('-'):
        i += 1
    else:
        url = a
        i += 1

assert url is not None, args
assert not any('Authorization:' in a or 'secret-ci-token' in a for a in args), f'Token leaked in curl argv: {args}'

auth_header = None
for cfg in config_files:
    text = Path(cfg).read_text(encoding='utf-8')
    m = re.search(r'header\\s*=\\s*"Authorization:\\s*([^"]+)"', text)
    if m:
        auth_header = m.group(1)

state_path = Path(os.environ['MOCK_CURL_STATE'])
log_path = Path(os.environ['MOCK_CURL_LOG'])
state = json.loads(state_path.read_text(encoding='utf-8'))

with log_path.open('a', encoding='utf-8') as log:
    log.write(json.dumps({'url': url, 'auth': auth_header, 'used_config': bool(config_files)}) + '\\n')

queue = state.get('routes', {}).get(url)
if not queue:
    resp = {'status': 404, 'headers': {}, 'body_text': ''}
else:
    resp = queue.pop(0) if len(queue) > 1 else queue[0]
    state_path.write_text(json.dumps(state), encoding='utf-8')

if resp.get('curl_exit', 0) != 0:
    sys.exit(resp['curl_exit'])

status = resp['status']
headers = resp.get('headers', {})
if headers_out:
    lines = [f'HTTP/1.1 {status} Status']
    for k, v in headers.items():
        lines.append(f'{k}: {v}')
    Path(headers_out).write_text('\\r\\n'.join(lines) + '\\r\\n\\r\\n', encoding='utf-8')

if 'body_file' in resp:
    sys.stdout.buffer.write(Path(resp['body_file']).read_bytes())
else:
    sys.stdout.buffer.write(resp.get('body_text', '').encode('utf-8'))
''',
        encoding='utf-8',
    )
    wrapper = f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(impl_path))} "$@"\n'
    path.write_text(wrapper, encoding='utf-8')
    path.chmod(0o755)


def build_candidate_script(path: Path, version: str, source: str, payload_digest: str, distribution: str, fault_injection: bool, args_log: Path) -> bytes:
    py_script = path.with_suffix('.py')
    py_script.write_text(
        f'''import json, sys
from pathlib import Path

args = sys.argv[1:]
if args == ['--version', '--json']:
    print(json.dumps({{
        'schema': 'agentfoundry.command-result/v1',
        'command': 'version',
        'status': 'ok',
        'code': 'OK',
        'mutation': 'none',
        'data': {{
            'version': {version!r},
            'source': {source!r},
            'payload_digest': {payload_digest!r},
            'distribution': {distribution!r},
            'fault_injection': {fault_injection!r},
        }},
        'warnings': [],
        'errors': [],
    }}))
    sys.exit(0)

if args and args[0] == 'install':
    Path({str(args_log)!r}).write_text(json.dumps(args), encoding='utf-8')
    print(json.dumps({{'status': 'ok', 'forwarded': args}}))
    sys.exit(0)

sys.exit(2)
''',
        encoding='utf-8',
    )
    data = f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(py_script))} "$@"\n'.encode('utf-8')
    return data


def make_fixture(work: Path, platform: str, version: str = '1.0.0', source: str = 'a' * 40, payload_digest: str = 'b' * 64, distribution: str = 'stable', fault_injection: bool = False):
    tag = f'v{version}'
    args_log = work / 'forwarded-args.json'
    args_log.unlink(missing_ok=True)
    candidate_bytes = build_candidate_script(
        work / 'candidate_impl', version, source, payload_digest, distribution, fault_injection, args_log
    )
    cand_file = work / f'agentfoundry-{platform}'
    cand_file.write_bytes(candidate_bytes)
    cand_sha = hashlib.sha256(candidate_bytes).hexdigest()

    assets = []
    for p in PLATFORMS:
        name = f'agentfoundry-{p}' + ('.exe' if p.endswith('windows-msvc') else '')
        size = len(candidate_bytes) if p == platform else 1024
        sha = cand_sha if p == platform else ('c' * 64)
        assets.append({
            'platform': p,
            'name': name,
            'size': size,
            'sha256': sha,
            'checksum_name': f'{name}.sha256',
        })

    metadata = {
        'schema': 'agentfoundry.release/v1',
        'version': version,
        'tag': tag,
        'source_commit': source,
        'payload_digest': payload_digest,
        'state_schema_min': 1,
        'state_schema_max': 1,
        'handoff_protocol': 1,
        'assets': assets,
    }
    api = {
        'tag_name': tag,
        'draft': False,
        'prerelease': False,
        'assets': [{'name': 'agentfoundry-release.json'}]
        + [{'name': a[k]} for a in assets for k in ('name', 'checksum_name')],
    }

    target_asset = next(a for a in assets if a['platform'] == platform)
    api_url = 'https://api.github.com/repos/anquocviet/agent-foundry/releases/latest'
    dl_prefix = f'https://github.com/anquocviet/agent-foundry/releases/download/{tag}/'
    redirect_url = f'https://release-assets.githubusercontent.com/signed/{target_asset["name"]}?sig=test123'

    routes = {
        api_url: [{'status': 200, 'headers': {}, 'body_text': json.dumps(api)}],
        dl_prefix + 'agentfoundry-release.json': [{'status': 200, 'headers': {}, 'body_text': json.dumps(metadata)}],
        dl_prefix + target_asset['name']: [{'status': 302, 'headers': {'Location': redirect_url}, 'body_text': ''}],
        redirect_url: [{'status': 200, 'headers': {}, 'body_file': str(cand_file)}],
        dl_prefix + target_asset['checksum_name']: [
            {'status': 200, 'headers': {}, 'body_text': f"{cand_sha}  {target_asset['name']}\n"}
        ],
    }
    return api, metadata, routes, api_url, dl_prefix, args_log


def run_install(install_sh: Path, path_env: str, state_path: Path, log_path: Path, extra_env=None, args=('--dry-run', '--claude', '--json')):
    log_path.unlink(missing_ok=True)
    env = {
        'PATH': path_env,
        'TMPDIR': str(state_path.parent),
        'MOCK_CURL_STATE': str(state_path),
        'MOCK_CURL_LOG': str(log_path),
    }
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ['bash', str(install_sh), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_engine_suite(engine_name: str, path_env: str, install_sh: Path, work: Path, platform: str) -> None:
    state_path = work / 'curl-state.json'
    log_path = work / 'curl-log.jsonl'

    # 1. Happy path with GITHUB_TOKEN + 503 retry + 302 signed redirect
    api, metadata, routes, api_url, dl_prefix, args_log = make_fixture(work, platform)
    routes[api_url].insert(0, {'status': 503, 'headers': {}, 'body_text': 'upstream error'})
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(
        install_sh,
        path_env,
        state_path,
        log_path,
        extra_env={'GITHUB_TOKEN': 'secret-ci-token'},
    )
    assert res.returncode == 0, (engine_name, res.returncode, res.stdout, res.stderr)
    forwarded = json.loads(args_log.read_text(encoding='utf-8'))
    assert forwarded == ['install', '--dry-run', '--claude', '--json'], forwarded

    calls = [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines()]
    api_calls = [c for c in calls if c['url'] == api_url]
    dl_calls = [c for c in calls if c['url'] != api_url]
    assert len(api_calls) == 2, api_calls
    assert all(c['auth'] == 'Bearer secret-ci-token' and c['used_config'] for c in api_calls), api_calls
    assert len(dl_calls) == 4 and all(c['auth'] is None and not c['used_config'] for c in dl_calls), dl_calls

    # 2. Malformed API JSON -> exit 5
    _, _, routes, api_url, _, _ = make_fixture(work, platform)
    routes[api_url] = [{'status': 200, 'headers': {}, 'body_text': '{'}]
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 3. Draft release -> exit 7
    api, _, routes, api_url, _, _ = make_fixture(work, platform)
    draft_api = dict(api, draft=True)
    routes[api_url] = [{'status': 200, 'headers': {}, 'body_text': json.dumps(draft_api)}]
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 7 and 'RELEASE_UNAVAILABLE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 4. Duplicate API asset -> exit 5
    api, _, routes, api_url, _, _ = make_fixture(work, platform)
    dup_api = copy.deepcopy(api)
    dup_api['assets'][1] = dict(dup_api['assets'][0])
    routes[api_url] = [{'status': 200, 'headers': {}, 'body_text': json.dumps(dup_api)}]
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 5. Malformed metadata JSON -> exit 5
    _, _, routes, _, dl_prefix, _ = make_fixture(work, platform)
    routes[dl_prefix + 'agentfoundry-release.json'] = [{'status': 200, 'headers': {}, 'body_text': '{'}]
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 6. Boolean size=true in metadata (catches Python isinstance(True, int) pitfall) -> exit 5
    _, metadata, routes, _, dl_prefix, _ = make_fixture(work, platform)
    bad_meta = copy.deepcopy(metadata)
    bad_meta['assets'][0]['size'] = True
    routes[dl_prefix + 'agentfoundry-release.json'] = [{'status': 200, 'headers': {}, 'body_text': json.dumps(bad_meta)}]
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 7. Candidate fault_injection=true -> exit 5
    _, _, routes, _, _, _ = make_fixture(work, platform, fault_injection=True)
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    # 8. Candidate distribution=development -> exit 5
    _, _, routes, _, _, _ = make_fixture(work, platform, distribution='development')
    state_path.write_text(json.dumps({'routes': routes}), encoding='utf-8')
    res = run_install(install_sh, path_env, state_path, log_path)
    assert res.returncode == 5 and 'INTEGRITY_FAILURE' in res.stderr, (engine_name, res.returncode, res.stderr)

    print(f'install_sh acceptance passed for engine={engine_name} (8 scenarios)', flush=True)


def main() -> None:
    repo = Path(__file__).resolve().parents[2]
    install_sh = repo / 'scripts/install.sh'
    platform = current_posix_platform()

    with tempfile.TemporaryDirectory(prefix='af-install-sh-test-') as tmp:
        work = Path(tmp)
        mock_curl = work / 'mock_curl'
        write_mock_curl(mock_curl)

        # Always verify python3-only mode (no jq in PATH)
        py_path = build_restricted_path(work / 'bin-python3', mock_curl, include_jq=False, include_python3=True)
        run_engine_suite('python3', py_path, install_sh, work, platform)

        # Verify jq-only mode when jq is installed on the host
        if shutil.which('jq') is not None:
            jq_path = build_restricted_path(work / 'bin-jq', mock_curl, include_jq=True, include_python3=False)
            run_engine_suite('jq', jq_path, install_sh, work, platform)
        else:
            print('install_sh acceptance: jq not installed on host; skipped jq-only subsuite', flush=True)

        # Verify missing both jq and python3 fails closed with exit 6 (MISSING_CAPABILITY)
        none_path = build_restricted_path(work / 'bin-none', mock_curl, include_jq=False, include_python3=False)
        res = run_install(install_sh, none_path, work / 'curl-state.json', work / 'curl-log.jsonl')
        assert res.returncode == 6 and 'MISSING_CAPABILITY' in res.stderr, (res.returncode, res.stderr)
        print('install_sh acceptance passed for missing-both (exit 6 MISSING_CAPABILITY)', flush=True)


if __name__ == '__main__':
    main()
