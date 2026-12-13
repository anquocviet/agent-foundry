#!/usr/bin/env python3
"""Multi-platform Rust dependency license auditor for AgentFoundry.

Verifies resolved external crate licenses across all supported release targets
against a permissive SPDX allowlist without requiring third-party Python packages.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import subprocess
import sys

SUPPORTED_TARGETS = (
    'x86_64-unknown-linux-gnu',
    'aarch64-unknown-linux-gnu',
    'x86_64-apple-darwin',
    'aarch64-apple-darwin',
    'x86_64-pc-windows-msvc',
)

APPROVED_SPDX_IDS = frozenset({
    'MIT',
    'Apache-2.0',
    'BSD-2-Clause',
    'BSD-3-Clause',
    'ISC',
    'Unlicense',
    'Zlib',
    'CDLA-Permissive-2.0',
    'Unicode-3.0',
})

_TOKEN_RE = re.compile(r'\s*(?:(\()|(\))|(/)|([A-Za-z0-9.\-+]+))\s*')


def _tokenize_spdx(expr: str) -> list[str] | None:
    if not isinstance(expr, str) or not expr.strip():
        return None
    tokens: list[str] = []
    pos = 0
    length = len(expr)
    while pos < length:
        match = _TOKEN_RE.match(expr, pos)
        if not match or match.end() == pos:
            return None
        tok = match.group(1) or match.group(2) or match.group(3) or match.group(4)
        assert tok is not None
        tokens.append(tok)
        pos = match.end()
    return tokens if tokens else None


def is_permissive_spdx(expr: str | None) -> bool:
    """Evaluate an SPDX license expression against APPROVED_SPDX_IDS."""
    if not isinstance(expr, str):
        return False
    tokens = _tokenize_spdx(expr)
    if not tokens:
        return False

    index = 0

    def peek() -> str | None:
        return tokens[index] if index < len(tokens) else None

    def consume() -> str:
        nonlocal index
        tok = tokens[index]
        index += 1
        return tok

    def parse_expr() -> bool:
        val = parse_term()
        while peek() in ('OR', '/'):
            consume()
            rhs = parse_term()
            val = val or rhs
        return val

    def parse_term() -> bool:
        val = parse_factor()
        while peek() == 'AND':
            consume()
            rhs = parse_factor()
            val = val and rhs
        return val

    def parse_factor() -> bool:
        tok = peek()
        if tok is None:
            raise ValueError('unexpected end of SPDX expression')
        if tok == '(':
            consume()
            val = parse_expr()
            if peek() != ')':
                raise ValueError('missing closing parenthesis')
            consume()
            return val
        if tok in (')', 'AND', 'OR', '/'):
            raise ValueError(f'unexpected token {tok!r}')
        consume()
        return tok in APPROVED_SPDX_IDS

    try:
        result = parse_expr()
        if index != len(tokens):
            return False
        return result
    except ValueError:
        return False


def audit_target(manifest_path: Path, target: str, offline: bool) -> dict:
    cmd = [
        'cargo',
        'metadata',
        '--locked',
        '--filter-platform',
        target,
        '--format-version',
        '1',
        '--manifest-path',
        str(manifest_path),
    ]
    if offline:
        cmd.insert(3, '--offline')

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f'cargo metadata failed for {target} (exit {proc.returncode}): {proc.stderr.strip()}'
        )

    metadata = json.loads(proc.stdout)
    external = [p for p in metadata.get('packages', []) if p.get('source')]
    license_counts: dict[str, int] = collections.Counter()
    crates: list[dict[str, str | None]] = []
    violations: list[dict[str, str | None]] = []

    for pkg in sorted(external, key=lambda p: (p['name'], p['version'])):
        lic = pkg.get('license')
        lic_label = lic if isinstance(lic, str) and lic.strip() else 'NONE'
        license_counts[lic_label] += 1
        crates.append({
            'name': pkg['name'],
            'version': pkg['version'],
            'license': lic,
        })
        if not is_permissive_spdx(lic):
            violations.append({
                'target': target,
                'name': pkg['name'],
                'version': pkg['version'],
                'license': lic,
                'license_file': pkg.get('license_file'),
            })

    return {
        'target': target,
        'external_crate_count': len(crates),
        'license_counts': dict(sorted(license_counts.items())),
        'crates': crates,
        'violations': violations,
    }


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description='Audit external Rust dependency licenses across AgentFoundry targets.'
    )
    parser.add_argument(
        '--target',
        action='append',
        default=[],
        help='Target triple to audit (repeatable). Defaults to all 5 supported targets.',
    )
    parser.add_argument(
        '--all-targets',
        action='store_true',
        help='Audit all 5 supported release targets.',
    )
    parser.add_argument(
        '--offline',
        action='store_true',
        help='Pass --offline to cargo metadata.',
    )
    parser.add_argument(
        '--manifest-path',
        default=str(repo_root / 'Cargo.toml'),
        help='Path to Cargo.toml (defaults to repository root).',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Emit structured JSON audit summary.',
    )
    args = parser.parse_args(argv)

    if args.all_targets or not args.target:
        targets = list(SUPPORTED_TARGETS)
    else:
        targets = list(dict.fromkeys(args.target))

    manifest_path = Path(args.manifest_path).resolve()
    results = []
    all_violations = []
    for target in targets:
        report = audit_target(manifest_path, target, args.offline)
        results.append(report)
        all_violations.extend(report['violations'])

    baseline_target = 'x86_64-unknown-linux-gnu'
    baseline_report = next((r for r in results if r['target'] == baseline_target), results[0])
    baseline_set = {
        (c['name'], c['version'], c['license']) for c in baseline_report['crates']
    }

    deltas = {}
    for r in results:
        cur_set = {(c['name'], c['version'], c['license']) for c in r['crates']}
        added = sorted(cur_set - baseline_set)
        removed = sorted(baseline_set - cur_set)
        if added or removed:
            deltas[r['target']] = {
                'added_vs_' + baseline_report['target']: [
                    {'name': n, 'version': v, 'license': l} for n, v, l in added
                ],
                'removed_vs_' + baseline_report['target']: [
                    {'name': n, 'version': v, 'license': l} for n, v, l in removed
                ],
            }

    summary = {
        'approved_spdx_ids': sorted(APPROVED_SPDX_IDS),
        'targets_audited': targets,
        'violation_count': len(all_violations),
        'violations': all_violations,
        'deltas': deltas,
        'targets': [
            {
                'target': r['target'],
                'external_crate_count': r['external_crate_count'],
                'license_counts': r['license_counts'],
                'violation_count': len(r['violations']),
            }
            for r in results
        ],
    }

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        for r in results:
            print(
                f"[{r['target']}] external_crates={r['external_crate_count']} "
                f"violations={len(r['violations'])}"
            )
            for lic, count in r['license_counts'].items():
                print(f"  {lic}: {count}")
        if deltas:
            print(f"Platform differences vs {baseline_report['target']}:")
            for t, diff in deltas.items():
                added_key = 'added_vs_' + baseline_report['target']
                removed_key = 'removed_vs_' + baseline_report['target']
                added_str = ', '.join(f"{x['name']}@{x['version']} ({x['license']})" for x in diff[added_key]) or 'none'
                removed_str = ', '.join(f"{x['name']}@{x['version']} ({x['license']})" for x in diff[removed_key]) or 'none'
                print(f"  {t}: +[{added_str}] -[{removed_str}]")
        if all_violations:
            print('License policy violations:', file=sys.stderr)
            for v in all_violations:
                print(
                    f"  {v['target']}: {v['name']} {v['version']} -> {v['license']}",
                    file=sys.stderr,
                )

    return 0 if not all_violations else 1


if __name__ == '__main__':
    sys.exit(main())
