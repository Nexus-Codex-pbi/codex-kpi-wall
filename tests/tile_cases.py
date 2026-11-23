#!/usr/bin/env python3
"""Geographic tiles: the 55 registered cases of plan 261115-kw1 (P8), mapped one-to-one to scope section 3
(B01-B20), section 8 (L01-L05), section 9 per-style (SA1-6, SB1-6, SC1-6) and section 9 semantic (X01-X12),
plus fix round 1: H01-H02 (real dark, contrast) and one F-case per fix item.

Every case mounts the BUILT bundle ($KW_OUT/bundle/visual.js, `node tests/build.cjs`) through the mock host
in headless Chromium and asserts LITERAL values (P5, P7, semantic colours as hex per theme) and agreement
with tests/tile_reference.py (exact Fractions, written independently of src/).

Cases only Power BI Desktop can settle are registered `desktop`, carry a reason, count toward G7 and never
count as passed: B01 entirely, and the save/reopen half of B20, SA6, SB6 and SC6 (whose saved-objects mock
half does run here).

  python3 tests/tile_cases.py [--only B12,X03] [--jobs N] [--list] [--perf-json FILE]
Prints one line per case and
  TILE_CASES: <n> registered, <s> selected, <p> passed, <f> failed, <e> harness errors, <r> not run (Desktop-only: ...),
              <d> desktop-only items (G7)          where s = p + f + e + r (exit 2 if it does not close)
Exit 0 every harness-runnable case passed, 1 a case failed, 2 harness error (never reported as a pass).
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render  # noqa: E402
import tile_reference as ref  # noqa: E402
from tile_overlap_check import CHECK_JS  # noqa: E402

REPO = HERE.parent
STATES = ['NSW', 'VIC', 'QLD', 'SA', 'WA', 'TAS', 'NT', 'ACT']
Q = ['@@date:2024-01-01', '@@date:2024-04-01', '@@date:2024-07-01', '@@date:2024-10-01']
DATE = {'timeAxis': 'dateTime'}
NUM = {'timeAxis': 'numeric'}
FMT = {'value': '#,0', 'target': '#,0', 'changeValue': '#,0'}

# Semantic colour tokens, literal per theme (the plan's P7 literals; NOT read from src/).
HEX = {
    'light': {'success': '#1f8a3b', 'danger': '#c81d6b', 'warning': '#a85f00', 'muted': '#5b5b74', 'accent': '#0384a3'},
    'dark': {'success': '#8aff2b', 'danger': '#ff3b52', 'warning': '#ffb020', 'muted': '#8f8ab8', 'accent': '#00d9ff'},
}
HC_FG = 'rgb(255, 255, 255)'
UP, DOWN = '▲', '▼'
STRINGS = render.strings()


def rgb(hexstr):
    h = hexstr.lstrip('#')
    return f'rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})'


def rgb_part(css):
    m = re.match(r'rgba?\((\d+), (\d+), (\d+)', css or '')
    return f'rgb({m.group(1)}, {m.group(2)}, {m.group(3)})' if m else css


def S(key, **vars):
    """A resource string with its placeholders filled: the literal the customer must see."""
    text = STRINGS[key]
    for k, v in vars.items():
        text = text.replace('{' + k + '}', str(v))
    return text


def thousands(n):
    """'#,0' for an integer reading."""
    return f'{int(n):,}'


def signed(n):
    return f'+{thousands(abs(n))}' if n > 0 else f'-{thousands(abs(n))}' if n < 0 else thousands(0)


def tile(style, **extra):
    return {'tileMap': dict({'mode': 'tileMap', 'style': style}, **extra)}


def theme_obj(theme):
    return {'codexTheme': {'mode': theme}} if theme in ('light', 'dark') else {}


def series(spec, times=Q, extra=None):
    """{label: [values]} -> rows, one per (label, time); None values are blank."""
    rows = []
    for label, values in spec.items():
        for i, v in enumerate(values):
            row = {'cardLabel': label, 'timeAxis': times[i], 'value': v}
            if extra:
                row.update(extra(label, i) or {})
            rows.append(row)
    return rows


def ms(iso):
    return ref.iso_ms(iso.replace('@@date:', ''))


# ─── page helpers ────────────────────────────────────────────────────────────────────────────────────
TILES_JS = r"""
() => Array.from(document.querySelectorAll('.kw-tile')).map(t => {
  const cs = getComputedStyle(t);
  const q = s => t.querySelector(s);
  const bar = q('.kw-bar');
  const pill = q('.kw-tile-pill');
  return {
    cls: t.className, eye: q('.kw-tile-eye') ? q('.kw-tile-eye').textContent : null,
    val: q('.kw-tile-val') ? q('.kw-tile-val').textContent : null,
    nd: !!q('.kw-tile-nd'), valColor: q('.kw-tile-val') ? getComputedStyle(q('.kw-tile-val')).color : null,
    aria: t.getAttribute('aria-label'), pressed: t.getAttribute('aria-pressed'), role: t.getAttribute('role'),
    tabIndex: t.tabIndex, sign: t.dataset.sign || null,
    border: cs.borderTopColor, borderStyle: cs.borderTopStyle, borderWidth: cs.borderTopWidth,
    opacity: t.style.opacity, gridColumn: t.style.gridColumnStart, gridRow: t.style.gridRowStart,
    over: t.classList.contains('kw-tile-over'), dim: t.classList.contains('kw-tile-dim'),
    pill: pill ? pill.textContent : null, pillColor: pill ? getComputedStyle(pill).color : null,
    pillBg: pill ? pill.style.background : null, pillBorder: pill ? pill.style.border : null,
    src: Array.from(t.querySelectorAll('.kw-tile-src')).map(e => e.textContent),
    sub: q('.kw-tile-sub') ? q('.kw-tile-sub').textContent : null,
    glyph: q('.kw-tile-glyph') ? q('.kw-tile-glyph').textContent : null,
    dup: q('.kw-tile-dup') ? q('.kw-tile-dup').textContent : null,
    bar: bar ? getComputedStyle(bar).borderTopColor : null,
    trend: !!q('.kw-trend'), line: q('.kw-trend-line') ? q('.kw-trend-line').getAttribute('d') : null,
    zero: q('.kw-trend-zero') ? q('.kw-trend-zero').getAttribute('d') : null,
    cols: Array.from(t.querySelectorAll('path.kw-col-latest, path.kw-col-history')).map(p => ({
      cls: p.getAttribute('class'), d: p.getAttribute('d'), fill: p.getAttribute('fill'), stroke: p.getAttribute('stroke') })),
    textColors: Array.from(t.querySelectorAll('*')).filter(e => e.childNodes.length && Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim()))
      .map(e => getComputedStyle(e).color),
    nodes: t.querySelectorAll('*').length,
  };
})
"""
WALL_JS = r"""
() => {
  const txt = s => Array.from(document.querySelectorAll(s)).map(e => e.textContent);
  const host = document.getElementById('host');
  return {
    notices: txt('.kw-map-notice'), keys: txt('.kw-map-key-line'), caption: txt('.kw-map-overflow-caption'),
    state: txt('.kw-map-state-body'), stateTitle: txt('.kw-map-state-title'), gridNotice: txt('.kw-grid-notice'),
    map: document.querySelector('.kw-map') ? document.querySelector('.kw-map').className : null,
    legacyCards: document.querySelectorAll('.kw-card:not(.kw-tile)').length,
    tiles: document.querySelectorAll('.kw-tile').length,
    hostDisplay: host ? getComputedStyle(host).display : null,
    svgBad: Array.from(document.querySelectorAll('svg, svg *')).some(el => Array.from(el.attributes).some(a => /NaN|Infinity/.test(a.value))),
  };
}
"""
RX_JS = r"""
() => { const r = KW.instances.host.receipts; return {
  started: r.started, finished: r.finished, failed: r.failed, selectCalls: r.selectCalls, clearCalls: r.clearCalls,
  tooltipShows: r.tooltipShows, tooltipHides: r.tooltipHides, contextMenus: r.contextMenus, persistCalls: r.persistCalls,
  licenceCalls: r.licenceCalls, licenceNotices: r.licenceNotices, localizationManagers: r.localizationManagers,
  updateMs: r.updateMs }; }
"""
ACT_JS = r"""
async ([sel, i, kind, opts]) => {
  const el = sel === 'root' ? document.querySelector('.codex-visual-root') : document.querySelectorAll(sel)[i];
  if (!el) throw new Error('no element ' + sel + '[' + i + ']');
  const b = el.getBoundingClientRect();
  let ev, out = null;
  if (kind === 'click') ev = new MouseEvent('click', Object.assign({ bubbles: true, cancelable: true, clientX: b.left + 4, clientY: b.top + 4 }, opts || {}));
  else if (kind === 'contextmenu') ev = new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: b.left + 3, clientY: b.top + 3 });
  else if (kind === 'key') ev = new KeyboardEvent('keydown', Object.assign({ bubbles: true, cancelable: true }, opts));
  else if (kind === 'focus') { el.focus(); }
  else if (kind === 'blur') { el.blur(); }
  if (ev) { el.dispatchEvent(ev); out = ev.defaultPrevented; }
  await new Promise(r => setTimeout(r, 30));
  return out;
}
"""
FM_JS = r"""
() => { const m = KW.instances.host.visual.getFormattingModel();
  const c = (m.cards || []).find(c => String(c.uid || '').startsWith('tileMap'));
  const slices = {};
  if (c) for (const g of c.groups || []) for (const s of g.slices || []) {
    const p = s.control && s.control.properties; slices[s.uid] = p ? (p.value && p.value.value !== undefined ? p.value.value : p.value) : null; }
  const cards = (m.cards || []).map(c => c.uid);
  return { slices, cards }; }
"""


class Mounted:
    def __init__(self, page, context, errors):
        self.page, self.context, self.errors = page, context, errors

    def js(self, expr, arg=None):
        return self.page.evaluate(expr, arg) if arg is not None else self.page.evaluate(expr)

    def model(self):
        return self.js('() => { const m = KW.instances.host.visual.tileModel; return m ? JSON.parse(JSON.stringify(m)) : null; }')

    def tiles(self):
        return self.js(TILES_JS)

    def wall(self):
        return self.js(WALL_JS)

    def rx(self):
        return self.js(RX_JS)

    def fm(self):
        return self.js(FM_JS)

    def act(self, sel, i, kind, opts=None):
        return self.js(ACT_JS, [sel, i, kind, opts])

    def update(self, change):
        self.js('c => KW.updateVisual("host", c)', change)
        self.js('KW.settle()')

    def dom(self):
        return self.js('kwSerialize()')

    def active_aria(self):
        return self.js('() => document.activeElement ? document.activeElement.getAttribute("aria-label") : null')


class Session:
    """One browser per worker; every mount gets a fresh context."""

    def __init__(self, browser, bundle):
        self.browser, self.bundle, self.open = browser, bundle, []

    def secure_page(self, width, height):
        """The same page as render.make_page, served from an https origin (fulfilled locally, no network)
        so it is a secure context and crypto.subtle exists: about:blank has no crypto.subtle, which would
        make every suite key read 'unavailable' rather than exercise the real ECDSA check."""
        context = self.browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1, reduced_motion='reduce')
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.route('https://kw-harness.test/**', lambda r: r.fulfill(
            status=200, content_type='text/html', body='<html><head></head><body style="margin:0"></body></html>'))
        page.goto('https://kw-harness.test/')
        page.add_script_tag(path=str(self.bundle))
        page.add_script_tag(path=str(HERE / 'host.js'))
        page.add_script_tag(path=str(HERE / 'normalize.js'))
        return context, page, errors

    def mount(self, rows, objects=None, theme='light', vp='wide', before=None, settle=True, secure=False, codex=True, zone=None, **opts):
        width, height = render.VIEWPORTS[vp] if isinstance(vp, str) else vp
        if os.environ.get('KW_CONSTANT_IDENTITY'):  # negative control: every selection id the same key
            opts.setdefault('constantIdentity', True)
        # codex=False: the Auto theme path (no forced Codex theme); dark then comes only from objects.background.
        fixture = dict({'rows': rows, 'objects': render.deep_merge(theme_obj(theme) if codex else {}, objects or {})}, **opts)
        config = render.mount_config(fixture, theme, width, height, real_dark=True)
        if secure:
            context, page, errors = self.secure_page(width, height)
        else:
            context, page, errors = render.make_page(self.browser, width, height, Path(self.bundle), timezone_id=zone)
        m = Mounted(page, context, errors)
        self.open.append(m)
        if before:
            page.evaluate(before)
        page.evaluate('c => KW.mountVisual(c)', config)
        if settle:
            page.evaluate('KW.settle()')
        return m

    def close(self):
        for m in self.open:
            try:
                m.context.close()
            except Exception:
                pass
        self.open = []


class Check:
    """Collects failures; every assertion names what it expected."""

    def __init__(self):
        self.fails = []
        self.notes = []

    def eq(self, got, want, what):
        if got != want:
            self.fails.append(f'{what}: got {got!r}, want {want!r}')

    def true(self, cond, what):
        if not cond:
            self.fails.append(what)

    def agree(self, model, expected, what='reference'):
        for e in ref.agree(model, expected):
            self.fails.append(f'{what}: {e}')

    def clean(self, m, what='page'):
        if m.errors:
            self.fails.append(f'{what}: page errors {m.errors[:2]}')
        rx = m.rx()
        if rx['failed']:
            self.fails.append(f'{what}: renderingFailed {rx["failed"][:2]}')


CASES = {}


def case(cid, title, desktop=None, split=None):
    """desktop: the whole case is Desktop-only (reason). split: the harness half runs here, the Desktop
    half (reason) is listed for G7 and never counted as passed."""
    def wrap(fn):
        CASES[cid] = {'fn': fn, 'title': title, 'desktop': desktop, 'split': split}
        return fn
    return wrap


def has_tile_card(fm):
    return any(str(u).startswith('tileMap') for u in fm['cards'])


def subpaths(d, what):
    """Every column subpath of a batched C path: [(x, h)] from 'M{x} {y}h{bw}v{h}h{-bw}Z' repeats."""
    return [(float(x), float(h)) for x, h in re.findall(r'M([-\d.]+) [-\d.]+h[-\d.]+v([-\d.]+)h', d)] if what else []


def by_aria(tiles, prefix):
    for t in tiles:
        if (t['aria'] or '').split(':')[0].split(',')[0] == prefix:
            return t
    return None


def a_series():
    """Eight regions over four quarters: mixed signs, a zero latest (ACT), unequal magnitudes."""
    return {'NSW': [-120, -80, -40, -60], 'VIC': [30, 50, 40, 70], 'QLD': [900, 1100, 1300, 1250],
            'SA': [-5, 4, -2, 6], 'WA': [400, 300, 200, -150], 'TAS': [10, 12, 9, 11],
            'NT': [-30, -20, -25, -10], 'ACT': [5, -5, 3, 0]}


# ─── B01-B20: scope section 3 ────────────────────────────────────────────────────────────────────────
@case('B01', 'Shipped saved PBIX reopens identically on the new build',
      desktop='Only Desktop opens the shipped sample .pbix and an old saved report; mapping 0 selection and the '
              'added timeAxis {max: 0} condition cannot be exercised by a mock host (Desktop-only list item 1).')
def b01(s, c):
    pass


@case('B02', 'Legacy mock render (defaults, columns, cell border, title, background) identical to main')
def b02(s, c):
    manifest = json.loads((HERE / 'baselines' / 'manifest.json').read_text())
    legacy = render.load_fixtures()
    for fx, theme, vp in (('defaults', 'light', 'wide'), ('cols-3', 'dark', 'narrow'), ('cellborder-on', 'light', 'wide'),
                          ('title-on', 'dark', 'wide'), ('bg-transparency', 'hc', 'narrow')):
        width, height = render.VIEWPORTS[vp]
        config = render.mount_config(legacy[fx], theme, width, height)
        context, page, errors = render.make_page(s.browser, width, height, Path(s.bundle))
        try:
            page.evaluate('c => KW.mountVisual(c)', config)
            page.evaluate('KW.settle()')
            dom = page.evaluate('kwSerialize()')
            name = f'{fx}__{theme}__{vp}'
            c.eq(render.sha(dom.encode()), manifest['domSha256'][name], f'{name} DOM sha256 vs main baseline')
            c.eq(page.evaluate('document.querySelectorAll(".kw-map").length'), 0, f'{name} tile map present')
            c.eq(page.evaluate('KW.instances.host.receipts.localizationManagers'), 0, f'{name} localization managers')
            c.eq(errors, [], f'{name} page errors')
        finally:
            context.close()


@case('B03', 'Capability and default snapshot: GUID, schema delta, highlight support, Card grid default')
def b03(s, c):
    out = subprocess.run(['node', str(HERE / 'schema_check.cjs')], capture_output=True, text=True, cwd=REPO)
    c.eq(out.returncode, 0, 'schema_check.cjs exit')
    # 19 since the padding round (#1147): + 'contentPadding deep-equals its literal'; the object count check now reads 14 -> 16.
    c.true('SCHEMA: 19/19 checks pass' in out.stdout, f'schema line missing: {out.stdout.strip().splitlines()[-1:]}')
    main_cfg = json.loads(subprocess.run(['git', 'show', 'main:pbiviz.json'], capture_output=True, text=True, cwd=REPO, check=True).stdout)
    cur = json.loads((REPO / 'pbiviz.json').read_text())
    c.eq(cur['visual']['guid'], main_cfg['visual']['guid'], 'GUID vs main')
    caps = json.loads((REPO / 'capabilities.json').read_text())
    c.eq(caps.get('supportsHighlight'), True, 'supportsHighlight')
    legacy = render.load_fixtures()
    m = s.mount(legacy['defaults']['rows'], legacy['defaults'].get('objects'), formats=legacy['defaults'].get('formats'))
    fm = m.fm()
    c.eq(fm['slices'].get('tileMap-mode'), 'grid', 'Tile map Layout default')
    c.eq(sorted(fm['slices']), ['tileMap-mode'], 'Card grid shows only the Layout slice of Tile map')
    c.eq(m.wall()['map'], None, 'no tile map on a legacy report')


@case('B04', 'Numeric parser inputs: null, undefined, empty, whitespace, text, zero, negative, large finite')
def b04(s, c):
    raws = [None, '@@undef', '', '  ', 'North', 0, -1, 1000000000000]
    rows = [{'cardLabel': code, 'value': v} for code, v in zip(STATES, raws)]
    m = s.mount(rows, tile('signedTrend'), formats=FMT)
    model = m.model()
    c.eq([r['endpoint']['reading'] for r in model['regions']], [None, None, None, None, None, 0, -1, 1000000000000],
         'endpoint readings (literal)')
    c.agree(model, ref.build(rows))
    tiles = m.tiles()
    for code, want in zip(STATES, ['No data'] * 5 + ['0', '-1', '+1,000,000,000,000']):
        c.eq(by_aria(tiles, code)['val'], want, f'{code} headline')
    c.clean(m)


@case('B05', 'Text format: nonblank text renders, whitespace is No data; number formats unchanged')
def b05(s, c):
    rows = [{'cardLabel': 'NSW', 'value': '  '}, {'cardLabel': 'VIC', 'value': '\t '},
            {'cardLabel': 'QLD', 'value': 'On call'}, {'cardLabel': 'SA', 'value': None}]
    m = s.mount(rows, dict(tile('wallCards'), valueFormat={'valueFormatType': 'text'}))
    tiles = m.tiles()
    for code, want, nd in (('NSW', 'No data', True), ('VIC', 'No data', True), ('QLD', 'On call', False), ('SA', 'No data', True)):
        t = by_aria(tiles, code)
        c.eq((t['val'], t['nd']), (want, nd), f'{code} text-mode headline')
    c.eq(by_aria(tiles, 'QLD')['aria'], 'QLD, Queensland: On call', 'QLD aria label (code said once, W5)')
    m2 = s.mount([{'cardLabel': 'NSW', 'value': 1250}], tile('wallCards'), formats=FMT)
    c.eq(m2.tiles()[0]['val'], '1,250', 'model format unchanged')
    c.clean(m)


@case('B06', 'Target bands and independent change under up/down/neutral, zero and absent target')
def b06(s, c):
    rows = [{'cardLabel': 'NSW', 'value': 200, 'target': 100, 'changeValue': 0.05},
            {'cardLabel': 'VIC', 'value': 95, 'target': 100, 'changeValue': 0.05},
            {'cardLabel': 'QLD', 'value': 50, 'target': 100, 'changeValue': -0.05},
            {'cardLabel': 'SA', 'value': 50, 'target': 0, 'changeValue': 0.05},
            {'cardLabel': 'WA', 'value': 50, 'changeValue': 0.05}]
    h = HEX['light']
    up = s.mount(rows, tile('wallCards', directionLogic='upIsGood'), formats={'value': '#,0', 'target': '#,0', 'changeValue': '0.0%'})
    t = up.tiles()
    c.eq(by_aria(t, 'NSW')['bar'], rgb(h['success']), 'upIsGood NSW 200/100 band')
    c.eq(by_aria(t, 'VIC')['bar'], rgb(h['warning']), 'upIsGood VIC 95/100 band')
    c.eq(by_aria(t, 'QLD')['bar'], rgb(h['danger']), 'upIsGood QLD 50/100 band')
    c.eq(by_aria(t, 'SA')['bar'], by_aria(t, 'WA')['bar'], 'zero target reads as absent target (no verdict)')
    c.true(by_aria(t, 'SA')['bar'] not in (rgb(h['success']), rgb(h['warning']), rgb(h['danger'])), 'zero target has no band colour')
    c.eq(rgb_part(by_aria(t, 'QLD')['pillBg']), rgb(h['danger']), 'upIsGood negative change pill (independent of band)')
    c.eq(rgb_part(by_aria(t, 'WA')['pillBg']), rgb(h['success']), 'upIsGood positive change pill with no target')
    down = s.mount(rows, tile('wallCards', directionLogic='downIsGood'), formats={'value': '#,0', 'target': '#,0', 'changeValue': '0.0%'})
    t = down.tiles()
    c.eq(by_aria(t, 'NSW')['bar'], rgb(h['danger']), 'downIsGood NSW 200 vs budget 100')
    c.eq(by_aria(t, 'QLD')['bar'], rgb(h['success']), 'downIsGood QLD 50 vs budget 100')
    c.eq(rgb_part(by_aria(t, 'NSW')['pillBg']), rgb(h['danger']), 'downIsGood positive change pill')
    neutral = s.mount(rows, tile('wallCards'), formats={'value': '#,0', 'target': '#,0', 'changeValue': '0.0%'})
    t = neutral.tiles()
    c.eq(len({x['bar'] for x in t}), 1, 'neutral: one accent for every tile (no verdict)')
    c.eq(rgb_part(by_aria(t, 'NSW')['pillBg']), rgb(h['muted']), 'neutral pill is muted')
    c.clean(up)


@case('B07', 'Headline, change, tooltip and highlight population agree, incl. highlighted zero and no contribution')
def b07(s, c):
    rows = series({'NSW': [10, 20, 30], 'VIC': [1, 2, 3], 'QLD': [4, 5, 6]},
                  extra=lambda lab, i: {'valueHL': {'NSW': [5, 6, 7], 'QLD': [1, 2, 0]}[lab][i]} if lab != 'VIC' else None)
    m = s.mount(rows, tile('wallCards'), formats=FMT, types=DATE, highlight=True)
    model = m.model()
    c.agree(model, ref.build(rows, 'date', highlight=True))
    reg = {r['label']: r for r in model['regions']}
    c.eq(reg['NSW']['endpoint']['reading'], 7, 'NSW endpoint on the highlight population')
    c.eq(reg['QLD']['endpoint']['reading'], 0, 'QLD highlighted zero is a reading, not No data')
    c.eq(reg['VIC']['contributes'], False, 'VIC contributes nothing to the highlight')
    t = m.tiles()
    c.eq(by_aria(t, 'NSW')['val'], '7', 'NSW headline')
    c.eq(by_aria(t, 'QLD')['val'], '0', 'QLD headline')
    c.eq(by_aria(t, 'VIC')['opacity'], '0.35', 'VIC dimmed')
    c.eq(by_aria(t, 'NSW')['pill'], '▲ 1', 'NSW computed change on the highlight population (7 - 6)')
    m.act('.kw-tile', [x['aria'].startswith('NSW') for x in t].index(True), 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(items.get('Value'), '7', 'tooltip value')
    c.eq(items.get(S('TileMap_Tip_Unfiltered', name='Value')), '30', 'tooltip unfiltered total')
    c.clean(m)


@case('B08', 'Sort Order blank-last incl. a rank above MAX_SAFE_INTEGER; identity follows the sorted tile')
def b08(s, c):
    rows = [{'cardLabel': 'Zeta', 'value': 1}, {'cardLabel': 'Alpha', 'value': 2, 'sortOrder': 1e16},
            {'cardLabel': 'Mid', 'value': 3, 'sortOrder': 5}, {'cardLabel': 'NSW', 'value': 4}]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    c.agree(m.model(), ref.build(rows))
    over = [t['aria'].split(':')[0] for t in m.tiles() if t['over']]
    c.eq(over, ['Mid', 'Alpha', 'Zeta'], 'overflow order: 5, 1e16, blank')
    idx = [t['aria'].split(':')[0] for t in m.tiles()].index('Alpha')
    m.act('.kw-tile', idx, 'click')
    c.eq(m.rx()['selectCalls'][-1]['keys'], ['t.region=s:Alpha'], 'clicked Alpha selects Alpha')
    c.clean(m)


@case('B09', 'Partial bindings, two fields in a max-one role, empty dataView, mode/role mismatch')
def b09(s, c):
    m = s.mount([{'cardLabel': 'NSW', 'target': 1}], tile('signedTrend'))
    c.eq(m.wall()['state'], [S('TileMap_State_Missing')], 'no Value: stated, not rendered')
    m = s.mount(series({'NSW': [1, 2]}), {}, types=DATE)
    w = m.wall()
    c.eq(w['state'], [S('TileMap_State_Mismatch')], 'Time axis bound in Card grid')
    c.eq(w['legacyCards'], 0, 'region-period rows never reach the Card grid parser')
    m = s.mount([], tile('signedTrend'), noDataView=True)
    rx = m.rx()
    c.eq(rx['started'], rx['finished'], 'empty dataView: rendering events balanced')
    c.true(has_tile_card(m.fm()), 'formatting model builds with no dataView')
    rows = [dict(r, cardLabel2='Other', value2=99) for r in series({'NSW': [1, 2], 'VIC': [3, 4]})]
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    c.eq([r['label'] for r in m.model()['regions']], ['NSW', 'VIC'], 'first Card label field and first Value field are used')
    c.clean(m)


@case('B10', 'Oversized input: region cap and row cap state explicit truncation')
def b10(s, c):
    rows = [{'cardLabel': f'R{i:03d}', 'value': i} for i in range(101)]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    w = m.wall()
    c.eq(w['tiles'], 100, 'tiles drawn')
    c.true(S('TileMap_Notice_Regions', shown=100, total=101, country='Australia') in w['notices'], f'region notice in {w["notices"]}')
    c.agree(m.model(), ref.build(rows))
    rows = [{'cardLabel': 'NSW', 'timeAxis': i + 1, 'value': i % 7} for i in range(30001)]
    m = s.mount(rows, tile('signedTrend'), types=NUM, formats=FMT)
    w = m.wall()
    c.true(S('TileMap_Notice_Rows', shown=30000, total=30001) in w['notices'], f'row notice in {w["notices"]}')
    c.true(S('TileMap_Notice_Points_One', regions=1, hidden=S('TileMap_Notice_PointsHidden', dropped=30000 - 120)) in w['notices'], 'point cap notice')
    c.agree(m.model(), ref.build(rows, 'number'))
    c.clean(m)


@case('B11', 'Two category arrays, reversed order, repeated regions, same label distinct identity, mismatched lengths')
def b11(s, c):
    rows = series({'NSW': [1, 2, 3], 'VIC': [4, 5, 6]})
    rows = rows[::2] + rows[1::2]   # interleave: regions repeat out of order
    a = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT).model()
    b = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT, categoryOrder=['timeAxis', 'cardLabel']).model()
    pick = lambda mm: [(r['key'], [(p['row'], p['time'], p['reading']) for p in r['obs']]) for r in mm['regions']]
    c.eq(pick(b), pick(a), 'Time axis first gives the same model')
    c.agree(a, ref.build(rows, 'date'))
    dup = series({'NSW': [1, 2]}, extra=lambda lab, i: {'cardLabelKey': 'k1'}) + \
        series({'NSW': [7, 8]}, extra=lambda lab, i: {'cardLabelKey': 'k2'})
    m = s.mount(dup, tile('wallCards'), types=DATE, formats=FMT)
    model = m.model()
    c.eq(len(model['regions']), 2, 'same label, distinct identities: two regions')
    c.agree(model, ref.build(dup, 'date'))
    c.eq([t['dup'] for t in m.tiles()], [None, S('TileMap_Duplicate', code='NSW')], 'second NSW marked duplicate')
    m.act('.kw-tile', 0, 'click')
    c.eq(m.rx()['selectCalls'][-1]['keys'], ['k1'], 'P6: the first NSW selects its own identity')
    c.eq([t['pressed'] for t in m.tiles()], ['true', 'false'], 'P6: selecting one NSW does not ring the other')
    m = s.mount(series({'NSW': [1, 2]}), tile('signedTrend'), types=DATE, mismatch=True)
    c.eq(m.wall()['state'], [S('TileMap_State_Lengths')], 'mismatched lengths')
    c.clean(m)


@case('B12', 'Unsorted time, numeric index, raw and invalid dates, ties, irregular gaps, latest-bucket blank')
def b12(s, c):
    rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': v} for t, v in ((10, 100), (2, 20), (7, 70), (1, 10))]
    rows += [{'cardLabel': 'VIC', 'timeAxis': t, 'value': v} for t, v in ((1, 5), (2, 6), (2, 7))]
    rows += [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in ((1, 5), (2, 6), (3, None))]
    rows += [{'cardLabel': 'WA', 'timeAxis': t, 'value': v} for t, v in ((1, 1), (5, 50), (6, 56))]
    m = s.mount(rows, tile('wallCards'), types=NUM, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(rows, 'number'))
    reg = {r['label']: r for r in model['regions']}
    c.eq([p['time'] for p in reg['NSW']['obs']], [1, 2, 7, 10], 'NSW sorted by number, not text')
    c.eq(reg['NSW']['endpoint']['reading'], 100, 'NSW endpoint is time 10')
    c.eq(reg['VIC']['endpoint']['reading'], 6, 'tie keeps the first delivered row')
    c.eq(reg['SA']['endpoint']['reading'], None, 'latest blank is No data, never the older 6')
    c.eq((reg['WA']['change']['kind'], reg['WA']['change']['value']), ('computed', 6), 'gap 1 -> 5 -> 6: 56 - 50')
    t = m.tiles()
    c.eq(by_aria(t, 'SA')['val'], 'No data', 'SA headline')
    c.true(S('TileMap_Notice_Duplicates_One', count=1) in m.wall()['notices'], 'duplicate notice')
    drows = [{'cardLabel': 'QLD', 'timeAxis': '@@date:2024-01-01', 'value': 1}, {'cardLabel': 'QLD', 'timeAxis': '@@date:bad', 'value': 2},
             {'cardLabel': 'QLD', 'timeAxis': '@@date:2024-03-01', 'value': 3},
             {'cardLabel': 'TAS', 'timeAxis': '2024-02-30', 'value': 4}, {'cardLabel': 'TAS', 'timeAxis': '2024-02-28', 'value': 5}]
    m = s.mount(drows, tile('signedTrend'), types=DATE, formats=FMT)
    c.agree(m.model(), ref.build(drows, 'date'))
    c.eq(m.model()['notices']['rejectedTime'], 2, 'invalid Date and 2024-02-30 rejected')
    c.true(S('TileMap_Notice_Rejected', count=2) in m.wall()['notices'], 'rejected notice')
    c.clean(m)


@case('B13', 'Nonadditive measures: endpoint-matched target, change and tooltip; never summed')
def b13(s, c):
    rows = series({'NSW': [0.5, 0.25, 0.4]}, extra=lambda lab, i: {'target': [0.3, 0.3, 0.45][i], 'tooltip1': [10, 20, 30][i]})
    m = s.mount(rows, tile('wallCards'), types=DATE, formats={'value': '#,0.00', 'target': '#,0.00', 'tooltip1': '#,0'})
    t = m.tiles()[0]
    c.eq(t['val'], '0.40', 'headline is the latest ratio, not the sum 1.15')
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(items.get('Target'), '0.45', 'target at the endpoint row')
    c.eq(items.get('Margin'), '30', 'tooltip measure at the endpoint row')
    c.eq(m.rx()['tooltipShows'][-1]['keys'], [f't.period=d:{ms(Q[2])}&t.region=s:NSW'], 'joint identity of the endpoint')
    c.clean(m)


def perf_run(s, style, regions, points, rows_total=None):
    rows = []
    for k in range(regions):
        label = STATES[k] if k < len(STATES) else f'Region {k:03d}'
        n = points if rows_total is None else rows_total // regions
        for t in range(n):
            rows.append({'cardLabel': label, 'timeAxis': t + 1, 'value': ((t * 37 + k * 11) % 200) - 100})
    m = s.mount(rows, tile(style), types=NUM, formats=FMT)
    for _ in range(3):
        m.update({})
    rx = m.rx()
    nodes = m.js('() => Array.from(document.querySelectorAll(".kw-tile")).map(t => t.querySelectorAll("*").length)')
    out = {'style': style, 'regions': regions, 'points': points, 'rows': len(rows), 'updateMs': [round(x, 1) for x in rx['updateMs'][1:]],
           'maxMs': round(max(rx['updateMs'][1:]), 1), 'maxNodesPerTile': max(nodes), 'tiles': len(nodes),
           'errors': m.errors, 'failed': rx['failed']}
    m.context.close()
    s.open.remove(m)
    return out


@case('B14', '100 regions x 120 points and a 30,000-row response; segment and clipping notices independent (P11)')
def b14(s, c):
    small = series({'NSW': [1, 2], 'VIC': [3, 4]})
    w = s.mount(small, tile('signedTrend'), types=DATE, segment=True).wall()
    c.eq(w['notices'], [S('TileMap_Notice_Segment')], 'segment alone')
    big = [{'cardLabel': 'NSW', 'timeAxis': i + 1, 'value': 1} for i in range(30001)]
    w = s.mount(big, tile('signedTrend'), types=NUM).wall()
    c.true(S('TileMap_Notice_Segment') not in w['notices'] and S('TileMap_Notice_Rows', shown=30000, total=30001) in w['notices'],
           f'row clipping alone: {w["notices"]}')
    w = s.mount(big, tile('signedTrend'), types=NUM, segment=True).wall()
    c.true(S('TileMap_Notice_Segment') in w['notices'] and S('TileMap_Notice_Rows', shown=30000, total=30001) in w['notices'],
           f'both, independently: {w["notices"]}')
    s.close()
    perf = []
    for style in ('signedTrend', 'wallCards', 'sharedColumns'):
        few = perf_run(s, style, 100, 2)
        many = perf_run(s, style, 100, 120)
        rows30k = perf_run(s, style, 100, None, rows_total=30000)
        perf += [few, many, rows30k]
        for r in (many, rows30k):
            c.true(r['maxMs'] < 1000, f"P11 {style} {r['rows']} rows: update {r['maxMs']} ms >= 1000")
            c.eq(r['errors'] + r['failed'], [], f'P11 {style} {r["rows"]} rows errors')
        c.eq(many['maxNodesPerTile'], few['maxNodesPerTile'], f'P11 {style}: per-tile nodes at 120 points vs 2 points')
    c.notes.append(json.dumps(perf))


@case('B15', 'AU canonical codes, aliases, unknown and numeric codes, no-match; nothing silently dropped')
def b15(s, c):
    labels = ['NSW', 'au-vic', ' Queensland ', 'South  Australia', 'AU-WA', 'tas', 'Northern Territory', 'ACT']
    rows = [{'cardLabel': lab, 'value': i + 1} for i, lab in enumerate(labels)]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    c.agree(m.model(), ref.build(rows))
    tiles = m.tiles()
    for lab in labels:
        # Looked up by code, not DOM position: tiles join the DOM in map order (W8), not delivery order.
        code = ref.au_lookup(lab)
        t = by_aria(tiles, code)
        _, col, row = ref.AU[code]
        if t is None:  # a missing tile is a finding, never a harness error
            c.eq(None, (str(col + 1), str(row + 1), False), f'{lab!r} placed as {code}: no tile named {code}')
            continue
        c.eq((t['gridColumn'], t['gridRow'], t['over']), (str(col + 1), str(row + 1), False), f'{lab!r} placed as {code}')
    rows = [{'cardLabel': i + 1, 'value': i + 1} for i in range(8)]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    w = m.wall()
    c.eq(w['tiles'], 8, 'numeric codes are kept, in the overflow row')
    c.true(S('TileMap_Notice_NoMatch', country='Australia') in w['notices'], 'no-match notice')
    c.agree(m.model(), ref.build(rows))
    rows = [{'cardLabel': 'NSW', 'value': 1}, {'cardLabel': 'New Zealand', 'value': 2}, {'cardLabel': 'Jervis Bay', 'value': 3}]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    w = m.wall()
    c.eq(w['caption'], [S('TileMap_Overflow_Caption', count=2, country='Australia')], 'overflow caption')
    c.eq(w['caption'], ['Not on the Australia layout (2)'], 'overflow caption literal')
    c.eq(w['tiles'], 3, 'every region drawn')
    c.clean(m)


@case('B16', 'Region tile identity vs joint point identity, Ctrl, context menu, background clear, selection survives update')
def b16(s, c):
    rows = series({'NSW': [1, 2, 3, 4], 'VIC': [5, 6, 7, 8]})
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    order = [t['aria'].split(',')[0] for t in m.tiles()]
    nsw, vic = order.index('NSW'), order.index('VIC')
    m.act('.kw-tile', nsw, 'click')
    c.eq(m.rx()['selectCalls'][-1], {'keys': ['t.region=s:NSW'], 'isArray': False, 'multi': False}, 'click selects the region')
    m.act('.kw-tile', vic, 'click', {'ctrlKey': True})
    c.eq(m.rx()['selectCalls'][-1]['multi'], True, 'Ctrl+click multi-selects')
    m.act('.kw-tile', nsw, 'focus')
    c.eq(m.rx()['tooltipShows'][-1]['keys'], [f't.period=d:{ms(Q[3])}&t.region=s:NSW'], 'point tooltip carries the joint identity')
    m.act('.kw-tile', vic, 'contextmenu')
    c.eq(m.rx()['contextMenus'][-1]['keys'], ['t.region=s:VIC'], 'context menu on a tile: region identity')
    m.act('root', 0, 'contextmenu')
    c.eq(m.rx()['contextMenus'][-1]['empty'], True, 'context menu on empty map space: no identity')
    before = m.rx()['clearCalls']
    m.act('root', 0, 'click')
    c.eq(m.rx()['clearCalls'], before + 1, 'background click clears')
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT, hostSelection=['t.region=s:VIC'])
    m.update({'rows': series({'VIC': [5, 6, 7, 8], 'QLD': [1, 1, 1, 1]})})
    t = m.tiles()
    c.eq((by_aria(t, 'VIC')['pressed'], by_aria(t, 'QLD')['pressed']), ('true', 'false'), 'held selection survives a filtered update')
    c.clean(m)


@case('BK1', 'A bookmark restore (the Desktop class of Variance Waterfall 25aa359): ids rebuilt from saved selectors, equal to the cards\' ids but with another getKey() text, hold exactly those cards (Card grid) and tiles (Wall cards), from the callback and after an update with no click; the others dim')
def bk1(s, c):
    state_js = """() => Array.from(document.querySelectorAll('.kw-card')).map(e =>
        [(e.getAttribute('aria-label') || '').split(':')[0].split(',')[0], e.getAttribute('aria-pressed'), e.style.opacity])"""
    grid_rows = [{'cardLabel': r, 'value': i + 1} for i, r in enumerate(['NSW', 'VIC', 'QLD'])]
    mounts = (('Card grid', lambda: s.mount(grid_rows, formats=FMT)),
              ('Wall cards', lambda: s.mount(series({'NSW': [1, 2, 3, 4], 'VIC': [5, 6, 7, 8], 'QLD': [1, 1, 1, 1]}),
                                             tile('wallCards'), types=DATE, formats=FMT)))
    for label, mount in mounts:
        m = mount()
        names = [x[0] for x in m.js(state_js)]
        c.true('VIC' in names and len(names) == 3, f'{label}: cards {names}')
        if 'VIC' not in names:
            continue
        # The card's own identity key, read from a real click, then cleared from the background.
        m.act('.kw-card', names.index('VIC'), 'click')
        key = m.rx()['selectCalls'][-1]['keys'][0]
        m.act('root', 0, 'click')
        c.eq([x[1] for x in m.js(state_js)], ['false'] * 3, f'{label}: cleared before the restore')
        m.js(f"() => KW.instances.host.receipts.hostRestore([{key!r}])")
        m.js('KW.settle()')
        for when in ('after the restore callback', 'after an update with no click'):
            st = m.js(state_js)
            pressed = {n: p for n, p, _ in st}
            c.eq(pressed, {n: 'true' if n == 'VIC' else 'false' for n in names}, f'{label} {when}: aria-pressed')
            dim = {n: o for n, _, o in st}
            c.true(all(dim[n] not in ('', '1') for n in names if n != 'VIC') and dim['VIC'] in ('', '1'),
                   f'{label} {when}: the unheld cards dim, the held one does not ({dim})')
            m.update({})
        c.clean(m)


@case('B17', 'Focus restoration, keyboard activation, HC palettes, narrow viewport, long names, no overlap')
def b17(s, c):
    rows = series({'NSW': [1, 2, 3, 4], 'VIC': [5, 6, 7, 8]})
    m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT)
    order = [t['aria'].split(',')[0] for t in m.tiles()]
    m.act('.kw-tile', order.index('VIC'), 'focus')
    m.update({})
    c.true((m.active_aria() or '').startswith('VIC'), f'focus restored to VIC after update, got {m.active_aria()!r}')
    for key in ('Enter', ' '):
        n = len(m.rx()['selectCalls'])
        m.act('.kw-tile', order.index('NSW'), 'key', {'key': key})
        c.eq(len(m.rx()['selectCalls']), n + 1, f'{key!r} selects')
    hc = s.mount(rows, tile('wallCards'), theme='hc', types=DATE, formats=FMT)
    hc.act('.kw-tile', 0, 'click')
    c.true(all(t['opacity'] in ('', '1') for t in hc.tiles()), 'HC never uses opacity')
    fx = render.load_fixtures('fixtures_tile.json')
    for name in ('tile-a-long', 'tile-b-overflow', 'tile-c-long'):
        f = fx[name]
        mm = s.mount(f['rows'], f['objects'], vp='narrow', types=f.get('types'), formats=f.get('formats'))
        found = mm.js(CHECK_JS, [])['findings']
        c.eq(found, [], f'{name} narrow: overlap/clip/split findings')
    c.clean(m)


@case('B18', 'Constant, all-null, one-point, zero-only, negative and mixed series; no invalid SVG, no false interpolation')
def b18(s, c):
    spec = {'NSW': [5, 5, 5], 'VIC': [None, None, None], 'QLD': [3], 'SA': [0, 0, 0],
            'WA': [-1, -2, -3], 'TAS': [-2, 0, 2], 'NT': [1, None, 3]}
    rows = series(spec)
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(rows, 'date'))
    dom = {r['label']: r['aDomain'] for r in model['regions']}
    # Each trend's own data range, zero not forced in (#1138 W2; was zero-inclusive before fix round 4).
    c.eq(dom, {'NSW': [5, 5], 'VIC': None, 'QLD': [3, 3], 'SA': [0, 0], 'WA': [-3, -1], 'TAS': [-2, 2], 'NT': [1, 3]}, 'A domains (literal)')
    w = m.wall()
    c.eq(w['svgBad'], False, 'no NaN/Infinity in SVG')
    t = m.tiles()
    c.eq(by_aria(t, 'QLD')['trend'], False, 'one point: no trend')
    c.eq(by_aria(t, 'VIC')['val'], 'No data', 'all-null: No data')
    c.eq(by_aria(t, 'SA')['line'], None, 'zero-only: zero line only, no invented trend')
    c.eq(by_aria(t, 'SA')['zero'], 'M0 50H100', 'zero-only: the zero line, mid-tile')
    c.eq((by_aria(t, 'NSW')['line'], by_aria(t, 'NSW')['zero']), ('M0 50L50 50L100 50', None), 'constant 5: a flat line mid-tile, no zero line (W2)')
    nt = by_aria(t, 'NT')['line'] or ''
    c.eq(nt.count('M'), 2, f'gap is not interpolated across ({nt})')
    c.true('L' not in nt, f'no segment joins the points around the gap ({nt})')
    c.clean(m)


@case('B19', 'Neutral vs signed colouring; target status coexists; the key never calls sign performance')
def b19(s, c):
    a = s.mount(series({'NSW': [1, 2], 'VIC': [3, -4]}), tile('signedTrend', directionLogic='downIsGood'), types=DATE, formats=FMT)
    h = HEX['light']
    t = a.tiles()
    c.eq(by_aria(t, 'NSW')['border'], rgb(h['success']), 'A positive is the success token whatever directionLogic says')
    c.eq(by_aria(t, 'VIC')['border'], rgb(h['danger']), 'A negative is the danger token')
    keys = a.wall()['keys']
    c.eq(keys, [S('TileMap_Key_A')], 'A key line')
    c.true('not performance' in keys[0], 'the A key says sign is not performance')
    rows = series({'NSW': [45, 50]}, extra=lambda lab, i: {'target': 100})
    b = s.mount(rows, tile('wallCards', directionLogic='upIsGood'), types=DATE, formats=FMT)
    t = b.tiles()[0]
    c.eq(t['bar'], rgb(h['danger']), 'target status: 50 of 100 is danger')
    c.eq(rgb_part(t['pillBg']), rgb(h['success']), 'change +5 is success beside it')
    n = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT).tiles()[0]
    c.eq(rgb_part(n['pillBg']), rgb(h['muted']), 'neutral pill is muted')
    c.clean(b)


@case('B20', 'Balanced events, repeated update and destroy, handler cleanup, formatting model, saved objects',
      split='Save/reopen persistence of every tileMap property and existing fx colours with two category columns '
            'is Desktop-only (Desktop-only list item 8).')
def b20(s, c):
    rows = series({'NSW': [1, 2, 3, 4], 'VIC': [5, 6, 7, 8]})
    m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT)
    for i in range(6):
        m.update({'rows': rows if i % 2 else rows[:6]})
        c.true(has_tile_card(m.fm()), f'formatting model after update {i}')
    rx = m.rx()
    c.eq((rx['started'], rx['failed']), (rx['finished'], []), 'rendering events balanced, none failed')
    n = len(rx['tooltipShows'])
    m.act('.kw-tile', 0, 'focus')
    c.eq(len(m.rx()['tooltipShows']), n + 1, 'one focus, one tooltip: no listener survived an update')
    n = len(m.rx()['selectCalls'])
    m.js('() => { window.__old = document.querySelector(".kw-tile"); KW.instances.host.visual.destroy(); }')
    m.js('() => window.__old.dispatchEvent(new MouseEvent("click", { bubbles: true }))')
    c.eq(len(m.rx()['selectCalls']), n, 'a destroyed tile answers nothing')
    c.eq(m.errors, [], 'destroy raised no page error')
    saved = tile('sharedColumns', showTrend=False, directionLogic='downIsGood', changeSource='boundOnly', country='AU')
    a = s.mount(rows, saved, types=DATE, formats=FMT)
    sl = a.fm()['slices']
    c.eq((sl.get('tileMap-mode'), sl.get('tileMap-style'), sl.get('tileMap-directionLogic'), sl.get('tileMap-country')),
         ('tileMap', 'sharedColumns', 'downIsGood', 'AU'), 'saved objects read back into the pane')
    b = s.mount(rows, saved, types=DATE, formats=FMT)
    c.eq(render.sha(a.dom().encode()), render.sha(b.dom().encode()), 'reopen with the same saved objects draws identically')
    c.eq(a.rx()['persistCalls'], 0, 'nothing is persisted by rendering')


# ─── L01-L05: scope section 8 licensing, through the mock host (src/shared/licensing.ts unedited) ─────
LIC_ROWS = [{'cardLabel': code, 'value': i + 1} for i, code in enumerate(STATES)]


def visible_tiles(m):
    return m.js('() => { const h = document.getElementById("host"); return h && getComputedStyle(h).display !== "none" ? document.querySelectorAll(".kw-tile").length : 0; }')


@case('L01', 'Any arbitrary plan id that is Active or Warning opens the visual')
def l01(s, c):
    for state in (1, 2):
        m = s.mount(LIC_ROWS, tile('wallCards'), formats=FMT,
                    licencePlans={'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False,
                                  'plans': [{'state': state, 'spIdentifier': 'zz-any-plan-7f3'}]})
        c.eq((visible_tiles(m), m.rx()['licenceNotices']), (8, 0), f'plan state {state}: 8 tiles, no licence notice')
        c.true(m.rx()['licenceCalls'] >= 1, 'licence was asked')


@case('L02', 'A definitive no-plan answer blocks the whole visual, tile mode included')
def l02(s, c):
    for plans in ([], [{'state': 0, 'spIdentifier': 'old'}, {'state': 3, 'spIdentifier': 'gone'}]):
        m = s.mount(LIC_ROWS, tile('wallCards'), formats=FMT,
                    licencePlans={'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': plans})
        c.eq(visible_tiles(m), 0, f'plans {plans}: no visible tile')
        c.true(m.rx()['licenceNotices'] >= 1, f'plans {plans}: Power BI licence notice raised')


@case('L03', 'Every fail-open path renders tiles: no manager, throw, reject, info unavailable, unsupported env')
def l03(s, c):
    variants = {'noLicenseManager': {'noLicenseManager': True}, 'throw': {'licenceThrow': True}, 'reject': {'licenceReject': True},
                'unavailable': {'licencePlans': {'isLicenseInfoAvailable': False, 'isLicenseUnsupportedEnv': False, 'plans': []}},
                'unsupported': {'licencePlans': {'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': True, 'plans': []}}}
    for name, opts in variants.items():
        m = s.mount(LIC_ROWS, tile('wallCards'), formats=FMT, **opts)
        c.eq((visible_tiles(m), m.rx()['licenceNotices']), (8, 0), f'{name}: fail open')
        c.eq(m.errors, [], f'{name}: page errors')


def suite_key(payload, sig=b'\x01' * 64):
    b64 = lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip('=')
    return f'NCX1.{b64(json.dumps(payload).encode())}.{b64(sig)}'


STUB_VERIFY = '() => { const s = crypto.subtle; Object.defineProperty(s, "verify", { value: async () => true, configurable: true }); }'


@case('L04', 'Suite key: a verified grant overrides a block; malformed, bad-signature, wrong-scope and expired keys do not')
def l04(s, c):
    blocked = {'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': []}
    good = {'t': 'tenant-x', 's': ['kpi-wall'], 'e': '2999-01-01'}
    # Real ECDSA verification (the bundled public key): a malformed key and a well-formed key with a forged
    # signature both grant nothing.
    for name, key in (('malformed', 'garbage'), ('bad-signature', suite_key(good))):
        m = s.mount(LIC_ROWS, dict(tile('wallCards'), licence={'key': key}), formats=FMT, licencePlans=blocked, secure=True)
        c.eq(m.js('() => !!(window.isSecureContext && crypto.subtle)'), True, f'{name}: page is a secure context with crypto.subtle')
        m.js('() => new Promise(r => setTimeout(r, 300))')
        c.eq(visible_tiles(m), 0, f'{name} key: still blocked')
    # The signature check is stubbed to pass ONLY to reach the scope and expiry branches: there is no issuer
    # secret in this repository, so a genuinely signed grant is not producible here (stated, not hidden).
    for name, payload, want in (('scoped grant', good, 8), ('wildcard grant', dict(good, s='*'), 8),
                                ('wrong scope', dict(good, s=['other-visual']), 0), ('expired', dict(good, e='2000-01-01'), 0)):
        m = s.mount(LIC_ROWS, dict(tile('wallCards'), licence={'key': suite_key(payload)}), formats=FMT,
                    licencePlans=blocked, before=STUB_VERIFY, secure=True)
        m.js('() => new Promise(r => setTimeout(r, 300))')
        m.js('KW.settle()')
        c.eq(visible_tiles(m), want, f'{name}: tiles visible')


@case('L05', 'Asynchronous licence resolution and teardown')
def l05(s, c):
    blocked = {'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': []}
    m = s.mount(LIC_ROWS, tile('wallCards'), formats=FMT, licencePlans=blocked, licenceDelayMs=250)
    c.eq(visible_tiles(m), 0, 'a late no-plan answer still blocks once it lands')
    rx = m.rx()
    c.eq((rx['started'], rx['failed']), (rx['finished'], []), 'events balanced across the late redraw')
    m = s.mount(LIC_ROWS, tile('wallCards'), formats=FMT, licenceDelayMs=250, settle=False)
    m.js('() => KW.instances.host.visual.destroy()')
    m.js('() => new Promise(r => setTimeout(r, 450))')
    c.eq(m.errors, [], 'destroy before the licence lands: no page error')
    c.eq(m.rx()['failed'], [], 'destroy before the licence lands: no renderingFailed')
    c.eq(m.js('() => document.querySelectorAll(".kw-tile").length'), 0, 'no redraw after destroy')


# ─── SA/SB/SC 1-6: scope section 9 per style ─────────────────────────────────────────────────────────
STYLE = {'A': 'signedTrend', 'B': 'wallCards', 'C': 'sharedColumns'}


def style_rows():
    return series(a_series())


def s1(s, c, L):
    rows = style_rows()
    expected = ref.build(rows, 'date')
    for theme in ('light', 'dark'):
        m = s.mount(rows, tile(STYLE[L]), theme=theme, types=DATE, formats=FMT)
        c.agree(m.model(), expected, f'{theme} reference')
        tiles = m.tiles()
        c.eq(len(tiles), 8, f'{theme}: 8 tiles')
        h = HEX[theme]
        for r in expected['placed']:
            t = by_aria(tiles, r['code'])
            _, col, row = ref.AU[r['code']]
            c.eq((t['gridColumn'], t['gridRow']), (str(col + 1), str(row + 1)), f'{theme} {r["code"]} position')
            v = int(r['endpoint']['reading'])
            if L == 'A':
                c.eq(t['val'], signed(v), f'{theme} {r["code"]} signed headline')
                want = h['success'] if v > 0 else h['danger'] if v < 0 else h['muted']
                c.eq(t['border'], rgb(want), f'{theme} {r["code"]} sign outline')
            else:
                c.eq(t['val'], thousands(v), f'{theme} {r["code"]} headline')
            if L == 'B':
                d = int(r['change']['value'])
                arrow = UP if d >= 0 else DOWN
                c.eq(t['pill'], f'{arrow} {thousands(abs(d))}', f'{theme} {r["code"]} computed pill')
                c.eq(t['src'], [S('TileMap_Change_Previous')], f'{theme} {r["code"]} computed source')
            if L == 'C':
                M = expected['M']
                latest = [x for x in t['cols'] if x['cls'] == 'kw-col-latest']
                hgt = float(re.search(r'v([-\d.]+)', latest[0]['d']).group(1)) if latest else None
                c.true(hgt is not None and abs(hgt - float(abs(r['endpoint']['reading']) / M * 46)) < 0.0015,
                       f'{theme} {r["code"]} latest column height {hgt} vs |v|/M*46')
        keys = m.wall()['keys']
        want_key = {'A': [S('TileMap_Key_A')], 'B': [S('TileMap_Key_B') + ' ' + S('TileMap_Key_B_Trend')],
                    'C': [S('TileMap_Key_C', M=thousands(expected['M']))]}[L]
        c.eq(keys, want_key, f'{theme} key line')
        c.clean(m, theme)


def s2(s, c, L):
    fx = render.load_fixtures('fixtures_tile.json')[f'tile-{L.lower()}-long']
    for theme in ('light', 'dark'):
        m = s.mount(fx['rows'], fx['objects'], theme=theme, vp='narrow', types=fx.get('types'), formats=fx.get('formats'))
        c.eq(m.js(CHECK_JS, [])['findings'], [], f'{theme} narrow long-label findings')
        c.eq(sorted(t['eye'] for t in m.tiles()), sorted(STATES), f'{theme} padded lower-case labels resolve to codes')
        c.clean(m, theme)


def s3(s, c, L):
    rows = style_rows()
    m = s.mount(rows, tile(STYLE[L]), theme='hc', types=DATE, formats=FMT)
    tiles = m.tiles()
    for t in tiles:
        c.true(t['opacity'] in ('', '1'), f'HC {t["aria"][:12]} opacity {t["opacity"]}')
        c.true(all(col == HC_FG for col in t['textColors']), f'HC {t["aria"][:12]} text not foreground: {set(t["textColors"])}')
    if L == 'A':
        nsw, qld, act = by_aria(tiles, 'NSW'), by_aria(tiles, 'QLD'), by_aria(tiles, 'ACT')
        c.eq((nsw['borderWidth'], nsw['borderStyle'], nsw['glyph']), ('2px', 'dashed', '▼'), 'HC negative: 2px dashed, down glyph')
        c.eq((qld['borderWidth'], qld['borderStyle'], qld['glyph']), ('2px', 'solid', '▲'), 'HC positive: 2px solid, up glyph')
        c.eq((act['borderWidth'], act['borderStyle'], act['glyph']), ('1px', 'solid', None), 'HC zero: 1px solid, no glyph')
    if L == 'B':
        p = by_aria(tiles, 'QLD')
        c.eq((p['pillBg'], p['pillBorder']), ('transparent', '1px solid rgb(255, 255, 255)'), 'HC pill: outlined, no fill')
    if L == 'C':
        for t in tiles:
            for col in t['cols']:
                want = '#ffffff' if col['cls'] == 'kw-col-latest' else 'none'
                c.eq(col['fill'], want, f'HC {t["aria"][:6]} {col["cls"]} fill')
    hl = render.load_fixtures('fixtures_tile.json')[f'tile-{L.lower()}-highlight']
    m = s.mount(hl['rows'], hl['objects'], theme='hc', types=hl.get('types'), formats=hl.get('formats'), highlight=True)
    tiles = m.tiles()
    c.eq(sorted(t['aria'].split(',')[0] for t in tiles if t['dim']), ['NT', 'TAS'], 'HC dimmed tiles take the dashed inner outline')
    c.true(all(t['opacity'] in ('', '1') for t in tiles), 'HC highlight never uses opacity')
    c.clean(m)


def s4(s, c, L):
    rows = style_rows()
    m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=FMT)
    order = [t['aria'].split(',')[0] for t in m.tiles()]
    m.act('.kw-tile', order.index('NSW'), 'click')
    c.eq(m.rx()['selectCalls'][-1]['keys'], ['t.region=s:NSW'], 'click selects the NSW region')
    tiles = m.tiles()
    c.eq([t['aria'].split(',')[0] for t in tiles if t['pressed'] == 'true'], ['NSW'], 'only NSW rings')
    c.true(all(t['opacity'] == '0.55' for t in tiles if not t['aria'].startswith('NSW')), 'unselected tiles recede')
    m.act('.kw-tile', order.index('VIC'), 'click', {'metaKey': True})
    c.eq(m.rx()['selectCalls'][-1], {'keys': ['t.region=s:VIC'], 'isArray': False, 'multi': True}, 'Meta+click adds VIC')
    m.act('.kw-tile', order.index('QLD'), 'contextmenu')
    c.eq(m.rx()['contextMenus'][-1]['keys'], ['t.region=s:QLD'], 'context menu: QLD region')
    prevented = m.act('.kw-tile', order.index('WA'), 'key', {'key': 'F10', 'shiftKey': True})
    c.eq((prevented, m.rx()['contextMenus'][-1]['keys']), (True, ['t.region=s:WA']), 'Shift+F10 opens the WA context menu')
    c.clean(m)


def s5(s, c, L):
    rows = style_rows()
    expected = ref.build(rows, 'date')
    m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=FMT)
    tiles = m.tiles()
    order = [t['aria'].split(',')[0] for t in tiles]
    t = tiles[order.index('VIC')]
    v = int(expected['regions'][1]['endpoint']['reading'])
    c.eq((t['role'], t['tabIndex']), ('button', 0), 'tile is a focusable button')
    c.eq(t['aria'], f'VIC, Victoria: {signed(v) if L == "A" else thousands(v)}', 'aria label (code said once, W5)')
    m.act('.kw-tile', order.index('VIC'), 'focus')
    tip = m.rx()['tooltipShows'][-1]
    items = dict(map(tuple, tip['items']))
    c.eq(items.get('Region'), 'VIC (Victoria)', 'tooltip region')
    c.eq(items.get('Value'), thousands(v), 'tooltip value')
    c.eq(tip['keys'], [f't.period=d:{ms(Q[3])}&t.region=s:VIC'], 'tooltip joint identity (latest)')
    if L == 'B':
        r = expected['regions'][1]
        c.eq(items.get(S('TileMap_Tip_ChangeComputed')), signed(int(r['change']['value'])), 'B computed change')
        c.eq(items.get(S('TileMap_Tip_Operands')), S('TileMap_Tip_OperandsValue', latest=thousands(70), previous=thousands(40),
                                                    period='Jul 1, 2024'), 'B both operands')
    if L == 'C':
        c.eq(items.get(S('TileMap_Tip_Scale')), S('TileMap_Tip_ScaleValue', M=thousands(expected['M'])), 'C shared scale')
    m.act('.kw-tile', order.index('VIC'), 'key', {'key': 'ArrowLeft'})
    c.eq(m.rx()['tooltipShows'][-1]['keys'], [f't.period=d:{ms(Q[2])}&t.region=s:VIC'], 'ArrowLeft steps to the previous period')
    m.act('.kw-tile', order.index('VIC'), 'key', {'key': 'Home'})
    c.eq(m.rx()['tooltipShows'][-1]['keys'], [f't.period=d:{ms(Q[0])}&t.region=s:VIC'], 'Home steps to the first period')
    hides = len(m.rx()['tooltipHides'])
    esc = m.act('.kw-tile', order.index('VIC'), 'key', {'key': 'Escape'})
    c.eq((esc, m.rx()['tooltipHides'][hides:]), (True, [{'immediately': True}]), 'Escape dismisses the open tooltip and is consumed')
    esc2 = m.act('.kw-tile', order.index('VIC'), 'key', {'key': 'Escape'})
    c.eq(esc2, False, 'Escape with no tooltip open passes through to the host')
    c.clean(m)


def s6(s, c, L):
    rows = style_rows()
    saved = tile(STYLE[L], showTrend=False, directionLogic='upIsGood', changeSource='boundOnly')
    a = s.mount(rows, saved, types=DATE, formats=FMT)
    sl = a.fm()['slices']
    c.eq(sl.get('tileMap-style'), STYLE[L], 'saved style reads back')
    want = {'A': ['tileMap-country', 'tileMap-mode', 'tileMap-showTrend', 'tileMap-style'],
            'B': ['tileMap-changeSource', 'tileMap-country', 'tileMap-directionLogic', 'tileMap-mode', 'tileMap-showTrend', 'tileMap-style'],
            'C': ['tileMap-country', 'tileMap-directionLogic', 'tileMap-mode', 'tileMap-style']}[L]
    c.eq(sorted(sl), want, f'{L}: pane shows exactly the slices this style honours')
    if 'tileMap-showTrend' in sl:
        c.eq(sl['tileMap-showTrend'], False, 'saved Show trend reads back')
    b = s.mount(rows, saved, types=DATE, formats=FMT)
    c.eq(render.sha(a.dom().encode()), render.sha(b.dom().encode()), 'reopen with the same saved objects draws identically')
    c.eq(a.rx()['persistCalls'], 0, 'rendering persists nothing')
    if L != 'C':
        c.true(not any(t['trend'] for t in a.tiles()), 'saved Show trend off: no trend drawn')


for _L in 'ABC':
    for _n, _fn, _title in ((1, s1, 'normal render, positions, headline, semantic colour, key line (light and dark)'),
                            (2, s2, 'narrow long-label render, no overlap/clip/split'),
                            (3, s3, 'high contrast: foreground ink, no opacity, sign cues without colour'),
                            (4, s4, 'selection, ring, Ctrl/Meta, context menu (pointer and Shift+F10)'),
                            (5, s5, 'tooltip and accessibility: aria, joint identity, period stepping, Escape'),
                            (6, s6, 'saved objects read back, pane visibility, reopen identical')):
        _split = ('Save/reopen in Power BI Desktop (persisting each tileMap property through a real .pbix) is '
                  'Desktop-only (Desktop-only list item 8).') if _n == 6 else None
        case(f'S{_L}{_n}', f'{_L}: {_title}', split=_split)((lambda f, L: lambda s, c: f(s, c, L))(_fn, _L))


# ─── X01-X12: scope section 9 semantics ──────────────────────────────────────────────────────────────
@case('X01', 'A: sign colour per theme (zero muted); per-tile domain is the trend\'s own range, zero line only when zero is inside it (W2)')
def x01(s, c):
    rows = series({'NSW': [5, 7], 'VIC': [-3, -1], 'QLD': [2, 0]})
    for theme in ('light', 'dark'):
        m = s.mount(rows, tile('signedTrend'), theme=theme, types=DATE, formats=FMT)
        t = m.tiles()
        h = HEX[theme]
        c.eq(by_aria(t, 'NSW')['border'], rgb(h['success']), f'{theme} positive = success {h["success"]}')
        c.eq(by_aria(t, 'VIC')['border'], rgb(h['danger']), f'{theme} negative = danger {h["danger"]}')
        c.eq(by_aria(t, 'QLD')['border'], rgb(h['muted']), f'{theme} zero = muted {h["muted"]}')
        c.eq([by_aria(t, x)['sign'] for x in ('NSW', 'VIC', 'QLD')], ['pos', 'neg', 'zero'], f'{theme} data-sign')
        # W2: [5, 7] and [-3, -1] do not contain zero, so no zero line; QLD [0, 2] has it at the bottom pad.
        c.eq((by_aria(t, 'NSW')['zero'], by_aria(t, 'NSW')['line']), (None, 'M0 92L100 8'), f'{theme} NSW [5,7]: own range, no zero line')
        c.eq((by_aria(t, 'VIC')['zero'], by_aria(t, 'VIC')['line']), (None, 'M0 92L100 8'), f'{theme} VIC [-3,-1]: own range, no zero line')
        c.eq((by_aria(t, 'QLD')['zero'], by_aria(t, 'QLD')['line']), ('M0 92H100', 'M0 8L100 92'), f'{theme} QLD [2,0]: zero at the bottom pad')
        c.agree(m.model(), ref.build(rows, 'date'), theme)


@case('X02', 'B: a bound Change Value takes precedence, its blank included; label only on bound')
def x02(s, c):
    rows = series({'NSW': [1, 2, 3], 'VIC': [1, 2, 3], 'QLD': [1, 2, 3]},
                  extra=lambda lab, i: {'NSW': {'changeValue': None}, 'VIC': {'changeValue': 0.05, 'changeLabel': 'strong'},
                                        'QLD': {'changeValue': 0.1}}[lab])
    m = s.mount(rows, tile('wallCards'), types=DATE, formats={'value': '#,0', 'changeValue': '0.0%'})
    model = m.model()
    c.agree(model, ref.build(rows, 'date'))
    reg = {r['label']: r['change'] for r in model['regions']}
    c.eq((reg['NSW']['kind'], reg['NSW']['value']), ('bound', None), 'bound blank stays blank (no computed 3 - 2)')
    t = m.tiles()
    c.eq(by_aria(t, 'NSW')['pill'], None, 'no pill for a bound blank')
    c.eq(by_aria(t, 'VIC')['pill'], '▲ strong', 'bound label')
    c.eq(by_aria(t, 'QLD')['pill'], '▲ 10.0%', 'bound value in its own format')
    # No computed change, so no "Change: previous supplied period."; the trend clause stays (#1138 Z2).
    c.eq(m.wall()['keys'], [S('TileMap_Key_B_TrendNoZero')], 'no computed-change key line when Change Value is bound')


@case('X03', 'B: absolute computed change in value units; P5 and P7 arithmetic literals')
def x03(s, c):
    p5 = [{'cardLabel': 'AU-SA', 'timeAxis': 1, 'value': 10}, {'cardLabel': 'AU-SA', 'timeAxis': 2, 'value': 20},
          {'cardLabel': 'AU-VIC', 'timeAxis': 1, 'value': 30}]
    m = s.mount(p5, tile('wallCards'), types=NUM, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(p5, 'number'))
    c.eq(len(model['regions']), 2, 'P5: 2 regions, not 3 cards')
    sa, vic = model['regions']
    c.eq((sa['endpoint']['reading'], sa['endpoint']['time']), (20, 2), 'P5: SA endpoint 20 at time 2')
    c.eq((sa['change']['kind'], sa['change']['value']), ('computed', 10), 'P5: SA computed change +10')
    c.eq((vic['change']['kind'], vic['change']['reason']), ('none', 'noPrior'), 'P5: VIC has no prior')
    t = m.tiles()
    c.eq((by_aria(t, 'SA')['pill'], by_aria(t, 'VIC')['pill']), ('▲ 10', None), 'P5: SA pill +10, VIC no pill')
    p7 = [{'cardLabel': lab, 'timeAxis': i + 1, 'value': v} for lab, vals in
          (('NSW', [1e16, 1e16 + 2]), ('VIC', [0.1, 0.3]), ('QLD', [-1e308, 1e308]), ('WA', [10, 4])) for i, v in enumerate(vals)]
    m = s.mount(p7, tile('wallCards'), types=NUM, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(p7, 'number'))
    ch = {r['label']: r['change'] for r in model['regions']}
    c.eq(ch['NSW']['value'], 2, 'P7: [1e16, 1e16+2] = 2')
    c.eq(repr(ch['VIC']['value']), '0.19999999999999998', 'P7: [0.1, 0.3] = 0.19999999999999998')
    c.eq((ch['QLD']['kind'], ch['QLD']['value']), ('outOfRange', None), 'P7: [-1e308, 1e308] out of range')
    t = m.tiles()
    c.eq((by_aria(t, 'QLD')['pill'], by_aria(t, 'QLD')['src']), (None, [S('TileMap_OutOfRange')]), 'P7: out-of-range state, no pill')
    c.eq(by_aria(t, 'NSW')['pill'], '▲ 2', 'absolute delta in the value format')
    c.eq(by_aria(t, 'WA')['pill'], '▼ 6', 'negative delta: down arrow, magnitude')


@case('X04', 'B: one point and blank prior give no change; a blank is never skipped to manufacture a prior')
def x04(s, c):
    rows = series({'NSW': [5], 'VIC': [1, None, 3], 'QLD': [1, 2, None]})
    m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(rows, 'date'))
    reason = {r['label']: (r['change']['kind'], r['change']['reason']) for r in model['regions']}
    c.eq(reason, {'NSW': ('none', 'noPrior'), 'VIC': ('none', 'blankOperand'), 'QLD': ('none', 'blankOperand')}, 'change reasons')
    c.eq([t['pill'] for t in m.tiles()], [None, None, None], 'no pill (VIC is not 3 - 1)')


@case('X05', 'B: irregular time is worded as previous supplied period, never quarter-on-quarter')
def x05(s, c):
    rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': v} for t, v in ((1, 10), (4, 12), (13, 20))]
    m = s.mount(rows, tile('wallCards'), types=NUM, formats=FMT)
    t = m.tiles()[0]
    c.eq((t['pill'], t['src']), ('▲ 8', [S('TileMap_Change_Previous')]), 'pill and source')
    c.eq(m.wall()['keys'], ['Change: previous supplied period. Each trend has its own scale.'], 'key line literal')
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(items.get('Change on previous supplied period'), '+8', 'tooltip label literal')
    words = ' '.join([t['src'][0]] + m.wall()['keys'] + list(items))
    for bad in ('q/q', 'QoQ', 'quarter', 'Quarter', '%'):
        c.true(bad not in words, f'wording claims a cadence: {bad!r}')


@case('X06', 'C: the shared domain includes overflow regions (P7 C literal)')
def x06(s, c):
    rows = [{'cardLabel': lab, 'timeAxis': i + 1, 'value': v} for lab, vals in (('NSW', [5, 25]), ('Atlantis', [-40, 10]))
            for i, v in enumerate(vals)]
    m = s.mount(rows, tile('sharedColumns'), types=NUM, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(rows, 'number'))
    c.eq(model['cDomain'], {'M': 40, 'zero': False, 'denom': 40}, 'M = 40 from the overflow region')
    heights = {t['aria'].split(',')[0].split(':')[0]: [h for x in t['cols'] for _, h in subpaths(x['d'], True)] for t in m.tiles()}
    c.eq(sorted(heights['NSW']), [5.75, 28.75], 'NSW columns 5/40 and 25/40 of 46')
    c.eq(sorted(heights['Atlantis']), [11.5, 46.0], 'Atlantis columns 10/40 and 40/40 of 46')
    c.eq(m.wall()['keys'], [S('TileMap_Key_C', M='40')], 'C key states the shared full column')


@case('X07', 'C: all-zero and all-null use a stable denominator without claiming a nonzero domain')
def x07(s, c):
    for name, vals in (('zero', [0, 0]), ('null', [None, None])):
        rows = series({'NSW': vals, 'VIC': vals})
        m = s.mount(rows, tile('sharedColumns'), types=DATE, formats=FMT)
        model = m.model()
        c.agree(model, ref.build(rows, 'date'), name)
        c.eq(model['cDomain'], {'M': 0, 'zero': True, 'denom': 1}, f'{name}: zero domain')
        c.eq(m.wall()['keys'], [S('TileMap_Key_C_Zero')], f'{name}: key line')
        c.eq(m.wall()['svgBad'], False, f'{name}: no NaN/Infinity')
    c.eq([t['val'] for t in m.tiles()], ['No data', 'No data'], 'all-null tiles read No data')


@case('X08', 'C: shared sorted period slots with gaps reserved; per-region endpoint explicit')
def x08(s, c):
    rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': t} for t in (1, 2, 3)] + \
           [{'cardLabel': 'VIC', 'timeAxis': t, 'value': t} for t in (3, 1)] + [{'cardLabel': 'QLD', 'timeAxis': 1, 'value': 4}]
    m = s.mount(rows, tile('sharedColumns'), types=NUM, formats=FMT)
    model = m.model()
    c.agree(model, ref.build(rows, 'number'))
    c.eq(model['slots'], [1, 2, 3], 'slots')
    xs = {t['aria'].split(',')[0]: sorted(x0 for x in t['cols'] for x0, _ in subpaths(x['d'], True)) for t in m.tiles()}
    c.eq(xs['NSW'], [3.667, 37.0, 70.333], 'NSW in slots 1, 2, 3')
    c.eq(xs['VIC'], [3.667, 70.333], 'VIC leaves slot 2 empty')
    c.eq(xs['QLD'], [3.667], 'QLD ends at slot 1, drawn there (not at the global last slot)')
    qld = [x for x in m.tiles() if x['aria'].startswith('QLD')][0]
    c.eq([x['cls'] for x in qld['cols']], ['kw-col-latest'], 'QLD latest column is its own endpoint')


@case('X09', 'Reduced population disclosed: host segment, point cap, C slot clipping')
def x09(s, c):
    rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': t % 9} for t in range(1, 131)] + \
           [{'cardLabel': 'VIC', 'timeAxis': t, 'value': 1} for t in range(200, 206)]
    expected = ref.build(rows, 'number')
    clipped = expected['notices']['slotClipped']
    c.eq(clipped, 6, 'reference: 6 NSW points fall before the latest 120 shared slots')
    m = s.mount(rows, tile('sharedColumns'), types=NUM, formats=FMT, segment=True)
    c.agree(m.model(), expected)
    n = m.wall()['notices']
    for line in (S('TileMap_Notice_Segment'), S('TileMap_Notice_Points_One', regions=1, hidden=S('TileMap_Notice_PointsHidden', dropped=10)), S('TileMap_Notice_Slots', dropped=clipped)):
        c.true(line in n, f'missing notice {line!r} in {n}')
    a = s.mount(rows, tile('signedTrend'), types=NUM, formats=FMT).wall()['notices']
    c.true(S('TileMap_Notice_Slots', dropped=clipped) not in a, 'slot notice is C-only')


@case('X10', 'Style and direction persist independently; pane visibility follows the style; nothing written')
def x10(s, c):
    rows = series({'NSW': [1, 3], 'VIC': [3, 1]})
    m = s.mount(rows, tile('wallCards', directionLogic='upIsGood', changeSource='boundOnly'), types=DATE, formats=FMT)
    sl = m.fm()['slices']
    c.true('tileMap-changeSource' in sl and 'tileMap-directionLogic' in sl, f'B shows change source and direction: {sorted(sl)}')
    m.update({'objects': render.deep_merge(theme_obj('light'), tile('sharedColumns', directionLogic='upIsGood', changeSource='boundOnly'))})
    sl = m.fm()['slices']
    c.eq(('tileMap-changeSource' in sl, sl.get('tileMap-directionLogic'), 'tileMap-showTrend' in sl), (False, 'upIsGood', False),
         'C hides change source and show trend, keeps direction')
    h = HEX['light']
    fills = {t['aria'].split(',')[0]: {x['fill'] for x in t['cols'] if x['cls'] == 'kw-col-latest'} for t in m.tiles()}
    c.eq(fills['NSW'], {h['success']}, 'C upIsGood: positive latest column success')
    m.update({'objects': render.deep_merge(theme_obj('light'), tile('signedTrend', directionLogic='downIsGood', changeSource='boundOnly'))})
    sl = m.fm()['slices']
    c.eq(('tileMap-changeSource' in sl, 'tileMap-directionLogic' in sl), (False, False), 'A hides both')
    c.eq(by_aria(m.tiles(), 'NSW')['border'], rgb(h['success']), 'A sign ignores downIsGood')
    m.update({'objects': render.deep_merge(theme_obj('light'), {'tileMap': {'mode': 'grid', 'style': 'signedTrend'}}), 'rows': [{'cardLabel': 'NSW', 'value': 1}]})
    c.eq(sorted(m.fm()['slices']), ['tileMap-mode'], 'Card grid shows only Layout')
    c.eq(m.rx()['persistCalls'], 0, 'no style or direction value was written')


@case('X11', 'Unknown style falls back to A without a write; a near-miss mode stays Card grid')
def x11(s, c):
    rows = [{'cardLabel': 'NSW', 'value': 5}, {'cardLabel': 'VIC', 'value': -2}]
    m = s.mount(rows, tile('bogus'), formats=FMT)
    c.eq(m.wall()['map'], 'kw-map kw-map-signedTrend', 'unknown style renders A')
    c.eq(m.rx()['persistCalls'], 0, 'nothing written')
    m = s.mount(rows, {'tileMap': {'mode': 'TileMap', 'style': 'wallCards'}}, formats=FMT)
    w = m.wall()
    c.eq((w['map'], w['legacyCards']), (None, 2), 'mode "TileMap" (wrong case) is the Card grid')


@case('X12', 'Repeated A/B/C/grid switching: balanced events, transition tooltip hide, stable focus')
def x12(s, c):
    rows = [{'cardLabel': code, 'value': i - 3} for i, code in enumerate(STATES)]
    m = s.mount(rows, tile('signedTrend'), formats=FMT)
    order = [t['aria'].split(',')[0] for t in m.tiles()]
    m.act('.kw-tile', order.index('VIC'), 'focus')
    for style in ('wallCards', 'sharedColumns', 'signedTrend'):
        m.update({'objects': render.deep_merge(theme_obj('light'), tile(style))})
        c.true((m.active_aria() or '').startswith('VIC'), f'focus stays on VIC after switching to {style}')
    before = sum(1 for h in m.rx()['tooltipHides'] if h['immediately'])
    m.update({'objects': render.deep_merge(theme_obj('light'), {'tileMap': {'mode': 'grid'}})})
    c.eq((m.wall()['map'], m.wall()['legacyCards']), (None, 8), 'grid draws the Card grid')
    c.eq(sum(1 for h in m.rx()['tooltipHides'] if h['immediately']), before + 1, 'leaving tile mode hides the tooltip')
    m.update({'objects': render.deep_merge(theme_obj('light'), tile('wallCards'))})
    c.eq(m.wall()['tiles'], 8, 'back to tiles')
    rx = m.rx()
    c.eq((rx['started'], rx['failed']), (rx['finished'], []), 'rendering events balanced across every switch')
    c.true(sum(1 for h in rx['tooltipHides'] if h['immediately']) >= 4, 'every style/mode change hid the tooltip immediately')
    c.clean(m)


# ─── Fix round 1 (H0, F1-F13) ───────────────────────────────────────────────────────────────────────
# WCAG 2.x relative luminance and contrast, written here from the formula (not read from src/).
def lum(css):
    m = re.match(r'rgba?\((\d+), (\d+), (\d+)', css or '')
    if not m:
        return None

    def lin(c):
        c = int(c) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(m.group(1)) + 0.7152 * lin(m.group(2)) + 0.0722 * lin(m.group(3))


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


TEXT_MIN, NONTEXT_MIN = 4.5, 3.0  # WCAG 1.4.3 (AA text) and 1.4.11 (non-text), literal thresholds

# Every visible text run and every meaningful non-text mark in each tile, with the colour it is SEEN against: the
# composite of every ancestor background (rgba layered over the page) up to the visual's host element.
INK_JS = r"""
() => {
  const parse = s => {
    s = (s || '').trim();
    const h = s.match(/^#([0-9a-f]{6})$/i);
    if (h) return [parseInt(h[1].slice(0, 2), 16), parseInt(h[1].slice(2, 4), 16), parseInt(h[1].slice(4, 6), 16), 1];
    const m = s.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)/);
    return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const css = c => `rgb(${Math.round(c[0])}, ${Math.round(c[1])}, ${Math.round(c[2])})`;
  const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat([1]);
  const behind = el => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c[3] > 0) layers.push(c); if (c && c[3] >= 1) break; }
    let acc = parse(getComputedStyle(document.body).backgroundColor) || [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) acc = over(layers[i], acc);
    return acc;
  };
  const out = [];
  for (const t of document.querySelectorAll('.kw-tile')) {
    if (t.classList.contains('kw-tile-dim') || (t.style.opacity && +t.style.opacity < 1)) continue;
    const name = (t.getAttribute('aria-label') || '').split(':')[0];
    const surf = behind(t);
    const walker = document.createTreeWalker(t, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      if (!n.textContent.trim()) continue;
      const el = n.parentElement, cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      const ink = parse(cs.color);
      out.push({ tile: name, kind: 'text', what: el.className + ' "' + n.textContent.trim().slice(0, 24) + '"',
                 ink: css(ink[3] < 1 ? over(ink, behind(el)) : ink), bg: css(behind(el)) });
    }
    const mark = (what, color) => { const c = parse(color); if (c && c[3] > 0) out.push({ tile: name, kind: 'mark', what,
      ink: css(c[3] < 1 ? over(c, surf) : c), bg: css(surf) }); };
    if (t.dataset.sign && t.dataset.sign !== 'none') mark('A sign outline', getComputedStyle(t).borderTopColor);
    for (const p of t.querySelectorAll('.kw-trend-line, .kw-trend-dot, .kw-trend-zero, .kw-cols-zero')) mark(p.getAttribute('class'), p.getAttribute('stroke'));
    for (const p of t.querySelectorAll('path.kw-col-latest, path.kw-col-history')) {
      // A column's shape is carried by its edge when it has one (HC and C history), else by its fill.
      const st = p.getAttribute('stroke');
      if (st && st !== 'none') mark(p.getAttribute('class') + ' edge', st); else mark(p.getAttribute('class') + ' fill', p.getAttribute('fill'));
    }
    const bar = t.querySelector('.kw-bar');
    if (bar && getComputedStyle(bar).borderTopStyle !== 'none') mark('B corner mark', getComputedStyle(bar).borderTopColor);
    // Lit strip segments carry the accent (the corner mark's colour); unlit ones are the track, which is not
    // needed to read the ratio (the lit run against the surface is).
    const acc = bar ? getComputedStyle(bar).borderTopColor : null;
    for (const seg of t.querySelectorAll('.kw-tile-strip span')) if (acc && getComputedStyle(seg).backgroundColor === acc)
      mark('B strip segment', acc);
  }
  return out;
}
"""


@case('H01', 'Dark is real: every tile fixture renders a dark surface whose PNG differs from light')
def h01(s, c):
    fixtures = render.load_fixtures('fixtures_tile.json')
    for name, fx in fixtures.items():
        extra = dict(types=fx.get('types'), formats=fx.get('formats'),
                     **({'segment': True} if fx.get('segment') else {}), **({'highlight': True} if fx.get('highlight') else {}))
        for path in ('auto', 'forced'):
            shots, surf = {}, {}
            for theme in ('light', 'dark'):
                m = s.mount(fx['rows'], fx.get('objects'), theme=theme, codex=(path == 'forced'), **extra)
                shots[theme] = render.sha(m.page.screenshot())
                surf[theme] = m.js("() => { const el = document.querySelector('.kw-tile') || document.getElementById('host');"
                                   " return getComputedStyle(el).backgroundColor; }")
            c.true(shots['light'] != shots['dark'], f'{name} {path}: dark PNG is byte-identical to light')
            c.true(lum(surf['dark']) is not None and lum(surf['dark']) < 0.2, f'{name} {path}: dark surface {surf["dark"]} is not dark')
            c.true(lum(surf['light']) is not None and lum(surf['light']) > 0.6, f'{name} {path}: light surface {surf["light"]} is not light')
    cfg = render.mount_config(fixtures['tile-b'], 'dark', 1024, 560, real_dark=True)
    c.eq(cfg['objects'].get('background'), render.DARK_OBJECTS['background'], 'real dark sets objects.background.backgroundColor')
    c.eq(cfg['objects'].get('codexTheme'), None, 'render/overlap dark is the Auto path (no forced Codex theme)')
    legacy = render.mount_config(fixtures['tile-b'], 'dark', 1024, 560)
    c.eq(legacy['objects'].get('background'), None, 'the legacy control matrix (control.sh) is unchanged: no background object')


@case('H02', 'Contrast: tile text >= 4.5:1 and meaningful marks >= 3:1 against what they sit on, light and dark')
def h02(s, c):
    fixtures = render.load_fixtures('fixtures_tile.json')
    for name in ('tile-a', 'tile-b', 'tile-b-bound', 'tile-b-static', 'tile-c', 'tile-a-overflow', 'tile-c-highlight'):
        fx = fixtures[name]
        for theme in ('light', 'dark'):
            for direction in (('neutral', 'upIsGood') if name in ('tile-b', 'tile-c') else ('neutral',)):
                objects = render.deep_merge(fx.get('objects'), {'tileMap': {'directionLogic': direction}}) if direction != 'neutral' else fx.get('objects')
                m = s.mount(fx['rows'], objects, theme=theme, types=fx.get('types'), formats=fx.get('formats'),
                            **({'highlight': True} if fx.get('highlight') else {}))
                marks = m.js(INK_JS)
                kinds = {k['what'].split(' ')[0] if k['kind'] == 'mark' else 'text' for k in marks}
                want = {'tile-a': {'text', 'A', 'kw-trend-line', 'kw-trend-dot', 'kw-trend-zero'},
                        'tile-b': {'text', 'B', 'kw-trend-line', 'kw-trend-dot', 'kw-trend-zero'},
                        'tile-b-bound': {'text', 'B'}, 'tile-c': {'text', 'kw-col-latest', 'kw-col-history', 'kw-cols-zero'}}.get(name, {'text'})
                c.true(want <= kinds, f'{name} {theme}: measured kinds {sorted(kinds)} miss {sorted(want - kinds)}')
                for k in marks:
                    need = TEXT_MIN if k['kind'] == 'text' else NONTEXT_MIN
                    r = contrast(k['ink'], k['bg'])
                    c.true(r >= need, f'{name} {theme} {direction} {k["tile"]} {k["what"]}: {k["ink"]} on {k["bg"]} = {r:.2f}:1 (< {need})')


# A real pointer move over a tile's mark area: f is the fraction across the trend/columns SVG (0..1), at its vertical
# middle; f=None moves over the headline instead (off the marks). Returns the last tooltip shown, and how many.
HOVER_JS = r"""
async ([prefix, f]) => {
  const t = Array.from(document.querySelectorAll('.kw-tile')).find(e => (e.getAttribute('aria-label') || '').split(/[,:]/)[0] === prefix);
  if (!t) throw new Error('no tile ' + prefix);
  const svg = t.querySelector('.kw-trend');
  let x, y;
  if (f === null || !svg) { const v = t.querySelector('.kw-tile-val').getBoundingClientRect(); x = v.left + v.width / 2; y = v.top + v.height / 2; }
  else { const r = svg.getBoundingClientRect(); x = r.left + r.width * f; y = r.top + r.height / 2; }
  const rx = KW.instances.host.receipts, before = rx.tooltipShows.length;
  t.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  await new Promise(r => setTimeout(r, 0));
  return { shown: rx.tooltipShows.length - before, tip: rx.tooltipShows[rx.tooltipShows.length - 1] || null };
}
"""


def col_centres(t):
    """Centre (0..1 of the SVG) of every drawn C column in a tile: [(centre, height)], left to right."""
    out = []
    for x in t['cols']:
        for x0, bw, h in re.findall(r'M([-\d.]+) [-\d.]+h([-\d.]+)v([-\d.]+)h', x['d']):
            out.append(((float(x0) + float(bw) / 2) / 100, float(h)))
    return sorted(out)


@case('F01', 'C: pointer over a bar returns that bar (shared slots), incl. a sparse region; a blank slot answers itself, an empty one nothing')
def f01(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': t * 10} for t in (1, 2, 10)] + \
           [{'cardLabel': 'VIC', 'timeAxis': t, 'value': t * 100} for t in range(1, 11)]
    m = s.mount(rows, tile('sharedColumns'), types=NUM, formats=FMT)
    tiles = {t['aria'].split(',')[0]: t for t in m.tiles()}
    sa = col_centres(tiles['SA'])
    c.eq([round(x, 3) for x, _ in sa], [0.05, 0.15, 0.95], 'SA bars sit in shared slots 1, 2 and 10 of 10')
    for (x, _), period, value in zip(sa, (1, 2, 10), (10, 20, 100)):
        r = m.js(HOVER_JS, ['SA', x])
        items = dict(map(tuple, r['tip']['items'])) if r['tip'] else {}
        c.eq((r['shown'], items.get('Period'), items.get('Value'), r['tip']['keys'] if r['tip'] else None),
             (1, str(period), thousands(value), [f't.period=n:{period}&t.region=s:SA']),
             f'SA hover on the period-{period} bar returns period {period}, value {value}, its joint identity')
    # Between bars (slot 6, empty for SA): no tooltip at all, never an invented or neighbouring period (S7).
    r = m.js(HOVER_JS, ['SA', 0.55])
    c.eq(r['shown'], 0, f'SA empty-slot hover shows no tooltip: {r["tip"] and r["tip"]["keys"]}')
    vic = col_centres(tiles['VIC'])
    for k, (x, _) in enumerate(vic):
        tip = m.js(HOVER_JS, ['VIC', x])['tip']
        c.eq(tip['keys'] if tip else None, [f't.period=n:{k + 1}&t.region=s:VIC'], f'VIC bar {k + 1} hover')
    # A blank observation draws no column, but its slot answers its own period as "No data" (S7).
    rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': v} for t, v in ((1, 5), (2, None), (3, 7))]
    m = s.mount(rows, tile('sharedColumns'), types=NUM, formats=FMT)
    tip = m.js(HOVER_JS, ['NSW', 0.5])['tip']
    c.eq(tip['keys'] if tip else None, ['t.period=n:2&t.region=s:NSW'], 'blank slot answers its own period')
    c.clean(m)


@case('F05', 'Pointer tooltips, all three styles: every point by real mousemove, off-mark endpoint, leave hides; sparse C')
def f05(s, c):
    rows = style_rows()
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=FMT)
        t = {x['aria'].split(',')[0]: x for x in m.tiles()}['NSW']
        xs = [x for x, _ in col_centres(t)] if L == 'C' else [i / 3 for i in range(4)]
        c.eq(len(xs), 4, f'{L}: four NSW points to hover')
        for i, f in enumerate(xs):
            r = m.js(HOVER_JS, ['NSW', f])
            items = dict(map(tuple, r['tip']['items'])) if r['tip'] else {}
            c.eq((r['shown'], r['tip']['keys'] if r['tip'] else None, items.get('Value')),
                 (1, [f't.period=d:{ms(Q[i])}&t.region=s:NSW'], thousands(a_series()['NSW'][i])),
                 f'{L}: pointer on NSW point {i + 1} shows that period and value')
        r = m.js(HOVER_JS, ['NSW', None])
        c.eq((r['shown'], r['tip']['keys'] if r['tip'] else None), (1, [f't.period=d:{ms(Q[3])}&t.region=s:NSW']),
             f'{L}: pointer over the headline shows the endpoint')
        hides = len(m.rx()['tooltipHides'])
        m.js('() => { const t = Array.from(document.querySelectorAll(".kw-tile")).find(e => e.getAttribute("aria-label").startsWith("NSW"));'
             ' t.dispatchEvent(new MouseEvent("mouseleave", { bubbles: false })); }')
        c.eq(len(m.rx()['tooltipHides']) - hides, 1, f'{L}: mouseleave hides the tooltip')
        c.clean(m, L)
    sparse = [{'cardLabel': 'SA', 'timeAxis': t, 'value': t * 10} for t in (1, 2, 10)] + \
             [{'cardLabel': 'VIC', 'timeAxis': t, 'value': t * 100} for t in range(1, 11)]
    m = s.mount(sparse, tile('sharedColumns'), types=NUM, formats=FMT)
    sa = {x['aria'].split(',')[0]: x for x in m.tiles()}['SA']
    r = m.js(HOVER_JS, ['SA', col_centres(sa)[1][0]])
    c.eq((r['shown'], r['tip']['keys'] if r['tip'] else None), (1, ['t.period=n:2&t.region=s:SA']), 'sparse C: SA period-2 bar by pointer')


@case('F02', 'Offset-less date-times are UTC wall-clock: identical endpoints in UTC, New York and Adelaide; offsets kept',
      split='Whether Desktop ever delivers Time axis date-times as offset-less strings (rather than Date objects) is '
            'Desktop-only (Desktop-only list item 3).')
def f02(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': '2026-01-01T00:00:00', 'value': 10},
            {'cardLabel': 'SA', 'timeAxis': '2025-12-31T20:00:00Z', 'value': 20},
            {'cardLabel': 'VIC', 'timeAxis': '2026-03-01T09:30:00.5', 'value': 1},
            {'cardLabel': 'VIC', 'timeAxis': '2026-03-01T10:00:00+10:30', 'value': 2}]
    expected = ref.build(rows, 'date')
    c.eq(ref.iso_ms('2026-01-01T00:00:00'), 1767225600000, 'reference: offset-less midnight is 2026-01-01T00:00Z')
    seen = {}
    for zone in ('UTC', 'America/New_York', 'Australia/Adelaide'):
        m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT, zone=zone)
        c.eq(m.js('() => Intl.DateTimeFormat().resolvedOptions().timeZone'), zone, f'page runs in {zone}')
        model = m.model()
        c.agree(model, expected, zone)
        sa, vic = model['regions']
        seen[zone] = (sa['endpoint']['time'], sa['endpoint']['reading'], sa['change']['value'],
                      vic['endpoint']['time'], vic['endpoint']['reading'], [t['pill'] for t in m.tiles()])
    c.eq(seen['UTC'], (1767225600000, 10, -10, 1772357400500, 1, ['\u25bc 10', '\u25bc 1']),
         'UTC literals: SA ends 10 at 2026-01-01T00:00Z (20 at 20:00Z the day before), change -10; '
         'VIC 09:30:00.5 wall-clock UTC (value 1) is after 10:00+10:30 = 23:30Z the day before (value 2): change -1')
    c.eq(seen['America/New_York'], seen['UTC'], 'New York gives the same endpoints, change and pills as UTC')
    c.eq(seen['Australia/Adelaide'], seen['UTC'], 'Adelaide gives the same endpoints, change and pills as UTC')
    # A host Date object is unchanged: same instant in every zone.
    drows = [{'cardLabel': 'SA', 'timeAxis': '@@date:2026-01-01', 'value': 3}, {'cardLabel': 'SA', 'timeAxis': '@@date:2026-02-01', 'value': 4}]
    ends = {z: s.mount(drows, tile('wallCards'), types=DATE, formats=FMT, zone=z).model()['regions'][0]['endpoint']['time']
            for z in ('UTC', 'Australia/Adelaide')}
    c.eq(ends, {'UTC': ms('@@date:2026-02-01'), 'Australia/Adelaide': ms('@@date:2026-02-01')}, 'Date objects keep their instant')


@case('F03', 'A/B: finite interpolation at extreme ranges; [-1e308, 0, 1e308] draws y 92/50/8 with zero at 50')
def f03(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': i + 1, 'value': v} for i, v in enumerate([-1e308, 0, 1e308])] + \
           [{'cardLabel': 'VIC', 'timeAxis': i + 1, 'value': v} for i, v in enumerate([-1.7976931348623157e308, 1e308])] + \
           [{'cardLabel': 'QLD', 'timeAxis': i + 1, 'value': v} for i, v in enumerate([3, 7, 5])]
    for L in 'AB':
        m = s.mount(rows, tile(STYLE[L]), types=NUM, formats=FMT)
        t = {x['aria'].split(',')[0]: x for x in m.tiles()}
        dot = lambda code: m.js('c => { const t = Array.from(document.querySelectorAll(".kw-tile")).find(e => e.getAttribute("aria-label").startsWith(c));'
                                ' const d = t.querySelector(".kw-trend-dot"); return d ? d.getAttribute("d") : null; }', code)
        c.eq((t['SA']['zero'], t['SA']['line'], dot('SA')), ('M0 50H100', 'M0 92L50 50L100 8', 'M100 8h0'),
             f'{L} SA [-1e308, 0, 1e308]: zero at 50, points at 92, 50, 8, end dot at 8')
        # VIC [-MAX, 1e308]: lo = -MAX is the scale; y(-MAX) = 92, y(0) = 92 - 84 * MAX/(MAX + 1e308), y(1e308) = 8.
        mx = 1.7976931348623157e308
        zy = round(92 - 84 * (mx / mx) / (1 + 1e308 / mx), 3)
        c.eq((t['VIC']['zero'], t['VIC']['line']), (f'M0 {zy:g}H100', 'M0 92L100 8'), f'{L} VIC [-MAX, 1e308]: finite, zero at {zy:g}')
        # An ordinary range uses its own extent (W2): [3, 7, 5] over [3, 7] is 92/8/50, and draws no zero line.
        c.eq((t['QLD']['zero'], t['QLD']['line']), (None, 'M0 92L50 8L100 50'), f'{L} QLD [3, 7, 5] on its own range')
        c.eq(m.wall()['svgBad'], False, f'{L}: no NaN/Infinity in any SVG attribute')
        c.clean(m, L)


@case('F04', 'An owned tooltip is dismissed before every Tile update/teardown, early returns included; Escape stays honest')
def f04(s, c):
    rows = style_rows()
    hides = lambda m: [h['immediately'] for h in m.rx()['tooltipHides']]
    esc_root = ('() => { const e = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });'
                ' document.querySelector(".codex-visual-root").dispatchEvent(e); return e.defaultPrevented; }')
    steps = (
        ('empty rows (missing fields state)', {'rows': []}, 'TileMap_State_Missing'),
        ('same-mode data update', {'rows': series({'NSW': [1, 2], 'VIC': [3, 4]})}, None),
        ('text Time axis (state)', {'types': {'timeAxis': 'text'}, 'rows': [{'cardLabel': 'NSW', 'timeAxis': 'Jan', 'value': 1}]}, 'TileMap_State_TimeText'),
        ('no rows survive (all times invalid)', {'rows': [{'cardLabel': 'NSW', 'timeAxis': 'not a date', 'value': 1}]}, 'TileMap_State_TimeInvalid'),
    )
    for what, change, state in steps:
        m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
        r = m.js(HOVER_JS, ['NSW', 0.5])
        c.eq(r['shown'], 1, f'{what}: tooltip open before the update')
        before = hides(m)
        m.update(change)
        if state:
            c.true(len(m.wall()['state']) == 1, f'{what}: the state screen is shown ({m.wall()["state"]})')
        c.eq(hides(m)[len(before):], [True], f'{what}: exactly one immediate hide before the redraw')
        c.eq(m.js(esc_root), False, f'{what}: a later Escape is not consumed (no tooltip is open)')
        c.clean(m, what)
    # Mode/style change: the existing transition hide fires once, never twice.
    for what, objects in (('style change A -> B', tile('wallCards')), ('Tile map -> Card grid', {'tileMap': {'mode': 'grid'}})):
        m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
        m.js(HOVER_JS, ['NSW', 0.5])
        before = hides(m)
        m.update({'objects': render.deep_merge(theme_obj('light'), objects)})
        c.eq(hides(m)[len(before):], [True], f'{what}: one immediate hide')
    # No tooltip open: an update hides nothing (the call log of an idle update is unchanged).
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    before = hides(m)
    m.update({'rows': []})
    c.eq(hides(m)[len(before):], [], 'no tooltip open: no hide call')
    # A tooltip reopened after a state screen is handled again (Escape listener reinstalled with the tiles).
    m.update({'rows': rows})
    m.js(HOVER_JS, ['NSW', 0.5])
    c.eq(m.js(esc_root), True, 'after tiles return, Escape dismisses the reopened tooltip')
    # Teardown: destroy with an owned tooltip open hides it.
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    m.js(HOVER_JS, ['NSW', 0.5])
    before = hides(m)
    m.js('() => KW.instances.host.visual.destroy()')
    c.eq(hides(m)[len(before):], [True], 'destroy with an owned tooltip open hides it immediately')


@case('F06', 'Plural-aware notices and the invalid-Time state, at counts 1 and 2 (English literals, not resource lookups)')
def f06(s, c):
    def notices(rows, style='signedTrend', types=NUM):
        return s.mount(rows, tile(style), types=types, formats=FMT).wall()['notices']
    # Invalid Time state: every Time value rejected.
    for n, want in ((1, 'No Time axis value could be read as a date or a number (1 row rejected).'),
                    (2, 'No Time axis value could be read as a date or a number (2 rows rejected).')):
        rows = [{'cardLabel': 'NSW', 'timeAxis': f'not a date {i}', 'value': 1} for i in range(n)]
        st = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT).wall()['state']
        c.eq(st, [want], f'invalid Time state at {n}')
    # Point cap: one region over by 1 period; two regions over by 2 each.
    one = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': 1} for t in range(1, 122)]
    two = [{'cardLabel': lab, 'timeAxis': t, 'value': 1} for lab in ('NSW', 'VIC') for t in range(1, 123)]
    c.true('1 region shows only its latest 120 periods (1 older period hidden).' in notices(one), f'point cap at 1: {notices(one)}')
    c.true('2 regions show only their latest 120 periods (4 older periods hidden).' in notices(two), f'point cap at 2: {notices(two)}')
    # Mixed counts: 1 region, 2 hidden periods.
    mixed = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': 1} for t in range(1, 123)]
    c.true('1 region shows only its latest 120 periods (2 older periods hidden).' in notices(mixed), 'point cap 1 region, 2 periods')
    # C slot clipping: NSW starts 1 / 2 periods before the latest 120 shared slots.
    for n, want in ((1, '1 point falls before the latest 120 shared periods and is not drawn.'),
                    (2, '2 points fall before the latest 120 shared periods and are not drawn.')):
        rows = [{'cardLabel': 'NSW', 'timeAxis': t, 'value': 1} for t in range(1, n + 1)] + \
               [{'cardLabel': 'VIC', 'timeAxis': t, 'value': 1} for t in range(n + 1, n + 121)]
        c.true(want in notices(rows, 'sharedColumns'), f'slot clipping at {n}: {notices(rows, "sharedColumns")}')
    # Duplicates: repeated region and period rows.
    for n, want in ((1, '1 repeated region and period row: the first delivered row is shown, never summed.'),
                    (2, '2 repeated region and period rows: the first delivered row is shown, never summed.')):
        rows = [{'cardLabel': 'NSW', 'timeAxis': 1, 'value': 1}] + [{'cardLabel': 'NSW', 'timeAxis': 1, 'value': 9}] * n + \
               [{'cardLabel': 'NSW', 'timeAxis': 2, 'value': 2}]
        c.true(want in notices(rows), f'duplicates at {n}: {notices(rows)}')
    # Rejected Time values alongside valid rows.
    for n, want in ((1, '1 row has a Time axis value that is not a valid date or number and is left out.'),
                    (2, '2 rows have a Time axis value that is not a valid date or number and are left out.')):
        rows = [{'cardLabel': 'NSW', 'timeAxis': '2024-01-01', 'value': 1}, {'cardLabel': 'NSW', 'timeAxis': '2024-02-01', 'value': 2}] + \
               [{'cardLabel': 'NSW', 'timeAxis': f'2024-02-3{i}', 'value': 3} for i in range(n)]
        c.true(want in notices(rows, types=DATE), f'rejected at {n}: {notices(rows, types=DATE)}')


PILL_JS = r"""
() => Array.from(document.querySelectorAll('.kw-tile')).map(t => { const p = t.querySelector('.kw-tile-pill');
  return { tile: (t.getAttribute('aria-label') || '').split(',')[0], text: p ? p.textContent : null,
           bg: p ? p.style.background : null, border: p ? p.style.border : null, zero: p ? p.classList.contains('kw-tile-pill-zero') : null }; })
"""
TINY = 5e-324  # Number.MIN_VALUE: the smallest non-zero either side of zero


@case('F07', 'B: a zero change is neutral (no arrow, muted pill, never good/bad), -0 and changes shown as zero included; HC zero distinct by shape')
def f07(s, c):
    # Computed changes: latest - previous = 0, -0, +MIN, -MIN.  Bound changes: the same four values supplied.
    comp = [{'cardLabel': lab, 'timeAxis': t, 'value': v} for lab, pair in
            (('NSW', (5, 5)), ('VIC', (0, -0.0)), ('QLD', (0, TINY)), ('SA', (0, -TINY)), ('WA', (0, 1)))
            for t, v in zip((1, 2), pair)]
    bound = [{'cardLabel': lab, 'timeAxis': 1, 'value': 1, 'changeValue': cv} for lab, cv in
             (('NSW', 0), ('VIC', -0.0), ('QLD', TINY), ('SA', -TINY), ('WA', 0.5))]
    h = HEX['light']
    for kind, rows, fmt in (('computed', comp, FMT), ('bound', bound, {'value': '#,0', 'changeValue': '0.0%'})):
        m = s.mount(rows, tile('wallCards', directionLogic='upIsGood'), types=NUM, formats=fmt)
        p = {x['tile']: x for x in m.js(PILL_JS)}
        zero_text = '0' if kind == 'computed' else '0.0%'
        for code in ('NSW', 'VIC'):
            c.eq((p[code]['text'], p[code]['zero']), (zero_text, True), f'{kind} {code} zero: no arrow, marked neutral')
            c.eq(rgb_part(p[code]['bg']), rgb(h['muted']), f'{kind} {code} zero: muted pill (not success/danger)')
        # +-MIN print as zero at the shown precision, so they are neutral too (S11 reverses round 1's arrows).
        for code in ('QLD', 'SA'):
            c.eq((p[code]['text'], p[code]['zero'], rgb_part(p[code]['bg'])), (zero_text, True, rgb(h['muted'])), f'{kind} {code} +-MIN: shown as zero, neutral')
        one = '1' if kind == 'computed' else '50.0%'
        c.eq((p['WA']['text'], rgb_part(p['WA']['bg'])), (f'{UP} {one}', rgb(h['success'])), f'{kind} WA visible rise: up arrow, success')
        if kind == 'computed':
            # VIC by code, not DOM position (tiles join the DOM in map order, W8).
            names = [(x['aria'] or '').split(',')[0] for x in m.tiles()]
            c.true('VIC' in names, f'computed VIC tile present: got {names}')
            m.act('.kw-tile', names.index('VIC') if 'VIC' in names else 1, 'focus')
            items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
            c.eq(items.get(S('TileMap_Tip_ChangeComputed')), '0', 'VIC -0 computed change reads 0 in the tooltip (never -0)')
        hm = s.mount(rows, tile('wallCards', directionLogic='upIsGood'), theme='hc', types=NUM, formats=fmt)
        hp = {x['tile']: x for x in hm.js(PILL_JS)}
        c.eq(hp['NSW']['border'], '1px dashed rgb(255, 255, 255)', f'HC {kind} zero pill: dashed outline, no arrow')
        c.eq(hp['WA']['border'], '1px solid rgb(255, 255, 255)', f'HC {kind} non-zero pill: solid outline with arrow')
        c.true(UP not in hp['NSW']['text'] and DOWN not in hp['NSW']['text'], f'HC {kind} zero pill carries no arrow')
        c.clean(m, kind)


@case('F08', 'Sign and format: A formats through the Value format (accounting, percent, default); same negative in A, B, C')
def f08(s, c):
    rows = series({'NSW': [5, -1234], 'VIC': [5, 987], 'QLD': [5, 0]})
    pct = series({'NSW': [0.1, -0.125], 'VIC': [0.1, 0.0987], 'QLD': [0.1, 0]})
    # (format, rows, NSW negative / VIC positive / QLD zero, each as the format prints it)
    # No format string: the shared formatter prints a plain ungrouped number (owner: no comma by default).
    table = ((None, rows, '-1234', '987', '0'), ('#,##0;(#,##0)', rows, '(1,234)', '987', '0'), ('0.0%', pct, '-12.5%', '9.9%', '0.0%'))
    for fmt, data, neg, pos, zero in table:
        heads = {}
        for L in 'ABC':
            m = s.mount(data, tile(STYLE[L]), types=DATE, formats={'value': fmt} if fmt else {})
            t = {x['aria'].split(',')[0]: x for x in m.tiles()}
            heads[L] = (t['NSW']['val'], t['VIC']['val'], t['QLD']['val'])
            c.true('−' not in ''.join(x or '' for x in heads[L]), f'{fmt} {L}: no hand-built U+2212 minus')
        c.eq(heads['A'], (neg, f'+{pos}', zero), f'{fmt} A: negative as the format prints it, + only on a positive, unsigned zero')
        c.eq(heads['B'], (neg, pos, zero), f'{fmt} B headline')
        c.eq(heads['C'], heads['B'], f'{fmt} C headline equals B')
        c.eq(heads['A'][0], heads['B'][0], f'{fmt}: A prints the same negative as B and C')
    # A format whose positive section carries its own sign gets no second "+".
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats={'value': '+#,0;-#,0'})
    b = s.mount(rows, tile('wallCards'), types=DATE, formats={'value': '+#,0;-#,0'})
    av, bv = by_aria(m.tiles(), 'VIC')['val'], by_aria(b.tiles(), 'VIC')['val']
    c.true(not av.startswith('++'), f'own positive sign: no doubled + ({av!r})')
    c.eq(av, bv if bv.startswith('+') else f'+{bv}', 'own positive sign: A prints the format, adding + only if the format did not')
    # B's computed change in the tooltip uses the same rule: formatter minus, never U+2212.
    m = s.mount(series({'NSW': [10, 4]}), tile('wallCards'), types=DATE, formats={'value': '#,##0;(#,##0)'})
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(items.get(S('TileMap_Tip_ChangeComputed')), '(6)', 'B computed change -6 in the accounting format')


@case('F12', 'B: a zero target shows a plain "Target 0" caption, no ratio/verdict/strip; missing target unchanged; aria agrees')
def f12(s, c):
    rows = [{'cardLabel': 'SA', 'value': 50, 'target': 0}, {'cardLabel': 'WA', 'value': 50},
            {'cardLabel': 'QLD', 'value': 50, 'target': 100}, {'cardLabel': 'NT', 'value': -5, 'target': 0}]
    fmt = {'value': '#,0', 'target': '#,##0.0'}
    h = HEX['light']
    for direction in ('upIsGood', 'downIsGood', 'neutral'):
        m = s.mount(rows, tile('wallCards', directionLogic=direction), formats=fmt)
        t = m.tiles()
        strips = dict((x[0], x[1]) for x in m.js("() => Array.from(document.querySelectorAll('.kw-tile')).map(t => [t.getAttribute('aria-label').split(',')[0], !!t.querySelector('.kw-tile-strip')])"))
        for code in ('SA', 'NT'):
            x = by_aria(t, code)
            c.eq(x['sub'], 'Target 0.0', f'{direction} {code}: plain zero-target caption in the target format')
            c.true(x['aria'].endswith('target 0.0'), f'{direction} {code}: aria carries the same target ({x["aria"]!r})')
            c.eq(x['bar'], by_aria(t, 'WA')['bar'], f'{direction} {code}: no verdict colour (same accent as a missing target)')
            c.true(x['bar'] not in (rgb(h['success']), rgb(h['warning']), rgb(h['danger'])), f'{direction} {code}: no band colour')
            c.eq(strips[code], False, f'{direction} {code}: no progress strip (no ratio)')
        c.eq(by_aria(t, 'WA')['sub'], None, f'{direction}: missing target shows no caption (as before)')
        c.true(by_aria(t, 'QLD')['sub'] in ('to target 100.0', 'vs target 100.0'), f'{direction}: positive target caption unchanged')
        c.clean(m)
    off = s.mount(rows, render.deep_merge(tile('wallCards'), {'kpiWall': {'showSub': False}}), formats=fmt)
    c.eq(by_aria(off.tiles(), 'SA')['sub'], None, 'Target line off: no zero-target caption either')


CORNER_JS = r"""
() => Array.from(document.querySelectorAll('.kw-tile-b')).map(t => { const r = t.getBoundingClientRect(), cs = getComputedStyle(t);
  const bar = t.querySelector('.kw-bar'), c2 = t.querySelector('.kw-corner2');
  return { code: t.getAttribute('aria-label').split(',')[0], x: r.left, y: r.top, w: r.width, h: r.height,
           radius: parseFloat(cs.borderTopLeftRadius), bw: parseFloat(cs.borderTopWidth),
           barR: bar ? parseFloat(getComputedStyle(bar).borderTopLeftRadius) : null,
           c2R: c2 ? parseFloat(getComputedStyle(c2).borderBottomRightRadius) : null }; })
"""


def light_runs(img, pts):
    """Number of separate light runs (luminance > 128) along a pixel path."""
    runs, prev = 0, False
    for x, y in pts:
        r, g, b = img.getpixel((x, y))[:3]
        on = (r + g + b) / 3 > 128
        if on and not prev:
            runs += 1
        prev = on
    return runs


@case('F13', 'B corner marks follow the tile corner: no notch between border and bracket (HC and light, both corners)')
def f13(s, c):
    from io import BytesIO
    from PIL import Image
    rows = [{'cardLabel': k, 'value': v} for k, v in (('NSW', -2590), ('VIC', -410), ('QLD', 1980), ('WA', 97))]
    for theme, cellborder in (('hc', None), ('light', None), ('hc', {'show': True, 'width': 3, 'radius': 12})):
        objects = tile('wallCards')
        if cellborder:
            objects = render.deep_merge(objects, {'cellBorder': cellborder})
        m = s.mount(rows, objects, theme=theme, formats=FMT)
        geo = m.js(CORNER_JS)
        img = Image.open(BytesIO(m.page.screenshot())).convert('RGB')
        what = f'{theme}{" cell border 3/12" if cellborder else ""}'
        for g in geo:
            inner = max(0.0, g['radius'] - g['bw'])
            c.eq((g['barR'], g['c2R']), (inner, inner), f'{what} {g["code"]}: bracket radii = tile inner radius {inner}')
            if theme != 'hc':
                continue
            # HC: border and bracket are both foreground; along each corner diagonal they must form ONE light band.
            x0, y0, x1, y1 = round(g['x']), round(g['y']), round(g['x'] + g['w']) - 1, round(g['y'] + g['h']) - 1
            # 10 px: border + bracket + the gap a notch would leave; the eyebrow text starts beyond it.
            tl = [(x0 + i, y0 + i) for i in range(10)]
            br = [(x1 - i, y1 - i) for i in range(10)]
            c.eq(light_runs(img, tl), 1, f'{what} {g["code"]}: top-left corner diagonal is one light band (no notch)')
            c.eq(light_runs(img, br), 1, f'{what} {g["code"]}: bottom-right corner diagonal is one light band (no notch)')
        c.clean(m, what)


OVERROW_JS = r"""
() => Array.from(document.querySelectorAll('.kw-map-overflow-row .kw-tile')).map(t => {
  const tr = t.getBoundingClientRect(), eye = t.querySelector('.kw-tile-eye'), val = t.querySelector('.kw-tile-val');
  const ecs = getComputedStyle(eye), lh = parseFloat(ecs.lineHeight);
  return { aria: t.getAttribute('aria-label'), title: eye.title, text: eye.textContent, clamp: ecs.webkitLineClamp,
           eyeH: eye.clientHeight, eyeScrollH: eye.scrollHeight, lineH: lh, valBottom: val.getBoundingClientRect().bottom - tr.top,
           dupe: t.classList.contains('kw-tile-dupe'), dupH: t.querySelector('.kw-tile-dup') ? t.querySelector('.kw-tile-dup').clientHeight : 0,
           valRow: Math.round(tr.top) }; })
"""


@case('F11', 'Overflow row: labels clamp to two lines with the full text in title/aria; values share one baseline')
def f11(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}-overflow']
        for vp in ('wide', 'narrow'):
            m = s.mount(f['rows'], tile(STYLE[L]), vp=vp, types=f.get('types', DATE), formats=f['formats'])
            o = m.js(OVERROW_JS)
            c.true(len(o) >= 3, f'{L} {vp}: overflow tiles present ({len(o)})')
            for t in o:
                c.true(t['title'] and t['aria'].startswith(t['title']), f'{L} {vp}: full label in title and aria ({t["title"]!r} / {t["aria"]!r})')
                if t['dupe']:
                    # A duplicate (T2 for B, W7 for A/C): a one-line label plus its tag fill the two-line label box.
                    c.eq(t['clamp'], '1', f'{L} {vp} {t["title"]!r}: duplicate label clamps to one line')
                    c.true(abs(t['eyeH'] + t['dupH'] - 2 * t['lineH']) <= 1, f'{L} {vp} {t["title"]!r}: label + tag are two lines tall ({t["eyeH"]} + {t["dupH"]} vs 2 x {t["lineH"]})')
                    continue
                c.eq(t['clamp'], '2', f'{L} {vp} {t["title"]!r}: two-line clamp')
                c.true(abs(t['eyeH'] - 2 * t['lineH']) <= 1, f'{L} {vp} {t["title"]!r}: label box is two lines tall ({t["eyeH"]} vs 2 x {t["lineH"]})')
            longest = max(o, key=lambda t: len(t['title']))
            c.true(longest['eyeScrollH'] > longest['eyeH'] + 1, f'{L} {vp}: the longest label is actually clamped ({longest["title"]!r})')
            rows = {}
            for t in o:
                rows.setdefault(t['valRow'], []).append(t['valBottom'])
            for top, bottoms in rows.items():
                c.true(max(bottoms) - min(bottoms) <= 0.5, f'{L} {vp} row at {top}: values on one baseline ({bottoms})')
            c.clean(m, f'{L} {vp}')


EMPTY_JS = r"""
() => Array.from(document.querySelectorAll('.kw-map .kw-tile')).map(t => {
  const r = t.getBoundingClientRect(), cs = getComputedStyle(t);
  const kids = Array.from(t.children).filter(e => getComputedStyle(e).position !== 'absolute');
  const bottom = Math.max(...kids.map(e => e.getBoundingClientRect().bottom));
  const empty = r.bottom - parseFloat(cs.paddingBottom) - parseFloat(cs.borderBottomWidth) - bottom;
  return { code: t.getAttribute('aria-label').split(',')[0], h: r.height, empty, frac: empty / r.height }; })
"""


@case('F10', 'Static tiles (no trend) hug their content: no tile body more than 35% empty (B and A static fixtures)')
def f10(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    worst = {}
    for name in ('tile-b-static', 'tile-a-static'):
        f = fx[name]
        for theme in ('light', 'hc'):
            for vp in ('wide', 'narrow'):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'])
                e = m.js(EMPTY_JS)
                top = max(e, key=lambda x: x['frac'])
                worst[(name, theme, vp)] = round(top['frac'], 3)
                c.true(top['frac'] <= 0.35, f'{name} {theme} {vp}: {top["code"]} body {top["frac"]:.1%} empty ({top["empty"]:.1f} of {top["h"]:.1f}px)')
                c.clean(m, f'{name} {theme} {vp}')
    c.notes.append('F10 worst empty-body fraction: ' + ', '.join(f'{k[0]} {k[1]} {k[2]} {v:.1%}' for k, v in worst.items()))
    # A trend tile still fills its cell (the trend flexes into the row): unchanged behaviour.
    f = fx['tile-b']
    m = s.mount(f['rows'], f['objects'], formats=f['formats'], types=f.get('types', DATE))
    rows = m.js("() => getComputedStyle(document.querySelector('.kw-map')).gridTemplateRows")
    c.true(rows and len(set(rows.split())) >= 1, f'trend map rows laid out ({rows})')


FIT_JS = r"""
() => {
  const root = document.querySelector('.codex-visual-root'), map = document.querySelector('.kw-map');
  const mr = map.getBoundingClientRect(), vw = window.innerWidth;
  const view = { left: Math.max(mr.left, 0), right: Math.min(mr.left + map.clientWidth, vw) };
  const hidden = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const cs = getComputedStyle(x);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true; } return false; };
  const cut = [];
  for (const t of map.querySelectorAll('.kw-tile')) {
    const tr = t.getBoundingClientRect();
    const w = document.createTreeWalker(t, NodeFilter.SHOW_TEXT); let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim() || hidden(n.parentElement)) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) {
        if (!r.width) continue;
        const inTile = r.left >= tr.left - 0.5 && r.right <= tr.right + 0.5;
        // Text across the visible edge is allowed only under that edge's scroll cue (fade / HC dashed edge).
        const cueR = map.classList.contains('kw-fade-r'), cueL = map.classList.contains('kw-fade-l');
        const right = r.left < view.right - 0.5 && r.right > view.right + 0.5, left = r.left < view.left - 0.5 && r.right > view.left + 0.5;
        if (!inTile) cut.push(`tile-cut ${n.textContent.trim()}`);
        else if (right && !cueR || left && !cueL) cut.push(`edge-cut ${n.textContent.trim()}`);
      }
    }
  }
  const tiles = Array.from(map.querySelectorAll('.kw-tile')).map(t => ({ code: t.getAttribute('aria-label').split(',')[0],
    col: t.style.gridColumnStart, row: t.style.gridRowStart }));
  const shown = sel => Array.from(map.querySelectorAll(sel)).filter(e => !hidden(e)).length;
  const notices = Array.from(document.querySelectorAll('.kw-map-notice')).map(e => e.textContent);
  const cs = getComputedStyle(map);
  return { compact: map.classList.contains('kw-map-compact'), scroll: map.classList.contains('kw-map-scroll'),
           fadeR: map.classList.contains('kw-fade-r'), fadeL: map.classList.contains('kw-fade-l'),
           mask: cs.webkitMaskImage || cs.maskImage || 'none', edge: cs.borderRightStyle,
           mapOver: map.scrollWidth - map.clientWidth, rootOver: root.scrollWidth - root.clientWidth,
           cut, tiles, src: shown('.kw-tile-src'), sub: shown('.kw-tile-sub'), notices };
}
"""

ACT_VISIBLE_JS = r"""
() => { const map = document.querySelector('.kw-map');
  const act = Array.from(map.querySelectorAll('.kw-tile')).find(t => t.getAttribute('aria-label').startsWith('ACT'));
  act.focus();
  const a = act.getBoundingClientRect(), m = map.getBoundingClientRect();
  return { focused: document.activeElement === act, inMap: a.left >= m.left - 0.5 && a.right <= m.left + map.clientWidth + 0.5,
           inView: a.left >= -0.5 && a.right <= window.innerWidth + 0.5, scrollLeft: map.scrollLeft }; }
"""


@case('F09', 'Narrow widths 360/300/240, all styles: compact first, else map-only scroll with a visible cue; no cut text; ACT reachable')
def f09(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    modes = {}
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}']
        wide = s.mount(f['rows'], f['objects'], formats=f['formats'], types=f.get('types', DATE))
        place = {t['code']: (t['col'], t['row']) for t in wide.js(FIT_JS)['tiles']}
        c.eq(wide.js(FIT_JS)['compact'], False, f'{L} wide: normal tiles (no compact)')
        for theme in ('light', 'hc'):
            for width in (360, 300, 240):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=(width, 520), formats=f['formats'], types=f.get('types', DATE))
                r = m.js(FIT_JS)
                what = f'{L} {theme} {width}px'
                mode = 'scroll' if r['scroll'] else 'compact' if r['compact'] else 'normal'
                modes[(L, theme, width)] = mode
                c.eq({t['code']: (t['col'], t['row']) for t in r['tiles']}, place, f'{what}: geography unchanged')
                c.eq(r['cut'], [], f'{what}: no text cut by its tile, nor by a visible edge without a scroll cue')
                c.true(r['rootOver'] <= 0, f'{what}: the visual root never scrolls sideways ({r["rootOver"]}px)')
                if r['compact']:
                    c.eq((r['src'], r['sub']), (0, 0), f'{what}: compact drops "vs previous" and target text')
                if mode == 'scroll':
                    c.true(r['mapOver'] > 0, f'{what}: the map scrolls')
                    c.true(S('TileMap_Notice_Scroll') in r['notices'], f'{what}: scroll notice shown ({r["notices"]})')
                    c.true(r['fadeR'], f'{what}: right edge cue at the start')
                    if theme == 'hc':
                        c.eq((r['mask'], r['edge']), ('none', 'solid'), f'{what}: HC cue is a solid edge, no fade (no opacity in HC; S4)')
                    else:
                        c.true('gradient' in r['mask'], f'{what}: edge fade ({r["mask"][:40]})')
                else:
                    c.eq(r['mapOver'], 0, f'{what}: fits without scrolling')
                    c.true(S('TileMap_Notice_Scroll') not in r['notices'], f'{what}: no scroll notice when everything fits')
                a = m.js(ACT_VISIBLE_JS)
                c.true(a['focused'] and a['inMap'] and a['inView'], f'{what}: keyboard focus brings ACT fully into view ({a})')
                if mode == 'scroll':
                    m.js('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
                    r2 = m.js(FIT_JS)
                    c.true(r2['fadeL'], f'{what}: after scrolling right the left edge cue shows')
                c.clean(m, what)
    c.notes.append('F09 modes: ' + ', '.join(f'{k[0]}/{k[1]}/{k[2]}={v}' for k, v in modes.items()))


FLOOR_JS = r"""
() => Array.from(document.querySelectorAll('.kw-tile-c')).map(t => { const svg = t.querySelector('svg.kw-cols');
  const kids = Array.from(svg.children).map(e => e.getAttribute('class'));
  const f = Array.from(svg.querySelectorAll('path.kw-col-floor'));
  return { code: t.getAttribute('aria-label').split(',')[0], floors: f.map(p => [p.getAttribute('d'), p.getAttribute('stroke'), p.getAttribute('stroke-width'), p.getAttribute('vector-effect')]),
           order: kids, cols: Array.from(svg.querySelectorAll('path.kw-col-latest, path.kw-col-history')).map(p => p.getAttribute('d')),
           px: svg.getBoundingClientRect().height }; })
"""


@case('N01', 'C: every non-zero column gets a non-scaling floor tick over the zero line (the latest 3px, S14); bars stay proportional; zero gets none')
def n01(s, c):
    rows = [{'cardLabel': k, 'value': v} for k, v in (('NSW', 10000), ('SA', 1), ('WA', -1), ('ACT', 0))]
    for theme in ('light', 'hc'):
        m = s.mount(rows, tile('sharedColumns'), theme=theme, formats=FMT)
        f = {x['code']: x for x in m.js(FLOOR_JS)}
        for code in ('NSW', 'SA', 'WA'):
            fl = f[code]['floors']
            c.eq(len(fl), 1, f'{theme} {code}: one floor tick')
            if fl:
                c.eq(fl[0][2:], ['3', 'non-scaling-stroke'], f'{theme} {code}: the static column is the latest: 3px non-scaling (S14)')
                c.true(re.fullmatch(r'M[\d.]+ 50h[\d.]+', fl[0][0]) is not None, f'{theme} {code}: tick sits on the zero line ({fl[0][0]})')
            order = f[code]['order']
            c.true('kw-col-floor' in order and order.index('kw-col-floor') > order.index('kw-cols-zero'), f'{theme} {code}: tick drawn over the zero line')
        c.eq(f['ACT']['floors'], [], f'{theme} ACT zero: no tick')
        # Proportional bars: SA's column height is exactly 1/10000 of NSW's (46 units at the max).
        nsw = subpaths(f['NSW']['cols'][0], True)[0][1]
        sa = subpaths(f['SA']['cols'][0], True)[0][1]
        c.eq(sa, round(nsw / 10000, 3), f'{theme}: bar lengths stay proportional (SA = NSW / 10000 at the path precision of 3 dp)')
        c.clean(m, theme)


@case('S01', 'Period text: local-midnight Date and UTC-midnight instants print the same date-only text in every zone; other times in UTC',
      split='Whether Desktop delivers Time axis dates as local-midnight Date objects (vs UTC) is Desktop-only (Desktop-only list item 3).')
def s01(s, c):
    def tip(rows, zone):
        m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT, zone=zone)
        m.act('.kw-tile', 0, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        c.clean(m, zone)
        return items.get('Period'), items.get(S('TileMap_Tip_Operands'))
    inputs = {
        'local midnight Date': ['@@date:2024-01-01T00:00:00', '@@date:2024-04-01T00:00:00'],
        'UTC midnight Date': ['@@date:2024-01-01T00:00:00Z', '@@date:2024-04-01T00:00:00Z'],
        'UTC midnight string': ['2024-01-01T00:00:00Z', '2024-04-01'],
    }
    want = ('Apr 1, 2024', S('TileMap_Tip_OperandsValue', latest='20', previous='10', period='Jan 1, 2024'))
    for kind, times in inputs.items():
        rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in zip(times, (10, 20))]
        for zone in ('UTC', 'America/New_York', 'Australia/Adelaide'):
            c.eq(tip(rows, zone), want, f'{kind} in {zone}: date only, no time, same calendar date')
    # Not midnight in either sense: date and 24-hour time in UTC, labelled, identical in every zone.
    rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in (('@@date:2024-01-01T00:00:00Z', 10), ('@@date:2024-04-01T13:45:00Z', 20))]
    for zone in ('UTC', 'America/New_York', 'Australia/Adelaide'):
        c.eq(tip(rows, zone)[0], 'Apr 1, 2024, 13:45 UTC', f'13:45Z in {zone}: date and UTC time, stated')


@case('S02', 'Every tooltip item at a non-endpoint period, by pointer and by focus, A/B/C, equals the reference row')
def s02(s, c):
    vals = a_series()
    # Each extra column carries a per-period value distinct from the endpoint's, so an item read from the
    # wrong row (the endpoint, or a neighbour) cannot pass.
    rows = series(vals, extra=lambda label, i: {'target': 1000 + 10 * i, 'tooltip1': 2000 + 100 * i, 'tooltip2': 7 + i})
    fmts = dict(FMT, tooltip1='#,0', tooltip2='0')
    expected = ref.build(rows, 'date')
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=fmts)
        c.agree(m.model(), expected, f'{L} reference')

        def want(i):
            items = [('Region', 'NSW (New South Wales)'), ('Period', PERIOD_TEXT[i]), ('Value', thousands(vals['NSW'][i])),
                     ('Target', thousands(1000 + 10 * i))]
            if L == 'C':
                items.append((S('TileMap_Tip_Scale'), S('TileMap_Tip_ScaleValue', M=thousands(expected['M']))))
            return items + [('Margin', thousands(2000 + 100 * i)), ('Headcount', str(7 + i))]

        t = {x['aria'].split(',')[0]: x for x in m.tiles()}['NSW']
        xs = [x for x, _ in col_centres(t)] if L == 'C' else [i / 3 for i in range(4)]
        for i in range(3):
            r = m.js(HOVER_JS, ['NSW', xs[i]])
            c.eq((r['tip']['keys'] if r['tip'] else None, [tuple(x) for x in r['tip']['items']] if r['tip'] else None),
                 ([f't.period=d:{ms(Q[i])}&t.region=s:NSW'], want(i)), f'{L}: pointer on period {i + 1}: every item')
        k = [x['aria'].split(',')[0] for x in m.tiles()].index('NSW')
        m.act('.kw-tile', k, 'focus')
        m.act('.kw-tile', k, 'key', {'key': 'Home'})
        for i in range(3):
            if i:
                m.act('.kw-tile', k, 'key', {'key': 'ArrowRight'})
            tip = m.rx()['tooltipShows'][-1]
            c.eq((tip['keys'], [tuple(x) for x in tip['items']]), ([f't.period=d:{ms(Q[i])}&t.region=s:NSW'], want(i)),
                 f'{L}: focus, stepped to period {i + 1}: every item')
        c.clean(m, L)


PERIOD_TEXT = ['Jan 1, 2024', 'Apr 1, 2024', 'Jul 1, 2024', 'Oct 1, 2024']


# Every text node and tile box against the map's visible box (inside its borders) at rest.
REST_JS = r"""
async (where) => {
  const map = document.querySelector('.kw-map');
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const max = map.scrollWidth - map.clientWidth;
  if (where !== null) { map.scrollTo({ left: Math.round(max * where), behavior: 'instant' }); await frames(); await frames(); }
  const mr = map.getBoundingClientRect();
  const L = mr.left + map.clientLeft, R = L + map.clientWidth;
  const hidden = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const cs = getComputedStyle(x);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true; } return false; };
  const crosses = r => (r.left < L - 0.5 && r.right > L + 0.5) || (r.left < R - 0.5 && r.right > R + 0.5);
  const text = [], boxes = [];
  for (const t of map.querySelectorAll('.kw-tile')) {
    const code = t.getAttribute('aria-label').split(',')[0];
    if (crosses(t.getBoundingClientRect())) boxes.push(code);
    const w = document.createTreeWalker(t, NodeFilter.SHOW_TEXT); let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim() || hidden(n.parentElement)) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) if (r.width && crosses(r)) text.push(`${code} "${n.textContent.trim()}"`);
    }
  }
  return { scroll: map.classList.contains('kw-map-scroll'), left: map.scrollLeft, max, text, boxes,
           fadeL: map.classList.contains('kw-fade-l'), fadeR: map.classList.contains('kw-fade-r') };
}
"""


@case('S03', 'Scroll mode rests on whole tiles: no text node or tile crosses a visible edge at 300/240px, every style and theme')
def s03(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = []
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}']
        for theme in ('light', 'dark', 'hc'):
            for width in (300, 240):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=(width, 520), formats=f['formats'], types=f.get('types', DATE))
                what = f'{L} {theme} {width}px'
                for where in (None, 0.5, 0.37, 1.0, 0.0):
                    r = m.js(REST_JS, where)
                    at = 'start' if where is None else f'scrolled to {where}'
                    c.eq((r['text'], r['boxes']), ([], []), f'{what} {at} (scrollLeft {r["left"]}/{r["max"]}): nothing crosses an edge')
                    if not r['scroll']:
                        break
                seen.append(f'{L}/{theme}/{width}={"scroll" if r["scroll"] else "fits"}')
                c.clean(m, what)
    c.true(any(x.endswith('=scroll') for x in seen), 'at least one combination scrolls (the rule is exercised)')
    c.notes.append('S03 modes: ' + ', '.join(seen))


CUE_JS = r"""
async (where) => {
  const map = document.querySelector('.kw-map');
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (where !== null) { map.scrollTo({ left: Math.round((map.scrollWidth - map.clientWidth) * where), behavior: 'instant' }); await frames(); await frames(); }
  const cs = getComputedStyle(map);
  const chip = s => { const e = document.querySelector('.kw-scroll-chip-' + s); return e ? { on: getComputedStyle(e).visibility === 'visible',
    border: getComputedStyle(e).borderTopColor, style: getComputedStyle(e).borderTopStyle, text: e.textContent, hidden: e.getAttribute('aria-hidden') } : null; };
  return { scroll: map.classList.contains('kw-map-scroll'), clientWidth: map.clientWidth,
           left: map.scrollLeft, right: map.scrollWidth - map.clientWidth - map.scrollLeft,
           r: [cs.borderRightStyle, cs.borderRightWidth, cs.borderRightColor], l: [cs.borderLeftStyle, cs.borderLeftWidth, cs.borderLeftColor],
           mask: cs.webkitMaskImage || cs.maskImage || 'none', chipL: chip('l'), chipR: chip('r'),
           notices: Array.from(document.querySelectorAll('.kw-map-notice')).map(e => e.textContent) };
}
"""


@case('S04', 'HC scroll cue: solid 3px foreground edge on each side with more, never dashed; chevron chip on the side with more; notice kept')
def s04(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    clear = 'rgba(0, 0, 0, 0)'
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}']
        both = lean = False
        for theme in ('hc', 'light'):
            for width in (240, 180, 130):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=(width, 520), formats=f['formats'], types=f.get('types', DATE))
                what = f'{L} {theme} {width}px'
                start = m.js(CUE_JS, None)
                c.true(start['scroll'], f'{what}: scrolls')
                ink = start['chipR']['border'] if start['chipR'] else None
                for where in (None, 0.5, 0.7, 1.0):
                    r = start if where is None else m.js(CUE_JS, where)
                    at = 'start' if where is None else f'at {where} (left {r["left"]}, right {r["right"]})'
                    wl, wr = r['left'] > 1, r['right'] > 1
                    if where is None:
                        c.eq((wl, wr), (False, True), f'{what} {at}: more to the right only')
                    if where == 1.0:
                        c.eq((wl, wr), (True, False), f'{what} {at}: more to the left only')
                    both = both or (wl and wr and theme == 'hc')
                    lean = lean or (wr and r['left'] > r['right'])
                    c.true(S('TileMap_Notice_Scroll') in r['notices'], f'{what} {at}: the notice stays, text unchanged ({r["notices"]})')
                    c.eq((r['chipL']['text'], r['chipR']['text'], r['chipL']['hidden'], r['chipR']['hidden']), ('', '', 'true', 'true'),
                         f'{what} {at}: chips are drawn, textless and hidden from assistive tech')
                    more = 'l' if r['left'] > r['right'] else 'r'
                    c.eq((r['chipL']['on'], r['chipR']['on']), (more == 'l', more == 'r'), f'{what} {at}: chevron chip on the {more} side only')
                    c.eq((r['chipL']['style'], r['chipR']['style']), ('solid', 'solid'), f'{what} {at}: chips are solid')
                    if theme == 'hc':
                        c.eq(r['mask'], 'none', f'{what} {at}: no fade in HC')
                        c.eq((r['l'][:2], r['r'][:2]), (['solid', '3px'], ['solid', '3px']), f'{what} {at}: 3px solid edges reserved both sides')
                        c.eq((r['l'][2] == ink, r['r'][2] == ink), (wl, wr), f'{what} {at}: foreground edge on each side with more ({r["l"][2]}, {r["r"][2]})')
                        c.true((r['l'][2] == clear) == (not wl) and (r['r'][2] == clear) == (not wr), f'{what} {at}: no edge where nothing is hidden')
                        c.eq(r['clientWidth'], start['clientWidth'], f'{what} {at}: viewport width never changes while scrolling')
                c.clean(m, what)
        c.true(both, f'{L}: a resting middle position shows the HC edge on both sides')
        c.true(lean, f'{L}: a resting position with more on the left but some on the right is exercised')
    m = s.mount(fx['tile-a']['rows'], fx['tile-a']['objects'], theme='hc', formats=fx['tile-a']['formats'], types=fx['tile-a'].get('types', DATE))
    c.eq(m.js('() => document.querySelectorAll(".kw-scroll-chip").length'), 0, 'wide: no chips when nothing scrolls')
    c.clean(m)


@case('S05', 'Review matrix and overlap check cover 300/240px x every style x light/dark/hc, plus a scrolled-to-middle capture per style')
def s05(s, c):
    import tile_overlap_check as ov
    fx = render.load_fixtures('fixtures_tile.json')
    styles = {f'tile-{L.lower()}': STYLE[L] for L in 'ABC'}
    grid = [(name, theme, vp) for name in styles for theme in ('light', 'dark', 'hc') for vp in ('w300', 'w240')]
    mids = [(name, 'hc', 'w180mid') for name in styles]
    matrix = {(f, t, v) for _, f, t, v in render.case_matrix(list(fx), narrow_widths=True)}
    c.eq([x for x in grid + mids if x not in matrix], [], 'render matrix (--narrow-widths) has every 300/240 combination and the three middles')
    c.eq({(f, t, v) for _, f, t, v in render.case_matrix(list(fx))} & {(f, t, v) for f, t, v in grid + mids}, set(),
         'the default matrix (control.sh) is unchanged: no narrow widths')
    overlap = {(f, st, t, v) for f, st, t, v in ov.cases_for(fx, list(fx))}
    tile_fx = [k for k, v in fx.items() if v.get('objects', {}).get('tileMap', {}).get('mode') == 'tileMap']
    want = [(f, st, t, v) for f in tile_fx for st in ov.STYLES for t in ('light', 'dark', 'hc') for v in ('w300', 'w240')] + \
           [(name, st, 'hc', 'w180mid') for name, st in styles.items()]
    c.eq([x for x in want if x not in overlap], [], 'overlap check covers every fixture x style x theme at 300/240 and the middles')
    for name, st in styles.items():
        f = fx[name]
        m = s.mount(f['rows'], f['objects'], theme='hc', vp=(180, 520), formats=f['formats'], types=f.get('types', DATE))
        r = render.scroll_mid(m.page)
        cue = m.js(CUE_JS, None)
        c.true(r['left'] > 1 and r['right'] > 1, f'{name} 180px: a middle resting position ({r})')
        c.eq((cue['l'][2] != 'rgba(0, 0, 0, 0)', cue['r'][2] != 'rgba(0, 0, 0, 0)'), (True, True), f'{name} middle: cue on both edges')
        c.eq(m.js(CHECK_JS, [])['findings'], [], f'{name} middle: overlap findings')
        # Sensitivity of check 7: resting off the snap grid must be reported.
        m.page.add_style_tag(content='.kw-map-scroll { scroll-snap-type: none !important; }')
        m.js('() => { const m = document.querySelector(".kw-map"); m.scrollLeft = m.scrollLeft + 23; }')
        c.true(any('crosses the scroll edge' in x for x in m.js(CHECK_JS, [])['findings']), f'{name}: the edge check fires off the snap grid')
        c.clean(m, name)
    m = s.mount(fx['tile-a']['rows'], fx['tile-a']['objects'], theme='hc', formats=fx['tile-a']['formats'], types=fx['tile-a'].get('types', DATE))
    try:
        render.scroll_mid(m.page)
        c.true(False, 'wide: scroll_mid must refuse a map with no middle')
    except RuntimeError:
        pass
    c.clean(m)


@case('S06', 'Integer numeric periods with no format print ungrouped ("2026", not "2,026"), incl. B\'s Calculated as; fractions keep the formatter')
def s06(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in ((2024, 5), (2025, 10), (2026, 20))]
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), types=NUM, formats=FMT)
        m.act('.kw-tile', 0, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        c.eq(items.get('Period'), '2026', f'{L}: endpoint period prints as 2026')
        m.act('.kw-tile', 0, 'key', {'key': 'Home'})
        c.eq(dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])).get('Period'), '2024', f'{L}: first period prints as 2024')
        if L == 'B':
            c.eq(items.get(S('TileMap_Tip_Operands')), S('TileMap_Tip_OperandsValue', latest='20', previous='10', period='2025'),
                 'B: Calculated as names the previous period ungrouped')
        c.true(not any(',' in str(v) and k == 'Period' for k, v in items.items()), f'{L}: no grouping separator in the period')
        c.clean(m, L)
    # A fractional period is a quantity: it still goes through the model formatter (with no format string that
    # prints a plain ungrouped number; owner: no comma by default).
    rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in ((1000.5, 5), (2000.5, 10))]
    m = s.mount(rows, tile('wallCards'), types=NUM, formats=FMT)
    m.act('.kw-tile', 0, 'focus')
    c.eq(dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])).get('Period'), '2000.5', 'fractional period keeps the formatter (no format: plain, ungrouped)')
    c.clean(m)


@case('S07', 'C: a null slot shows its own period with "No data"; an empty slot shows no tooltip (and hides an open one)')
def s07(s, c):
    # SA: periods 1..5 with period 3 null and period 4 absent (no row): slot 3 is null, slot 4 is empty.
    rows = [{'cardLabel': 'SA', 'timeAxis': t, 'value': v} for t, v in ((1, 10), (2, 20), (3, None), (5, 50))] + \
           [{'cardLabel': 'VIC', 'timeAxis': t, 'value': t * 100} for t in range(1, 6)]
    for theme in ('light', 'hc'):
        m = s.mount(rows, tile('sharedColumns'), theme=theme, types=NUM, formats=FMT)
        slot = lambda k: (k - 0.5) / 5
        r = m.js(HOVER_JS, ['SA', slot(2)])
        c.eq((r['shown'], r['tip']['keys']), (1, ['t.period=n:2&t.region=s:SA']), f'{theme}: a drawn slot answers itself')
        r = m.js(HOVER_JS, ['SA', slot(3)])
        items = dict(map(tuple, r['tip']['items'])) if r['tip'] else {}
        c.eq((r['shown'], r['tip']['keys'] if r['tip'] else None, items.get('Period'), items.get('Value')),
             (1, ['t.period=n:3&t.region=s:SA'], '3', S('TileMap_NoData')), f'{theme}: the null slot shows its own period, "No data"')
        hides = len(m.rx()['tooltipHides'])
        r = m.js(HOVER_JS, ['SA', slot(4)])
        c.eq((r['shown'], len(m.rx()['tooltipHides']) - hides), (0, 1), f'{theme}: the empty slot shows nothing and hides the open tooltip')
        r = m.js(HOVER_JS, ['SA', slot(4) + 0.03])
        c.eq((r['shown'], len(m.rx()['tooltipHides']) - hides), (0, 1), f'{theme}: moving within the empty slot stays quiet (no repeated hides)')
        r = m.js(HOVER_JS, ['SA', slot(5)])
        c.eq((r['shown'], r['tip']['keys']), (1, ['t.period=n:5&t.region=s:SA']), f'{theme}: the next drawn slot answers again')
        c.clean(m, theme)


@case('S08', 'Region cap keeps known-layout regions first; the no-match notice says what happened when the row cap hid rows')
def s08(s, c):
    unknown = [{'cardLabel': f'R{i:03d}', 'value': i} for i in range(100)]
    known = [{'cardLabel': lab, 'value': 1000 + i} for i, lab in enumerate(['NSW', 'Victoria', 'QLD', 'VIC', 'sa'])]
    rows = unknown + known
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), formats=FMT)
        c.agree(m.model(), ref.build(rows), f'{L} reference')
        w = m.wall()
        placed = sorted(t['aria'].split(',')[0] for t in m.tiles() if not t['over'])
        c.eq(placed, ['NSW', 'QLD', 'SA', 'VIC'], f'{L}: every known region delivered after 100 unknown ones is on the map')
        c.eq(w['tiles'], 100, f'{L}: still 100 tiles')
        c.true(S('TileMap_Notice_Regions', shown=100, total=105, country='Australia') in w['notices'], f'{L}: cap notice ({w["notices"]})')
        c.true(S('TileMap_Notice_NoMatch', country='Australia') not in w['notices'], f'{L}: no false "no region matched"')
        over = [t['eye'] for t in m.tiles() if t['over']]
        c.eq((len(over), 'R095' in over, 'R096' in over, 'VIC' in over), (96, True, False, False),
             f'{L}: the remaining 96 slots are the first unknown regions in delivered order; a duplicate code is not prioritised')
        c.clean(m, L)
    # Under the cap nothing is reordered: the first-delivered rule alone.
    rows = unknown[:50] + known
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    c.agree(m.model(), ref.build(rows), 'under the cap')
    c.eq([n for n in m.wall()['notices'] if 'regions' in n], [], 'under the cap: no region notice')
    c.clean(m)
    # The row cap hid the only matching region: the notice names the rows read, not a blanket no-match.
    rows = [{'cardLabel': 'Zed', 'value': 1}] * 30000 + [{'cardLabel': 'NSW', 'value': 2}]
    m = s.mount(rows, tile('wallCards'), formats=FMT)
    w = m.wall()
    c.true(S('TileMap_Notice_NoMatchRows', shown=30000, country='Australia') in w['notices'], f'row-capped no-match names the rows read ({w["notices"]})')
    c.true(S('TileMap_Notice_NoMatch', country='Australia') not in w['notices'], 'no blanket no-match when rows were never read')
    c.clean(m)


@case('S09', 'C under an explicit format: tooltip value and scale use the headline format, matching the key; text mode makes no zero/blank claim')
def s09(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': y, 'value': v} for y, v in ((2023, 0.25), (2024, 0.5))] + \
           [{'cardLabel': 'VIC', 'timeAxis': 2024, 'value': 0.125}]
    for fmt, want_val, want_m in (({'valueFormatType': 'percent', 'decimalPlaces': 1}, '50.0%', '50.0%'),
                                  ({'valueFormatType': 'currency', 'currencySymbol': '\u20ac', 'decimalPlaces': 2}, '\u20ac0.50', '\u20ac0.50')):
        m = s.mount(rows, dict(tile('sharedColumns'), valueFormat=fmt), types=NUM)
        k = [t['aria'].split(',')[0] for t in m.tiles()].index('SA')
        m.act('.kw-tile', k, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        what = fmt['valueFormatType']
        c.eq((m.tiles()[k]['val'], items.get('Value')), (want_val, want_val), f'{what}: tooltip value reads as the headline')
        c.eq(items.get(S('TileMap_Tip_Scale')), S('TileMap_Tip_ScaleValue', M=want_m), f'{what}: tooltip scale in the headline format')
        c.eq(m.wall()['keys'], [S('TileMap_Key_C', M=want_m)], f'{what}: key in the same format')
        m.act('.kw-tile', k, 'key', {'key': 'Home'})
        c.eq(dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])).get('Value'), '25.0%' if what == 'percent' else '\u20ac0.25',
             f'{what}: a non-endpoint period too')
        c.clean(m, what)
    trows = [{'cardLabel': 'SA', 'timeAxis': y, 'value': v} for y, v in ((1, 'Amber'), (2, 'Green'))]
    m = s.mount(trows, dict(tile('sharedColumns'), valueFormat={'valueFormatType': 'text'}), types=NUM)
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(m.wall()['keys'], [S('TileMap_Key_C_Text')], 'text: the key says values are text, not that every value is zero or blank')
    c.eq((items.get('Value'), S('TileMap_Tip_Scale') in items), ('Green', False), 'text: tooltip shows the text, and no scale claim')
    c.clean(m)


@case('S10', 'Overflow labels that are blank, null, whitespace, numeric or a date get a legible eyebrow: "(Blank)" (resource), the number, the date')
def s10(s, c):
    labels = ['NSW', None, '', '   ', 2026, 12345.5, '@@date:2024-04-01T00:00:00']
    want = [S('TileMap_Label_Blank')] * 3 + ['2026', '12345.5', 'Apr 1, 2024']
    rows = [{'cardLabel': lab, 'value': i + 1} for i, lab in enumerate(labels)]
    for L in 'ABC':
        for upper in (True, False):
            objs = tile(STYLE[L])
            if not upper:
                objs['labelStyle'] = {'uppercase': False}
            m = s.mount(rows, objs, formats=FMT, zone='UTC')  # the reference reads '@@date:' as UTC
            c.agree(m.model(), ref.build(rows), f'{L} reference')
            over = [t for t in m.tiles() if t['over']]
            shown = [w.upper() if upper else w for w in want]
            c.eq([t['eye'] for t in over], shown, f'{L} upper={upper}: overflow eyebrows')
            c.eq([t['aria'].split(':')[0] for t in over], want, f'{L} upper={upper}: aria names carry the shown label')
            titles = m.js("() => Array.from(document.querySelectorAll('.kw-tile-over .kw-tile-eye')).map(e => e.title)")
            c.eq(titles, want, f'{L} upper={upper}: titles carry the full shown label')
            k = [t['over'] for t in m.tiles()].index(True)
            m.act('.kw-tile', k, 'focus')
            c.eq(m.rx()['tooltipShows'][-1]['items'][0], ['Region', want[0]], f'{L} upper={upper}: tooltip region names the blank label')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{L} upper={upper}: overlap findings')
            c.clean(m, f'{L} {upper}')


@case('S11', 'A value or change that rounds to zero at the shown precision prints as neutral 0 (no arrow, no minus, no sign ink); the true value is in the tooltip')
def s11(s, c):
    rows = [{'cardLabel': 'NT', 'timeAxis': 1, 'value': 0.1}, {'cardLabel': 'NT', 'timeAxis': 2, 'value': -0.0004},
            {'cardLabel': 'SA', 'timeAxis': 1, 'value': 3}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 0}]
    # No format string prints the value as it is (-0.0004), so the rounds-to-zero leg runs at format "0.0".
    zeros = {'0.0': '0.0', '0.0%': '0.0%', '#,##0;(#,##0)': '0', '$#,0.00;-$#,0.00': '$0.00'}
    for fmt, zero in zeros.items():
        for theme in ('light', 'hc'):
            for L in 'ABC':
                m = s.mount(rows, tile(STYLE[L], directionLogic='upIsGood'), theme=theme, types=NUM, formats={'value': fmt} if fmt else {})
                what = f'{L} {theme} {fmt}'
                tl = {t['aria'].split(',')[0]: t for t in m.tiles()}
                nt = tl['NT']
                c.eq(nt['val'], zero, f'{what}: NT -0.0004 prints as the format zero')
                c.true('-' not in nt['val'] and '(' not in nt['val'], f'{what}: no minus or brackets ({nt["val"]})')
                c.true(nt['aria'].endswith(f': {zero}'), f'{what}: aria reads zero ({nt["aria"]})')
                if L == 'A':
                    c.eq((nt['sign'], nt['glyph']), ('zero', None), f'{what}: A treats it as zero (no sign, no HC glyph)')
                    c.eq((nt['border'], nt['borderStyle']), (tl['SA']['border'], tl['SA']['borderStyle']), f'{what}: A outline as exact zero (SA)')
                if L == 'B':
                    pill = nt['pill']
                    shown_zero = fmt in ('#,##0;(#,##0)',)
                    if shown_zero:
                        c.eq(pill, zero, f'{what}: a change that rounds to zero is a neutral pill, no arrow')
                        c.true('kw-tile-pill-zero' in m.js("() => Array.from(document.querySelectorAll('.kw-tile')).find(t => t.getAttribute('aria-label').startsWith('NT')).querySelector('.kw-tile-pill').className"),
                               f'{what}: zero pill style')
                    else:
                        c.true(pill.startswith('\u25bc '), f'{what}: a change that does not round to zero keeps its arrow ({pill})')
                k = list(tl).index('NT')
                m.act('.kw-tile', k, 'focus')
                items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
                c.eq((items.get('Value'), items.get(S('TileMap_Tip_Exact', name='Value'))), (zero, '-0.0004'),
                     f'{what}: tooltip shows the zero and the true value')
                if L == 'B' and fmt == '#,##0;(#,##0)':
                    ch = S('TileMap_Tip_ChangeComputed')
                    c.eq((items.get(ch), items.get(S('TileMap_Tip_Exact', name=ch))), ('0', '-0.1004'), f'{what}: computed change zero plus its true value')
                m.act('.kw-tile', list(tl).index('SA'), 'focus')
                sa = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
                c.eq(S('TileMap_Tip_Exact', name='Value') in sa, False, f'{what}: an exact zero adds no exact line')
                c.clean(m, what)



@case('K01', 'Tooltip never coarser than the drawn text: under an explicit Value Format the value and target tooltips print the drawn headline / target text (cards and every tile style)')
def k01(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 1000, 'target': 900}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 1234.567, 'target': 1000.4}]
    vf = {'valueFormatType': 'number', 'decimalPlaces': 2}
    fm = {'value': '0', 'target': '0'}
    for L in 'ABC':
        m = s.mount(rows, dict(tile(STYLE[L]), valueFormat=vf), types=NUM, formats=fm)
        m.act('.kw-tile', 0, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        # A draws a "+" on a positive headline; the tooltip prints the number without it.
        c.eq((m.tiles()[0]['val'], items.get('Value')), ('+1,234.57' if L == 'A' else '1,234.57', '1,234.57'), f'{L}: tooltip value is the drawn headline (was "1235")')
        c.eq(items.get('Target'), '1,000.40', f'{L}: tooltip target in the drawn target format (was "1000")')
        c.clean(m, L)
    m = s.mount([{'cardLabel': 'SA', 'value': 1234.567, 'target': 1000.4}], {'tileMap': {'mode': 'grid'}, 'valueFormat': vf}, formats=fm)
    m.act('.kw-card', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    drawn = m.js("() => [document.querySelector('.kw-card .kw-val').textContent, (document.querySelector('.kw-card .kw-sub') || {}).textContent]")
    c.eq((drawn[0], items.get('Value')), ('1,234.57', '1,234.57'), 'Card grid: tooltip value is the drawn headline')
    c.true('1,000.40' in (drawn[1] or ''), f'Card grid: target line draws 1,000.40 ({drawn[1]!r})')
    c.eq(items.get('Target'), '1,000.40', 'Card grid: tooltip target is the drawn target text')
    # Model format: unchanged, the column formats.
    m = s.mount([{'cardLabel': 'SA', 'value': 1234.567, 'target': 1000.4}], {'tileMap': {'mode': 'grid'}}, formats=fm)
    m.act('.kw-card', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq((items.get('Value'), items.get('Target')), ('1235', '1000'), 'Model format: tooltips keep the column format')
    c.clean(m, 'grid')


@case('K02', 'Numeric captions print through the column format: card label, change label, Text-mode headline (cards and tiles); a real string stays text; no format prints a plain ungrouped number')
def k02(s, c):
    card_js = "() => Array.from(document.querySelectorAll('.kw-card:not(.kw-tile)')).map(e => [e.querySelector('.kw-val') ? e.querySelector('.kw-val').textContent : null, e.textContent, e.getAttribute('aria-label')])"
    rows = [{'cardLabel': 1234.5, 'value': 10, 'changeValue': 0.1, 'changeLabel': 0.25}]
    fm = {'cardLabel': '#,0.0', 'changeLabel': '0.0%', 'value': '#,0'}
    m = s.mount(rows, {'tileMap': {'mode': 'grid'}}, formats=fm)
    cards = m.js(card_js)
    c.true('1,234.5' in cards[0][1] and '1234.5' not in cards[0][1], f'Card grid: numeric card label in its column format ({cards[0][1]!r})')
    c.true('25.0%' in cards[0][1], f'Card grid: numeric change label in its column format ({cards[0][1]!r})')
    m.act('.kw-card', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq((items.get('Region'), items.get('Change')), ('1,234.5', '25.0%'), 'Card grid tooltip: label and change label formatted')
    c.clean(m, 'grid caption')
    m = s.mount([{'cardLabel': 1234.5, 'value': 10}], {'tileMap': {'mode': 'grid'}}, formats={'value': '#,0'})
    c.true('1234.5' in m.js(card_js)[0][1], 'Card grid: no label format prints a plain ungrouped number')
    trows = [{'cardLabel': 'SA', 'value': 1234.5}, {'cardLabel': 'VIC', 'value': 'Amber'}]
    m = s.mount(trows, {'tileMap': {'mode': 'grid'}, 'valueFormat': {'valueFormatType': 'text'}}, formats={'value': '#,0.00'})
    vals = sorted(x[0] for x in m.js(card_js))
    c.eq(vals, ['1,234.50', 'Amber'], 'Card grid Text mode: a number prints through its format, a real string stays text')
    c.clean(m, 'grid text')
    for L in 'BC':
        m = s.mount([{'cardLabel': 'SA', 'timeAxis': 1, 'value': 1234.5}, {'cardLabel': 'VIC', 'timeAxis': 1, 'value': 'Amber'}],
                    dict(tile(STYLE[L]), valueFormat={'valueFormatType': 'text'}), types=NUM, formats={'value': '#,0.00'})
        t = {x['aria'].split(',')[0]: x['val'] for x in m.tiles()}
        c.eq((t.get('SA'), t.get('VIC')), ('1,234.50', 'Amber'), f'{L} Text mode: number formatted, string as text')
        c.clean(m, f'{L} text')
    # An unplaced numeric region label prints through its format (identity stays raw).
    m = s.mount([{'cardLabel': 1234.5, 'value': 10, 'changeValue': 0.1, 'changeLabel': 0.25}], tile('wallCards'), formats=fm)
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq(items.get('Region'), '1,234.5', 'B unplaced numeric label in its column format')
    c.true('25.0%' in (m.tiles()[0].get('pill') or ''), f"B: numeric change label in its format ({m.tiles()[0].get('pill')!r})")
    c.clean(m, 'B caption')


@case('K03', 'Text mode: the target prints in the same text on tiles as on cards (the explicit Value Format, as the Card grid prints it); neither draws a target line in Text mode')
def k03(s, c):
    vf = {'valueFormatType': 'text', 'decimalPlaces': 2}
    fm = {'value': '0', 'target': '0'}
    m = s.mount([{'cardLabel': 'SA', 'value': 1234.567, 'target': 1000.4}], {'tileMap': {'mode': 'grid'}, 'valueFormat': vf}, formats=fm)
    m.act('.kw-card', 0, 'focus')
    card = dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])).get('Target')
    c.eq(card, '1,000.40', 'Card grid Text mode: tooltip target in the Value Format')
    c.eq(m.js("() => document.querySelectorAll('.kw-card .kw-sub').length"), 0, 'Card grid Text mode: no target line drawn')
    c.clean(m, 'grid')
    rows = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 1000, 'target': 900}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 1234.567, 'target': 1000.4}]
    for L in 'ABC':
        m = s.mount(rows, dict(tile(STYLE[L]), valueFormat=vf), types=NUM, formats=fm)
        t = m.tiles()[0]
        c.true('1,000.40' not in (t['aria'] or '') and '1000' not in (t['aria'] or ''), f'{L}: Text mode names no target in aria ({t["aria"]!r})')
        m.act('.kw-tile', 0, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        c.eq(items.get('Target'), card, f'{L} Text mode: tooltip target as the Card grid prints it (was "1000")')
        c.clean(m, L)


@case('K04', 'The exact value under a reading or computed change shown as zero prints through the shared formatter (no grouping comma); the computed-change operands print through it with the Value format; neither reaches the tile text or aria')
def k04(s, c):
    # '#,0,,' prints in millions, so 400,100.5 shows as "0" and the tooltip adds the exact value.
    rows = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 100}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 400100.5}]
    m = s.mount(rows, tile('wallCards', directionLogic='upIsGood'), types=NUM, formats={'value': '#,0,,'})
    t = m.tiles()[0]
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    ch = S('TileMap_Tip_ChangeComputed')
    c.eq((items.get('Value'), items.get(S('TileMap_Tip_Exact', name='Value'))), ('0', '400100.5'), 'exact value through the shared formatter (was "400,100.5")')
    c.eq((items.get(ch), items.get(S('TileMap_Tip_Exact', name=ch))), ('0', '400000.5'), 'exact computed change through the shared formatter (was "400,000.5")')
    c.eq(items.get(S('TileMap_Tip_Operands')), S('TileMap_Tip_OperandsValue', latest='0', previous='0', period='1'), 'operands in the Value format')
    shown = m.js("() => { const t = document.querySelector('.kw-tile'); return [t.textContent, t.getAttribute('aria-label'), Array.from(t.querySelectorAll('[title],[aria-label]')).map(e => (e.title || '') + '|' + (e.getAttribute('aria-label') || '')).join(' ')]; }")
    c.true(all('400' not in x for x in shown), f'exact value and operands stay out of the tile text, aria and titles ({shown!r})')
    c.clean(m, 'B')
    # Past what the plain digits can hold, the exponent form keeps the digits (toLocaleString wrote 20 places).
    m = s.mount([{'cardLabel': 'SA', 'timeAxis': 1, 'value': 1e-20}], tile('wallCards'), types=NUM, formats={'value': '0'})
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq((items.get('Value'), items.get(S('TileMap_Tip_Exact', name='Value'))), ('0', '1E-20'), 'a tiny exact value in exponent form (was "0.00000000000000000001")')
    c.clean(m, 'B tiny')


# Text mode over numbers that cross zero (SA), text strings (VIC) and a numeric region that stays positive (NSW).
K_TEXT_ROWS = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': -5}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 10},
               {'cardLabel': 'VIC', 'timeAxis': 1, 'value': 'Amber'}, {'cardLabel': 'VIC', 'timeAxis': 2, 'value': 'Green'},
               {'cardLabel': 'NSW', 'timeAxis': 1, 'value': 0}, {'cardLabel': 'NSW', 'timeAxis': 2, 'value': 40}]


@case('K05', 'Value Format Text draws no number, so no tile draws a dashed zero line (Signed trend and Wall cards, numbers crossing zero and text strings, light/dark/hc) and no key line explains one; the same rows under Auto still draw it')
def k05(s, c):
    for L in 'AB':
        for theme in ('light', 'dark', 'hc'):
            m = s.mount(K_TEXT_ROWS, dict(tile(STYLE[L]), valueFormat={'valueFormatType': 'text'}), theme=theme, types=NUM)
            zero = {(t['aria'] or '').split(',')[0]: t['zero'] for t in m.tiles() if t['zero']}
            c.eq(zero, {}, f'{L} {theme} Text mode: no dashed zero line on any tile')
            keys = m.wall()['keys']
            c.true(not any('dashed' in k for k in keys), f'{L} {theme} Text mode: no key line explains a zero line ({keys!r})')
            c.clean(m, f'{L} {theme} text')
        m = s.mount(K_TEXT_ROWS, tile(STYLE[L]), types=NUM)
        sa = by_aria(m.tiles(), 'SA')
        c.true(bool(sa and sa['zero']), f'{L} Auto: the sign-crossing SA trend still draws its zero line (control)')
        c.clean(m, f'{L} auto')


@case('K06', 'Value Format Text: the Wall cards tile tooltip states no computed change and no operands (the tile draws no number and no pill); the value prints as text; under Auto the same tile keeps both')
def k06(s, c):
    rows = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 100}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 250}]
    ch, op = S('TileMap_Tip_ChangeComputed'), S('TileMap_Tip_Operands')
    big = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': -1.5e308}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 1.5e308}]
    for name, r in (('numbers', rows), ('out of range', big)):
        m = s.mount(r, dict(tile('wallCards'), valueFormat={'valueFormatType': 'text'}), types=NUM, formats={'value': '0'})
        m.act('.kw-tile', 0, 'focus')
        items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
        c.eq([k for k in items if k.startswith(ch) or k == op], [], f'Text mode ({name}): no computed change, exact change or operands in the tooltip ({items!r})')
        if name == 'numbers':
            c.eq(items.get('Value'), '250', 'Text mode: the tooltip value is the text the tile shows')
        c.clean(m, f'text {name}')
    m = s.mount(rows, tile('wallCards'), types=NUM, formats={'value': '0'})
    m.act('.kw-tile', 0, 'focus')
    items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
    c.eq((items.get(ch), op in items), ('+150', True), 'Auto: the computed change and operands stay (control)')
    c.clean(m, 'auto')


# Text mode over values past the digits a double holds (1e15 up), and a small value as the control.
K07_ROWS = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 5}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': 1.5e308},
            {'cardLabel': 'VIC', 'timeAxis': 1, 'value': 3}, {'cardLabel': 'VIC', 'timeAxis': 2, 'value': -1.7976931348623157e308},
            {'cardLabel': 'QLD', 'timeAxis': 1, 'value': 2}, {'cardLabel': 'QLD', 'timeAxis': 2, 'value': 1e15},
            {'cardLabel': 'NSW', 'timeAxis': 1, 'value': 1}, {'cardLabel': 'NSW', 'timeAxis': 2, 'value': 1234.5}]
K07_SMALL = {None: '1234.5', 'General': '1234.5', '0': '1235', '#,0': '1,235', '0.00': '1234.50'}
# Currency: exponent from 1e21 at the format's decimals; 1e15 (under 1e21) and 1234.5 keep the format's digits.
K07_CURRENCY = {'$#,0.00': {'SA': '$1.50E+308', 'VIC': '-$1.80E+308', 'QLD': '$1,000,000,000,000,000.00', 'NSW': '$1,234.50'},
                '#,0.00 €': {'SA': '1.50E+308 €', 'VIC': '-1.80E+308 €', 'NSW': '1,234.50 €'}}


@case('K07', 'Value Format Text: a number from 1e15 up under no model format, General or a plain digit pattern prints in exponent notation through the shared formatter ("1.5E+308", "-1.798E+308", "1E+15") in the tile, its screen-reader name and its tooltip, in every style (it printed 309 digits); a custom currency format from 1e21 up prints an exponent at its own decimals ("$1.50E+308", it printed 415 characters), tiles and Card grid; smaller values keep their format')
def k07(s, c):
    want = {'SA': '1.5E+308', 'VIC': '-1.798E+308', 'QLD': '1E+15'}
    for L in 'ABC':
        for fmt, small in K07_SMALL.items():
            m = s.mount(K07_ROWS, dict(tile(STYLE[L]), valueFormat={'valueFormatType': 'text'}), types=NUM,
                        formats={} if fmt is None else {'value': fmt})
            tiles = m.tiles()
            what = f'{L} {fmt!r}'
            for code, w in list(want.items()) + [('NSW', small)]:
                t = by_aria(tiles, code)
                c.true(bool(t), f'{what}: {code} tile drawn')
                if not t:
                    continue
                if L != 'C':
                    c.eq(t['val'], w, f'{what}: {code} tile text')
                c.true(w in (t['aria'] or '') and len(t['aria'] or '') < 200, f'{what}: {code} screen-reader name carries {w!r} ({(t["aria"] or "")[:120]!r}, {len(t["aria"] or "")} chars)')
            i = next(i for i, t in enumerate(tiles) if by_aria([t], 'SA'))
            m.act('.kw-tile', i, 'focus')
            items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
            c.eq(items.get('Value'), want['SA'], f'{what}: SA tooltip value')
            c.clean(m, what)
    # The Card grid's Text-mode value prints through the same rule (main printed the raw "1.5e+308").
    m = s.mount([{'cardLabel': 'SA', 'value': 1.5e308}, {'cardLabel': 'NSW', 'value': 1234.5}], dict(tile('wallCards'), tileMap={'mode': 'grid'}, valueFormat={'valueFormatType': 'text'}),
                formats={'value': '0'})
    vals = m.js("() => Array.from(document.querySelectorAll('.kw-card .kw-val')).map(e => e.textContent)")
    c.eq(vals, ['1.5E+308', '1235'], 'Card grid, Text mode, format "0": the value in exponent notation, the small value in its format')
    c.clean(m, 'grid')
    # Currency from 1e21 (coordinator ruling 2026-11-23, as Now vs Then 919926c): an exponent at the format's own
    # decimals, symbol and literals kept ("$#,0.00" printed 415 characters for 1.5e308). Below 1e21 unchanged.
    for fmt, want_c in K07_CURRENCY.items():
        for L in 'ABC':
            m = s.mount(K07_ROWS, dict(tile(STYLE[L]), valueFormat={'valueFormatType': 'text'}), types=NUM, formats={'value': fmt})
            tiles = m.tiles()
            what = f'{L} {fmt!r}'
            for code, w in want_c.items():
                t = by_aria(tiles, code)
                c.true(bool(t), f'{what}: {code} tile drawn')
                if not t:
                    continue
                if L != 'C':
                    c.eq(t['val'], w, f'{what}: {code} tile text')
                c.true(w in (t['aria'] or '') and len(t['aria'] or '') < 200, f'{what}: {code} screen-reader name carries {w!r} ({(t["aria"] or "")[:120]!r}, {len(t["aria"] or "")} chars)')
            i = next(i for i, t in enumerate(tiles) if by_aria([t], 'SA'))
            m.act('.kw-tile', i, 'focus')
            items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
            c.eq(items.get('Value'), want_c['SA'], f'{what}: SA tooltip value')
            c.clean(m, what)
    m = s.mount([{'cardLabel': 'SA', 'value': 1.5e308}, {'cardLabel': 'NSW', 'value': 1234.5}], dict(tile('wallCards'), tileMap={'mode': 'grid'}, valueFormat={'valueFormatType': 'text'}),
                formats={'value': '$#,0.00'})
    vals = m.js("() => Array.from(document.querySelectorAll('.kw-card .kw-val')).map(e => e.textContent)")
    c.eq(vals, ['$1.50E+308', '$1,234.50'], 'Card grid, Text mode, format "$#,0.00": 1.5e308 in exponent form at 2 decimals, the small value in its format')
    c.clean(m, 'grid currency')
    # Model format (Auto) is not this rule: the headline keeps its abbreviation and the tooltip its full text (S12).
    m = s.mount(K07_ROWS, tile('wallCards'), types=NUM, formats={'value': '0'})
    c.true(len(by_aria(m.tiles(), 'SA')['val']) < 20, 'Auto: the headline stays abbreviated (control)')
    c.clean(m, 'auto')


# The too-small state's text lines, its content area (inside the padding) and the corner accents' drawn arms (each
# bracket's two border strokes; the 56x56 bracket box itself cannot be avoided at 120x80, its free middle is 8px).
SMALL_JS = r"""
() => { const box = document.querySelector('.kw-map-state'); if (!box) return null;
  const rr = r => [r.left, r.top, r.right, r.bottom].map(v => Math.round(v * 10) / 10);
  const lines = [];
  for (const el of box.children) { const rg = document.createRange(); rg.selectNodeContents(el);
    for (const r of rg.getClientRects()) if (r.width > 0.5) lines.push({ r: rr(r), px: parseFloat(getComputedStyle(el).fontSize) }); }
  const b = box.getBoundingClientRect(), cs = getComputedStyle(box);
  const content = [b.left + parseFloat(cs.paddingLeft), b.top + parseFloat(cs.paddingTop), b.right - parseFloat(cs.paddingRight), b.bottom - parseFloat(cs.paddingBottom)];
  const arms = [];
  for (const e of document.querySelectorAll('.codex-card-signature')) { const s = getComputedStyle(e); if (s.display === 'none') continue;
    const r = e.getBoundingClientRect(), bt = parseFloat(s.borderTopWidth), bl = parseFloat(s.borderLeftWidth), bb = parseFloat(s.borderBottomWidth), br = parseFloat(s.borderRightWidth);
    if (bt) arms.push([r.left, r.top, r.right, r.top + bt]); if (bl) arms.push([r.left, r.top, r.left + bl, r.bottom]);
    if (bb) arms.push([r.left, r.bottom - bb, r.right, r.bottom]); if (br) arms.push([r.right - br, r.top, r.right, r.bottom]); }
  const inside = (r, q) => r[0] >= q[0] - 0.5 && r[1] >= q[1] - 0.5 && r[2] <= q[2] + 0.5 && r[3] <= q[3] + 0.5;
  const near = (r, a) => r[0] < a[2] + 4 && a[0] - 4 < r[2] && r[1] < a[3] + 4 && a[1] - 4 < r[3];
  return { texts: Array.from(box.children).map(e => e.textContent), lines: lines.length, minPx: Math.min(...lines.map(l => l.px)),
           outside: lines.filter(l => !inside(l.r, content)).map(l => l.r), onArm: lines.filter(l => arms.some(a => near(l.r, a))).map(l => l.r),
           arms: arms.length, scrolls: box.scrollHeight > box.clientHeight + 1, title: box.getAttribute('title'), aria: box.getAttribute('aria-label') }; }
"""
K08_ROWS = [{'cardLabel': c, 'timeAxis': t, 'value': v} for c in ('SA', 'VIC', 'NSW', 'QLD', 'WA', 'TAS', 'NT', 'ACT') for t, v in ((1, 10), (2, 14))]


@case('K08', 'Too-small state, never clipped: at 160x100, 120x80 and 200x120 (every style, light/dark/hc) every line of the message sits inside the state box content area, at least 4px clear of the corner accents\' drawn arms, at 8px or larger, with nothing to scroll; where heading and message do not fit, the short wording from resources with the full text in the title and screen-reader name; at 300x100 the full heading and message as before; with Content padding 32 at 160x100, 120x80 and 200x120 the padding gives way before the message is cut')
def k08(s, c):
    full = [S('TileMap_State_Heading'), S('TileMap_State_TooSmall')]
    compact = 0
    for L in 'ABC':
        for theme in ('light', 'dark', 'hc'):
            for vp in ((160, 100), (120, 80), (200, 120), (300, 100)):
                what = f'{L} {theme} {vp[0]}x{vp[1]}'
                m = s.mount(K08_ROWS, tile(STYLE[L]), theme=theme, vp=vp, types=NUM)
                g = m.js(SMALL_JS)
                c.true(g is not None, f'{what}: the too-small state is shown')
                if g is None:
                    continue
                c.eq((g['outside'], g['onArm'], g['scrolls']), ([], [], False), f'{what}: every line inside the content area, clear of the accent arms ({g["arms"]}), nothing to scroll')
                c.true(g['minPx'] >= 8, f'{what}: text at 8px or larger ({g["minPx"]})')
                if vp == (300, 100):
                    c.eq((g['texts'], g['title']), (full, None), f'{what}: the full heading and message, as before')
                elif g['texts'] != full:
                    compact += 1
                    c.eq((g['texts'], g['title'], g['aria']), ([S('TileMap_State_TooSmallShort')], f'{full[0]}. {full[1]}', f'{full[0]}. {full[1]}'),
                         f'{what}: the short wording, the full text in title and aria-label')
                c.clean(m, what)
    c.true(compact >= 18, f'the short wording was used at 160x100 and 120x80 in every style and theme ({compact} renders)')
    # desk9: Content padding 32 at the too-small sizes (the Card grid's e25070f rule): the padding gives way before the
    # message is cut (at 160x100 its first line was cut at the top of the box); every line inside the content area,
    # clear of the accent arms, at 8px or larger, nothing to scroll; the short wording keeps the full text in title/aria.
    # Title on and off (the owner's shot had the title on). At 200x120 A and C lay out a map row once the padding
    # yields (the starvation rule), so there the map may draw instead.
    for title in (False, True):
        for L in 'ABC':
            for theme in ('light', 'dark', 'hc'):
                for vp in ((160, 100), (120, 80), (200, 120)):
                    what = f'padding 32 title={int(title)} {L} {theme} {vp[0]}x{vp[1]}'
                    objects = dict(tile(STYLE[L]), **pad(32, 32, 32, 32))
                    if title:
                        objects['titleSettings'] = {'showTitle': True, 'titleText': 'Regional KPIs'}
                    m = s.mount(K08_ROWS, objects, theme=theme, vp=vp, types=NUM)
                    g = m.js(SMALL_JS)
                    if g is None and vp == (200, 120):
                        c.true(len(m.tiles()) > 0, f'{what}: no state box, so the map draws')
                        c.clean(m, what)
                        continue
                    c.true(g is not None, f'{what}: the too-small state is shown')
                    if g is None:
                        continue
                    c.eq((g['outside'], g['onArm'], g['scrolls']), ([], [], False), f'{what}: every line inside the content area, clear of the accent arms ({g["arms"]}), nothing to scroll')
                    c.true(g['minPx'] >= 8, f'{what}: text at 8px or larger ({g["minPx"]})')
                    if g['texts'] != full:
                        c.eq((g['texts'], g['title'], g['aria']), ([S('TileMap_State_TooSmallShort')], f'{full[0]}. {full[1]}', f'{full[0]}. {full[1]}'),
                             f'{what}: the short wording, the full text in title and aria-label')
                    c.clean(m, what)

# K10/K11 (owner Desktop 2026-11-23, Dev 47a2dcb): the owner's report page, as the sample binds it: the Card grid (no
# Tile map), title on, corner brackets, measure "KW Value $" in "$#,0.00" with Revenue = 1.5E+308 and Pipeline = 1,234.5.
# Labels and the other values are the ones Desktop drew. K07 asserted the Card grid's text only; Desktop drew it cut.
OWNER_OBJECTS = {'titleSettings': {'showTitle': True, 'titleText': 'CODEX KPI WALL', 'titleAlign': 'center'},
                 'kpiWall': {'accentStyle': 'cornerBracket'}, 'cardSignature': {'show': False}}
OWNER_ROWS = [{'cardLabel': k, 'value': v} for k, v in (('Revenue', 1.5e308), ('Pipeline', 1234.5), ('New Logos', 41),
              ('Active Customers', 8342), ('On-Time Delivery', 94), ('Support Tickets Closed', 187))]
VALS_JS = r"""
() => Array.from(document.querySelectorAll('.kw-card .kw-val')).map(e => ({ text: e.textContent,
  cut: e.scrollWidth > e.clientWidth + 0.5, px: parseFloat(getComputedStyle(e).fontSize) }))
"""


@case('K10', 'A Card grid number is never ellipsized: the owner\'s page (Card grid, "$#,0.00", 1.5E+308) at 600x500, 560x500, 760x400 and 400x250, Value Format Text and Model format, light/dark: every headline whole; 1.5E+308 prints "$1.50E+308" (Text) or its exponent form (Model format) with the exponent whole, at 16px or larger; "$1,234.50" and the other values keep their text and the stylesheet\'s 42px; the tooltip keeps the full value')
def k10(s, c):
    for mode in ('text', 'auto'):
        for theme in ('light', 'dark'):
            # 560x500: the harness's fallback face is narrower than Desktop's Segoe UI Bold, so the owner's 600x500 cut
            # ($1.50E+3…) shows here a few pixels narrower (base: 224px of text in a 213px box).
            for vp in ((600, 500), (560, 500), (760, 400), (400, 250)):
                what = f'{mode} {theme} {vp[0]}x{vp[1]}'
                m = s.mount(OWNER_ROWS, dict(OWNER_OBJECTS, valueFormat={'valueFormatType': mode}), theme=theme, vp=vp,
                            formats={'value': '$#,0.00'})
                vals = m.js(VALS_JS)
                c.eq([v['text'] for v in vals[1:]], ['$1,234.50', '$41.00', '$8,342.00', '$94.00', '$187.00'], f'{what}: the values that fit keep their text')
                c.eq([v['px'] for v in vals[1:]], [42.0] * 5, f'{what}: the values that fit keep 42px')
                c.eq([v['text'] for v in vals if v['cut']], [], f'{what}: no headline ellipsized')
                c.true(vals and vals[0]['text'].endswith('E+308') and vals[0]['text'].startswith('$') and vals[0]['px'] >= 16,
                       f'{what}: Revenue prints a whole exponent at 16px or larger ({vals[0] if vals else None})')
                if mode == 'text':
                    c.eq(vals[0]['text'], '$1.50E+308', f'{what}: Revenue text')
                m.act('.kw-card', 0, 'focus')
                items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])) if m.rx()['tooltipShows'] else {}
                # The tooltip prints the headline's format (certified rule): the exponent under Text, every digit under
                # Model format ($150,000,... 309 digits .00); either way the whole value, never an ellipsis.
                c.true(any('E+308' in str(v) or (str(v).startswith('$150,000,000') and len(re.sub(r'[^0-9]', '', str(v))) >= 309
                                                 and '…' not in str(v)) for v in items.values()),
                       f'{what}: the tooltip carries the full value ({str(items)[:120]})')
                c.clean(m, what)


GRID_SMALL_JS = r"""
() => { const root = document.querySelector('.codex-visual-root'), box = document.querySelector('.kw-map-state');
  const out = { rootScrolls: root.scrollWidth > root.clientWidth + 0.5 || root.scrollHeight > root.clientHeight + 0.5,
                cards: document.querySelectorAll('.kw-card').length, state: null };
  const first = document.querySelector('.kw-grid > *');
  if (first) { const r = first.getBoundingClientRect(), q = root.getBoundingClientRect();
    out.firstWhole = r.right <= q.left + root.clientWidth + 0.5 && r.bottom <= q.top + root.clientHeight + 0.5; }
  if (box) { const b = box.getBoundingClientRect(), cs = getComputedStyle(box);
    const content = [b.left + parseFloat(cs.paddingLeft), b.top + parseFloat(cs.paddingTop), b.right - parseFloat(cs.paddingRight), b.bottom - parseFloat(cs.paddingBottom)];
    const lines = []; for (const el of box.children) { const rg = document.createRange(); rg.selectNodeContents(el);
      for (const r of rg.getClientRects()) if (r.width > 0.5) lines.push([r.left, r.top, r.right, r.bottom, parseFloat(getComputedStyle(el).fontSize)]); }
    out.state = { texts: Array.from(box.children).map(e => e.textContent), title: box.getAttribute('title'), role: box.getAttribute('role'),
      outside: lines.filter(l => l[0] < content[0] - 0.5 || l[1] < content[1] - 0.5 || l[2] > content[2] + 0.5 || l[3] > content[3] + 0.5).length,
      minPx: Math.min(...lines.map(l => l[4])), boxScrolls: box.scrollHeight > box.clientHeight + 1 }; }
  return out; }
"""


@case('K11', 'The Card grid below one whole card states it is too small and never scrolls: the owner\'s page (Card grid, title on and off) at 160x100, 120x80 and 200x120, light/dark/hc: no card, the root does not scroll, the message from resources (the short wording with the full text in title and screen-reader name where the full one does not fit) inside the box at 8px or larger, nothing to scroll; at 400x250 and 600x500 the grid draws with its first card whole and scrolls as before')
def k11(s, c):
    full, short = S('Grid_State_TooSmall'), S('Grid_State_TooSmallShort')
    for title in (True, False):
        objects = dict(OWNER_OBJECTS, valueFormat={'valueFormatType': 'text'})
        if not title:
            objects = dict(objects, titleSettings={'showTitle': False})
        for theme in ('light', 'dark', 'hc'):
            for vp in ((160, 100), (120, 80), (200, 120), (400, 250), (600, 500)):
                what = f'title={int(title)} {theme} {vp[0]}x{vp[1]}'
                m = s.mount(OWNER_ROWS, objects, theme=theme, vp=vp, formats={'value': '$#,0.00'})
                g = m.js(GRID_SMALL_JS)
                if vp[0] >= 400:
                    c.eq((g['state'], g['cards'] > 0, g.get('firstWhole')), (None, True, True), f'{what}: the grid draws, first card whole')
                else:
                    st = g['state']
                    c.true(st is not None and g['cards'] == 0 and not g['rootScrolls'], f'{what}: the too-small state, no card, the root does not scroll ({g})')
                    if st:
                        c.true(st['texts'] in ([full], [short]) and st['role'] == 'status', f'{what}: the message from resources ({st["texts"]})')
                        if st['texts'] == [short]:
                            c.eq(st['title'], full, f'{what}: short wording carries the full text in its title')
                        c.eq((st['outside'], st['boxScrolls']), (0, False), f'{what}: every line inside the box, nothing to scroll')
                        c.true(st['minPx'] >= 8, f'{what}: 8px or larger ({st["minPx"]})')
                c.clean(m, what)
    # desk8: Content padding 32 at the too-small sizes: the padding gives way before the message is cut (at 160x100
    # the first line was cut at the top of its box); the message stays whole and inside the box, nothing scrolls.
    for theme in ('light', 'dark', 'hc'):
        for vp in ((160, 100), (120, 80), (200, 120)):
            what = f'padding 32 {theme} {vp[0]}x{vp[1]}'
            objects = dict(OWNER_OBJECTS, valueFormat={'valueFormatType': 'text'}, **pad(32, 32, 32, 32))
            m = s.mount(OWNER_ROWS, objects, theme=theme, vp=vp, formats={'value': '$#,0.00'})
            g = m.js(GRID_SMALL_JS)
            st = g['state']
            c.true(st is not None and g['cards'] == 0 and not g['rootScrolls'], f'{what}: the too-small state, the root does not scroll ({g})')
            if st:
                c.eq((st['outside'], st['boxScrolls']), (0, False), f'{what}: every line inside the box, nothing to scroll')
                c.true(st['minPx'] >= 8, f'{what}: 8px or larger ({st["minPx"]})')
            c.clean(m, what)


GEOM_JS = r"""
() => { const m = document.querySelector('.kw-map'), root = document.querySelector('.codex-visual-root');
  return { mapScroll: m.scrollWidth, rootOver: root.scrollWidth - root.clientWidth, scroll: m.classList.contains('kw-map-scroll'),
           widths: Array.from(m.querySelectorAll('.kw-tile')).map(t => Math.round(t.getBoundingClientRect().width)),
           cut: Array.from(document.querySelectorAll('.kw-cut')).map(e => [e.textContent, e.title]) }; }
"""


@case('S12', 'A 1e308 value never widens a tile or the map: abbreviated with its format kept, full value in the tooltip; long text ellipsises with a title')
def s12(s, c):
    def rows(v, t=None):
        out = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 5}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': v},
               {'cardLabel': 'VIC', 'timeAxis': 1, 'value': 2}, {'cardLabel': 'VIC', 'timeAxis': 2, 'value': 3}]
        if t is not None:
            for r in out:
                r['target'] = t
        return out
    for L in 'ABC':
        for vp in ('wide', (360, 520), (240, 520)):
            what = f'{L} {vp}'
            # Against an ordinary value of similar printed width (12,345,678 vs 1.00E308).
            base = s.mount(rows(12345678), tile(STYLE[L]), vp=vp, types=NUM, formats=FMT).js(GEOM_JS)
            m = s.mount(rows(1e308), tile(STYLE[L]), vp=vp, types=NUM, formats=FMT)
            g = m.js(GEOM_JS)
            c.true(g['mapScroll'] <= base['mapScroll'] and all(w <= bw for w, bw in zip(g['widths'], base['widths'])) and g['rootOver'] == 0
                   and (base['scroll'] or not g['scroll']), f'{what}: 1e308 is no wider than an ordinary value ({g} vs {base})')
            sa = {t['aria'].split(',')[0]: t for t in m.tiles()}['SA']
            c.eq(sa['val'], '+1.00E308' if L == 'A' else '1.00E308', f'{what}: abbreviated headline')
            if L == 'B':
                c.eq(sa['pill'], '\u25b2 1.00E308', f'{what}: abbreviated change pill')
            m.act('.kw-tile', [t['aria'].split(',')[0] for t in m.tiles()].index('SA'), 'focus')
            items = dict(map(tuple, m.rx()['tooltipShows'][-1]['items']))
            c.eq((items.get('Value', '').replace(',', '')[:4], len(items.get('Value', '').replace(',', ''))), ('1000', 309),
                 f'{what}: the tooltip keeps the full 309-digit value')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)
    # The format's own sign, symbol, brackets and suffix survive the abbreviation.
    for fmt, v, want in (('$#,0.00;-$#,0.00', 1e308, '$1.00E308'), ('#,##0;(#,##0)', -1.234e20, '(1.23E20)'), ('0.0%', 1e300, '1.00E302%')):
        m = s.mount(rows(v), tile('wallCards'), types=NUM, formats={'value': fmt})
        c.eq({t['aria'].split(',')[0]: t for t in m.tiles()}['SA']['val'], want, f'{fmt}: {want}')
        c.clean(m, fmt)
    # B's target text is abbreviated the same way.
    m = s.mount(rows(5, 1e308), tile('wallCards'), types=NUM, formats=FMT)
    sub = {t['aria'].split(',')[0]: t for t in m.tiles()}['SA']['sub']
    c.eq(sub, S('TileMap_Target_To', target='1.00E308'), 'B target text abbreviated')
    c.clean(m)
    # A long text value: ellipsis inside the tile, the full text in its title and the tooltip; no findings.
    long = 'Awaiting regional reconciliation from the field office'
    trows = [{'cardLabel': 'SA', 'timeAxis': 1, 'value': 'OK'}, {'cardLabel': 'SA', 'timeAxis': 2, 'value': long},
             {'cardLabel': 'VIC', 'timeAxis': 2, 'value': 'OK'}]
    for L in 'ABC':
        for vp in ('wide', (360, 520)):
            m = s.mount(trows, dict(tile(STYLE[L]), valueFormat={'valueFormatType': 'text'}), vp=vp, types=NUM)
            g = m.js(GEOM_JS)
            what = f'{L} text {vp}'
            c.eq(g['cut'], [[long, long]], f'{what}: the long text ellipsises with its full text as the title')
            c.true(max(g['widths']) <= 240, f'{what}: no tile wider than the cap ({g["widths"]})')
            m.act('.kw-tile', [t['aria'].split(',')[0] for t in m.tiles()].index('SA'), 'focus')
            c.eq(dict(map(tuple, m.rx()['tooltipShows'][-1]['items'])).get('Value'), long, f'{what}: tooltip has the full text')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)


TYPE_JS = r"""
() => { const m = document.querySelector('.kw-map'), out = [];
  const w = document.createTreeWalker(m, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { if (!n.textContent.trim()) continue; const e = n.parentElement;
    if (!e.getClientRects().length) continue; out.push([n.textContent.trim(), parseFloat(getComputedStyle(e).fontSize)]); }
  return { compact: m.classList.contains('kw-map-compact'), small: out.filter(f => f[1] < 10.5), n: out.length }; }
"""

FIT80_JS = r"""
(code) => { const t = Array.from(document.querySelectorAll('.kw-map .kw-tile')).find(e => e.getAttribute('aria-label').startsWith(code + ','));
  const cs = getComputedStyle(t), tr = t.getBoundingClientRect();
  const lo = tr.left + parseFloat(cs.borderLeftWidth) + parseFloat(cs.paddingLeft), hi = tr.right - parseFloat(cs.borderRightWidth) - parseFloat(cs.paddingRight);
  const box = sel => { const e = t.querySelector(sel); if (!e) return null; const r = document.createRange(); r.selectNodeContents(e);
    const b = r.getBoundingClientRect(), o = e.getBoundingClientRect();
    return { text: e.textContent, inside: b.left >= lo - 0.5 && b.right <= hi + 0.5 && o.left >= lo - 0.5 && o.right <= hi + 0.5,
             cut: e.scrollWidth > e.clientWidth + 1 || e.classList.contains('kw-cut'), px: parseFloat(getComputedStyle(e).fontSize) }; };
  return { width: Math.round(tr.width), eye: box('.kw-tile-eye'), pill: box('.kw-tile-pill') }; }
"""

HEADB_JS = r"""
() => { const vals = Array.from(document.querySelectorAll('.kw-map .kw-tile-val-b:not(.kw-tile-nd)'));
  return vals.map(v => { const t = v.parentElement, cs = getComputedStyle(t), r = document.createRange(); r.selectNodeContents(v);
    return { px: parseFloat(getComputedStyle(v).fontSize), text: r.getBoundingClientRect().width,
             room: t.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight),
             fits: t.scrollHeight <= t.clientHeight + 1 }; }); }
"""


@case('S13', 'Compact type never below 10.5px; NSW and "▼ 437" fit an 80px compact tile; B\'s headline uses the room a wide tile has, one size for all')
def s13(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}']
        for theme in ('light', 'hc'):
            for vp in ('wide', (360, 520), (300, 520), (240, 520)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f.get('types', DATE))
                what = f'{L} {theme} {vp}'
                r = m.js(TYPE_JS)
                c.true(r['n'] > 0 and r['small'] == [], f'{what}: no tile text below 10.5px ({r["small"][:4]})')
                if vp == (360, 520):
                    c.true(r['compact'], f'{what}: compact at 360px')
                    g = m.js(FIT80_JS, 'NSW')
                    c.eq(g['width'], 80, f'{what}: the NSW tile is 80px wide')
                    c.true(g['eye']['text'] == 'NSW' and g['eye']['inside'] and not g['eye']['cut'] and g['eye']['px'] >= 10.5,
                           f'{what}: "NSW" fits inside the tile at >= 10.5px ({g["eye"]})')
                    if L == 'B':
                        c.true(g['pill']['text'] == '▼ 437' and g['pill']['inside'] and not g['pill']['cut'] and g['pill']['px'] >= 10.5,
                               f'{what}: "▼ 437" fits inside the tile at >= 10.5px ({g["pill"]})')
                c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
                c.clean(m, what)
    # B's headline grows on a wide map, by one shared size, never past the room or 32px.
    f = fx['tile-b']
    grown = {}
    for vp in ('wide', (1400, 700), (760, 560)):
        m = s.mount(f['rows'], f['objects'], vp=vp, formats=f['formats'], types=f.get('types', DATE))
        h = m.js(HEADB_JS)
        what = f'B {vp}'
        sizes = {v['px'] for v in h}
        c.eq(len(sizes), 1, f'{what}: every headline one size ({sizes})')
        px = sizes.pop()
        grown[vp] = px
        c.true(21 <= px <= 32, f'{what}: headline between 21px and 32px ({px})')
        c.true(all(v['text'] <= v['room'] + 0.5 and v['fits'] for v in h), f'{what}: every headline inside its tile, nothing clipped ({h})')
        c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
        c.clean(m, what)
    c.true(grown['wide'] > 21, f'B wide: the headline grows ({grown["wide"]}px)')
    # A long headline: the room, not the 32px cap, sets the shared size.
    big = [{'cardLabel': k, 'timeAxis': t, 'value': v * t} for k, v in (('NSW', 98765432109), ('VIC', 4), ('QLD', 7)) for t in (1, 2)]
    m = s.mount(big, tile('wallCards'), types=NUM, formats=FMT)
    h = m.js(HEADB_JS)
    px = {v['px'] for v in h}
    c.true(len(px) == 1 and 21 < min(px) < 32 and all(v['text'] <= v['room'] + 0.5 for v in h),
           f'B long headline wide: one size between 21 and 32px, inside the room ({h})')
    grown['long wide'] = min(px)
    c.eq(m.js(CHECK_JS, [])['findings'], [], 'B long headline: overlap findings')
    c.clean(m, 'long headline')
    # An author's own Value font size is kept exactly.
    m = s.mount(f['rows'], dict(f['objects'], valueStyle={'fontSize': 18}), formats=f['formats'], types=f.get('types', DATE))
    c.eq({v['px'] for v in m.js(HEADB_JS)}, {18}, 'B wide with Value font size 18: kept')
    c.clean(m, 'author size')
    c.notes.append('S13 B headline px: ' + ', '.join(f'{k}={v}' for k, v in grown.items()))


ALIGN_JS = r"""
() => { const m = document.querySelector('.kw-map'), cs = getComputedStyle(m), mr = m.getBoundingClientRect();
  const tops = Array.from(m.querySelectorAll('.kw-tile')).map(t => t.getBoundingClientRect().top);
  const bottoms = Array.from(m.querySelectorAll('.kw-tile')).map(t => t.getBoundingClientRect().bottom);
  return { align: cs.alignContent, gapTop: Math.min(...tops) - mr.top - parseFloat(cs.paddingTop) - parseFloat(cs.borderTopWidth),
           gapBottom: mr.bottom - parseFloat(cs.paddingBottom) - parseFloat(cs.borderBottomWidth) - Math.max(...bottoms) }; }
"""


@case('S14', 'C: the latest column\'s floor tick is 3px (history 1.5px), so a latest 0 reads apart from a small one; B renders "Target 0"; static B top-aligns')
def s14(s, c):
    def rows(latest):
        return [{'cardLabel': k, 'timeAxis': t, 'value': v} for k, vs in (('NSW', (9000, 8000, 10000)), ('SA', (3, 2, latest)), ('WA', (-4, 5, 1)))
                for t, v in zip((1, 2, 3), vs)]
    for theme in ('light', 'hc'):
        for latest in (0, 1, -1):
            m = s.mount(rows(latest), tile('sharedColumns'), theme=theme, types=NUM, formats=FMT)
            f = {x['code']: x for x in m.js(FLOOR_JS)}
            what = f'{theme} SA latest {latest}'
            widths = sorted(w for d, ink, w, ve in f['SA']['floors'] for _ in re.findall(r'M', d))
            c.eq(widths, ['1.5', '1.5'] if latest == 0 else ['1.5', '1.5', '3'], f'{what}: history ticks 1.5px; the latest {"none" if latest == 0 else "3px"}')
            c.eq(sorted(w for d, ink, w, ve in f['WA']['floors'] for _ in re.findall(r'M', d)), ['1.5', '1.5', '3'], f'{what}: WA latest 3px')
            c.clean(m, what)
    fx = render.load_fixtures('fixtures_tile.json')
    f = fx['tile-b-zero-target']
    for theme in ('light', 'dark', 'hc'):
        m = s.mount(f['rows'], f['objects'], theme=theme, formats=f['formats'], types=f['types'])
        subs = {t['aria'].split(',')[0]: t['sub'] for t in m.tiles()}
        c.eq((subs['NSW'], subs['TAS']), (S('TileMap_Target_Zero', target='0'),) * 2, f'{theme}: NSW and TAS render "Target 0"')
        c.true(subs['QLD'] and subs['QLD'] != S('TileMap_Target_Zero', target='0'), f'{theme}: QLD keeps its own target text ({subs["QLD"]})')
        c.eq(m.js(CHECK_JS, [])['findings'], [], f'{theme} zero target: overlap findings')
        c.clean(m, f'{theme} zero target')
    for name, want in (('tile-b-static', 'start'),):  # static A: S16 (T1)
        f = fx[name]
        for vp in ('wide', 'narrow'):
            m = s.mount(f['rows'], f['objects'], vp=vp, formats=f['formats'])
            a = m.js(ALIGN_JS)
            what = f'{name} {vp}'
            c.eq(a['align'], want, f'{what}: align-content')
            if want == 'start':
                c.true(abs(a['gapTop']) <= 0.5 and a['gapBottom'] > 0, f'{what}: tiles sit at the top, the spare space below ({a})')
            else:
                c.true(abs(a['gapTop'] - a['gapBottom']) <= 1, f'{what}: tiles centred ({a})')
            c.clean(m, what)


ESC_AT_JS = r"""
(where) => { if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  const el = where === 'body' ? document.body : document.querySelector(where);
  const e = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }); el.dispatchEvent(e);
  return { consumed: e.defaultPrevented, focusInRoot: document.querySelector('.codex-visual-root').contains(document.activeElement),
           selected: KW.instances.host.visual.selectedIds.length }; }
"""


@case('S15', 'Escape with focus outside the visual root closes a pointer tooltip; then clears the tile selection; else goes to the host; Card grid unchanged')
def s15(s, c):
    rows = style_rows()
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=FMT)
        rx = lambda: (len(m.rx()['tooltipHides']), m.rx()['clearCalls'])
        c.eq(m.js(HOVER_JS, ['NSW', 0.5])['shown'], 1, f'{L}: pointer tooltip open')
        h0, k0 = rx()
        e = m.js(ESC_AT_JS, 'body')
        c.eq((e['consumed'], e['focusInRoot']), (True, False), f'{L}: Escape on the body (focus outside the root) is consumed ({e})')
        c.eq(rx(), (h0 + 1, k0), f'{L}: exactly one immediate hide, no selection call')
        c.eq((m.rx()['tooltipHides'] or [None])[-1], {'immediately': True}, f'{L}: the hide is immediate')
        e = m.js(ESC_AT_JS, 'body')
        c.eq((e['consumed'], rx()), (False, (h0 + 1, k0)), f'{L}: nothing open, nothing selected: Escape goes to the host')
        # Tooltip and selection: tooltip first, then the selection, then the host.
        order = [t['aria'].split(',')[0] for t in m.tiles()]
        m.act('.kw-tile', order.index('VIC'), 'click')
        c.eq(KW_SEL(m), 1, f'{L}: VIC selected')
        m.js(HOVER_JS, ['NSW', 0.5])
        h1, k1 = rx()
        e1 = m.js(ESC_AT_JS, 'body')
        c.eq((e1['consumed'], e1['selected'], rx()), (True, 1, (h1 + 1, k1)), f'{L}: first Escape closes the tooltip only')
        e2 = m.js(ESC_AT_JS, 'body')
        c.eq((e2['consumed'], e2['selected'], rx()), (True, 0, (h1 + 1, k1 + 1)), f'{L}: second Escape clears the selection')
        c.eq(m.js("() => Array.from(document.querySelectorAll('.kw-tile')).filter(t => t.getAttribute('aria-pressed') === 'true' || t.style.opacity === '0.55').length"), 0, f'{L}: no tile ring or dimming after the clear')
        e3 = m.js(ESC_AT_JS, 'body')
        c.eq((e3['consumed'], rx()), (False, (h1 + 1, k1 + 1)), f'{L}: third Escape goes to the host')
        # Focus on a tile: one Escape, one hide (the document listener does not double up).
        m.js(HOVER_JS, ['NSW', 0.5])
        h2, _ = rx()
        m.act('.kw-tile', order.index('NSW'), 'focus')
        esc = m.act('.kw-tile', order.index('NSW'), 'key', {'key': 'Escape'})
        c.eq((esc, rx()[0] - h2 >= 1, len([x for x in m.rx()['tooltipHides'][h2:] if x == {'immediately': True}])), (True, True, 1),
             f'{L}: Escape on a focused tile is consumed with one immediate hide')
        c.clean(m, L)
    # A redraw replaces the listener (cardEvents signal): one hide per Escape after several updates.
    m = s.mount(rows, tile('signedTrend'), types=DATE, formats=FMT)
    for _ in range(3):
        m.update({'rows': rows})
    m.js(HOVER_JS, ['NSW', 0.5])
    h = len(m.rx()['tooltipHides'])
    c.eq((m.js(ESC_AT_JS, 'body')['consumed'], len(m.rx()['tooltipHides']) - h), (True, 1), 'after 3 updates: one listener, one hide')
    c.clean(m, 'updates')
    # Card grid (legacy): Escape is never consumed and never clears its selection.
    m = s.mount([{'cardLabel': k, 'value': v} for k, v in (('NSW', 1), ('VIC', 2))], {'tileMap': {'mode': 'grid'}}, formats=FMT)
    m.act('.kw-card', 0, 'click')
    k = m.rx()['clearCalls']
    sel = KW_SEL(m)
    e = m.js(ESC_AT_JS, 'body')
    c.eq((e['consumed'], e['selected'], m.rx()['clearCalls']), (False, sel, k), f'Card grid: Escape not consumed, selection kept ({sel} selected)')
    c.true(sel == 1, f'Card grid: a card was selected for the check ({sel})')
    c.clean(m, 'grid')


FIRSTROW_JS = r"""
() => { const m = document.querySelector('.kw-map'), mr = m.getBoundingClientRect(), cs = getComputedStyle(m);
  const tops = Array.from(m.querySelectorAll('.kw-tile')).map(t => t.getBoundingClientRect().top - mr.top);
  return { top: Math.round(Math.min(...tops) * 100) / 100, align: cs.alignContent, pad: parseFloat(cs.paddingTop) }; }
"""


@case('S16', 'Static maps (no Time axis) A, B and C all sit at the top: the first tile row starts at the same offset, the map padding, light and HC (T1)')
def s16(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    got = {}
    for vp, want in (('wide', 14.0), ('narrow', 8.0)):
        for theme in ('light', 'hc'):
            for L in 'ABC':
                f = fx[f'tile-{L.lower()}-static']
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'])
                r = m.js(FIRSTROW_JS)
                got[(vp, theme, L)] = r['top']
                c.eq(r['top'], want, f'{L} {theme} {vp}: first tile row {want}px below the map top ({r})')
                c.clean(m, f'{L} {theme} {vp}')
    c.notes.append('S16 first-row offsets: ' + ', '.join(f'{k[0]}/{k[1]}/{k[2]}={v}' for k, v in got.items()))


DUPGEO_JS = r"""
() => Array.from(document.querySelectorAll('.kw-map-overflow-row .kw-tile')).map(t => {
  const tr = t.getBoundingClientRect(), q = s => t.querySelector(s);
  const text = e => { if (!e) return null; const r = document.createRange(); r.selectNodeContents(e); const b = r.getBoundingClientRect();
    return { top: b.top - tr.top, bottom: b.bottom - tr.top }; };
  const box = e => e ? { top: e.getBoundingClientRect().top - tr.top, bottom: e.getBoundingClientRect().bottom - tr.top } : null;
  const eye = q('.kw-tile-eye'), dup = q('.kw-tile-dup'), val = q('.kw-tile-val'), dot = q('.kw-tile-dot');
  return { code: eye.textContent, dupText: dup ? dup.textContent : null, eyeText: text(eye), eyeBox: box(eye), dup: text(dup), dupBox: box(dup),
           val: text(val), valBox: box(val), dot: box(dot), dupCut: dup ? dup.scrollWidth > dup.clientWidth + 1 : null }; })
"""


@case('S17', 'Overflow duplicate tile, A/B/C: the "Duplicate of" tag sits directly under the label with no blank band, above the headline, on the row baseline (T2 for B, W7 for A/C); split words still flagged')
def s17(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    r2 = lambda v: round(v, 2)
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}-overflow']
        # 1024x900: the overflow row at normal size (at 1024x560 it no longer fits the height, so tiles go compact, Z1).
        for vp in ('wide', 'narrow', (240, 560), (1024, 900)):
            m = s.mount(f['rows'], f['objects'], vp=vp, formats=f['formats'], types=f.get('types', DATE))
            g = m.js(DUPGEO_JS)
            compact = m.js("() => document.querySelector('.kw-map').classList.contains('kw-map-compact')")
            what = f'{L} {vp}'
            dups = [t for t in g if t['dupText']]
            c.eq([t['dupText'] for t in dups], [S('TileMap_Duplicate', code='NSW')], f'{what}: one duplicate tile')
            if not dups:
                continue
            d = dups[0]
            # Every style (T2 for B, W7 for A/C): label text, then the tag, then the headline.
            c.true(d['eyeText']['bottom'] <= d['dup']['top'] + 0.5 and d['dup']['bottom'] <= d['val']['top'] + 0.5,
                   f'{what}: label, then tag, then headline ({d})')
            # No blank band: the tag box starts where the one-line label box ends (0px), one label line tall, unclipped.
            c.eq(r2(d['dupBox']['top'] - d['eyeBox']['bottom']), 0.0, f'{what}: tag directly under the label box ({d})')
            c.eq(r2(d['dupBox']['bottom'] - d['dupBox']['top']), r2(d['eyeBox']['bottom'] - d['eyeBox']['top']), f'{what}: tag one label line tall')
            c.eq(d['dupCut'], False, f'{what}: the tag fits unclipped')
            # Every overflow headline (duplicate or not) shares one top within a row.
            rows = {}
            for t in g:
                rows.setdefault(round(t['eyeBox']['top']), []).append(t['valBox']['top'])
            for top, vt in rows.items():
                c.true(max(vt) - min(vt) <= 0.5, f'{what}: headlines on one line ({vt})')
            if L == 'B':
                # The headline follows the tag box by the tile gap (4px; compact 2px).
                gap = 2.0 if compact else 4.0
                if vp == (1024, 900):
                    c.eq(compact, False, f'{what}: normal tiles at 1024x900')
                c.eq(r2(d['valBox']['top'] - d['dupBox']['bottom']), gap, f'{what}: headline {gap}px under the tag ({d})')
                for t in g:
                    if t['dot']:
                        c.true(t['dot']['bottom'] <= t['eyeBox']['bottom'] + 0.5 and t['dot']['top'] >= t['eyeBox']['top'] - 0.5,
                               f'{what} {t["code"]!r}: the dot sits on the label line, no band of its own ({t["dot"]} vs {t["eyeBox"]})')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)
    # The overlap check still flags a word genuinely broken across two lines (its per-line dedupe, T2).
    f = fx['tile-b-overflow']
    m = s.mount(f['rows'], f['objects'], vp='narrow', formats=f['formats'], types=f.get('types', DATE))
    m.js("() => { const d = document.createElement('div'); d.textContent = 'Supercalifragilistic'; d.style.cssText = 'width:40px;word-break:break-all;font-size:11px';"
         " document.querySelector('.kw-map-overflow-row .kw-tile').appendChild(d); }")
    found = [x for x in m.js(CHECK_JS, [])['findings'] if x.startswith('word split across lines: "Supercalifragilistic"')]
    c.eq(len(found), 1, f'a broken word is still a finding ({found})')


# The vertical-fit rule for every style (#1138 Z1): the visual's root never scrolls; notices (top), the key line
# (bottom) and a state screen are fully inside it; when the tiles do not fit, the map region (.kw-map-body) is the
# only vertical scroller, and only once the tiles are compact. Every tile stays reachable in that scroller.
ZFIT_JS = r"""
() => { const root = document.querySelector('.codex-visual-root'), rr = root.getBoundingClientRect();
  const top = rr.top, bottom = rr.top + root.clientHeight;
  const box = el => { const b = el.getBoundingClientRect();
    return { text: el.textContent, top: +(b.top - top).toFixed(1), bottom: +(b.bottom - top).toFixed(1),
             inside: b.height > 0 && b.top >= top - 0.5 && b.bottom <= bottom + 0.5, clipped: el.scrollWidth > el.clientWidth + 1 }; };
  const all = sel => Array.from(document.querySelectorAll(sel));
  const body = document.querySelector('.kw-map-body'), map = document.querySelector('.kw-map');
  const bb = body ? body.getBoundingClientRect() : null;
  const scrolls = !!body && body.scrollHeight > body.clientHeight + 1;
  const viewBottom = Math.min(bottom, bb ? bb.top + body.clientHeight : bottom);
  const name = t => (t.getAttribute('aria-label') || '').split(':')[0];
  const tiles = all('.kw-tile');
  // At rest (scrollTop 0), with no map scroller, no tile may end below the visible map region.
  const tilesOut = scrolls ? [] : tiles.filter(t => t.getBoundingClientRect().bottom > viewBottom + 0.5).map(name);
  // In the scroller every tile is reachable: inside its content height, and inside its width.
  const unreachable = !body ? [] : tiles.filter(t => { const b = t.getBoundingClientRect();
    // Content coordinates start inside the region's top border (3px reserved since #1138 U3).
    return b.bottom - bb.top - body.clientTop + body.scrollTop > body.scrollHeight + 0.5 || b.left < bb.left - 0.5 || b.right > bb.right + 0.5 && !t.closest('.kw-map-scroll'); }).map(name);
  // The summary line of a capped box (#1138 round 8 W1) is not one of the notices.
  const notices = all('.kw-map-notice:not(.kw-map-notice-summary)').map(box), keys = all('.kw-map-key-line').map(box), nbox = document.querySelector('.kw-map-notices');
  const hb = document.querySelector('.kw-map .kw-tile-val-b:not(.kw-tile-nd)');
  return { content: root.scrollHeight, viewport: root.clientHeight, contentW: root.scrollWidth, viewportW: root.clientWidth,
           notices, keys, state: all('.kw-map-state-title, .kw-map-state-body').map(box),
           // The notices box (capped to whole lines when the map needs the room, #1138 V1) ends above the map region.
           order: !body || ((nbox ? +(nbox.getBoundingClientRect().bottom - top).toFixed(1) : -1e9) <= +(bb.top - top).toFixed(1) + 0.5
                  && (keys.length ? keys[0].top : 1e9) >= +(bb.bottom - top).toFixed(1) - 0.5),
           body: body ? { scrolls, overflowY: getComputedStyle(body).overflowY, h: body.clientHeight, content: body.scrollHeight } : null,
           compact: !!map && map.classList.contains('kw-map-compact'), tilesOut, unreachable,
           headPx: hb ? parseFloat(getComputedStyle(hb).fontSize) : null }; }
"""


def fits(c, r, what):
    """Assert the Z1 vertical-fit rule on a ZFIT_JS result."""
    c.true(r['content'] <= r['viewport'], f'{what}: content {r["content"]}px fits the {r["viewport"]}px visual (the root never scrolls)')
    c.true(r['contentW'] <= r['viewportW'], f'{what}: content {r["contentW"]}px wide fits the {r["viewportW"]}px visual')
    for kind in ('notices', 'keys', 'state'):
        bad = [x for x in r[kind] if not x['inside'] or x['clipped']]
        c.eq(bad, [], f'{what}: every {kind} line fully inside the visual, never clipped')
    c.true(r['order'], f'{what}: notices above the map region, key line below it ({r["notices"][-1:]} / {r["keys"][:1]} / {r["body"]})')
    c.eq(r['tilesOut'], [], f'{what}: no tile cut at the bottom of the visible map region')
    c.eq(r['unreachable'], [], f'{what}: every tile reachable in the map region')
    if r['body'] and r['body']['scrolls']:
        c.true(r['compact'], f'{what}: the map region scrolls only after the tiles are compact ({r["body"]})')
        c.true(r['body']['overflowY'] in ('auto', 'scroll'), f'{what}: the map region is the vertical scroller ({r["body"]})')


@case('W01', 'B wide: automatic headline growth never pushes content past the visual: the root never scrolls, the key line and every tile fully inside or reachable in the map region (with-Target fixture, light/dark/hc); growth kept where it fits; the overflow row fits too (W1, Z1)')
def w01(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = {}
    for name in ('tile-b-target', 'tile-b', 'tile-b-bound', 'tile-b-highlight', 'tile-b-long', 'tile-b-overflow'):
        f = fx[name]
        extra = dict(**({'highlight': True} if f.get('highlight') else {}))
        for theme in ('light', 'dark', 'hc'):
            m = s.mount(f['rows'], f['objects'], theme=theme, vp='wide', formats=f['formats'], types=f.get('types', DATE), **extra)
            r = m.js(ZFIT_JS)
            what = f'{name} {theme} wide'
            seen[what] = (r['content'], r['viewport'], r['headPx'], r['body'] and r['body']['scrolls'])
            fits(c, r, what)
            if not r['compact']:
                c.true(r['headPx'] is not None and 21 <= r['headPx'] <= 32, f'{what}: headline between 21 and 32px ({r["headPx"]})')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)
        if name == 'tile-b-target':
            c.true(bool(m.js(ZFIT_JS)['keys']), f'{name}: the computed-change key line is drawn (the line W1 must keep in view)')
    # Growth is kept where the room exists (light tile-b at 1024x560 grows, S13).
    c.true(seen['tile-b light wide'][2] > 21, f'tile-b light wide: the headline still grows ({seen["tile-b light wide"]})')
    c.notes.append('W01 content/viewport/headPx/bodyScrolls: ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


@case('W02', 'A/B trends scale to their own data range: all-positive data spans the tile with no zero line; the dashed zero line only when zero is inside the range; the A key says "dashed line is zero" only when a tile draws one; C unchanged (W2)')
def w02(s, c):
    pos = series({'NSW': [1000, 3000, 2000], 'VIC': [4380, 1640, 1640]})
    mixed = series({'NSW': [-2, 6, 2], 'VIC': [1000, 3000, 2000]})
    # Literals: [1000, 3000, 2000] over [1000, 3000] is y 92/8/50; [4380, 1640, 1640] is 8/92/92;
    # [-2, 6, 2] over [-2, 6] is 92/8/50 with zero at 92 - 84 * 2/8 = 71.
    want = {'pos': {'NSW': ('M0 92L50 8L100 50', None), 'VIC': ('M0 8L50 92L100 92', None)},
            'mixed': {'NSW': ('M0 92L50 8L100 50', 'M0 71H100'), 'VIC': ('M0 92L50 8L100 50', None)}}
    for kind, rows in (('pos', pos), ('mixed', mixed)):
        for L in 'AB':
            for theme in ('light', 'hc'):
                m = s.mount(rows, tile(STYLE[L]), theme=theme, types=DATE, formats=FMT)
                t = m.tiles()
                what = f'{kind} {L} {theme}'
                for code, (line, zero) in want[kind].items():
                    c.eq((by_aria(t, code)['line'], by_aria(t, code)['zero']), (line, zero), f'{what} {code}: trend and zero line')
                keys = m.wall()['keys']
                if L == 'A':
                    c.eq(keys, [S('TileMap_Key_A' if kind == 'mixed' else 'TileMap_Key_A_NoZero')], f'{what}: key line')
                c.true(kind == 'mixed' or not any('dashed' in k for k in keys), f'{what}: no key mentions a dashed line no tile draws ({keys})')
                c.agree(m.model(), ref.build(rows, 'date'), what)
                c.clean(m, what)
    # Shared-scale columns are unchanged: one symmetric scale and a solid zero line on every tile.
    m = s.mount(pos, tile('sharedColumns'), types=DATE, formats=FMT)
    zs = m.js("() => Array.from(document.querySelectorAll('.kw-tile')).map(t => { const z = t.querySelector('.kw-cols-zero'); return z ? z.getAttribute('d') : null; })")
    c.eq(zs, ['M0 50H100'] * 2, 'C: the zero line stays at the centre on every tile')
    c.eq(m.wall()['keys'], [S('TileMap_Key_C', M=thousands(4380))], 'C: key unchanged')
    c.clean(m, 'C')
    # The guide's all-positive orders (tile-b-target): every B trend spans the tile (8..92), none draws a zero line.
    f = render.load_fixtures('fixtures_tile.json')['tile-b-target']
    for L in 'AB':
        m = s.mount(f['rows'], tile(STYLE[L], directionLogic='upIsGood'), formats=f['formats'], types=f.get('types', DATE))
        for t in m.tiles():
            ys = [float(v) for v in re.findall(r'[ML][-\d.]+ ([-\d.]+)', t['line'] or '')]
            c.true(ys and min(ys) == 8 and max(ys) == 92, f'tile-b-target {L} {t["aria"].split(":")[0]}: trend spans 8..92 ({t["line"]})')
            c.eq(t['zero'], None, f'tile-b-target {L} {t["aria"].split(":")[0]}: no zero line for all-positive data')
        if L == 'A':
            c.eq(m.wall()['keys'], [S('TileMap_Key_A_NoZero')], 'tile-b-target A: key makes no zero-line claim')
        c.clean(m, f'tile-b-target {L}')


PANE_NAMES_JS = r"""
() => { const m = KW.instances.host.visual.getFormattingModel(), out = { cards: {}, tileSlices: {} };
  for (const c of m.cards || []) { out.cards[c.uid] = c.displayName;
    if (String(c.uid || '').startsWith('tileMap')) for (const g of c.groups || []) for (const s of g.slices || []) out.tileSlices[s.uid] = s.displayName; }
  return out; }
"""


@case('W03', 'Format pane: the Tile map dropdown reads "Display as", never the Layout card\'s own name; the mismatch state names it (W3)')
def w03(s, c):
    f = render.load_fixtures('fixtures_tile.json')['tile-a']
    m = s.mount(f['rows'], f['objects'], formats=f['formats'], types=f.get('types', DATE))
    p = m.js(PANE_NAMES_JS)
    mode = [v for k, v in p['tileSlices'].items() if 'mode' in k]
    c.eq(mode, ['Display as'], f'Tile map mode slice display name ({p["tileSlices"]})')
    layout = [v for k, v in p['cards'].items() if str(k).startswith('layout')]
    c.eq(layout, ['Layout'], f'the Layout card keeps its name ({p["cards"]})')
    c.true(not set(mode) & set(layout), 'no two pane controls share the name "Layout"')
    c.clean(m)
    st = render.load_fixtures('fixtures_tile.json')['tile-state-mismatch']
    m = s.mount(st['rows'], st['objects'], formats=st.get('formats'), types=st.get('types', DATE))
    body = m.wall()['state']
    c.eq(body, [S('TileMap_State_Mismatch')], 'mismatch state text')
    c.true(bool(body) and 'Tile map > Display as' in body[0], f'mismatch state names the renamed control ({body})')
    c.clean(m, 'mismatch')


@case('W05', 'Screen-reader name says the code once: a label equal to the code reads "NSW, New South Wales", a full name or an alias keeps its title, A/B/C (W5)')
def w05(s, c):
    rows = series({'NSW': [1, -85], ' qld ': [2, 3], 'New South Wales': [4, 5], 'AU-VIC': [6, 7], 'Tasmania': [8, 9]})
    want = {'NSW': 'NSW, New South Wales: ', 'QLD': 'QLD, Queensland: ', 'VIC': 'VIC, AU-VIC (Victoria): ', 'TAS': 'TAS, Tasmania: '}
    for L in 'ABC':
        m = s.mount(rows, tile(STYLE[L]), types=DATE, formats=FMT)
        placed = [t['aria'] for t in m.tiles() if not t['over']]
        for code, prefix in want.items():
            got = [a for a in placed if a.startswith(code + ',')]
            c.true(len(got) == 1 and got[0].startswith(prefix), f'{L} {code}: aria starts {prefix!r} ({got})')
        for a in placed:
            code = a.split(',')[0]
            c.true(a.split(':')[0].count(code) == 1 or code == 'VIC', f'{L}: the code is said once in {a!r}')
        c.clean(m, L)


RESTRING_JS = r"""
(blankLabel) => { const i = KW.instances.host;
  i.config.strings = Object.assign({}, i.config.strings, { TileMap_Tip_Region: 'Zone', TileMap_Pill_Up: 'UP {change}', TileMap_Pill_Down: 'DOWN {change}' });
  if (blankLabel) for (const c of i.options.dataViews[0].categorical.categories) if (c.source.roles.cardLabel) c.source.displayName = '';
  i.visual.update(i.options); return true; }
"""


@case('W06', 'Tooltip Region fallback and the pill arrows come from resources, not code literals: replacing the strings changes the rendered text (W6)')
def w06(s, c):
    rows = series({'NSW': [10, 4], 'VIC': [3, 8], 'QLD': [5, 5]})
    m = s.mount(rows, tile('wallCards'), types=DATE, formats=FMT)
    pills = {by_aria(m.tiles(), k)['aria'].split(',')[0]: by_aria(m.tiles(), k)['pill'] for k in ('NSW', 'VIC', 'QLD')}
    c.eq(pills, {'NSW': f'{DOWN} 6', 'VIC': f'{UP} 5', 'QLD': '0'}, 'shipped strings: arrows from the resources, zero has none')
    m.js(RESTRING_JS, True)
    m.js('KW.settle()')
    t = m.tiles()
    c.eq({k: by_aria(t, k)['pill'] for k in ('NSW', 'VIC', 'QLD')}, {'NSW': 'DOWN 6', 'VIC': 'UP 5', 'QLD': '0'},
         'replaced TileMap_Pill_Up/Down change the pill text')
    k = [x['aria'].split(',')[0] for x in t].index('NSW')
    m.act('.kw-tile', k, 'focus')
    shows = m.rx()['tooltipShows']
    c.true(bool(shows) and shows[-1]['items'][0] == ['Zone', 'NSW (New South Wales)'],
           f'a Card label with no display name reads the TileMap_Tip_Region resource ({shows[-1]["items"][:1] if shows else None})')
    c.clean(m)


@case('W08', 'Tab order follows the map, row by row left to right (NT QLD / WA SA NSW ACT / VIC / TAS), then the overflow row, whatever the delivery order; real Tab presses, A/B/C (W8)')
def w08(s, c):
    want = ['NT', 'QLD', 'WA', 'SA', 'NSW', 'ACT', 'VIC', 'TAS']
    for L in 'ABC':
        m = s.mount(style_rows(), tile(STYLE[L]), types=DATE, formats=FMT)
        c.eq([t['aria'].split(',')[0] for t in m.tiles()], want, f'{L}: DOM (tab) order is the map reading order')
        m.act('.kw-tile', 0, 'focus')
        seen = [(m.active_aria() or '').split(',')[0]]
        for _ in range(len(want) - 1):
            m.page.keyboard.press('Tab')
            seen.append((m.active_aria() or '').split(',')[0])
        c.eq(seen, want, f'{L}: Tab walks the map row by row')
        pos = {t['aria'].split(',')[0]: (int(t['gridRow']), int(t['gridColumn'])) for t in m.tiles()}
        c.eq(pos, {'NT': (1, 2), 'QLD': (1, 3), 'WA': (2, 1), 'SA': (2, 2), 'NSW': (2, 3), 'ACT': (2, 4), 'VIC': (3, 3), 'TAS': (4, 3)},
             f'{L}: grid positions unchanged by the DOM order')
        c.clean(m, L)
    # Reversed delivery gives the same order; the overflow row comes last, in its own order.
    f = render.load_fixtures('fixtures_tile.json')['tile-a-overflow']
    for rows, what in ((f['rows'], 'delivered'), (list(reversed(f['rows'])), 'reversed')):
        m = s.mount(rows, f['objects'], types=f.get('types', DATE), formats=f['formats'])
        t = m.tiles()
        placed = [x['aria'].split(',')[0] for x in t if not x['over']]
        c.eq(placed, ['QLD', 'WA', 'NSW', 'VIC'], f'overflow fixture {what}: placed tiles in map order')
        first_over = [x['over'] for x in t].index(True)
        c.true(all(x['over'] for x in t[first_over:]), f'overflow fixture {what}: the overflow row is last in tab order')
        c.clean(m, what)


@case('Z01', 'Three notices stacked above the map, every style: the root never scrolls; notices stay at the top and the key line at the bottom, fully visible; tiles go compact before the map region alone scrolls (light/hc, wide, narrow, 300x200); state screens fit at the same sizes (Z1)')
def z01(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    want_notices = [S('TileMap_Notice_Segment'), S('TileMap_Notice_Duplicates_One', count=1), S('TileMap_Notice_Rejected_One', count=1)]
    seen = {}
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}-notices']
        for theme in ('light', 'hc'):
            for vp in ('wide', 'narrow', (300, 200)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=True)
                what = f'tile-{L.lower()}-notices {theme} {vp if isinstance(vp, str) else "%dx%d" % vp}'
                r = m.js(ZFIT_JS)
                seen[what] = (r['content'], r['viewport'], r['body'] and r['body']['scrolls'], r['compact'])
                c.eq([n['text'] for n in r['notices'] if 'Scroll sideways' not in n['text']], want_notices, f'{what}: the three notices')
                c.true(bool(r['keys']), f'{what}: a key line is drawn')
                fits(c, r, what)
                c.clean(m, what)
    # The B with-Target fixture at the smallest size: tiles compact, map region scrolls, key line in view.
    f = fx['tile-b-target']
    m = s.mount(f['rows'], f['objects'], theme='light', vp=(300, 200), formats=f['formats'], types=f['types'])
    r = m.js(ZFIT_JS)
    fits(c, r, 'tile-b-target light 300x200')
    c.true(bool(r['body'] and r['body']['scrolls'] and r['compact']), f'tile-b-target light 300x200: compact, and the map region scrolls ({r["body"]})')
    # Focus on a tile below the fold scrolls it into view inside the map region, never the root.
    m.act('.kw-tile', len(m.tiles()) - 1, 'focus')
    after = m.js("() => ({ body: (document.querySelector('.kw-map-body') || { scrollTop: 0 }).scrollTop, root: document.querySelector('.codex-visual-root').scrollTop })")
    c.true(after['body'] > 0 and after['root'] == 0, f'tile-b-target 300x200: focus scrolls the map region, not the root ({after})')
    c.clean(m, 'tile-b-target 300x200')
    # State screens: the root never scrolls and the stated text is fully inside the visual.
    states = (('mismatch', fx['tile-state-mismatch']['rows'], {}, DATE),
              ('missing (empty rows)', [], tile('wallCards'), DATE),
              ('text Time axis', fx['tile-state-texttime']['rows'], tile('signedTrend'), {'timeAxis': 'text'}))
    for what, rows, objects, types in states:
        for vp in ('wide', 'narrow', (300, 200)):
            m = s.mount(rows, objects, vp=vp, types=types, formats=FMT)
            r = m.js(ZFIT_JS)
            label = f'{what} {vp if isinstance(vp, str) else "%dx%d" % vp}'
            c.eq(len(r['state']), 2, f'{label}: state title and body drawn')
            fits(c, r, label)
            c.clean(m, label)
    # Smaller than any state text fits (200x120): the root still never scrolls; the state box scrolls its own text.
    for what, rows, objects, types in states:
        m = s.mount(rows, objects, vp=(200, 120), types=types, formats=FMT)
        r = m.js(ZFIT_JS)
        sb = m.js("() => { const b = document.querySelector('.kw-map-state'); return { scrolls: b.scrollHeight > b.clientHeight + 1, overflowY: getComputedStyle(b).overflowY }; }")
        c.true(r['content'] <= r['viewport'], f'{what} 200x120: the root never scrolls ({r["content"]} > {r["viewport"]})')
        c.eq(sb['overflowY'], 'auto', f'{what} 200x120: the state box can scroll its own text')
        if what == 'mismatch':  # the longest state text: it cannot fit at 200x120, so the state box scrolls
            c.true(sb['scrolls'], f'{what} 200x120: the state box scrolls its own text ({sb})')
        else:
            c.true(sb['scrolls'] or all(x['inside'] for x in r['state']), f'{what} 200x120: state text inside, or in the scrolling state box ({sb}, {r["state"]})')
        c.clean(m, f'{what} 200x120')
    c.notes.append('Z01 content/viewport/bodyScrolls/compact: ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


# Z2 literals (#1138 Z2): the B key line names the change source and the trends' own scales; "dashed line is
# zero" only when a tile draws the zero line (same rule as A).
KEY_B_ZERO = 'Change: previous supplied period. Each trend has its own scale; dashed line is zero.'
KEY_B_NOZERO = 'Change: previous supplied period. Each trend has its own scale.'


@case('Z02', 'B key line explains its trend: change source plus "each trend has its own scale", "dashed line is zero" only when a tile draws it; literals for all-positive and sign-crossing data; bound Change Value and static B; narrow widths wrap, never clip, and fit (Z2)')
def z02(s, c):
    pos = series({'NSW': [1000, 3000, 2000], 'VIC': [4380, 1640, 1640]})
    mixed = series({'NSW': [-2, 6, 2], 'VIC': [1000, 3000, 2000]})
    for kind, rows, want in (('all-positive', pos, KEY_B_NOZERO), ('sign-crossing', mixed, KEY_B_ZERO)):
        for theme in ('light', 'hc'):
            m = s.mount(rows, tile('wallCards'), theme=theme, types=DATE, formats=FMT)
            c.eq(m.wall()['keys'], [want], f'{kind} {theme}: B key line')
            zeros = [t['zero'] for t in m.tiles()]
            c.eq(any(zeros), kind == 'sign-crossing', f'{kind} {theme}: a tile draws the zero line exactly when the key says so ({zeros})')
            c.clean(m, f'{kind} {theme}')
    # The with-Target fixture (all positive) and a bound Change Value (no computed change: the scale clause alone).
    fx = render.load_fixtures('fixtures_tile.json')
    f = fx['tile-b-target']
    m = s.mount(f['rows'], f['objects'], types=f['types'], formats=f['formats'])
    c.eq(m.wall()['keys'], [KEY_B_NOZERO], 'tile-b-target: B key line')
    bound = [dict(r, changeValue=1) for r in pos]
    m = s.mount(bound, tile('wallCards'), types=DATE, formats=FMT)
    c.eq(m.wall()['keys'], ['Each trend has its own scale.'], 'bound Change Value: the scale clause only')
    # Static B (no Time axis): no trend and no computed change, so no key line.
    m = s.mount([{'cardLabel': 'NSW', 'value': 5}, {'cardLabel': 'VIC', 'value': -3}], tile('wallCards'), formats=FMT)
    c.eq(m.wall()['keys'], [], 'static B: no key line')
    # Narrow widths: the key wraps at word boundaries, is never clipped, and fits (Z1).
    for vp in ('narrow', 'w300', 'w240', (240, 200)):
        for name in ('tile-b-target', 'tile-b-notices') if vp != (240, 200) else ('tile-b-target',):
            f = fx[name]
            m = s.mount(f['rows'], f['objects'], vp=vp, types=f['types'], formats=f['formats'], segment=bool(f.get('segment')))
            r = m.js(ZFIT_JS)
            label = f'{name} {vp if isinstance(vp, str) else "%dx%d" % vp}'
            c.eq([k['text'] for k in r['keys']], [KEY_B_NOZERO], f'{label}: full key text')
            fits(c, r, label)
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{label}: overlap findings')
            c.clean(m, label)
    # Below the size where notices and key line both fit (three notices + the scroll cue at 240x200): the key line
    # stays whole and the root still never scrolls; the notices box alone scrolls, its text reachable there.
    f = fx['tile-b-notices']
    m = s.mount(f['rows'], f['objects'], vp=(240, 200), types=f['types'], formats=f['formats'], segment=True)
    r = m.js(ZFIT_JS)
    # Null-safe: if the notices could not give way the map states it is too small (#1138 V1) and there is no box.
    nb = m.js("() => { const b = document.querySelector('.kw-map-notices'); return b ? { scrolls: b.scrollHeight > b.clientHeight + 1, overflowY: getComputedStyle(b).overflowY } : null; }")
    c.true(not m.js("() => !!document.querySelector('.kw-map-state')"), 'tile-b-notices 240x200: the map is shown (the notices give way), not the too-small state')
    c.true(r['content'] <= r['viewport'], f'tile-b-notices 240x200: the root never scrolls ({r["content"]} > {r["viewport"]})')
    c.eq([(k['text'], k['inside'], k['clipped']) for k in r['keys']], [(KEY_B_NOZERO, True, False)], 'tile-b-notices 240x200: key line whole and inside')
    c.eq(nb, {'scrolls': True, 'overflowY': 'auto'}, 'tile-b-notices 240x200: the notices box is the scroller for its own text')
    c.eq(m.js(CHECK_JS, [])['findings'], [], 'tile-b-notices 240x200: overlap findings')
    c.clean(m, 'tile-b-notices 240x200')


# V1-V3 (#1138 fix round 6): the map keeps a whole tile row, an empty map collapses, vertical scroll has a cue.
ROW_JS = r"""
() => { const body = document.querySelector('.kw-map-body'), nb = document.querySelector('.kw-map-notices');
  const key = document.querySelector('.kw-map-key'), state = document.querySelector('.kw-map-state');
  const out = { state: state ? Array.from(state.children).map(e => e.textContent) : null, row: null, capped: false, noticesScroll: null,
                keyOne: !!key && key.classList.contains('kw-map-key-one'), keyLines: [], noticesAboveBody: null };
  if (key) out.keyLines = Array.from(key.querySelectorAll('.kw-map-key-line')).map(e => ({ text: e.textContent, title: e.title,
    lines: Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)), clipped: e.scrollWidth > e.clientWidth + 1 }));
  if (nb) { out.capped = nb.classList.contains('kw-map-notices-capped'); out.noticesScroll = nb.scrollHeight > nb.clientHeight + 1; }
  if (body) {
    const b = body.getBoundingClientRect(), top = b.top + body.clientTop, bottom = top + body.clientHeight;
    // A whole tile row at rest: some tile fully inside the visible map region.
    out.row = Array.from(body.querySelectorAll('.kw-tile')).some(t => { const r = t.getBoundingClientRect(); return r.height > 0 && r.top >= top - 0.5 && r.bottom <= bottom + 0.5; });
    out.bodyH = body.clientHeight;
    if (nb) out.noticesAboveBody = nb.getBoundingClientRect().bottom <= b.top + 0.5;
  }
  return out; }
"""


@case('V01', 'Three notices at 300x200 and 300x140, every style, light/dark/hc: the map region keeps a whole tile row at rest (notices box capped to whole lines and scrolling in its own box, key line on one line, its short variant when the full one does not fit, with its full text in its title), or the stated too-small state; never slivers; no text line cut; 300x100 is too small in every style (V1)')
def v01(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    too_small = [S('TileMap_State_Heading'), S('TileMap_State_TooSmall')]
    seen = {}
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}-notices']
        for theme in ('light', 'dark', 'hc'):
            for vp in ((300, 200), (300, 140), (300, 100)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=True)
                what = f'tile-{L.lower()}-notices {theme} {vp[0]}x{vp[1]}'
                r = m.js(ROW_JS)
                c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings (whole tile row, no text line cut)')
                root = m.js("() => { const r = document.querySelector('.codex-visual-root'); return [r.scrollHeight, r.clientHeight]; }")
                c.true(root[0] <= root[1], f'{what}: the root never scrolls ({root})')
                if r['state'] is not None:
                    seen[what] = 'too small'
                    c.eq(r['state'], too_small, f'{what}: the stated too-small state, from resources')
                    c.eq(m.js("() => document.querySelectorAll('.kw-tile, .kw-map-body').length"), 0, f'{what}: no tile slivers beside the state')
                else:
                    seen[what] = f'row in {r["bodyH"]}px, capped={r["capped"]}, keyOne={r["keyOne"]}'
                    c.true(r['row'], f'{what}: a whole tile row in the map region at rest ({r})')
                    c.true(r['noticesAboveBody'], f'{what}: the notices box ends above the map region ({r})')
                    if r['capped']:
                        c.true(r['noticesScroll'], f'{what}: capped notices scroll inside their own box ({r})')
                    for k in r['keyLines']:
                        if r['keyOne']:
                            # Round 7 (U2): the line shows a short variant; the full text is in its title.
                            c.eq(k['lines'], 1, f'{what}: the one-line key is one line ({k})')
                            c.true(len(k['title']) >= len(k['text']) and not k['clipped'], f'{what}: the one-line key keeps its full text in its title and is not clipped ({k})')
                        else:
                            c.true(not k['clipped'], f'{what}: key line not clipped ({k})')
                    c.true(bool(r['keyLines']), f'{what}: a key line is drawn')
                if vp == (300, 100):
                    c.true(r['state'] is not None, f'{what}: 300x100 is below the stated minimum: the too-small state ({r})')
                if vp == (300, 200):
                    c.true(r['state'] is None and r['capped'], f'{what}: 300x200 keeps the map by capping the notices ({r})')
                c.clean(m, what)
    # The stated minimum, measured: A holds a compact row at 300x140; B's and C's taller compact tiles do not.
    # Round 7 (U3): the high-contrast tile border is reserved in every theme, so C (78px light / 80px HC tile) is
    # too small at 300x140 in every theme; at 5f19853 light/dark showed tiles and HC the state.
    for L, want in (('A', False), ('B', True), ('C', True)):
        c.eq(seen[f'tile-{L.lower()}-notices light 300x140'] == 'too small', want, f'{L} light 300x140: too-small state is {want} ({seen})')
    c.notes.append('V01 per case: ' + ', '.join(f'{k}: {v}' for k, v in seen.items()))


NOMATCH_JS = r"""
() => { const root = document.querySelector('.codex-visual-root'), top = root.getBoundingClientRect().top, bottom = top + root.clientHeight;
  const y = el => el ? +(el.getBoundingClientRect().top - top).toFixed(1) : null, yb = el => el ? +(el.getBoundingClientRect().bottom - top).toFixed(1) : null;
  const q = s => document.querySelector(s), map = q('.kw-map');
  const over = Array.from(document.querySelectorAll('.kw-map-overflow-row .kw-tile'));
  return { notices: yb(q('.kw-map-notices')), mapTop: y(map), mapH: map ? +map.getBoundingClientRect().height.toFixed(1) : null,
           empty: !!map && map.classList.contains('kw-map-empty'), caption: y(q('.kw-map-overflow-caption')),
           captionText: (q('.kw-map-overflow-caption') || {}).textContent, rowTop: over.length ? y(over[0]) : null,
           firstRow: over.filter(t => Math.abs(t.getBoundingClientRect().top - over[0].getBoundingClientRect().top) < 1)
                         .map(t => ({ code: (t.getAttribute('aria-label') || '').split(',')[0].split(':')[0], inside: t.getBoundingClientRect().bottom <= bottom + 0.5 })),
           placed: document.querySelectorAll('.kw-map .kw-tile').length, viewport: root.clientHeight }; }
"""


@case('V02', 'No region matches the layout: the empty map grid collapses (0px), so "Not on the layout" sits directly under the notice and the first overflow row is whole inside a 480x360 visual; literal y positions, light/hc, 480x360 and 1024x560 (V2)')
def v02(s, c):
    f = render.load_fixtures('fixtures_tile.json')['tile-a-nomatch']
    measured = {}
    for theme in ('light', 'hc'):
        for vp in ((480, 360), 'wide'):
            m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'])
            what = f'tile-a-nomatch {theme} {vp if isinstance(vp, str) else "%dx%d" % vp}'
            r = m.js(NOMATCH_JS)
            measured[what] = r
            c.eq((r['placed'], r['empty'], r['mapH']), (0, True, 0), f'{what}: no tile placed, the empty grid collapses to 0px ({r})')
            c.eq(r['captionText'], S('TileMap_Overflow_Caption', count=5, country='Australia'), f'{what}: the overflow caption')
            # Literal positions (px from the visual's top): the one-line notice box ends at 29.5; the map starts and ends
            # there (0px); the caption starts at 29.5; the first overflow row under the caption at 53.
            c.eq((r['notices'], r['mapTop'], r['caption'], r['rowTop']), V02_Y[theme], f'{what}: y of notices bottom, map top, caption top, first overflow row')
            c.true(all(t['inside'] for t in r['firstRow']) and len(r['firstRow']) >= 2, f'{what}: the first overflow row is whole inside the visual ({r["firstRow"]})')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)
    # Short enough that the map region scrolls: at rest it shows the caption, never snapped past it to the first row.
    for theme in ('light', 'hc'):
        for vp in ((300, 200), (300, 140)):
            m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'])
            what = f'tile-a-nomatch {theme} {vp[0]}x{vp[1]}'
            r = m.js("""() => { const b = document.querySelector('.kw-map-body'), cap = document.querySelector('.kw-map-overflow-caption');
              if (!b || !cap) return { body: !!b, cap: !!cap, state: !!document.querySelector('.kw-map-state') };
              const bb = b.getBoundingClientRect(), cb = cap.getBoundingClientRect(), top = bb.top + b.clientTop;
              return { body: true, cap: true, scrolls: b.scrollHeight > b.clientHeight + 1, scrollTop: b.scrollTop,
                       capInside: cb.top >= top - 0.5 && cb.bottom <= top + b.clientHeight + 0.5 }; }""")
            measured[what] = r
            if r.get('state'):
                c.notes.append(f'{what}: too-small state')
            else:
                c.eq((r['scrollTop'], r['capInside']), (0, True), f'{what}: at rest the map region is at its top and the caption is in view ({r})')
            c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
            c.clean(m, what)
    c.notes.append('V02 measured: ' + json.dumps(measured))


# Literal y (px from the visual's top) of: notices box bottom, map top, overflow caption top, first overflow row top.
V02_Y = {'light': (29.5, 29.5, 29.5, 53), 'hc': (29.5, 29.5, 29.5, 53)}


VCUE_JS = r"""
async ([sel, where]) => {
  const box = document.querySelector(sel);
  if (!box) return null;
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (where !== null) {
    box.scrollTo({ top: typeof where === 'number' && where <= 1 ? Math.round((box.scrollHeight - box.clientHeight) * where) : where, behavior: 'instant' });
    await frames(); await new Promise(r => setTimeout(r, 200)); await frames();
  }
  const cs = getComputedStyle(box), b = box.getBoundingClientRect(), top = b.top + box.clientTop;
  const rows = Array.from(new Set(Array.from(box.querySelectorAll('.kw-tile')).map(t => +(t.getBoundingClientRect().top - top).toFixed(1))));
  return { scrolls: box.scrollHeight > box.clientHeight + 1, top: box.scrollTop, rest: box.scrollHeight - box.clientHeight - box.scrollTop,
           ft: box.classList.contains('kw-fade-t'), fb: box.classList.contains('kw-fade-b'), cue: box.classList.contains('kw-vcue'),
           mask: cs.webkitMaskImage || cs.maskImage || 'none', bt: [cs.borderTopStyle, cs.borderTopWidth, cs.borderTopColor],
           bb: [cs.borderBottomStyle, cs.borderBottomWidth, cs.borderBottomColor], h: box.clientHeight,
           snap: cs.scrollSnapType, pad: cs.scrollPaddingTop, rows,
           tileSnap: (box.querySelector('.kw-tile') ? getComputedStyle(box.querySelector('.kw-tile')).scrollSnapAlign : null) };
}
"""


@case('V03', 'Vertical scroll cue: the map region (and a capped notices box) fades only on the side with hidden content, updated as it scrolls; HC uses a solid 3px foreground edge, never a fade, reserved so the box never changes height; scrolling rests on a tile row; no cue when nothing is hidden (V3)')
def v03(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    clear = 'rgba(0, 0, 0, 0)'
    checked, both = [], []
    for name, vp, sel in (('tile-b-notices', (800, 420), '.kw-map-body'), ('tile-c-notices', (800, 420), '.kw-map-body'),
                          ('tile-b-notices', (480, 360), '.kw-map-body'), ('tile-a-notices', (300, 140), '.kw-map-notices')):
        f = fx[name]
        for theme in ('light', 'hc'):
            m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=True)
            what = f'{name} {theme} {vp[0]}x{vp[1]} {sel}'
            ink = m.js("() => getComputedStyle(document.querySelector('.kw-map-key-line') || document.body).color") if theme == 'hc' else None
            start = m.js(VCUE_JS, [sel, None])
            c.true(start is not None and start['scrolls'] and start['cue'], f'{what}: scrolls, with the cue ({start})')
            if not (start and start['scrolls']):
                c.clean(m, what)
                continue
            for where in (None, 0.5, 1.0):
                r = start if where is None else m.js(VCUE_JS, [sel, where])
                at = f'{what} at {where} (top {r["top"]}, rest {r["rest"]})'
                # The cue is present on a side iff content is hidden on that side.
                c.eq((r['ft'], r['fb']), (r['top'] > 1, r['rest'] > 1), f'{at}: cue on exactly the sides with hidden content')
                if r['ft'] and r['fb']:
                    both.append(f'{what} at {where}')
                if where is None:
                    c.eq((r['ft'], r['fb']), (False, True), f'{at}: at rest, more below only')
                if where == 1.0:
                    c.eq((r['ft'], r['fb']), (True, False), f'{at}: at the end, more above only')
                if theme == 'hc':
                    c.eq(r['mask'], 'none', f'{at}: no fade in HC')
                    c.eq((r['bt'][:2], r['bb'][:2]), (['solid', '3px'], ['solid', '3px']), f'{at}: 3px solid edges reserved both sides')
                    c.eq((r['bt'][2] == ink, r['bb'][2] == ink), (r['ft'], r['fb']), f'{at}: foreground edge on each side with more ({r["bt"][2]}, {r["bb"][2]}, ink {ink})')
                    c.true((r['bt'][2] == clear) == (not r['ft']) and (r['bb'][2] == clear) == (not r['fb']), f'{at}: no edge where nothing is hidden')
                    c.eq(r['h'], start['h'], f'{at}: the box height never changes while scrolling')
                else:
                    c.eq(r['mask'] != 'none', r['ft'] or r['fb'], f'{at}: a fade exactly when a side has more ({r["mask"][:60]})')
            if sel == '.kw-map-body':
                c.eq((start['snap'], start['tileSnap']), ('y mandatory', 'start'), f'{what}: the map region snaps to tile rows')
                # Scroll by an odd amount: the rest position is a tile row at the scroll padding, or the end.
                r = m.js(VCUE_JS, [sel, 37])
                pad = float(r['pad'][:-2]) if r['pad'].endswith('px') else 0.0
                c.true(any(abs(y - pad) <= 1 for y in r['rows']) or r['rest'] <= 1, f'{what}: scrolled 37px, rests on a tile row (rows at {r["rows"]}, top {r["top"]}, pad {pad})')
            checked.append(what)
            c.clean(m, what)
    c.true(any(' hc ' in w for w in both) and any(' light ' in w for w in both), f'a resting middle position with the cue on both sides is exercised, light and HC ({both})')
    # Nothing hidden: no cue on either side (the map region of a wide plain map; a notices box that fits).
    f = fx['tile-a']
    m = s.mount(f['rows'], f['objects'], theme='light', vp='wide', formats=f['formats'], types=f['types'])
    r = m.js(VCUE_JS, ['.kw-map-body', None])
    c.eq((r['scrolls'], r['ft'], r['fb'], r['mask']), (False, False, False, 'none'), f'tile-a light wide: nothing hidden, no cue ({r})')
    c.clean(m, 'tile-a light wide')
    c.notes.append('V03 checked: ' + ', '.join(checked))


# U1-U3 (#1138 fix round 7): the end of vertical scroll rests on a row; a one-line key is a short true variant;
# the too-small decision is the same in every theme.
END_ROW_JS = r"""
async () => {
  const body = document.querySelector('.kw-map-body');
  if (!body || document.querySelector('.kw-map-state')) return null;
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const rest0 = body.scrollTop;
  body.scrollTo({ top: body.scrollHeight, behavior: 'instant' });
  await frames(); await new Promise(r => setTimeout(r, 200)); await frames();
  const b = body.getBoundingClientRect(), top = b.top + body.clientTop, bottom = top + body.clientHeight;
  const tiles = Array.from(body.querySelectorAll('.kw-tile')).map(t => t.getBoundingClientRect());
  const vis = tiles.filter(r => r.bottom > top + 1 && r.top < bottom - 1);
  const firstTop = vis.length ? +(Math.min(...vis.map(r => r.top)) - top).toFixed(1) : null;
  return { scrolls: body.scrollHeight > body.clientHeight + 1, rest0, top: body.scrollTop, rest: body.scrollHeight - body.clientHeight - body.scrollTop,
           firstTop, cut: tiles.filter(r => r.top < top - 1 && r.bottom > top + 1).length,
           below: tiles.filter(r => r.bottom > bottom + 1).length,
           whole: tiles.some(r => r.top >= top - 0.5 && r.bottom <= bottom + 0.5),
           rows: Array.from(new Set(tiles.map(r => +(r.top - top).toFixed(1)))).sort((x, y) => x - y),
           pad: parseFloat(getComputedStyle(body).scrollPaddingTop) || 0 };
}
"""


@case('U01', 'The end of vertical scroll rests on a tile row in every style: scrolled to its end the map region shows its first visible row whole at the scroll padding, no tile cut by its top edge; the rest position at the top is unchanged; literals for Wall cards with three notices at 480x360 (U1)')
def u01(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = {}
    for name in ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch', 'tile-b-target'):
        f = fx[name]
        for theme in ('light', 'hc'):
            for vp in ((480, 360), (360, 240), (300, 200), (800, 420), (300, 520), (240, 520)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=bool(f.get('segment')))
                what = f'{name} {theme} {vp[0]}x{vp[1]}'
                r = m.js(END_ROW_JS)
                if not r or not r['scrolls']:
                    c.clean(m, what)
                    continue
                seen[what] = (r['top'], r['firstTop'], r['rows'][:3])
                c.eq(r['rest0'], 0, f'{what}: at rest the map region is at its top')
                # Mandatory snapping may rest just short of the largest position (hiding only the bottom padding).
                c.eq(r['below'], 0, f'{what}: at the end nothing is left below the view ({r})')
                c.eq(r['cut'], 0, f'{what}: at the end no tile is cut by the top edge ({r})')
                c.true(r['whole'], f'{what}: at the end a whole tile row is in view ({r})')
                c.true(r['firstTop'] is not None and -1 <= r['firstTop'] <= r['pad'] + 1, f'{what}: at the end the first visible row starts within the scroll padding ({r["pad"]}px): a row boundary ({r})')
                c.clean(m, what)
    # The guide writer's case: Wall cards, three notices, 480x360, light (at 5f19853: scrollTop 159, rows cut).
    c.eq(seen.get('tile-b-notices light 480x360', (None,))[0:2], U01_END, 'tile-b-notices light 480x360: end scrollTop and first visible row offset (literal)')
    c.true(len(seen) >= 20, f'at least 20 scrolling cases judged at their end ({len(seen)})')
    c.notes.append('U01 end (scrollTop, firstTop, rows): ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


# (scrollTop, first visible row's offset from the region's top) at the end, measured on the fixed build; at 5f19853
# the end rested at scrollTop 159 with the top row cut through.
U01_END = (194, 8)

# U2 literals: the short key variants (resources) a one-line key uses instead of an ellipsis.
KEY_A_FULL = 'Outline shows the sign of the latest period, not performance. Each trend has its own scale.'
KEY_A_SHORT = 'Outline: latest sign, not performance.'
KEY_C_FULL = 'All tiles share one scale: a full column is 4,380.'
KEY_C_SHORT = 'Full column = 4,380.'
KEY_B_SHORT = 'Change vs previous period; own-scale trends.'

KEY_JS = r"""
() => { const key = document.querySelector('.kw-map-key');
  if (!key) return null;
  return { one: key.classList.contains('kw-map-key-one'), state: !!document.querySelector('.kw-map-state'),
           lines: Array.from(key.querySelectorAll('.kw-map-key-line')).map(e => ({ text: e.textContent, title: e.title, aria: e.getAttribute('aria-label'),
             cut: e.scrollWidth > e.clientWidth + 1, h: Math.round(e.getBoundingClientRect().height) })) }; }
"""


@case('U02', 'A one-line key never ellipsises away its meaning: it uses the short resource variant that fits and stays true ("Outline: latest sign, not performance.", "Full column = 4,380.", B\'s short line), never a number cut mid-digits; the full text stays in title and aria-label; literals at 300x140 and 300x200 (plus B 300x170 and C 240x160, where their keys go to one line), every style, light/dark/hc (U2)')
def u02(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    full = {'A': KEY_A_FULL, 'B': KEY_B_NOZERO, 'C': KEY_C_FULL}
    short = {'A': KEY_A_SHORT, 'B': KEY_B_SHORT, 'C': KEY_C_SHORT}
    seen = {}
    for L in 'ABC':
        f = fx[f'tile-{L.lower()}-notices']
        for theme in ('light', 'dark', 'hc'):
            for vp in ((300, 140), (300, 200)) + {'A': (), 'B': ((300, 170),), 'C': ((240, 160),)}[L]:
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=True)
                what = f'{L} {theme} {vp[0]}x{vp[1]}'
                k = m.js(KEY_JS)
                if k is None:  # the too-small state has no key line
                    seen[what] = 'too small'
                    c.clean(m, what)
                    continue
                seen[what] = ('one' if k['one'] else 'full', [x['text'] for x in k['lines']])
                for x in k['lines']:
                    c.true(not x['cut'], f'{what}: key line not ellipsised ({x})')
                    if k['one']:
                        c.eq((x['text'], x['title'], x['aria']), (short[L], full[L], full[L]), f'{what}: one-line key: short variant shown, full text in title and aria-label')
                    else:
                        c.eq(x['text'], full[L], f'{what}: full key text')
                c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
                c.clean(m, what)
    # Where each style's key goes to one line (the guide writer saw A and C at 300x140; with the HC border reserved
    # in every theme, U3, B and C are too small at 300x140 and go to one line at the sizes below).
    for where in ('A light 300x140', 'A hc 300x140', 'B light 300x170', 'C light 240x160', 'C hc 240x160'):
        c.eq(seen.get(where, ('?',))[0], 'one', f'{where}: the key is one line ({seen.get(where)})')
    for where in ('B light 300x140', 'C light 300x140'):
        c.eq(seen.get(where), 'too small', f'{where}: too small (the same in every theme, U3)')
    c.notes.append('U02 key per case: ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


STATE_JS = r"""
() => { const body = document.querySelector('.kw-map-body'), nb = document.querySelector('.kw-map-notices');
  return { state: !!document.querySelector('.kw-map-state'), bodyH: body ? body.clientHeight : null,
           noticesH: nb ? Math.round(nb.getBoundingClientRect().height) : null,
           keyOne: !!document.querySelector('.kw-map-key-one') }; }
"""


@case('U03', 'The too-small decision is size-based, never theme-based: each style (three notices) and the no-match map takes the same state, map region height, notices height and key mode in light, dark and HC at 300x140, 300x160, 300x180 and 300x200; and it is monotonic in height (once the map shows, it shows at every taller size) (U3)')
def u03(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = {}
    for name in ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch'):
        f = fx[name]
        states = []
        for vp in ((300, 140), (300, 160), (300, 180), (300, 200)):
            got = {}
            for theme in ('light', 'dark', 'hc'):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=bool(f.get('segment')))
                got[theme] = m.js(STATE_JS)
                c.clean(m, f'{name} {theme} {vp[0]}x{vp[1]}')
            what = f'{name} {vp[0]}x{vp[1]}'
            seen[what] = {t: ('too small' if g['state'] else g['bodyH']) for t, g in got.items()}
            states.append(got['light']['state'])
            c.eq([got[t]['state'] for t in ('light', 'dark', 'hc')], [got['light']['state']] * 3, f'{what}: the same state in light/dark/hc ({got})')
            c.eq([(got[t]['bodyH'], got[t]['noticesH'], got[t]['keyOne']) for t in ('dark', 'hc')], [(got['light']['bodyH'], got['light']['noticesH'], got['light']['keyOne'])] * 2,
                 f'{what}: the same map region height, notices height and key mode in every theme ({got})')
        c.true(all(not (a is False and b is True) for a, b in zip(states, states[1:])), f'{name}: shown at one height, never too small at a taller one ({states} at 140/160/180/200)')
    c.notes.append('U03 per size: ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


# Y01 (fix round 8 W1) literals: the summary line a capped notices box shows first when it hides notices (resources).
SUMMARY = {1: '1 data notice. Scroll to read.', 'n': '{n} data notices. Scroll to read.'}

NOTICES_JS = r"""
() => { const box = document.querySelector('.kw-map-notices');
  if (!box || document.querySelector('.kw-map-state')) return null;
  const lines = Array.from(box.querySelectorAll('.kw-map-notice'));
  const data = lines.filter(e => !e.classList.contains('kw-map-notice-summary') && !e.classList.contains('kw-map-notice-scroll'));
  const sum = box.querySelector('.kw-map-notice-summary');
  const b = box.getBoundingClientRect(), top = b.top + box.clientTop, bottom = top + box.clientHeight;
  const r = sum && (() => { const g = document.createRange(); g.selectNodeContents(sum); return g.getBoundingClientRect(); })();  // its text, as capLines and check 9 judge lines
  return { capped: box.classList.contains('kw-map-notices-capped'), hides: box.scrollHeight > box.clientHeight + 1,
           first: lines.length ? lines[0].classList.contains('kw-map-notice-summary') : null, n: data.length,
           full: data.map(e => e.textContent), title: box.title || '',
           summary: sum ? { text: sum.textContent, whole: r.top >= top - 0.5 && r.bottom <= bottom + 0.5, h: Math.round(r.height) } : null,
           boxH: Math.round(b.height) }; }
"""


@case('Y01', 'A capped notices box that hides notices starts with a whole summary line ("3 data notices. Scroll to read.", singular form for one) above the scrollable list, so no visible line is a fragment with nothing saying more exists; the full notice text stays in the box title and in the list; a box that shows every notice has no summary; at 300x140/160/200, 360x240 and 480x360, three notices in every style and the no-match map, light/dark/hc (round 8 W1)')
def y01(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen, hiding = {}, 0
    for name in ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch'):
        f = fx[name]
        for theme in ('light', 'dark', 'hc'):
            for vp in ((300, 140), (300, 160), (300, 200), (360, 240), (480, 360)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=bool(f.get('segment')))
                what = f'{name} {theme} {vp[0]}x{vp[1]}'
                r = m.js(NOTICES_JS)
                if r is None:
                    c.clean(m, what)
                    continue
                seen[what] = (r['hides'], r['summary'] and r['summary']['text'])
                if r['hides']:
                    hiding += 1
                    want = SUMMARY[1] if r['n'] == 1 else SUMMARY['n'].format(n=r['n'])
                    c.true(r['first'] is True, f'{what}: the box hides notices, so its first line is the summary ({r})')
                    c.eq(r['summary'] and r['summary']['text'], want, f'{what}: summary text')
                    c.true(bool(r['summary'] and r['summary']['whole']), f'{what}: the summary line is whole inside the box at rest ({r})')
                    c.true(all(t in r['title'] for t in r['full']), f'{what}: the box title carries every notice in full ({r})')
                else:
                    c.true(r['summary'] is None, f'{what}: every notice shows, so there is no summary line ({r})')
                c.clean(m, what)
    c.eq(seen.get('tile-a-notices light 300x140'), (True, SUMMARY['n'].format(n=3)), 'tile-a-notices light 300x140: hides notices, summary literal')
    c.eq(seen.get('tile-b-notices light 480x360'), (False, None), 'tile-b-notices light 480x360: every notice shows, no summary (unchanged)')
    c.true(hiding >= 20, f'at least 20 hiding cases judged ({hiding})')
    c.notes.append('Y01 (hides, summary): ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


# Y02 (fix round 8 W2) literals: short keys that name the dashed zero line, and the shorter forms used when it is not drawn.
KEY_A_SHORT_ZERO = 'Outline: sign, not performance; dashed = zero.'
KEY_A_TINY = 'Outline: sign, not performance.'
KEY_B_SHORT_ZERO = 'Change vs previous; own scales; dashed = 0.'
KEY_B_TINY = 'Change vs previous; own scales.'

ZERO_KEY_JS = r"""
() => { const key = document.querySelector('.kw-map-key');
  if (!key || document.querySelector('.kw-map-state')) return null;
  const l = key.querySelector('.kw-map-key-line');
  return { one: key.classList.contains('kw-map-key-one'), text: l.textContent, title: l.title || '', aria: l.getAttribute('aria-label') || '',
           cut: l.scrollWidth > l.clientWidth + 1, zero: document.querySelectorAll('.kw-tile .kw-trend-zero').length }; }
"""


@case('Y02', 'A one-line key never drops the explanation of a dashed zero line that is drawn: a short form names it ("Outline: sign, not performance; dashed = zero.", B "... dashed = 0.") when it fits; where no such form fits, the zero lines are not drawn and the key reads the no-zero form ("Outline: sign, not performance." at 240px), never ellipsised; title and aria-label match what is drawn; Signed trend and Wall cards with zero lines at 300x140/170, 240x160/170, light/dark/hc (round 8 W2)')
def y02(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = {}
    for name in ('tile-a-capped', 'tile-a-long', 'tile-a-overflow', 'tile-b-capped', 'tile-b-long', 'tile-b-overflow'):
        f = fx[name]
        for theme in ('light', 'dark', 'hc'):
            for vp in ((300, 140), (300, 170), (240, 160), (240, 170)):
                m = s.mount(f['rows'], f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=bool(f.get('segment')))
                what = f'{name} {theme} {vp[0]}x{vp[1]}'
                k = m.js(ZERO_KEY_JS)
                if not k:
                    c.clean(m, what)
                    continue
                seen[what] = (k['one'], k['text'], k['zero'])
                names = 'dashed' in k['text']
                c.eq(names, k['zero'] > 0, f'{what}: the key names the dashed line exactly when one is drawn ({k})')
                c.true(not k['cut'], f'{what}: the key line is not cut ({k})')
                c.eq('dashed' in (k['title'] if k['one'] else k['text']), k['zero'] > 0, f'{what}: the full text (title when on one line) names the dashed line exactly when one is drawn ({k})')
                c.eq(k['aria'] if k['one'] else k['title'], k['title'], f'{what}: aria-label matches the title ({k})')
                c.clean(m, what)
    c.eq(seen.get('tile-a-capped light 300x140'), (True, KEY_A_SHORT_ZERO, 3), 'tile-a-capped light 300x140: short key names the dashed line (literal)')
    c.eq(seen.get('tile-a-capped light 240x160'), (True, KEY_A_TINY, 0), 'tile-a-capped light 240x160: no zero line drawn, the shorter no-zero key (literal)')
    c.eq(seen.get('tile-b-capped light 300x170'), (True, KEY_B_SHORT_ZERO, 3), 'tile-b-capped light 300x170: short key names the dashed line (literal)')
    c.eq(seen.get('tile-b-capped light 240x170'), (True, KEY_B_TINY, 0), 'tile-b-capped light 240x170: no zero line drawn, the shorter no-zero key (literal)')
    c.notes.append('Y02 (one, text, zero lines): ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


Y03_JS = r"""
async () => {
  const body = document.querySelector('.kw-map-body');
  if (!body || document.querySelector('.kw-map-state') || body.scrollHeight <= body.clientHeight + 1) return null;
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const max0 = body.scrollHeight - body.clientHeight;
  const settle = async () => { await frames(); await new Promise(r => setTimeout(r, 150)); await frames(); };
  const b = body.getBoundingClientRect(), top = b.top + body.clientTop, bottom = top + body.clientHeight;
  const els = Array.from(body.querySelectorAll('.kw-tile, .kw-map-overflow-caption'));
  const rects = () => els.map(e => e.getBoundingClientRect());
  // Every rest position: the bottom cue is on exactly when tile content is below the view.
  const pad = parseFloat(getComputedStyle(body).scrollPaddingTop) || 0;
  const stops = Array.from(new Set(rects().map(r => Math.round(r.top - top + body.scrollTop - pad)))).filter(y => y >= 0 && y <= max0).sort((x, y) => x - y);
  const wrongCue = [];
  for (const y of stops) {
    body.scrollTo({ top: y, behavior: 'instant' });
    await settle();
    const below = rects().filter(r => r.bottom > bottom + 1).length;
    if (body.classList.contains('kw-fade-b') !== below > 0) wrongCue.push([Math.round(body.scrollTop), body.classList.contains('kw-fade-b'), below]);
  }
  body.scrollTo({ top: body.scrollHeight, behavior: 'instant' });
  await settle();
  const items = rects();
  return { max: max0, top: body.scrollTop, range: body.scrollHeight - body.clientHeight - body.scrollTop, stops: stops.length, wrongCue,
           fadeB: body.classList.contains('kw-fade-b'), below: items.filter(r => r.bottom > bottom + 1).length,
           cut: items.filter(r => r.top < top - 1 && r.bottom > top + 1).length };
}
"""


@case('Y03', 'The end of vertical scroll is the last tile row\'s rest position: no scroll range past it (an empty grid row or bottom padding is not scrolled to), and the bottom cue is on, at every rest position, exactly when tile content is below (off at the end); every style with three notices, with and without an empty last grid row (TAS left out), light/HC at 300x160/200, 360x240, 480x360; literal for Shared columns without TAS at 300x200 (round 8 W3)')
def y03(s, c):
    fx = render.load_fixtures('fixtures_tile.json')
    seen = {}
    for name in ('tile-a-notices', 'tile-b-notices', 'tile-c-notices'):
        f = fx[name]
        for drop in (False, True):
            rows = [r for r in f['rows'] if not (drop and r.get('cardLabel') == 'TAS')]
            for theme in ('light', 'hc'):
                for vp in ((300, 160), (300, 200), (360, 240), (480, 360)):
                    m = s.mount(rows, f['objects'], theme=theme, vp=vp, formats=f['formats'], types=f['types'], segment=bool(f.get('segment')))
                    what = f'{name}{"-noTAS" if drop else ""} {theme} {vp[0]}x{vp[1]}'
                    r = m.js(Y03_JS)
                    if not r:
                        c.clean(m, what)
                        continue
                    seen[what] = (r['top'], r['max'])
                    c.true(r['range'] <= 1, f'{what}: nothing left to scroll at the end: the range ends at the last rest position ({r})')
                    c.true(not (r['fadeB'] and r['below'] == 0), f'{what}: no bottom cue at the end with no tile content below ({r})')
                    c.eq(r['cut'], 0, f'{what}: the end rests on a row ({r})')
                    c.eq(r['wrongCue'], [], f'{what}: at every rest position the bottom cue is on exactly when tile content is below ({r})')
                    c.clean(m, what)
    c.eq(seen.get('tile-c-notices-noTAS light 300x200'), Y03_END, 'tile-c-notices without TAS, light 300x200: end scrollTop and scroll range (literal)')
    c.true(len(seen) >= 30, f'at least 30 scrolling cases judged ({len(seen)})')
    c.notes.append('Y03 (end scrollTop, range): ' + ', '.join(f'{k}={v}' for k, v in seen.items()))


# (end scrollTop, largest scroll position) for Shared columns without TAS at 300x200, light, on the fixed build.
Y03_END = (172, 172)


# ─── Content padding (#1147 padding round): CP01-CP07, the brief's T1-T7 ────────────────────────────────────
# The card is off by default (automatic: today's spacing, drawn by the pre-padding code); on, Top/Right/Bottom/Left
# inset the content and replace the outer gutters each mode draws itself. CP01 compares against a build of the
# pre-padding head (PAD_REF, built once from `git archive` into $KW_OUT/ref-<sha>, as pane_check.py does for main).
PAD_REF = '2ffec73'
TFX = render.load_fixtures('fixtures_tile.json')
LFX = render.load_fixtures('fixtures.json')


def ref_bundle():
    import fcntl
    import shutil
    sha = subprocess.run(['git', '-C', str(REPO), 'rev-parse', PAD_REF], capture_output=True, text=True, check=True).stdout.strip()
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


def pad(t, r, b, l, show=True):
    return {'contentPadding': {'show': show, 'top': t, 'right': r, 'bottom': b, 'left': l}}


def mount_fx(s, name, theme, vp, overlay=None):
    """'empty-rows': the Card grid landing state WITH a dataView (so saved objects reach the visual), unlike the legacy
    'empty-dataview' fixture, which has no dataView and therefore no objects at all."""
    legacy = name not in TFX
    f = dict(LFX['defaults'], rows=[]) if name == 'empty-rows' else LFX[name] if legacy else TFX[name]
    opts = {k: f[k] for k in render.PASSTHROUGH if k in f}
    return s.mount(f['rows'], render.deep_merge(f.get('objects', {}), overlay or {}), theme=theme, vp=vp, codex=not legacy, **opts)


# Content edges: the outer boxes of the title, notices, cards/tiles, key line and state boxes, relative to the root's
# client box; top and bottom in the root's scroll coordinates (the bottom edge is measured to the end of the
# scrollable area, so a Card grid that scrolls reports its bottom inset). `pad` is the wrapper's used padding.
EDGES_JS = r"""
() => {
  const root = document.querySelector('.codex-visual-root'); const R = root.getBoundingClientRect();
  const els = Array.from(root.querySelectorAll('.codex-visual-title, .kw-grid-notice, .kw-map-notices, .kw-card, .kw-map-key, .kw-map-state, .codex-visual-empty'))
    .map(e => e.getBoundingClientRect()).filter(r => r.width > 0);
  if (!els.length) return null;
  const st = root.scrollTop;
  const p = root.querySelector('.kw-pad'), cs = p && getComputedStyle(p);
  const map = root.querySelector('.kw-map');
  // Across, each group on its own: the card grid / tile map content box (its box minus its own padding: where cards
  // and tiles may start and end, whether or not a short row reaches the end) and the text rows (full-width boxes),
  // so a group that keeps a gutter is not hidden behind the other group's edge.
  const across = (sel, inner) => { const g = Array.from(root.querySelectorAll(sel)).filter(e => e.getBoundingClientRect().width > 0).map(e => {
      const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
      return inner ? { left: b.left + parseFloat(cs.paddingLeft), right: b.right - parseFloat(cs.paddingRight) } : b; });
    return g.length ? { l: Math.min(...g.map(r => r.left)) - R.left, r: R.left + root.clientWidth - Math.max(...g.map(r => r.right)) } : null; };
  return {
    cards: across('.kw-grid, .kw-map', true), rows: across('.codex-visual-title, .kw-grid-notice, .kw-map-notices, .kw-map-key'),
    l: Math.min(...els.map(r => r.left)) - R.left,
    t: Math.min(...els.map(r => r.top)) - R.top + st,
    r: R.left + root.clientWidth - Math.max(...els.map(r => r.right)),
    b: Math.max(root.clientHeight, root.scrollHeight) - (Math.max(...els.map(r => r.bottom)) - R.top + st),
    pad: cs ? [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(parseFloat) : null,
    fit: map ? (map.classList.contains('kw-map-scroll') ? 'scroll' : map.classList.contains('kw-map-compact') ? 'compact' : 'normal') : null,
  };
}
"""
SIDES = ('t', 'r', 'b', 'l')
SIDE_KEY = {'t': 'top', 'r': 'right', 'b': 'bottom', 'l': 'left'}

# The content state the starvation rule keeps (written here from the brief, not imported from src).
PSTATE_JS = r"""
() => {
  const root = document.querySelector('.codex-visual-root');
  const map = root.querySelector('.kw-map');
  const on = s => !!root.querySelector(s);
  const p = root.querySelector('.kw-pad'), cs = p && getComputedStyle(p);
  return {
    sig: JSON.stringify({
      fit: map ? (map.classList.contains('kw-map-scroll') ? 'scroll' : map.classList.contains('kw-map-compact') ? 'compact' : 'normal') : null,
      vscroll: on('.kw-map-vscroll'), state: on('.kw-map-state'), capped: on('.kw-map-notices-capped'), keyOne: on('.kw-map-key-one'),
      summary: on('.kw-map-notice-summary'), keys: Array.from(root.querySelectorAll('.kw-map-key-line')).map(e => e.textContent),
      zero: root.querySelectorAll('.kw-trend-zero').length,
      rootScroll: [root.scrollWidth > root.clientWidth + 1, root.scrollHeight > root.clientHeight + 1] }),
    pad: cs ? [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(parseFloat) : null,
    hostH: p ? p.offsetHeight : null,
  };
}
"""

# Everything the visual draws sits inside the padded box: the wrapper's content box (its used padding, after any
# starvation yield) within the root. Tile mode: notices, key line, map region (whose edge fades are masks on it),
# state box and title, with nothing scrolling the root. Card grid: title, notice and cards, across; top in scroll
# coordinates.
PADBOX_JS = r"""
() => {
  const root = document.querySelector('.codex-visual-root'); const R = root.getBoundingClientRect();
  const p = root.querySelector('.kw-pad'); if (!p) return ['no .kw-pad wrapper'];
  const cs = getComputedStyle(p), pt = parseFloat(cs.paddingTop), pr = parseFloat(cs.paddingRight), pb = parseFloat(cs.paddingBottom), pl = parseFloat(cs.paddingLeft);
  const out = [], tile = p.classList.contains('kw-map-root'), st = root.scrollTop;
  const sel = tile ? '.kw-map-notices, .kw-map-key, .kw-map-body, .kw-map-state, .codex-visual-title' : '.codex-visual-title, .kw-grid-notice, .kw-card, .codex-visual-empty';
  for (const e of root.querySelectorAll(sel)) {
    const b = e.getBoundingClientRect(); if (!b.width) continue;
    const name = e.className.split(' ')[0];
    if (b.left < R.left + pl - 0.5) out.push(`${name} left ${b.left - R.left} < inset ${pl}`);
    if (b.right > R.left + root.clientWidth - pr + 0.5 && !(tile === false && root.scrollWidth > root.clientWidth)) out.push(`${name} right ${R.left + root.clientWidth - b.right} < inset ${pr}`);
    if (b.top - R.top + st < pt - 0.5) out.push(`${name} top ${b.top - R.top + st} < inset ${pt}`);
    if (tile && b.bottom > R.top + root.clientHeight - pb + 0.5) out.push(`${name} bottom ${R.top + root.clientHeight - b.bottom} < inset ${pb}`);
  }
  if (tile && (root.scrollHeight > root.clientHeight + 1 || root.scrollWidth > root.clientWidth + 1)) out.push('the root scrolls in tile mode');
  return out;
}
"""

# A right-click and a click in each padding strip (the middle of the strip) and on the root. The hit element must be
# the padding wrapper inside the visual's root (never the host element, never a card); the event is dispatched at the
# hit element, so it reaches the visual's handlers only by bubbling, as a real one would.
STRIP_JS = r"""
async ([side, w]) => {
  const root = document.querySelector('.codex-visual-root'); const R = root.getBoundingClientRect();
  root.scrollTop = side === 'b' ? root.scrollHeight : 0;
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const x = side === 'l' ? R.left + w / 2 : side === 'r' ? R.left + root.clientWidth - w / 2 : R.left + root.clientWidth / 2;
  const y = side === 't' ? R.top + w / 2 : side === 'b' ? R.top + root.clientHeight - w / 2 : R.top + root.clientHeight / 2;
  const el = document.elementFromPoint(x, y);
  const hit = { cls: el ? el.className : null, inRoot: !!el && root.contains(el), pad: !!el && el.classList.contains('kw-pad'), card: !!(el && el.closest('.kw-card')) };
  const rc = KW.instances.host.receipts;
  const n = rc.contextMenus.length;
  el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  hit.menu = rc.contextMenus.slice(n);
  const before = rc.clearCalls;
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  await new Promise(r => setTimeout(r, 30));
  hit.cleared = rc.clearCalls - before;
  hit.selected = KW.instances.host.visual.selectedIds.length;
  hit.x = Math.round(x * 100) / 100; hit.y = Math.round(y * 100) / 100;
  return hit;
}
"""


def close(m):
    try:
        m.context.close()
    except Exception:
        pass


@case('CP01', 'Content padding absent or switched off: every tile and Card grid case draws as the pre-padding head (DOM and PNG) (T1)')
def cp01(s, c):
    r = Session(s.browser, str(ref_bundle()))
    runs = [(n, th, vp, None) for n in TFX for th, vp in (('light', 'narrow'), ('dark', 'wide'), ('hc', (300, 200)))]
    off = pad(32, 32, 32, 32, show=False)
    runs += [(n, th, vp, off) for n in ('tile-a-notices', 'tile-b', 'tile-c-overflow', 'tile-state-mismatch') for th, vp in (('light', 'wide'), ('light', (300, 200)))]
    runs += [(n, th, vp, None) for n in ('defaults', 'title-on', 'gap-60', 'cols-3', 'empty-dataview') for th, vp in (('light', 'narrow'), ('hc', 'wide'))]
    runs += [(n, 'light', 'wide', ov) for n in ('defaults', 'title-on', 'empty-dataview', 'empty-rows') for ov in (None, off, {'contentPadding': {'top': 40}})]
    same = 0
    try:
        for name, theme, vp, ov in runs:
            a, b = mount_fx(s, name, theme, vp, ov), mount_fx(r, name, theme, vp, ov)
            what = f'{name} {theme} {vp}{" " + json.dumps(ov) if ov else ""}'
            da, db = a.dom(), b.dom()
            pa, pb = a.page.screenshot(), b.page.screenshot()
            c.true(da == db, f'{what}: DOM differs from {PAD_REF}')
            c.true(pa == pb, f'{what}: PNG differs from {PAD_REF}')
            c.true('kw-pad' not in da, f'{what}: no padding wrapper while the card is off')
            c.clean(a, what)
            same += (da == db and pa == pb)
            close(a)
            close(b)
    finally:
        r.close()
    c.true(len(runs) >= 110, f'at least 110 comparisons ({len(runs)})')
    c.notes.append(f'CP01: {same}/{len(runs)} identical to {PAD_REF}')


CP_MODES = (('defaults', 'narrow'), ('title-on', 'narrow'), ('tile-a-notices', 'wide'), ('tile-b', 'wide'), ('tile-c-overflow', 'wide'))


@case('CP02', 'Content padding: each side at 0, 8 and 32 moves that content edge by exactly N in every mode; the other sides stay (T2)')
def cp02(s, c):
    for name, vp in CP_MODES:
        m = mount_fx(s, name, 'light', vp, pad(0, 0, 0, 0))
        base = m.js(EDGES_JS)
        close(m)
        for g in ('cards', 'rows'):
            for k in ('l', 'r'):
                if base[g]:
                    c.true(abs(base[g][k]) <= 0.05, f'{name} at 0: the {g} {SIDE_KEY[k]} edge is the visual edge ({base[g][k]:.2f})')
        for k in SIDES:
            # 0.51: scrollHeight is a whole number, so a Card grid's bottom edge rounds (title-on: a 41.5px title row).
            c.true(abs(base[k]) <= 0.51, f'{name} at 0: the {SIDE_KEY[k]} content edge is the visual edge ({base[k]:.2f})')
        for k in SIDES:
            for n in (0, 8, 32):
                vals = {x: (n if x == k else 0) for x in SIDES}
                m = mount_fx(s, name, 'light', vp, pad(vals['t'], vals['r'], vals['b'], vals['l']))
                e = m.js(EDGES_JS)
                what = f'{name} {vp} {SIDE_KEY[k]}={n}'
                c.true(abs(e[k] - base[k] - n) <= 0.05, f'{what}: the {SIDE_KEY[k]} edge moves by exactly {n} ({e[k] - base[k]:.2f})')
                for o in SIDES:
                    if o != k:
                        c.true(abs(e[o] - base[o]) <= 0.05, f'{what}: the {SIDE_KEY[o]} edge stays ({e[o] - base[o]:.2f})')
                for g in ('cards', 'rows'):
                    for o in ('l', 'r'):
                        if base[g]:
                            d = e[g][o] - base[g][o]
                            c.true(abs(d - (n if o == k else 0)) <= 0.05, f'{what}: the {g} {SIDE_KEY[o]} edge moves by {n if o == k else 0} ({d:.2f})')
                c.eq(e['pad'], [vals['t'], vals['r'], vals['b'], vals['l']], f'{what}: no yield at this size')
                c.eq(e['fit'], base['fit'], f'{what}: same tile fit')
                c.clean(m, what)
                close(m)


CP3_FX = ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch', 'defaults', 'title-on', 'empty-rows')
CP3_RUNS = [(th, vp) for vp in ('narrow', 'wide', 'w240', 's300x140', 's300x200') for th in ('light', 'hc')] + [('dark', 'wide')]


@case('CP03', 'Content padding 0, 8 and 32: no overlap, overflow or clipped text, and everything inside the padded box, at the overlap suite sizes (T3)')
def cp03(s, c):
    judged = 0
    for name in CP3_FX:
        for theme, vp in CP3_RUNS:
            for n in (0, 8, 32):
                m = mount_fx(s, name, theme, vp, pad(n, n, n, n))
                what = f'{name} {theme} {vp} padding {n}'
                if name in TFX:
                    c.eq(m.js(CHECK_JS, [])['findings'], [], f'{what}: overlap findings')
                c.eq(m.js(PADBOX_JS), [], f'{what}: inside the padded box')
                c.clean(m, what)
                judged += 1
                close(m)
    c.notes.append(f'CP03: {judged} cases judged')


@case('CP04', 'Content padding 32: a right-click and a click in each strip and on the root reach the visual (context menu with no identity, selection cleared) (T4)',
      split='Desktop focus mode: a right-click in a 32px strip of a saved report opens the visual\'s menu, not host chrome '
            '(the host overlay of feedback_pbi_padding_deadzone cannot be mocked)')
def cp04(s, c):
    for name, vp in (('defaults', 'narrow'), ('tile-a-notices', 'wide'), ('tile-b', 'wide'), ('tile-c-overflow', 'wide')):
        for k in SIDES:
            m = mount_fx(s, name, 'light', vp, pad(32, 32, 32, 32))
            m.act('.kw-card', 0, 'click')
            c.true(KW_SEL(m) >= 1, f'{name}: a card is selected before the strip click')
            h = m.js(STRIP_JS, [k, 32])
            what = f'{name} {SIDE_KEY[k]} strip'
            c.true(h['inRoot'] and h['pad'] and not h['card'], f'{what}: the hit element is the padding wrapper inside the root ({h["cls"]})')
            c.eq([x['empty'] for x in h['menu']], [True], f'{what}: one context menu, no identity')
            c.eq([x['pos'] for x in h['menu']], [{'x': h['x'], 'y': h['y']}], f'{what}: menu at the pointer')
            c.eq((h['cleared'], h['selected']), (1, 0), f'{what}: the click clears the selection as empty space does')
            c.clean(m, what)
            close(m)
        m = mount_fx(s, name, 'light', vp, pad(32, 32, 32, 32))
        n = len(m.rx()['contextMenus'])
        m.act('root', 0, 'contextmenu')
        c.eq([x['empty'] for x in m.rx()['contextMenus'][n:]], [True], f'{name}: context menu on the root, no identity')
        close(m)


CP5_FX = ('tile-a-notices', 'tile-b-notices', 'tile-c-notices', 'tile-a-nomatch', 'tile-a', 'tile-b', 'tile-c')
CP5_VPS = ('s300x140', 's300x160', 's300x200', 's360x240', 's480x360', 'narrow', 'w240', 's800x420', 'wide')


@case('CP05', 'Starvation: padding yields toward 0 before any content-state change, the too-small state included; never where it is not needed (T5)')
def cp05(s, c):
    yielded = []
    for name in CP5_FX:
        for vp in CP5_VPS:
            m0 = mount_fx(s, name, 'light', vp, pad(0, 0, 0, 0))
            z = m0.js(PSTATE_JS)
            close(m0)
            m = mount_fx(s, name, 'light', vp, pad(32, 32, 32, 32))
            p = m.js(PSTATE_JS)
            what = f'{name} {vp}'
            c.eq(p['sig'], z['sig'], f'{what}: padding 32 shows the content state of padding 0')
            if p['pad'] != [32, 32, 32, 32]:
                yielded.append(f'{what}={p["pad"]}')
            if vp == 'wide':  # 1024x560: every one of these lays out in full at padding 32 (CP02 measures the same)
                c.eq(p['pad'], [32, 32, 32, 32], f'{what}: no yield where the state holds at full padding')
            c.clean(m, what)
            close(m)
    c.true(len(yielded) >= 5, f'the rule is exercised: padding yielded in at least 5 cases ({len(yielded)})')
    # Card grid across: the columns' minimum (one 240px column) must fit; 300 wide leaves 60 for the pair.
    for w, want in ((240, [32, 0, 32, 0]), (300, [32, 30, 32, 30]), (360, [32, 32, 32, 32])):
        m = mount_fx(s, 'defaults', 'light', (w, 520), pad(32, 32, 32, 32))
        p = m.js(PSTATE_JS)
        c.eq(p['pad'], want, f'Card grid {w}x520: horizontal padding yields to fit one 240px column')
        c.eq(json.loads(p['sig'])['rootScroll'][0], False, f'Card grid {w}x520: no sideways scroll')
        close(m)
    # Card grid down: a wall that fits its height without padding never scrolls because of padding.
    m = mount_fx(s, 'defaults', 'light', 'wide', pad(0, 0, 0, 0))
    h0 = m.js(PSTATE_JS)['hostH']
    close(m)
    for room in (10, 40):
        m0 = mount_fx(s, 'defaults', 'light', (1024, h0 + room), pad(0, 0, 0, 0))
        c.eq(json.loads(m0.js(PSTATE_JS)['sig'])['rootScroll'][1], False, f'Card grid control: fits 1024x{h0 + room} at padding 0')
        close(m0)
        m = mount_fx(s, 'defaults', 'light', (1024, h0 + room), pad(32, 32, 32, 32))
        p = m.js(PSTATE_JS)
        c.eq(json.loads(p['sig'])['rootScroll'][1], False, f'Card grid 1024x{h0 + room}: padding does not make the wall scroll')
        c.eq(p['pad'][0] + p['pad'][2], room // 2 * 2 if room % 2 == 0 else room - 1, f'Card grid 1024x{h0 + room}: top + bottom yield to the room left ({p["pad"]})')
        close(m)
    c.notes.append('CP05 yielded: ' + ', '.join(yielded))


@case('CP06', 'Odd saved values clamp safely: negative 0, over 64 is 64, fractions round, text, NaN and null take the default 14; only show=true switches it on (T6)')
def cp06(s, c):
    want = [(-5, 0), (100, 64), (64, 64), (12.6, 13), (12.4, 12), ('20', 20), ('abc', 14), (None, 14), (float('nan'), 14),
            (float('inf'), 64), (float('-inf'), 0), (True, 14), ('', 14)]
    # Sizes where even 64 all round starves nothing, so the drawn padding is the clamped value itself.
    for name, vp in (('tile-b', (1400, 900)), ('defaults', 'wide')):
        for v, n in want:
            m = mount_fx(s, name, 'light', vp, pad(v, v, v, v))
            p = m.js(PSTATE_JS)
            c.eq(p['pad'], [n, n, n, n], f'{name}: saved value {v!r} draws {n}')
            c.clean(m, f'{name} {v!r}')
            close(m)
        for show in ('true', 1, None, False):
            m = mount_fx(s, name, 'light', vp, pad(20, 20, 20, 20, show=show))
            c.eq(m.js('() => !!document.querySelector(".kw-pad")'), False, f'{name}: show={show!r} stays automatic')
            close(m)


CP_FM_JS = r"""
() => { const m = KW.instances.host.visual.getFormattingModel();
  const uids = m.cards.map(c => c.uid); const card = m.cards.find(c => String(c.uid).startsWith('contentPadding'));
  if (!card) return { uids };
  const slices = card.groups.flatMap(g => g.slices).map(s => ({ name: s.displayName, prop: s.control.properties.descriptor.propertyName,
    value: s.control.properties.value, min: s.control.properties.options.minValue.value, max: s.control.properties.options.maxValue.value }));
  return { uids, name: card.displayName, toggle: card.topLevelToggle && card.topLevelToggle.control.properties.value,
    toggleProp: card.topLevelToggle && card.topLevelToggle.control.properties.descriptor.propertyName, slices }; }
"""


@case('CP07', 'Composition: no earlier padding property exists; Gap, Visual border and title compose with the inset; the pane card reads its names from resources (T7)')
def cp07(s, c):
    main = json.loads(subprocess.run(['git', '-C', str(REPO), 'show', 'main:capabilities.json'], capture_output=True, text=True, check=True).stdout)
    now = json.loads((REPO / 'capabilities.json').read_text())
    rx = re.compile(r'pad|margin|inset|spacing', re.I)
    c.eq([f'{o}.{p}' for o, d in main['objects'].items() for p in d.get('properties', {}) if rx.search(o + p)], [], 'main has no padding-like property')
    c.eq(sorted(f'{o}.{p}' for o, d in now['objects'].items() for p in d.get('properties', {}) if rx.search(o + p)),
         ['contentPadding.bottom', 'contentPadding.left', 'contentPadding.right', 'contentPadding.show', 'contentPadding.top'], 'the only padding-like properties are the new card')
    # Gap stays the space between cards/tiles; the inset replaces only the outer gutter.
    m = mount_fx(s, 'gap-60', 'light', 'wide', pad(8, 8, 8, 8))
    g = m.js('() => { const cs = Array.from(document.querySelectorAll(".kw-card")).slice(0, 2).map(e => e.getBoundingClientRect()); '
             'const R = document.querySelector(".codex-visual-root").getBoundingClientRect(); return [cs[0].left - R.left, cs[0].top - R.top, cs[1].left - cs[0].right]; }')
    c.eq([round(x, 2) for x in g], [8, 8, 60], 'Card grid Gap 60 + padding 8: first card at 8,8; gap 60 between cards')
    close(m)
    m = mount_fx(s, 'tile-b', 'light', 'wide', render.deep_merge(pad(8, 8, 8, 8), {'layout': {'cardGap': 30}}))
    e = m.js(EDGES_JS)
    gap = m.js('() => getComputedStyle(document.querySelector(".kw-map")).columnGap')
    c.eq((round(e['l'], 2), round(e['t'], 2), gap), (8, 8, '30px'), 'tiles Gap 30 + padding 8: tiles at 8,8; map gap 30')
    close(m)
    # Visual border: drawn on the host element, outside the root; the inset is measured from the root's inner edge.
    for name, vp in (('defaults', 'narrow'), ('tile-a-notices', 'wide')):
        m = mount_fx(s, name, 'light', vp, render.deep_merge(pad(10, 10, 10, 10), {'visualBorder': {'show': True, 'width': 4}}))
        e = m.js(EDGES_JS)
        bw = m.js('() => getComputedStyle(document.querySelector(".codex-visual-root").parentElement).borderTopWidth')
        c.eq((round(e['l'], 2), round(e['t'], 2), round(e['r'], 2)), (10, 10, 10), f'{name}: border {bw} + padding 10: content 10 inside the root')
        c.clean(m, f'{name} border')
        close(m)
    # Title: inside the inset, at the inset.
    m = mount_fx(s, 'title-on', 'light', 'wide', pad(20, 20, 20, 20))
    t = m.js('() => { const b = document.querySelector(".codex-visual-title").getBoundingClientRect(), R = document.querySelector(".codex-visual-root").getBoundingClientRect(); return [b.left - R.left, b.top - R.top]; }')
    c.eq([round(x, 2) for x in t], [20, 20], 'title at the inset')
    close(m)
    # The pane card: after Tile map, toggle off by default, four 0..64 sides at 14, names from resources.
    m = mount_fx(s, 'defaults', 'light', 'narrow')
    fm = m.js(CP_FM_JS)
    c.eq(fm['uids'].index('contentPadding-card') - fm['uids'].index('tileMap-card'), 1, 'Content padding sits after Tile map')
    c.eq((fm['name'], fm['toggle'], fm['toggleProp']), (STRINGS['ContentPadding_Card'], False, 'show'), 'card name from resources; header toggle off')
    c.eq([(x['name'], x['prop'], x['value'], x['min'], x['max']) for x in fm['slices']],
         [(STRINGS[f'ContentPadding_{k}'], k.lower(), 14, 0, 64) for k in ('Top', 'Right', 'Bottom', 'Left')], 'four sides, 0..64, default 14')
    m.js('() => { KW.instances.host.config.strings.ContentPadding_Top = "Haut"; }')
    c.eq(m.js(CP_FM_JS)['slices'][0]['name'], 'Haut', 'a changed resource string renames the slice (names are read from resources)')
    close(m)


def KW_SEL(m):
    return m.js('() => KW.instances.host.visual.selectedIds.length')


# ─── runner ─────────────────────────────────────────────────────────────────────────────────────────
def _worker(batch):
    from playwright.sync_api import sync_playwright
    ids, bundle = batch
    out = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for cid in ids:
            spec = CASES[cid]
            c = Check()
            s = Session(browser, bundle)
            t0 = time.time()
            try:
                spec['fn'](s, c)
                status = 'FAIL' if c.fails else 'PASS'
            except Exception as error:  # a harness exception is never a pass
                status = 'ERROR'
                c.fails.append(f'{type(error).__name__}: {str(error)[:400]}')
            finally:
                s.close()
            out.append({'id': cid, 'status': status, 'fails': c.fails, 'notes': c.notes, 'seconds': round(time.time() - t0, 1)})
        browser.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--jobs', type=int, default=int(os.environ.get('KW_JOBS', '8')))
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--perf-json', default='')
    args = ap.parse_args()
    if args.list:
        for cid, spec in CASES.items():
            kind = 'desktop' if spec['desktop'] else 'split' if spec['split'] else 'harness'
            print(f'{cid}\t{kind}\t{spec["title"]}')
        print(f'{len(CASES)} registered')
        return
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        print(f'missing bundle {bundle}: run node tests/build.cjs first')
        sys.exit(2)
    wanted = [x for x in args.only.split(',') if x] or list(CASES)
    unknown = [x for x in wanted if x not in CASES]
    if unknown:
        print(f'unknown case ids {unknown}')
        sys.exit(2)
    runnable = [cid for cid in wanted if not CASES[cid]['desktop']]
    # B14 (performance) runs alone in its worker so timings are not shared with other cases' browsers.
    jobs = max(1, min(args.jobs, len(runnable)))
    batches = [[] for _ in range(jobs)]
    for i, cid in enumerate(sorted(runnable, key=lambda x: x != 'B14')):
        batches[i % jobs].append(cid)
    results = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for part in pool.map(_worker, [(b, str(bundle)) for b in batches if b]):
            for r in part:
                results[r['id']] = r
    passed = failed = errors = 0
    desktop = []
    for cid in wanted:
        spec = CASES[cid]
        if spec['desktop']:
            desktop.append(cid)
            print(f'DESKTOP {cid} {spec["title"]} -- {spec["desktop"]}')
            continue
        r = results[cid]
        extra = f' (+ Desktop half pending: {spec["split"]})' if spec['split'] else ''
        print(f'{r["status"]} {cid} {spec["title"]} [{r["seconds"]}s]{extra}')
        for f in r['fails']:
            print(f'    {f}')
        if spec['split']:
            desktop.append(f'{cid}/desktop-half')
        passed += r['status'] == 'PASS'
        failed += r['status'] == 'FAIL'
        errors += r['status'] == 'ERROR'
    perf = results.get('B14', {}).get('notes') or []
    if perf:
        rows = json.loads(perf[0])
        for p in rows:
            print(f"PERF {p['style']:<14} regions={p['regions']} points/region={p['points'] if p['points'] else p['rows'] // p['regions']} "
                  f"rows={p['rows']} tiles={p['tiles']} maxUpdateMs={p['maxMs']} maxNodesPerTile={p['maxNodesPerTile']}")
        if args.perf_json:
            Path(args.perf_json).write_text(json.dumps(rows, indent=1))
    # A whole-case Desktop item (B01) is selected but never run here: it is neither passed nor failed. Name it in the
    # line so selected = passed + failed + harness errors + not run, and refuse a count that does not close.
    not_run = [cid for cid in wanted if CASES[cid]['desktop']]
    print(f'TILE_CASES: {len(CASES)} registered, {len(wanted)} selected, {passed} passed, {failed} failed, {errors} harness errors, '
          f'{len(not_run)} not run (Desktop-only: {", ".join(not_run) or "none"}), '
          f'{len(desktop)} desktop-only items (G7: {", ".join(desktop)})')
    if passed + failed + errors + len(not_run) != len(wanted):
        print(f'TILE_CASES: COUNT DOES NOT CLOSE ({passed}+{failed}+{errors}+{len(not_run)} != {len(wanted)})')
        sys.exit(2)
    sys.exit(2 if errors else 1 if failed else 0)


if __name__ == '__main__':
    main()
