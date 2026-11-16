#!/usr/bin/env python3
"""Format pane vs main. Builds main's source (git archive main) into $KW_OUT/main-out with this harness's
build.cjs, mounts every legacy fixture in both bundles with the tileMap object absent, "grid", "bogus" and
grid-with-every-hidden-setting-non-default, and compares the full getFormattingModel() JSON. The one
intended differences, the new Tile map card (uid "tileMap...") and the padding round's Content padding card (uid
"contentPadding...", #1147), are removed before comparing; nothing else may differ.

  python3 tests/pane_check.py        (needs node tests/build.cjs first; builds main on first run)
Prints "PANE: N/M formatting models identical to main (Tile map and Content padding cards excluded)".
PANE_KEEP_TILE=1 keeps both cards (sensitivity proof: every model must then differ). Exit 2 = harness error.
"""
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
MODEL_JS = """(keep) => {
  const m = KW.instances.host.visual.getFormattingModel();
  if (!keep) m.cards = (m.cards || []).filter(c => !/^(tileMap|contentPadding)-/.test(String(c.uid || '')));
  return JSON.stringify(m);
}"""
VARIANTS = (
    ('absent', {}),
    ('grid', {'tileMap': {'mode': 'grid'}}),
    ('bogus', {'tileMap': {'mode': 'bogus', 'style': 'bogus'}}),
    ('hidden', {'tileMap': {'mode': 'grid', 'style': 'sharedColumns', 'country': 'NZ', 'showTrend': False,
                            'directionLogic': 'downIsGood', 'changeSource': 'boundOnly'}}),
)


def main_bundle():
    src = render.OUT_ROOT / 'main-src'
    out = render.OUT_ROOT / 'main-out'
    sha = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'main'], capture_output=True, text=True, check=True).stdout.strip()
    stamp = out / 'source-sha.txt'
    bundle = out / 'bundle' / 'visual.js'
    if bundle.exists() and stamp.exists() and stamp.read_text().strip() == sha:
        return bundle, sha
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    archive = subprocess.run(['git', '-C', str(REPO), 'archive', 'main'], capture_output=True, check=True).stdout
    subprocess.run(['tar', '-x', '-C', str(src)], input=archive, check=True)
    (src / 'tests').mkdir(exist_ok=True)
    for name in ('build.cjs', 'source-loader.cjs', 'style-loader.cjs'):
        shutil.copy(HERE / name, src / 'tests' / name)
    os.symlink(REPO / 'node_modules', src / 'node_modules')
    env = dict(os.environ, KW_OUT=str(out))
    subprocess.run(['node', str(src / 'tests' / 'build.cjs')], env=env, check=True, capture_output=True)
    stamp.write_text(sha + '\n')
    return bundle, sha


def _models(batch):
    from playwright.sync_api import sync_playwright
    items, bundle, keep = batch
    out = {}
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for key, fx, overlay in items:
            config = render.mount_config(fx, 'light', 360, 520, overlay)
            ctx, page, errors = render.make_page(browser, 360, 520, Path(bundle))
            try:
                page.evaluate('c => KW.mountVisual(c)', config)
                page.evaluate('KW.settle()')
                out[key] = page.evaluate(MODEL_JS, keep)
            finally:
                ctx.close()
            if errors:
                raise RuntimeError(f'page error in {key}: {errors}')
        browser.close()
    return out


def models(bundle, fixtures, keep=False, jobs=12):
    items = [(f'{name}/{variant}', fx, overlay) for name, fx in fixtures.items() for variant, overlay in VARIANTS]
    jobs = max(1, min(jobs, len(items)))
    out = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for part in pool.map(_models, [(items[i::jobs], str(bundle), keep) for i in range(jobs)]):
            out.update(part)
    return out


def main():
    keep = bool(os.environ.get('PANE_KEEP_TILE'))
    try:
        mb, sha = main_bundle()
        fixtures = render.load_fixtures()
        a = models(mb, fixtures, False)
        b = models(render.OUT_ROOT / 'bundle' / 'visual.js', fixtures, keep)
    except Exception as error:  # a harness failure is never "identical"
        print(f'PANE: HARNESS ERROR {error}')
        sys.exit(2)
    if not a or set(a) != set(b):
        print(f'PANE: HARNESS ERROR model sets differ ({len(a)} vs {len(b)})')
        sys.exit(2)
    diffs = [k for k in sorted(a) if a[k] != b[k]]
    same = len(a) - len(diffs)
    print(f'PANE: {same}/{len(a)} formatting models identical to main {sha[:7]} (Tile map and Content padding cards '
          f'{"KEPT" if keep else "excluded"})')
    for d in diffs[:10]:
        print('PANE DIFF', d)
    sys.exit(0 if not diffs else 1)


if __name__ == '__main__':
    main()
