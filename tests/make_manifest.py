#!/usr/bin/env python3
"""Record a baseline from a render run: copy dom/ and calls/ into DEST and write DEST/manifest.json with
every case's DOM, PNG and call-log sha256 plus the toolchain that produced them. PNG files stay in the
scratch run folder (their sha256 is the control); copy them yourself if you want to look at them.

  python3 tests/make_manifest.py RUN_DIR DEST KIND
Refuses to overwrite an existing DEST/manifest.json: baselines are recorded once, from main, and never
re-recorded to make a run pass. Refuses unless src/, capabilities.json and style/ equal main.
"""
import hashlib
import importlib.metadata as md
import json
import shutil
import subprocess
import sys
from pathlib import Path

run_dir, dest, kind = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
repo = Path(__file__).resolve().parents[1]
sh = lambda *a: subprocess.run(a, capture_output=True, text=True, cwd=repo).stdout.strip()
if (dest / 'manifest.json').exists():
    sys.exit(f'REFUSE: {dest}/manifest.json exists; baselines are never re-recorded')
if sh('git', 'diff', '--name-only', 'main', '--', 'src', 'capabilities.json', 'style', 'stringResources'):
    sys.exit('REFUSE: product source differs from main; a baseline must be captured from main')
if sh('git', 'status', '--porcelain', '--', 'src', 'capabilities.json', 'style', 'stringResources'):
    sys.exit('REFUSE: product source has uncommitted changes')
results = json.loads((run_dir / 'results.json').read_text())
bad = [r['case'] for r in results if r.get('exception') or r.get('pageErrors') or 'pngSha256' not in r]
if bad:
    sys.exit(f'REFUSE: {len(bad)} cases had render findings or no PNG, e.g. {bad[:3]}')
for sub in ('dom', 'calls'):
    shutil.rmtree(dest / sub, ignore_errors=True)
    shutil.copytree(run_dir / sub, dest / sub)
manifest = {
    'kind': kind,
    'sourceCommit': sh('git', 'rev-parse', 'HEAD'),
    'mainCommit': sh('git', 'rev-parse', 'main'),
    'chrome': sh('google-chrome', '--version'),
    'playwright': md.version('playwright'),
    'pngsAreControl': True,
    'cases': sorted(r['case'] for r in results),
    'domSha256': {r['case']: r['domSha256'] for r in results},
    'pngSha256': {r['case']: r['pngSha256'] for r in results},
    'callsSha256': {r['case']: r['callsSha256'] for r in results},
}
(dest / 'manifest.json').write_text(json.dumps(manifest, indent=1, sort_keys=True) + '\n')
print(f'{kind}: {len(results)} cases from {manifest["sourceCommit"][:7]} (main {manifest["mainCommit"][:7]}); {manifest["chrome"]}; playwright {manifest["playwright"]}')
