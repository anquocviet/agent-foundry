#!/usr/bin/env python3
"""Acceptance tests for scripts/audit-licenses.py.

Usage: python3 -B tests/acceptance/audit_licenses.py
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


def load_audit_module(repo: Path):
    script = repo / 'scripts/audit-licenses.py'
    spec = importlib.util.spec_from_file_location('audit_licenses', script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def current_target() -> str:
    if sys.platform == 'win32':
        return 'x86_64-pc-windows-msvc'
    machine = os.uname().machine
    arch = 'aarch64' if machine in ('aarch64', 'arm64') else 'x86_64'
    if sys.platform == 'darwin':
        return f'{arch}-apple-darwin'
    return f'{arch}-unknown-linux-gnu'


def main() -> None:
    repo = Path(__file__).resolve().parents[2]
    mod = load_audit_module(repo)

    for valid in (
        'MIT',
        'Apache-2.0',
        'MIT OR Apache-2.0',
        'MIT/Apache-2.0',
        'Apache-2.0 AND ISC',
        'Apache-2.0 OR ISC OR MIT',
        '(MIT OR Apache-2.0) AND Unicode-3.0',
        'Unlicense OR MIT',
        'CDLA-Permissive-2.0',
        'MIT OR GPL-3.0',
    ):
        assert mod.is_permissive_spdx(valid), f'Expected permissive SPDX to pass: {valid}'

    for invalid in (
        None,
        '',
        '   ',
        'GPL-3.0',
        'GPL-3.0-only',
        'LGPL-2.1',
        'MPL-2.0',
        'MIT AND GPL-3.0',
        '(MIT OR Apache-2.0) AND AGPL-3.0',
        '(MIT OR Apache-2.0',
        'MIT OR',
        'OR MIT',
        'MIT ()',
    ):
        assert not mod.is_permissive_spdx(invalid), f'Expected non-permissive/invalid SPDX to fail: {invalid!r}'

    target = current_target()
    proc = subprocess.run(
        [sys.executable, str(repo / 'scripts/audit-licenses.py'), '--offline', '--target', target, '--json'],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(proc.stdout)
    assert report['violation_count'] == 0, report
    assert report['targets_audited'] == [target], report
    assert len(report['targets']) == 1 and report['targets'][0]['external_crate_count'] > 0, report
    print(f"audit_licenses acceptance passed for {target} (crates={report['targets'][0]['external_crate_count']}, violations=0)")


if __name__ == '__main__':
    main()
