#!/usr/bin/env python3
"""Render the KPI Wall bundle in headless Chrome and save, per case: normalised DOM, PNG, and the host
call log of a fixed interaction probe (host.js KW.probe, run AFTER the DOM and PNG are captured).

  python3 tests/render.py --out DIR [--overlay JSON] [--cases SUBSTR,...] [--fixtures a,b]
                          [--fixture-file F] [--jobs N] [--no-png]

Needs the bundle from `node tests/build.cjs` ($KW_OUT/bundle/visual.js).
Each fixture in tests/fixtures.json is {rows, objects, ...config}; --overlay is deep-merged OVER the
fixture's objects (so a variant such as tileMap.mode reaches every case). reduced_motion is emulated.
Case matrix per fixture: light and dark at narrow and wide, plus high contrast at narrow AND wide.
Adapted from the pbiVarianceWaterfall harness (feat/small-multiples).
"""
import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_ROOT = Path(os.environ.get('KW_OUT', '/tmp/kw-tilemap-harness'))
CHROME = os.environ.get('KW_CHROME', '/usr/bin/google-chrome')

VIEWPORTS = {'narrow': (360, 520), 'wide': (1024, 560),
             # Geographic tiles only (render.py --narrow-widths, tile_overlap_check.py; never control.sh, #1138 S5):
             'w300': (300, 520), 'w240': (240, 520), 'w180mid': (180, 520),
             # Small and short sizes, notice-heavy fixtures only (render.py --narrow-widths, tile_overlap_check.py; #1138 V1-V3).
             's300x140': (300, 140), 's300x200': (300, 200), 's480x360': (480, 360), 's800x420': (800, 420),
             's300x160': (300, 160), 's360x240': (360, 240)}
# One scrolled-to-middle capture per tile style (vp 'w180mid': at 180px every style has a resting middle position).
MID_FIXTURES = ('tile-a', 'tile-b', 'tile-c')
# Fixtures captured and checked at the small sizes too, each in its own style, every theme (#1138 V1-V3).
SMALL_FIXTURES = ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch')
SMALL_VPS = ('s300x140', 's300x160', 's300x200', 's360x240', 's480x360', 's800x420')
# The same sizes scrolled to the end of the map region (render.py --narrow-widths captures only; the overlap check
# judges the end position inside every case, #1138 U1). A map region that does not scroll is captured at rest.
SMALL_END_VPS = tuple(f'{vp}end' for vp in SMALL_VPS)
for _vp in SMALL_VPS:
    VIEWPORTS[f'{_vp}end'] = VIEWPORTS[_vp]
# Scroll the map to its middle and let it snap; both edges must then have more to see.
SCROLL_MID_JS = r"""
async () => {
  const map = document.querySelector('.kw-map');
  if (!map) return null;
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  map.scrollTo({ left: Math.round((map.scrollWidth - map.clientWidth) / 2), behavior: 'instant' });
  await frames(); await frames();
  return { left: map.scrollLeft, right: map.scrollWidth - map.clientWidth - map.scrollLeft };
}
"""


# Scroll the map region (vertical) to its end and let it snap (#1138 U1).
SCROLL_END_JS = r"""
async () => {
  const body = document.querySelector('.kw-map-body');
  if (!body) return null;
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  body.scrollTo({ top: body.scrollHeight, behavior: 'instant' });
  await frames(); await new Promise(r => setTimeout(r, 200)); await frames();
  return { top: body.scrollTop, rest: body.scrollHeight - body.clientHeight - body.scrollTop, scrolls: body.scrollHeight > body.clientHeight + 1 };
}
"""


def scroll_end(page):
    """Scroll the map region to its end resting position (none when it does not scroll)."""
    return page.evaluate(SCROLL_END_JS)


def scroll_mid(page):
    """Scroll to the middle resting position; raises when the map has none (a wrong capture, never silent)."""
    r = page.evaluate(SCROLL_MID_JS)
    if not r or r['left'] <= 1 or r['right'] <= 1:
        raise RuntimeError(f'no scrolled-to-middle resting position: {r}')
    return r
THEMES = {
    'light': {'pageBackground': '#ffffff'},
    'dark': {'pageBackground': '#07071a'},
    'hc': {'pageBackground': '#000000', 'highContrast': True},
}
# The visual paints its own surface from the shared Background card (visual.ts themeFor(background.backgroundColor)),
# so a dark PAGE alone renders the light theme: every `dark` PNG of the recorded legacy matrix is byte-identical to
# its light twin. `real_dark` (render.py --real-dark; always on in the tile overlap check and tile cases) also sets
# objects.background.backgroundColor, which is what a customer does. The legacy control (control.sh) does NOT pass
# it: baselines/ were recorded without it and are never re-recorded.
DARK_SURFACE = '#07071a'
DARK_OBJECTS = {'background': {'backgroundColor': {'solid': {'color': DARK_SURFACE}}}}
# Fixture keys copied verbatim into the mount config (everything except rows/objects).
PASSTHROUGH = ('segment', 'formats', 'types', 'noDataView', 'noValues', 'licencePlans', 'noLicenseManager',
               'licenceReject', 'licenceThrow', 'licenceDelayMs', 'categoryOrder', 'highlight', 'noIdentity',
               'mismatch', 'hostSelection', 'constantIdentity', 'editMode', 'hcForeground', 'hcBackground',
               'allowInteractions')


def strings():
    return json.loads((HERE.parent / 'stringResources' / 'en-US' / 'resources.resjson').read_text(encoding='utf-8-sig'))


def deep_merge(a, b):
    out = dict(a or {})
    for key, value in (b or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def case_matrix(fixtures, narrow_widths=False):
    cases = []
    for fx in fixtures:
        for theme in ('light', 'dark'):
            for vp in ('narrow', 'wide'):
                cases.append((f'{fx}__{theme}__{vp}', fx, theme, vp))
        for vp in ('narrow', 'wide'):
            cases.append((f'{fx}__hc__{vp}', fx, 'hc', vp))
    if narrow_widths:
        for fx in fixtures:
            for theme in ('light', 'dark', 'hc'):
                for vp in ('w300', 'w240'):
                    cases.append((f'{fx}__{theme}__{vp}', fx, theme, vp))
        cases += [(f'{fx}__hc__w180mid', fx, 'hc', 'w180mid') for fx in MID_FIXTURES if fx in fixtures]
        cases += [(f'{fx}__{theme}__{vp}', fx, theme, vp) for fx in SMALL_FIXTURES if fx in fixtures
                  for theme in ('light', 'dark', 'hc') for vp in SMALL_VPS + SMALL_END_VPS]
    return cases


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_fixtures(name='fixtures.json'):
    return json.loads((HERE / name).read_text())


def make_page(browser, width, height, bundle, timezone_id=None):
    extra = {'timezone_id': timezone_id} if timezone_id else {}
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1, reduced_motion='reduce', **extra)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content('<html><head></head><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(HERE / 'host.js'))
    page.add_script_tag(path=str(HERE / 'normalize.js'))
    return context, page, errors


def mount_config(fixture, theme, width, height, overlay=None, extra=None, real_dark=False):
    objects = deep_merge(fixture.get('objects', {}), overlay or {})
    if real_dark and theme == 'dark':
        objects = deep_merge(DARK_OBJECTS, objects)  # a fixture's own Background setting still wins
    config = deep_merge({'width': width, 'height': height, 'rows': fixture['rows'],
                         'objects': objects, 'strings': strings()}, THEMES[theme])
    for key in PASSTHROUGH:
        if key in fixture:
            config[key] = fixture[key]
    config.update(extra or {})
    return config


def render_case(browser, bundle, name, fixture, theme, vp, overlay, out_dir, png=True, real_dark=False):
    width, height = VIEWPORTS[vp] if isinstance(vp, str) else vp
    config = mount_config(fixture, theme, width, height, overlay, real_dark=real_dark)
    context, page, errors = make_page(browser, width, height, bundle)
    result = {'case': name, 'pageErrors': errors}
    try:
        page.evaluate('c => KW.mountVisual(c)', config)
        page.evaluate('KW.settle()')
        if isinstance(vp, str) and vp.endswith('mid'):
            result['scroll'] = scroll_mid(page)
        if isinstance(vp, str) and vp.endswith('end'):
            result['scroll'] = scroll_end(page)
        dom = page.evaluate('kwSerialize()')
        (out_dir / 'dom').mkdir(parents=True, exist_ok=True)
        (out_dir / 'dom' / f'{name}.txt').write_text(dom)
        result['domSha256'] = sha(dom.encode())
        if png:
            (out_dir / 'png').mkdir(parents=True, exist_ok=True)
            shot = page.screenshot(path=str(out_dir / 'png' / f'{name}.png'))
            result['pngSha256'] = sha(shot)
        calls = page.evaluate('KW.probe()')
        text = json.dumps(calls, indent=1, sort_keys=True) + '\n'
        (out_dir / 'calls').mkdir(parents=True, exist_ok=True)
        (out_dir / 'calls' / f'{name}.json').write_text(text)
        result['callsSha256'] = sha(text.encode())
        result.update({'renderingFailed': len(calls['failed']), 'failedDetail': calls['failed'],
                       'started': calls['started'], 'finished': calls['finished']})
    except Exception as error:  # a render exception is a finding, never swallowed silently
        result['exception'] = str(error)
    finally:
        result['pageErrors'] = list(errors)
        context.close()
    return result


def _worker(batch):
    from playwright.sync_api import sync_playwright
    cases, fixtures, bundle, overlay, out_dir, png, real_dark = batch
    out = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=CHROME, headless=True, args=['--no-sandbox'])
        for name, fx, theme, vp in cases:
            out.append(render_case(browser, Path(bundle), name, fixtures[fx], theme, vp, overlay, Path(out_dir), png, real_dark))
        browser.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--overlay', default='{}')
    ap.add_argument('--cases', default='')
    ap.add_argument('--fixtures', default='')
    ap.add_argument('--fixture-file', default='fixtures.json')
    ap.add_argument('--bundle', default='')
    ap.add_argument('--jobs', type=int, default=int(os.environ.get('KW_JOBS', '12')))
    ap.add_argument('--no-png', action='store_true')
    ap.add_argument('--real-dark', action='store_true',
                    help='dark cases also set objects.background.backgroundColor (never used by control.sh)')
    ap.add_argument('--narrow-widths', action='store_true',
                    help='also 300 and 240px in every theme, and one scrolled-to-middle HC capture per tile style (never used by control.sh)')
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    overlay = json.loads(args.overlay)
    fixtures = load_fixtures(args.fixture_file)
    names = args.fixtures.split(',') if args.fixtures else list(fixtures.keys())
    filters = [c for c in args.cases.split(',') if c]
    cases = [c for c in case_matrix(names, args.narrow_widths) if not filters or any(f in c[0] for f in filters)]
    bundle = Path(args.bundle) if args.bundle else OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    jobs = max(1, min(args.jobs, len(cases)))
    batches = [(cases[i::jobs], fixtures, str(bundle), overlay, str(out_dir), not args.no_png, args.real_dark) for i in range(jobs)]
    results = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for part in pool.map(_worker, batches):
            results.extend(part)
    results.sort(key=lambda r: r['case'])
    (out_dir / 'results.json').write_text(json.dumps(results, indent=1))
    bad = [r for r in results if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed')]
    print(json.dumps({'cases': len(results), 'withFindings': len(bad), 'out': str(out_dir)}))
    for r in bad:
        print('FINDING', json.dumps({k: r.get(k) for k in ('case', 'exception', 'pageErrors', 'renderingFailed', 'failedDetail')}))


if __name__ == '__main__':
    main()
