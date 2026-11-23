#!/usr/bin/env python3
"""Compare a render run against a recorded baseline, case by case: DOM bytes, PNG sha256 and call-log
bytes. Prints "<LABEL>: N/M identical ..." and lists differing cases with which channel moved.

  python3 tests/compare.py BASELINE_DIR RUN_DIR LABEL [--only case,case] [--except case,case] [--expected FILE]
--expected FILE (tests/control_register.json): every case FILE lists under "cases" must DIFFER (a registered
change that stopped moving is a finding) and every other case must stay identical.
Exit 0 all identical (or exactly the registered set differs), 1 a difference or render finding, 2 harness
error (never "identical").
"""
import json
import sys
from pathlib import Path

base, run, label = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
args = sys.argv[4:]
only = set(args[args.index('--only') + 1].split(',')) if '--only' in args else None
skip = set(args[args.index('--except') + 1].split(',')) if '--except' in args else set()
expected = set(json.loads(Path(args[args.index('--expected') + 1]).read_text())['cases']) if '--expected' in args else None
try:
    manifest = json.loads((base / 'manifest.json').read_text())
    results = {r['case']: r for r in json.loads((run / 'results.json').read_text())}
except Exception as error:
    print(f'{label}: HARNESS ERROR {error}')
    sys.exit(2)
names = [n for n in manifest['cases'] if (only is None or n in only) and n not in skip]
dom_files = sorted(p.stem for p in (base / 'dom').glob('*.txt'))
if not names or dom_files != sorted(manifest['cases']):
    print(f'{label}: HARNESS ERROR baseline has {len(dom_files)} dom files, manifest lists {len(manifest["cases"])}')
    sys.exit(2)
missing = [n for n in names if n not in results]
if missing:
    print(f'{label}: HARNESS ERROR {len(missing)} baseline cases were not rendered, e.g. {missing[:3]}')
    sys.exit(2)
identical, different, findings = 0, [], []
for n in names:
    r = results[n]
    moved = []
    b = run / 'dom' / f'{n}.txt'
    if not b.exists() or (base / 'dom' / f'{n}.txt').read_bytes() != b.read_bytes():
        moved.append('dom')
    if r.get('pngSha256') != manifest['pngSha256'][n]:
        moved.append('png')
    c = run / 'calls' / f'{n}.json'
    if not c.exists() or (base / 'calls' / f'{n}.json').read_bytes() != c.read_bytes():
        moved.append('calls')
    if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed'):
        findings.append(n)
    if moved:
        different.append((n, moved))
    else:
        identical += 1
print(f'{label}: {identical}/{len(names)} identical (dom+png+calls; render findings: {len(findings)})')
if expected is not None:
    moved_names = {n for n, _ in different}
    registered = expected & set(names)
    unregistered = [(n, m) for n, m in different if n not in expected]
    still = sorted(registered - moved_names)
    print(f'{label}: registered {len(registered)}, registered and moved {len(registered & moved_names)}, '
          f'registered but identical {len(still)}, unregistered differences {len(unregistered)}')
    for n, moved in unregistered[:40]:
        print(f'  UNREGISTERED {n} [{",".join(moved)}]')
    for n in still[:40]:
        print(f'  REGISTERED BUT IDENTICAL {n}')
    for n in findings[:20]:
        print('  FINDING', n, json.dumps({k: results[n].get(k) for k in ('exception', 'pageErrors', 'failedDetail')})[:300])
    sys.exit(0 if not unregistered and not still and not findings else 1)
for n, moved in different[:40]:
    print(f'  DIFFERS {n} [{",".join(moved)}]')
if len(different) > 40:
    print(f'  ... and {len(different) - 40} more')
for n in findings[:20]:
    print('  FINDING', n, json.dumps({k: results[n].get(k) for k in ('exception', 'pageErrors', 'failedDetail')})[:300])
sys.exit(0 if not different and not findings else 1)
