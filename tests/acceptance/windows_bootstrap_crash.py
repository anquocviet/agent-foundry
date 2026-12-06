#!/usr/bin/env python3
"""PAR-20 / T-007: native Windows PowerShell bootstrap-wrapper override crash rollback.

Usage: python -B tests/acceptance/windows_bootstrap_crash.py RELEASE_BINARY FAULT_BINARY
Exercises disposable copies of scripts/install.ps1 against a local 11-asset release
fixture in consumer paths containing spaces, covering:
1. Unmodified scripts/install.ps1 production candidate guards (fault/dev/corrupt/missing).
2. PowerShell bootstrap-wrapper `install --override` process-crash rollback across
   journal-durable, managed-file, and executable-replacement checkpoints, followed by
   read-only recovery preview, launcher rollback, idempotent repeat recover, and retry.
3. Real Win32 sharing-denial rollback through the PowerShell bootstrap wrapper without
   fault injection, followed by clean retry after releasing the handle.
"""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

from native_matrix import snapshot

PLATFORMS = (
    'aarch64-apple-darwin',
    'x86_64-apple-darwin',
    'x86_64-unknown-linux-gnu',
    'aarch64-unknown-linux-gnu',
    'x86_64-pc-windows-msvc',
)
ASSETS = {
    'aarch64-apple-darwin': 'agentfoundry-aarch64-apple-darwin',
    'x86_64-apple-darwin': 'agentfoundry-x86_64-apple-darwin',
    'x86_64-unknown-linux-gnu': 'agentfoundry-x86_64-unknown-linux-gnu',
    'aarch64-unknown-linux-gnu': 'agentfoundry-aarch64-unknown-linux-gnu',
    'x86_64-pc-windows-msvc': 'agentfoundry-x86_64-pc-windows-msvc.exe',
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def without_backups(snap: dict) -> dict:
    return {
        k: v
        for k, v in snap.items()
        if k != '.agentfoundry/backups' and not k.startswith('.agentfoundry/backups/')
    }


def clean_env(extra: dict | None = None) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(('AF_', 'AGENTFOUNDRY_'))
    }
    if extra:
        env.update(extra)
    return env


def probe_version(binary: Path) -> dict:
    out = subprocess.check_output(
        [str(binary), '--version', '--json'],
        env=clean_env(),
        text=True,
        encoding='utf-8',
        timeout=60,
    )
    envelope = json.loads(out)
    assert envelope['code'] == 'OK', envelope
    return envelope['data']


def build_fixture(fixture_dir: Path, candidate_path: Path, candidate_identity: dict) -> Path:
    fixture_dir.mkdir(parents=True, exist_ok=True)
    version = candidate_identity['version']
    tag = 'v' + version
    source_commit = 'a' * 40
    payload_digest = candidate_identity['payload_digest']
    assets_meta = []
    release_assets = []
    win_asset_path = None
    for platform_name in PLATFORMS:
        name = ASSETS[platform_name]
        checksum_name = f'{name}.sha256'
        target_path = fixture_dir / name
        if platform_name == 'x86_64-pc-windows-msvc':
            shutil.copy2(candidate_path, target_path)
            win_asset_path = target_path
        else:
            target_path.write_bytes(f'stub-{platform_name}\n'.encode('ascii'))
        data = target_path.read_bytes()
        digest = sha256_bytes(data)
        (fixture_dir / checksum_name).write_text(
            f'{digest}  {name}\n', encoding='utf-8'
        )
        assets_meta.append(
            {
                'platform': platform_name,
                'name': name,
                'size': len(data),
                'sha256': digest,
                'checksum_name': checksum_name,
            }
        )
        release_assets.append({'name': name})
        release_assets.append({'name': checksum_name})

    metadata_name = 'agentfoundry-release.json'
    release_assets.append({'name': metadata_name})
    metadata = {
        'schema': 'agentfoundry.release/v1',
        'version': version,
        'tag': tag,
        'source_commit': source_commit,
        'payload_digest': payload_digest,
        'state_schema_min': 1,
        'state_schema_max': 1,
        'handoff_protocol': 1,
        'assets': assets_meta,
    }
    (fixture_dir / metadata_name).write_text(
        json.dumps(metadata, indent=2) + '\n', encoding='utf-8'
    )
    (fixture_dir / 'release.json').write_text(
        json.dumps(
            {
                'tag_name': tag,
                'draft': False,
                'prerelease': False,
                'assets': release_assets,
            },
            indent=2,
        )
        + '\n',
        encoding='utf-8',
    )
    assert win_asset_path is not None
    return win_asset_path


def write_wrapper(
    repo: Path,
    dest_path: Path,
    fixture_dir: Path,
    allow_dev_probe: tuple[str, bool] | None = None,
) -> Path:
    ps = (repo / 'scripts/install.ps1').read_text(encoding='utf-8')
    start_marker = 'function Invoke-BoundedGet('
    end_marker = '\nfunction Validate-Semver('
    start = ps.index(start_marker)
    end = ps.index(end_marker, start)
    escaped_fixture = str(fixture_dir).replace("'", "''")
    local_transport = (
        'function Invoke-BoundedGet([string]$initialUrl, [string]$context, '
        '[string]$accept, [long]$maxBytes, [string]$outFilePath = $null) {\n'
        f"    $name = if ($context -eq 'Api') {{ 'release.json' }} else {{ ($initialUrl -split '/')[-1] }}\n"
        f"    $source = Join-Path '{escaped_fixture}' $name\n"
        '    if (-not (Test-Path -LiteralPath $source)) {\n'
        '        throw "release unavailable (HTTP 404): $initialUrl"\n'
        '    }\n'
        '    if ($outFilePath) {\n'
        '        [System.IO.File]::Copy($source, $outFilePath, $true)\n'
        '        return $null\n'
        '    }\n'
        '    return [System.IO.File]::ReadAllText($source, [System.Text.Encoding]::UTF8)\n'
        '}\n'
    )
    ps = ps[:start] + local_transport + ps[end:]

    if allow_dev_probe is not None:
        expected_source, expected_fault_bool = allow_dev_probe
        src_old = '    if ($data.source -ne $metadata.source_commit) {'
        dist_old = '    if ($data.distribution -ne "stable") {'
        fault_old = '    if ($data.fault_injection -ne $false) {'
        for needle in (src_old, dist_old, fault_old):
            assert ps.count(needle) == 1, f'expected unique anchor: {needle}'
        fault_literal = '$true' if expected_fault_bool else '$false'
        ps = ps.replace(src_old, f'    if ($data.source -ne "{expected_source}") {{', 1)
        ps = ps.replace(dist_old, '    if ($data.distribution -ne "development") {', 1)
        ps = ps.replace(fault_old, f'    if ($data.fault_injection -ne {fault_literal}) {{', 1)

    dest_path.write_text(ps, encoding='utf-8')
    return dest_path


def seed_consumer(base_dir: Path, baseline_bin: Path) -> tuple[Path, Path]:
    root = base_dir / 'consumer space'
    sentinel = base_dir / 'outside-sentinel.txt'
    sentinel.write_bytes(b'outside owner\n')
    res = subprocess.run(
        [str(baseline_bin), 'install', '--directory', str(root), '--json'],
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=180,
    )
    assert res.returncode == 0, (res.returncode, res.stdout, res.stderr)
    workflow = root / 'docs/agentfoundry/WORKFLOW.md'
    workflow.write_bytes(workflow.read_bytes() + b'\nconsumer local workflow edit\n')
    agents = root / 'AGENTS.md'
    agents.write_bytes(
        b'Consumer private prefix\n' + agents.read_bytes() + b'\nConsumer private suffix\n'
    )
    (root / 'docs/CUSTOM.md').write_bytes(b'user custom doc\n')
    return root, sentinel


def run_ps(script_path: Path, *args: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            'powershell.exe',
            '-NoProfile',
            '-ExecutionPolicy',
            'Bypass',
            '-File',
            str(script_path),
            *args,
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=180,
    )


def run_launcher(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    launcher = root / 'scripts/agentfoundry.ps1'
    return run_ps(launcher, *args, env=env if env is not None else clean_env())


def run_scenario_1(repo: Path, release_bin: Path, release_id: dict, fault_bin: Path, fault_id: dict) -> None:
    with tempfile.TemporaryDirectory(prefix='af-ps-guard-') as tmp:
        base = Path(tmp)
        temp_dir = base / 'ps-temp'
        temp_dir.mkdir()
        env = clean_env({'TEMP': str(temp_dir), 'TMP': str(temp_dir)})

        root, sentinel = seed_consumer(base, release_bin)
        before = snapshot(root)

        # 1a. Fault-injection binary refused by unmodified Verify-CandidateBinary.
        fault_fixture = base / 'fixture-fault'
        build_fixture(fault_fixture, fault_bin, fault_id)
        wrapper_fault = write_wrapper(repo, base / 'install-fault.ps1', fault_fixture)
        res = run_ps(wrapper_fault, '--directory', str(root), '--override', '--json', env=env)
        assert res.returncode != 0, (res.returncode, res.stdout, res.stderr)
        assert snapshot(root) == before
        assert sentinel.read_bytes() == b'outside owner\n'

        # 1b. Development non-fault binary refused by unmodified Verify-CandidateBinary.
        dev_fixture = base / 'fixture-dev'
        win_asset = build_fixture(dev_fixture, release_bin, release_id)
        wrapper_dev = write_wrapper(repo, base / 'install-dev.ps1', dev_fixture)
        res = run_ps(wrapper_dev, '--directory', str(root), '--override', '--json', env=env)
        assert res.returncode != 0, (res.returncode, res.stdout, res.stderr)
        assert snapshot(root) == before
        assert sentinel.read_bytes() == b'outside owner\n'

        # 1c. Same-size corrupted Windows binary refused before probe/install.
        orig_bytes = bytearray(win_asset.read_bytes())
        orig_bytes[-1] ^= 0x01
        win_asset.write_bytes(bytes(orig_bytes))
        res = run_ps(wrapper_dev, '--directory', str(root), '--override', '--json', env=env)
        assert res.returncode != 0, (res.returncode, res.stdout, res.stderr)
        assert snapshot(root) == before
        assert sentinel.read_bytes() == b'outside owner\n'

        # 1d. Missing Windows binary refused before probe/install.
        win_asset.unlink()
        res = run_ps(wrapper_dev, '--directory', str(root), '--override', '--json', env=env)
        assert res.returncode != 0, (res.returncode, res.stdout, res.stderr)
        assert snapshot(root) == before
        assert sentinel.read_bytes() == b'outside owner\n'

    print('scenario 1: unmodified install.ps1 production guards preserved consumer snapshot')


def run_scenario_2(repo: Path, fault_bin: Path, fault_id: dict) -> None:
    fault_bytes = fault_bin.read_bytes()
    with tempfile.TemporaryDirectory(prefix='af-ps-crash-prep-') as prep_dir:
        baseline_bin = Path(prep_dir) / 'agentfoundry-baseline.exe'
        baseline_bin.write_bytes(fault_bytes + b'agentfoundry-test-overlay')
        fixture_dir = Path(prep_dir) / 'fixture'
        build_fixture(fixture_dir, fault_bin, fault_id)
        wrapper = write_wrapper(
            repo,
            Path(prep_dir) / 'install.ps1',
            fixture_dir,
            allow_dev_probe=(fault_id['source'], True),
        )

        checkpoints = (
            'journal-durable',
            'applied:docs/agentfoundry/WORKFLOW.md',
            'applied:scripts/bin/agentfoundry.exe',
        )
        for checkpoint in checkpoints:
            with tempfile.TemporaryDirectory(prefix='af-ps-crash-') as tmp:
                base = Path(tmp)
                temp_dir = base / 'ps-temp'
                temp_dir.mkdir()
                root, sentinel = seed_consumer(base, baseline_bin)
                before = snapshot(root)

                crash_env = clean_env(
                    {
                        'TEMP': str(temp_dir),
                        'TMP': str(temp_dir),
                        'AGENTFOUNDRY_TEST_CRASH': checkpoint,
                    }
                )
                crashed_res = run_ps(
                    wrapper, '--directory', str(root), '--override', '--json', env=crash_env
                )
                assert crashed_res.returncode == 86, (
                    checkpoint,
                    crashed_res.returncode,
                    crashed_res.stdout,
                    crashed_res.stderr,
                )
                journal = root / '.agentfoundry/runtime/transaction.json'
                assert journal.is_file(), checkpoint
                assert sentinel.read_bytes() == b'outside owner\n'
                if checkpoint == 'applied:scripts/bin/agentfoundry.exe':
                    assert (root / 'scripts/bin/agentfoundry.exe').read_bytes() == fault_bytes

                crashed_snap = snapshot(root)
                preview = run_launcher(
                    root, 'recover', '--directory', str(root), '--dry-run', '--json'
                )
                assert preview.returncode == 0, (preview.returncode, preview.stdout, preview.stderr)
                preview_env = json.loads(preview.stdout)
                assert preview_env['code'] == 'OK', preview_env
                assert snapshot(root) == crashed_snap

                recovered = run_launcher(root, 'recover', '--directory', str(root), '--json')
                assert recovered.returncode == 0, (
                    recovered.returncode,
                    recovered.stdout,
                    recovered.stderr,
                )
                recovered_env = json.loads(recovered.stdout)
                assert recovered_env['data']['recovery'] == 'rolled_back', recovered_env
                assert not journal.exists()
                assert without_backups(snapshot(root)) == without_backups(before)
                assert sentinel.read_bytes() == b'outside owner\n'

                repeat = run_launcher(root, 'recover', '--directory', str(root), '--json')
                assert repeat.returncode == 0, (repeat.returncode, repeat.stdout, repeat.stderr)
                assert json.loads(repeat.stdout)['data']['recovery'] == 'not_needed'

                clean_ps_env = clean_env({'TEMP': str(temp_dir), 'TMP': str(temp_dir)})
                retried = run_ps(
                    wrapper, '--directory', str(root), '--override', '--json', env=clean_ps_env
                )
                assert retried.returncode == 0, (retried.returncode, retried.stdout, retried.stderr)
                retried_env = json.loads(retried.stdout)
                assert retried_env['code'] == 'OK', retried_env
                assert retried_env['mutation'] == 'applied', retried_env

                assert (root / 'scripts/bin/agentfoundry.exe').read_bytes() == fault_bytes
                assert (root / 'docs/CUSTOM.md').read_bytes() == b'user custom doc\n'
                agents_bytes = (root / 'AGENTS.md').read_bytes()
                assert agents_bytes.startswith(b'Consumer private prefix\n')
                assert agents_bytes.endswith(b'\nConsumer private suffix\n')
                assert (
                    b'consumer local workflow edit'
                    not in (root / 'docs/agentfoundry/WORKFLOW.md').read_bytes()
                )
                assert sentinel.read_bytes() == b'outside owner\n'

                for cmd in ('status', 'doctor'):
                    out = run_launcher(root, cmd, '--directory', str(root), '--json')
                    assert out.returncode == 0, (cmd, out.returncode, out.stdout, out.stderr)
                    assert json.loads(out.stdout)['code'] == 'OK'
                final_rec = run_launcher(root, 'recover', '--directory', str(root), '--json')
                assert final_rec.returncode == 0
                assert json.loads(final_rec.stdout)['data']['recovery'] == 'not_needed'

    print(
        'scenario 2: PowerShell bootstrap override crash rollback and retry passed '
        '(3 checkpoints)'
    )


def run_scenario_3(repo: Path, release_bin: Path, release_id: dict) -> None:
    release_bytes = release_bin.read_bytes()
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    with tempfile.TemporaryDirectory(prefix='af-ps-share-') as tmp:
        base = Path(tmp)
        temp_dir = base / 'ps-temp'
        temp_dir.mkdir()
        env = clean_env({'TEMP': str(temp_dir), 'TMP': str(temp_dir)})

        baseline_bin = base / 'agentfoundry-baseline.exe'
        baseline_bin.write_bytes(release_bytes + b'agentfoundry-test-overlay')
        fixture_dir = base / 'fixture'
        build_fixture(fixture_dir, release_bin, release_id)
        wrapper = write_wrapper(
            repo,
            base / 'install.ps1',
            fixture_dir,
            allow_dev_probe=(release_id['source'], False),
        )

        root, sentinel = seed_consumer(base, baseline_bin)
        before = snapshot(root)
        exe = root / 'scripts/bin/agentfoundry.exe'

        handle = kernel.CreateFileW(str(exe), 0x80000000, 1, None, 3, 0x80, None)
        assert handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()
        try:
            denied = run_ps(
                wrapper, '--directory', str(root), '--override', '--json', env=env
            )
            assert denied.returncode == 1, (denied.returncode, denied.stdout, denied.stderr)
            denied_env = json.loads(denied.stdout)
            assert denied_env['code'] == 'IO_ERROR', denied_env
            assert denied_env['mutation'] == 'rolled_back', denied_env
            assert not (root / '.agentfoundry/runtime/transaction.json').exists()
            assert without_backups(snapshot(root)) == without_backups(before)
            assert sentinel.read_bytes() == b'outside owner\n'
        finally:
            assert kernel.CloseHandle(handle)

        retried = run_ps(
            wrapper, '--directory', str(root), '--override', '--json', env=env
        )
        assert retried.returncode == 0, (retried.returncode, retried.stdout, retried.stderr)
        retried_env = json.loads(retried.stdout)
        assert retried_env['code'] == 'OK', retried_env
        assert retried_env['mutation'] == 'applied', retried_env

        assert exe.read_bytes() == release_bytes
        assert (root / 'docs/CUSTOM.md').read_bytes() == b'user custom doc\n'
        agents_bytes = (root / 'AGENTS.md').read_bytes()
        assert agents_bytes.startswith(b'Consumer private prefix\n')
        assert agents_bytes.endswith(b'\nConsumer private suffix\n')
        assert sentinel.read_bytes() == b'outside owner\n'

        for cmd in ('status', 'doctor'):
            out = run_launcher(root, cmd, '--directory', str(root), '--json')
            assert out.returncode == 0, (cmd, out.returncode, out.stdout, out.stderr)
            assert json.loads(out.stdout)['code'] == 'OK'
        final_rec = run_launcher(root, 'recover', '--directory', str(root), '--json')
        assert final_rec.returncode == 0
        assert json.loads(final_rec.stdout)['data']['recovery'] == 'not_needed'

    print('scenario 3: Windows sharing-denial rollback through install.ps1 passed')


def main() -> None:
    assert sys.platform == 'win32', 'requires native Windows host'
    assert len(sys.argv) == 3, (
        'Usage: python -B tests/acceptance/windows_bootstrap_crash.py '
        'RELEASE_BINARY FAULT_BINARY'
    )
    release_bin = Path(sys.argv[1]).resolve()
    fault_bin = Path(sys.argv[2]).resolve()
    release_id = probe_version(release_bin)
    fault_id = probe_version(fault_bin)
    assert release_id['fault_injection'] is False, release_id
    assert fault_id['fault_injection'] is True, fault_id

    repo = Path(__file__).resolve().parents[2]
    run_scenario_1(repo, release_bin, release_id, fault_bin, fault_id)
    run_scenario_2(repo, fault_bin, fault_id)
    run_scenario_3(repo, release_bin, release_id)
    print('PAR-20 / T-007: Windows PowerShell bootstrap override crash & sharing-denial rollback passed')


if __name__ == '__main__':
    main()
