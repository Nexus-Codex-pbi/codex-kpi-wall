#!/usr/bin/env python3
"""Control for the Keep report colours / Show Background round: with both properties ABSENT, or set
explicitly to their defaults (codexTheme.keepReportColours false, background.show true), the built bundle draws
DOM-, PNG- and host-call-identical to the pre-roll head (REF below, built once from `git archive` into
$KW_OUT/ref-<sha>), on:
  * every Geographic tiles fixture, full matrix with --narrow-widths and --real-dark (Automatic);
  * every tile fixture (default matrix, real dark) and every legacy fixture (light narrow, hc narrow) under
    forced Dark, Light and Neon, the paths the round's guard wrapper touches.
The legacy Card grid control against main's baselines is tests/control.sh (plus its `defaults` variant).

  python3 tests/fxbg_identity.py [--quick]     needs node tests/build.cjs first
Prints one line per variant and  FXBG_IDENTITY: <i>/<n> identical (dom+png+calls) across <v> variants
Exit 0 all identical, 1 a difference, 2 harness error (never "identical").
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render  # noqa: E402

REPO = HERE.parent
REF = '604dc93'
EXPLICIT = {'codexTheme': {'keepReportColours': False}, 'background': {'show': True}}
FORCED = {'dark': {'codexTheme': {'mode': 'dark'}}, 'light': {'codexTheme': {'mode': 'light'}},
          'neon': {'codexTheme': {'mode': 'dark', 'neon': True}}}


def ref_bundle():
    import fcntl
    import shutil
    sha = subprocess.run(['git', '-C', str(REPO), 'rev-parse', REF], capture_output=True, text=True, check=True).stdout.strip()
    out = render.OUT_ROOT / f'ref-{sha[:7]}'
    bundle, stamp = out / 'bundle' / 'visual.js', out / 'source-sha.txt'
    render.OUT_ROOT.mkdir(parents=True, exist_ok=True)
    with open(render.OUT_ROOT / 'ref-build.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if bundle.exists() and stamp.exists() and stamp.read_text().strip() == sha:
            return bundle
        src = out / 'src'
        shutil.rmtree(src, ignore_errors=True)
        src.mkdir(parents=True)
        archive = subprocess.run(['git', '-C', str(REPO), 'archive', sha], capture_output=True, check=True).stdout
        subprocess.run(['tar', '-x', '-C', str(src)], input=archive, check=True)
        os.symlink(REPO / 'node_modules', src / 'node_modules')
        subprocess.run(['node', str(src / 'tests' / 'build.cjs')], env=dict(os.environ, KW_OUT=str(out)), check=True, capture_output=True)
        stamp.write_text(sha + '\n')
    return bundle


def run(bundle, out, overlay, fixture_file, extra_args):
    cmd = [sys.executable, str(HERE / 'render.py'), '--out', str(out), '--overlay', json.dumps(overlay),
           '--fixture-file', fixture_file, '--bundle', str(bundle), '--real-dark'] + extra_args
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f'render failed: {p.stdout[-400:]} {p.stderr[-400:]}')
    return {r['case']: r for r in json.loads((out / 'results.json').read_text())}


def compare(label, a_dir, a, b_dir, b):
    if set(a) != set(b) or not a:
        raise RuntimeError(f'{label}: case sets differ ({len(a)} vs {len(b)})')
    same, diffs, findings = 0, [], []
    for n in sorted(a):
        moved = []
        if (a_dir / 'dom' / f'{n}.txt').read_bytes() != (b_dir / 'dom' / f'{n}.txt').read_bytes():
            moved.append('dom')
        if a[n].get('pngSha256') != b[n].get('pngSha256'):
            moved.append('png')
        if (a_dir / 'calls' / f'{n}.json').read_bytes() != (b_dir / 'calls' / f'{n}.json').read_bytes():
            moved.append('calls')
        for r in (a[n], b[n]):
            if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed'):
                findings.append(n)
        if moved:
            diffs.append((n, moved))
        else:
            same += 1
    print(f'{label}: {same}/{len(a)} identical (dom+png+calls; render findings: {len(set(findings))})')
    for n, moved in diffs[:12]:
        print(f'  DIFFERS {n} [{",".join(moved)}]')
    return same, len(a), not diffs and not findings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true', help='tile Automatic variants only (never the final evidence)')
    args = ap.parse_args()
    new = render.OUT_ROOT / 'bundle' / 'visual.js'
    try:
        if not new.exists():
            raise RuntimeError(f'missing bundle {new}')
        ref = ref_bundle()
        root = render.OUT_ROOT / 'fxbg-identity'
        plan = [('tile', 'fixtures_tile.json', ['--narrow-widths'], 'auto', {})]
        if not args.quick:
            for m, ov in FORCED.items():
                plan.append(('tile', 'fixtures_tile.json', [], m, ov))
                plan.append(('legacy', 'fixtures.json', ['--cases', '__light__narrow,__hc__narrow'], m, ov))
        total = ident = variants = 0
        ok = True
        for suite, ffile, extra, mode, base in plan:
            rdir = root / f'{suite}-{mode}-ref'
            r = run(ref, rdir, base, ffile, extra)
            for vname, overlay in (('absent', base), ('explicit', render.deep_merge(base, EXPLICIT))):
                ndir = root / f'{suite}-{mode}-{vname}'
                n = run(new, ndir, overlay, ffile, extra)
                s, t, good = compare(f'IDENTITY {suite} {mode} {vname} vs {REF}', rdir, r, ndir, n)
                ident += s
                total += t
                variants += 1
                ok = ok and good
    except Exception as error:
        print(f'FXBG_IDENTITY: HARNESS ERROR {error}')
        sys.exit(2)
    print(f'FXBG_IDENTITY: {ident}/{total} identical (dom+png+calls) across {variants} variants')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
