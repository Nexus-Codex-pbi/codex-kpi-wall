#!/usr/bin/env python3
"""Keep report colours (codexTheme.keepReportColours) and Show Background (background.show), Card grid and
Geographic tiles. Ports the case shape of KPI Sparkline R51/R56/R61/R62 (pbiKpiSparklineCard 9bc8afc, 1e0d719,
4b4b048, 47e52e2); no numbers copied. Every case mounts the BUILT bundle ($KW_OUT/bundle/visual.js) through the
mock host in headless Chromium.

  K01  Forced-mode author text ink, Card grid (coordinator ruling desk5: the Keep report colours toggle is withdrawn,
       so K01 asserts the standing forcedInk rule): with Dark, Neon or Light forced, the title, every label, headline
       and subtitle set to Green / Orange / Red / #008000 / #D13438 / #FFA500 / #101018 / #f4f4f4 are painted as set
       exactly when that colour reads >= 4.5:1 on what the text sits on, and flipped to a mode ink that reads >= 4.5:1
       otherwise (both outcomes must occur); Automatic paints every one as set; untouched defaults read >= 4.5:1; a
       report saved with the withdrawn toggle renders as one without it; high contrast still wins.
  K02  The same for Geographic tiles A (signed trend), B (wall cards) and C (columns).
  K03  Chrome guard (shared forcedChrome): a Card Border and a Visual Border colour that separates from the forced
       surface (the six colours above) is painted exactly as Automatic paints it; one that does not (#14142e on Dark
       and Neon, #f6f6f6 on Light) is replaced by the mode's border token, at >= 1.3:1.
  G01  Show Background off, every mode (Automatic/Light/Dark/Neon) and display mode (grid, A, B, C, landing):
       no fill on the root; Visual Border, corner brackets, edge-to-edge root and a right-click on empty space
       (context menu with no identity) unchanged; high contrast DOM identical off vs on.
  G02  Show Background off on a light page #e8f0e0 and a dark page palette #101020 x 4 modes x grid/A/B/C:
       every visible text >= 4.5:1 against what it sits on, every card/tile edge on the page >= 1.3:1 (A's
       signed edge is a mark: reported, not asserted); marks measured and reported.
  G03  Show Background off takes its ink from the host palette, not the saved Background Colour: a saved
       #123456 on a light page inks like the page; the palette foreground is used where it reads >= 4.5:1 and
       not where it does not; forced Light/Dark/Neon off ink and chrome equal Automatic off (marks may differ);
       Keep report colours colours verbatim off.

  python3 tests/fxbg_cases.py [--only K01,G02] [--jobs N]
Prints one line per case and  FXBG_CASES: <n> registered, <p> passed, <f> failed, <e> harness errors
Exit 0 all passed, 1 a case failed, 2 harness error (never reported as a pass).
"""
import argparse
import colorsys
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render  # noqa: E402

BUNDLE = render.OUT_ROOT / 'bundle' / 'visual.js'
FIX = render.load_fixtures('fixtures.json')
TFIX = render.load_fixtures('fixtures_tile.json')
NAMES = {'Green': (0, 128, 0), 'Orange': (255, 165, 0), 'Red': (255, 0, 0)}
COLOURS = ['Green', 'Orange', 'Red', '#008000', '#D13438', '#FFA500']
FORCED = ['dark', 'neon', 'light']
LIGHT_PAGE, LIGHT_FG = '#e8f0e0', '#14141f'
DARK_PAGE, DARK_FG = '#101020', '#e8e6ff'
TITLE = {'titleSettings': {'showTitle': True, 'titleText': 'Regional KPIs'}}
SAVED_DARK_BG = {'background': {'backgroundColor': {'solid': {'color': '#123456'}}}}
OFF = {'background': {'show': False}}
KEEP = {'codexTheme': {'keepReportColours': True}}
# Display modes: (label, fixture set, fixture name, overlay)
DISPLAYS = [
    ('grid', 'legacy', 'defaults', {}),
    ('A', 'tile', 'tile-a', {}),
    ('B', 'tile', 'tile-b-target', {}),
    ('C', 'tile', 'tile-c', {}),
]


def rgb(c):
    if c in NAMES:
        r, g, b = NAMES[c]
    else:
        h = c.lstrip('#')
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f'rgb({r}, {g}, {b})'


def mode_obj(mode):
    if mode == 'neon':
        return {'codexTheme': {'mode': 'dark', 'neon': True}}
    if mode in ('dark', 'light'):
        return {'codexTheme': {'mode': mode}}
    return {}


def solid(c):
    return {'solid': {'color': c}}


def merge(*parts):
    out = {}
    for p in parts:
        out = render.deep_merge(out, p)
    return out


def inks(c):
    """Every fx-capable ink set to c."""
    return {'titleSettings': {'titleColor': solid(c)}, 'valueStyle': {'color': solid(c)},
            'labelStyle': {'color': solid(c)}, 'subtitleStyle': {'subtitleColor': solid(c)}}


def spec(display, overlay, page=LIGHT_PAGE, fg=None, hc=False, w=1024, h=560, menu=False, dom=False):
    label, fset, fname, base = next(d for d in DISPLAYS if d[0] == display) if display != 'landing' \
        else ('landing', 'legacy', 'no-rows', {})
    return {'display': label, 'fset': fset, 'fixture': fname, 'overlay': merge(base, overlay), 'page': page,
            'fg': fg, 'hc': hc, 'w': w, 'h': h, 'menu': menu, 'dom': dom}


PROBE_JS = r"""
async (opt) => {
  const parse = c => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return null;
    const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (t, u) => { const a = t[3]; return [t[0] * a + u[0] * (1 - a), t[1] * a + u[1] * (1 - a), t[2] * a + u[2] * (1 - a), 1]; };
  const lin = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = c => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const page = parse(getComputedStyle(document.body).backgroundColor);
  const host = document.getElementById('host');
  // What an element sits on: the opaque/translucent background-colours of its ancestors, composited over the page.
  const backdropOf = el => { const chain = [];
    for (let e = el; e && e !== document.body; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c[3] > 0) chain.push(c); }
    let acc = page; for (let i = chain.length - 1; i >= 0; i--) acc = over(chain[i], acc); return acc; };
  const opacityOf = el => { let o = 1; for (let e = el; e && e !== document.body; e = e.parentElement) o *= Number(getComputedStyle(e).opacity); return o; };
  const visible = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
  const hex = c => '#' + c.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  const texts = [];
  for (const el of host.querySelectorAll('*')) {
    if (!Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    if (!visible(el) || opacityOf(el) < 0.999) continue;
    const bd = backdropOf(el); const fgc = parse(getComputedStyle(el).color); if (!fgc) continue;
    const seen = over(fgc, bd);
    texts.push({ cls: el.className && el.className.baseVal === undefined ? String(el.className) : el.tagName, text: el.textContent.trim().slice(0, 30),
      color: hex(seen), on: hex(bd), ratio: Math.round(ratio(seen, bd) * 100) / 100 });
  }
  const cards = Array.from(host.querySelectorAll('.kw-card')).filter(visible).map(el => {
    const bd = backdropOf(el.parentElement); const b = parse(getComputedStyle(el).borderTopColor) || [0, 0, 0, 0];
    const seen = over(b, bd);
    return { cls: String(el.className), sign: el.dataset.sign || null, raw: getComputedStyle(el).borderTopColor,
      bg: getComputedStyle(el).backgroundColor, color: hex(seen), on: hex(bd), ratio: Math.round(ratio(seen, bd) * 100) / 100 };
  });
  const chips = Array.from(host.querySelectorAll('.kw-scroll-chip.kw-on')).filter(visible).map(el => {
    const bd = backdropOf(el); const seen = over(parse(getComputedStyle(el).borderTopColor), bd);
    return { color: hex(seen), on: hex(bd), ratio: Math.round(ratio(seen, bd) * 100) / 100 }; });
  // Marks (data and accent colours, WCAG 1.4.11 graphical objects): G02 asserts >= 3:1 with the fill off.
  // `track` (an unlit strip segment) is chrome, judged against the 1.3:1 chrome floor like an edge.
  const marks = [], tracks = [];
  const push = (arr, kind, css, bd) => { const c = parse(css); if (!c || c[3] === 0) return; const s = over(c, bd);
    arr.push({ kind, color: hex(s), on: hex(bd), ratio: Math.round(ratio(s, bd) * 100) / 100 }); };
  const side = e => { const cs = getComputedStyle(e);
    for (const k of ['Top', 'Right', 'Bottom', 'Left']) if (cs['border' + k + 'Style'] !== 'none' && parseFloat(cs['border' + k + 'Width']) > 0) return cs['border' + k + 'Color'];
    return null; };
  const cardBd = e => backdropOf(e.closest('.kw-card') || e);
  host.querySelectorAll('.kw-bar, .kw-corner2').forEach(e => { const c = side(e); if (c) push(marks, 'accent', c, cardBd(e)); });
  host.querySelectorAll('.kw-strip').forEach(st => { const card = st.closest('.kw-card'); const bar = card && card.querySelector('.kw-bar');
    const lit = bar ? side(bar) : null;
    st.querySelectorAll(':scope > span').forEach(e => { const c = getComputedStyle(e).backgroundColor;
      push(lit && c === lit ? marks : tracks, lit && c === lit ? 'strip' : 'track', c, cardBd(e)); }); });
  // A history column is a tint inside a full-ink 1px edge (the edge carries 1.4.11); the latest column is solid.
  host.querySelectorAll('path.kw-col-latest').forEach(e => push(marks, 'column', getComputedStyle(e).fill, cardBd(e)));
  host.querySelectorAll('path.kw-col-history').forEach(e => push(marks, 'column-edge', getComputedStyle(e).stroke, cardBd(e)));
  host.querySelectorAll('.kw-trend-line').forEach(e => push(marks, 'trend', getComputedStyle(e).stroke, cardBd(e)));
  // A sign edge borders the page outside and the tile inside: both sides are judged.
  host.querySelectorAll('.kw-tile[data-sign="pos"], .kw-tile[data-sign="neg"]').forEach(e => {
    push(marks, 'sign-edge', getComputedStyle(e).borderTopColor, backdropOf(e.parentElement));
    push(marks, 'sign-edge-in', getComputedStyle(e).borderTopColor, backdropOf(e)); });
  host.querySelectorAll('.codex-card-signature').forEach(e => { const c = side(e); if (c && getComputedStyle(e).display !== 'none') push(marks, 'signature', c, backdropOf(e.parentElement)); });
  const all = s => Array.from(host.querySelectorAll(s)).map(e => getComputedStyle(e).color);
  const hs = getComputedStyle(host); const hr = host.getBoundingClientRect();
  const root = host.querySelector('.codex-visual-root'); const rr = root ? root.getBoundingClientRect() : null;
  const out = {
    hostBg: hs.backgroundColor, hostBgImage: hs.backgroundImage, hostBorder: hs.borderTopColor, hostBorderStyle: hs.borderTopStyle,
    hostRect: [hr.left, hr.top, hr.width, hr.height], rootRect: rr ? [rr.left, rr.top, rr.width, rr.height] : null,
    rootBg: root ? getComputedStyle(root).backgroundColor : null,
    brackets: host.querySelectorAll('.codex-card-signature').length,
    bracketColors: Array.from(host.querySelectorAll('.codex-card-signature')).map(e => getComputedStyle(e).borderTopColor),
    title: all('.codex-visual-title'), eye: all('.kw-eye'), val: all('.kw-val, .kw-tile-val'), sub: all('.kw-sub:not(.kw-tile-src)'),
    cellBg: Array.from(host.querySelectorAll('.kw-card')).map(e => getComputedStyle(e).backgroundColor),
    texts, cards, chips, marks, tracks,
    bars: Array.from(host.querySelectorAll('.kw-bar')).map(side).filter(Boolean),
    colFills: Array.from(host.querySelectorAll('path.kw-col-latest')).map(e => getComputedStyle(e).fill),
    sigColors: Array.from(host.querySelectorAll('.codex-card-signature')).map(side).filter(Boolean),
  };
  if (opt.menu) {
    // A right-click on empty space (not on a card/tile): the menu opens with no identity.
    const inst = KW.instances.host; const before = inst.receipts.contextMenus.length;
    let pt = null;
    for (const [x, y] of [[3, hr.height - 3], [hr.width - 3, hr.height - 3], [hr.width / 2, hr.height - 3], [3, 3], [hr.width - 3, 3], [3, hr.height / 2]]) {
      const e = document.elementFromPoint(hr.left + x, hr.top + y);
      if (e && host.contains(e) && !e.closest('.kw-card')) { pt = [x, y, e]; break; }
    }
    if (pt) { pt[2].dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: hr.left + pt[0], clientY: hr.top + pt[1] }));
      await new Promise(r => setTimeout(r, 0)); }
    const got = inst.receipts.contextMenus.slice(before);
    out.menu = { point: pt ? [pt[0], pt[1], String(pt[2].className)] : null, calls: got };
  }
  if (opt.dom) out.dom = kwSerialize();
  return out;
}
"""


def _run(batch):
    from playwright.sync_api import sync_playwright
    items, bundle = batch
    out = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for key, s in items:
            fixture = (FIX if s['fset'] == 'legacy' else TFIX)[s['fixture']]
            config = render.mount_config(fixture, 'hc' if s['hc'] else 'light', s['w'], s['h'], s['overlay'])
            if not s['hc']:
                config['pageBackground'] = s['page']
                if s['fg']:
                    config['paletteForeground'] = s['fg']
            ctx, page, errors = render.make_page(browser, s['w'], s['h'], Path(bundle))
            try:
                page.evaluate('c => KW.mountVisual(c)', config)
                page.evaluate('KW.settle()')
                r = page.evaluate(PROBE_JS, {'menu': s['menu'], 'dom': s['dom']})
                r['failed'] = page.evaluate('KW.instances.host.receipts.failed')
                r['errors'] = list(errors)
            except Exception as error:  # never silent
                r = {'exception': str(error), 'errors': list(errors)}
            finally:
                ctx.close()
            out.append((key, r))
        browser.close()
    return out


# ─── cases: each returns (specs: {key: spec}, judge(results) -> (ok, lines)) ─────────────────────────────
# K01-K03 were written for the Keep report colours toggle (f9ad9b6), withdrawn by the owner (6b39904). Coordinator
# ruling desk5 (2026-11-24): they now assert the standing rule instead. A forced Light / Dark / Neon keeps an explicit
# author TEXT ink while it reads at >= 4.5:1 on what it sits on and flips it to the mode ink otherwise (shared
# forcedInk); an explicit Card Border / Visual Border colour is kept while it separates at >= 1.3:1 and replaced by
# the mode's border token otherwise (shared forcedChrome). A report saved with the withdrawn toggle renders as one
# without it.
AUTHOR_TEXT = ('codex-visual-title', 'kw-eye', 'kw-val', 'kw-tile-val', 'kw-sub')
INK_COLOURS = COLOURS + ['#101018', '#f4f4f4']


def hex_of(c):
    if c in NAMES:
        return '#' + ''.join(f'{v:02x}' for v in NAMES[c])
    return c.lower()


def _lum(h):
    h = h.lstrip('#')
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def case_k01():
    return ink_case(['grid'])


def case_k02():
    return ink_case(['A', 'B', 'C'])


def ink_case(displays):
    specs = {}
    for d in displays:
        for c in INK_COLOURS:
            specs[f'{d}/auto/{c}'] = spec(d, merge(TITLE, inks(c)))
            for m in FORCED:
                specs[f'{d}/{m}/{c}'] = spec(d, merge(TITLE, inks(c), mode_obj(m)))
        for m in FORCED:
            specs[f'{d}/{m}/default'] = spec(d, merge(TITLE, mode_obj(m)))
        # A report saved with the withdrawn toggle (true) renders as one without it.
        specs[f'{d}/dark/#101018/saved-keep'] = spec(d, merge(TITLE, inks('#101018'), mode_obj('dark'), KEEP))
        specs[f'{d}/hc/Green'] = spec(d, merge(TITLE, inks('Green'), mode_obj('dark')), hc=True)

    def judge(res):
        lines, bad, kept, flipped = [], 0, 0, 0
        sites = ('title', 'eye', 'val', 'sub')
        for d in displays:
            for c in INK_COLOURS:
                want, h = rgb(c), hex_of(c)
                auto = res[f'{d}/auto/{c}']
                for site in sites:
                    if site == 'sub' and d in ('A', 'C'):
                        continue
                    wrong = [v for v in auto[site] if v != want]
                    if not auto[site] or wrong:
                        bad += 1
                        lines.append(f'    {d} auto {c}: {site} {wrong[:1] or "absent"}, want {want} as set')
                for m in FORCED:
                    r = res[f'{d}/{m}/{c}']
                    for site in sites:
                        if site == 'sub' and d in ('A', 'C'):
                            continue
                        if not r[site]:
                            bad += 1
                            lines.append(f'    {d} {m} {c}: no {site} element')
                    judged = [t for t in r['texts'] if any(k in t['cls'].split() for k in AUTHOR_TEXT)
                              and 'kw-tile-src' not in t['cls'].split()]
                    if not judged:
                        bad += 1
                        lines.append(f'    {d} {m} {c}: no author text measured')
                    for t in judged:
                        should_keep = contrast(h, t['on']) >= 4.5
                        is_kept = t['color'] == h
                        if should_keep != is_kept:
                            bad += 1
                            lines.append(f'    {d} {m} {c}: "{t["text"]}" ({t["cls"]}) painted {t["color"]} on {t["on"]}; '
                                         f'{h} reads {contrast(h, t["on"]):.2f}:1 there, want {"kept" if should_keep else "flipped"}')
                        elif not is_kept and t['ratio'] < 4.5:
                            bad += 1
                            lines.append(f'    {d} {m} {c}: "{t["text"]}" flipped to {t["color"]} at {t["ratio"]}:1 < 4.5')
                        kept += int(is_kept)
                        flipped += int(not is_kept)
            for m in FORCED:
                low = [t for t in res[f'{d}/{m}/default']['texts']
                       if any(k in t['cls'].split() for k in AUTHOR_TEXT) and t['ratio'] < 4.5]
                if low:
                    bad += 1
                    lines.append(f'    {d} {m} default inks: {len(low)} texts under 4.5:1, e.g. {low[0]}')
            a, b = res[f'{d}/dark/#101018/saved-keep'], res[f'{d}/dark/#101018']
            if any(a[s] != b[s] for s in sites):
                bad += 1
                lines.append(f'    {d}: a report saved with Keep report colours renders differently from one without it')
            hc = res[f'{d}/hc/Green']
            nonfg = [v for site in ('title', 'eye', 'val') for v in hc[site] if v != 'rgb(255, 255, 255)']
            if nonfg:
                bad += 1
                lines.append(f'    {d} high contrast painted {nonfg[0]}, want the HC foreground')
        if kept == 0 or flipped == 0:
            bad += 1
            lines.append(f'    sensitivity: kept {kept}, flipped {flipped}; both must be non-zero or the case cannot fail')
        lines = lines[:30] + ([f'    ... {len(lines) - 30} more'] if len(lines) > 30 else [])
        lines.insert(0, f'    forced modes: {kept} author text paints kept as set, {flipped} flipped to the mode ink')
        return bad == 0, lines
    return specs, judge


LOW_SEP = {'dark': '#14142e', 'neon': '#14142e', 'light': '#f6f6f6'}


def case_k03():
    specs = {}
    for d in ('grid', 'A', 'B', 'C'):
        for m in FORCED:
            for c in COLOURS + [LOW_SEP[m]]:
                b = {'cellBorder': {'show': True, 'width': 2, 'color': solid(c)},
                     'visualBorder': {'show': True, 'width': 2, 'color': solid(c)}}
                specs[f'{d}/{m}/{c}'] = spec(d, merge(b, mode_obj(m)))
                specs[f'{d}/{m}/{c}/auto'] = spec(d, merge(b, {'codexTheme': {'neon': True}} if m == 'neon' else {}))

    def judge(res):
        lines, bad, kept, replaced = [], 0, 0, 0
        for d in ('grid', 'A', 'B', 'C'):
            for m in FORCED:
                for c in COLOURS + [LOW_SEP[m]]:
                    f, a = res[f'{d}/{m}/{c}'], res[f'{d}/{m}/{c}/auto']
                    # A's tile edge is always its sign mark (muted for zero/blank), never the Card Border colour:
                    # in A only the Visual Border carries the picked colour.
                    edge = (lambda r: []) if d == 'A' else (lambda r: [x['raw'] for x in r['cards']])
                    same = edge(f) == edge(a) and f['hostBorder'] == a['hostBorder']
                    if c == LOW_SEP[m]:
                        if same:
                            bad += 1
                            lines.append(f'    {d} {m} {c}: a border that does not separate from the forced surface was '
                                         f'painted as set ({f["hostBorder"]}), want the mode border token')
                        # The replacement is the mode's border token (forcedChrome's contract), the same paint an
                        # untouched Card Border gets; its own separation is the token's, not judged here.
                        replaced += int(edge(f) != edge(a)) + int(f['hostBorder'] != a['hostBorder'])
                    else:
                        if not same:
                            bad += 1
                            lines.append(f'    {d} {m} {c}: borders {edge(f)[:1]} / {f["hostBorder"]} differ from Automatic '
                                         f'{edge(a)[:1]} / {a["hostBorder"]} (a separating colour is kept as set)')
                        kept += 1
        if replaced == 0 or kept == 0:
            bad += 1
            lines.append(f'    sensitivity: kept {kept}, replaced {replaced}; both must be non-zero')
        lines.insert(0, f'    forced modes: {kept} separating border colours kept as Automatic paints them, {replaced} low-separation paints replaced')
        return bad == 0, lines
    return specs, judge


MODES = ['auto', 'light', 'dark', 'neon']


# K04 (desk7, 2026-11-24): a tile's author text is judged against the TILE's own fill, not the card surface. The two
# part ways when the forced surface is see-through (Surface transparency 100 shows the page behind) while the tile
# keeps its opaque mode fill: forced Dark over a light page paints dark tiles on a light surface, forced Light over a
# dark page light tiles on a dark surface. Tile texts whose set colour reads >= 4.5:1 on the tile are kept as set,
# the others flipped to a mode ink that reads; the opaque surface (transparency 0) is the in-between control.
# desk8: the Card grid is judged the same way against the card's own fill (label, headline, subtitle); it was only
# reported (66 texts wrong at 91b1521).
K04_SCENES = [('dark', LIGHT_PAGE, None), ('light', DARK_PAGE, DARK_FG)]
K04_INKS = ['#101018', '#f4f4f4', '#ff8c00']
TILE_TEXT = ('kw-eye', 'kw-tile-val', 'kw-val', 'kw-sub')


def case_k04():
    specs = {}
    for d in ('grid', 'A', 'B', 'C'):
        for m, page, fg in K04_SCENES:
            for t in (100, 0):
                for c in K04_INKS:
                    specs[f'{d}/{m}/t{t}/{c}'] = spec(d, merge(TITLE, inks(c), {'codexTheme': {'mode': m, 'surfaceTransparency': t}}),
                                                     page=page, fg=fg)

    def judge(res):
        lines, bad, kept, flipped, apart, grid_wrong, grid_judged = [], 0, 0, 0, 0, 0, 0
        for d in ('grid', 'A', 'B', 'C'):
            for m, page, fg in K04_SCENES:
                for t in (100, 0):
                    for c in K04_INKS:
                        r = res[f'{d}/{m}/t{t}/{c}']
                        judged = [x for x in r['texts'] if any(k in x['cls'].split() for k in TILE_TEXT)
                                  and 'kw-tile-src' not in x['cls'].split()]
                        if not judged:
                            bad += 1
                            lines.append(f'    {d} {m} t{t} {c}: no author text measured')
                        for x in judged:
                            should_keep = contrast(c, x['on']) >= 4.5
                            # The card surface the pre-fix guard judged against: the page when see-through.
                            surface = page if t == 100 else x['on']
                            apart += int(should_keep != (contrast(c, surface) >= 4.5))
                            is_kept = x['color'] == c
                            wrong = should_keep != is_kept or (not is_kept and x['ratio'] < 4.5)
                            if d == 'grid':
                                grid_wrong += int(wrong)
                                grid_judged += 1
                            if should_keep != is_kept:
                                bad += 1
                                lines.append(f'    {d} {m} t{t} {c}: "{x["text"]}" ({x["cls"]}) painted {x["color"]} on {x["on"]}; '
                                             f'{c} reads {contrast(c, x["on"]):.2f}:1 there, want {"kept" if should_keep else "flipped"}')
                            elif not is_kept and x['ratio'] < 4.5:
                                bad += 1
                                lines.append(f'    {d} {m} t{t} {c}: "{x["text"]}" flipped to {x["color"]} at {x["ratio"]}:1 < 4.5')
                            kept += int(is_kept)
                            flipped += int(not is_kept)
        if kept == 0 or flipped == 0 or apart == 0 or grid_judged == 0:
            bad += 1
            lines.append(f'    sensitivity: kept {kept}, flipped {flipped}, tile-vs-surface verdicts apart {apart}, Card grid texts '
                         f'judged {grid_judged}; all must be non-zero')
        lines = lines[:30] + ([f'    ... {len(lines) - 30} more'] if len(lines) > 30 else [])
        lines.insert(0, f'    tiles and cards: {kept} author text paints kept as set, {flipped} flipped; {apart} texts (all displays) where the '
                        f'tile/card fill and the card surface give different verdicts; Card grid: {grid_judged} texts judged, {grid_wrong} wrong')
        return bad == 0, lines
    return specs, judge


def case_g01():
    specs = {}
    for d in ('grid', 'A', 'B', 'C', 'landing'):
        for m in MODES:
            extra = merge(SAVED_DARK_BG, mode_obj(m), {'visualBorder': {'show': True, 'width': 2}},
                          {'cardSignature': {'show': True}})
            specs[f'{d}/{m}/off'] = spec(d, merge(extra, OFF), menu=True)
            specs[f'{d}/{m}/on'] = spec(d, extra, menu=True)
        specs[f'{d}/hc/off'] = spec(d, merge(SAVED_DARK_BG, OFF), hc=True, dom=True)
        specs[f'{d}/hc/on'] = spec(d, SAVED_DARK_BG, hc=True, dom=True)

    def judge(res):
        lines, bad = [], 0
        hues_checked = [0]
        for d in ('grid', 'A', 'B', 'C', 'landing'):
            for m in MODES:
                off, on = res[f'{d}/{m}/off'], res[f'{d}/{m}/on']
                fill_off = off['hostBg'] in ('rgba(0, 0, 0, 0)', 'transparent') and off['hostBgImage'] == 'none'
                if not fill_off:
                    bad += 1
                    lines.append(f'    {d} {m}: Show Background off still paints {off["hostBg"]}')
                if on['hostBg'] in ('rgba(0, 0, 0, 0)', 'transparent'):
                    bad += 1
                    lines.append(f'    {d} {m}: Show Background on paints no fill (control broken)')
                if off['rootBg'] not in (None, 'rgba(0, 0, 0, 0)'):
                    bad += 1
                    lines.append(f'    {d} {m}: off, the root element paints {off["rootBg"]}')
                if off['hostBorderStyle'] != on['hostBorderStyle'] or off['hostBorderStyle'] == 'none':
                    bad += 1
                    lines.append(f'    {d} {m}: Visual Border {off["hostBorderStyle"]} off vs {on["hostBorderStyle"]} on')
                # Presence and count only: off, a default bracket colour is held at >= 3:1 against the bare page
                # (G02) and a user-set one is painted verbatim (G04), so its colour is judged there.
                if off['brackets'] != on['brackets'] or off['brackets'] == 0:
                    bad += 1
                    lines.append(f'    {d} {m}: corner brackets {off["brackets"]} {off["bracketColors"][:1]} off vs {on["brackets"]} {on["bracketColors"][:1]} on')
                # A forced mode keeps its OWN mark colours off: the contrast hold moves lightness only, so every
                # accent (bar) and corner keeps the hue it has with the fill on (8-bit rounding: within 6 degrees).
                if m != 'auto':
                    hs_off = [hue(c) for c in off['bars'] + off['sigColors']]
                    hs_on = [hue(c) for c in on['bars'] + on['sigColors']]
                    moved = [(a, b) for a, b in zip(hs_off, hs_on) if a is not None and b is not None and hue_gap(a, b) > 6]
                    if len(hs_off) != len(hs_on) or moved:
                        bad += 1
                        lines.append(f'    {d} {m}: off, mark hues left the forced mode ({len(hs_off)} vs {len(hs_on)} marks; moved {moved[:3]})')
                    hues_checked[0] += sum(1 for a in hs_off if a is not None)
                if off['hostRect'] != on['hostRect'] or off['rootRect'] != on['rootRect']:
                    bad += 1
                    lines.append(f'    {d} {m}: root geometry moved {off["rootRect"]} vs {on["rootRect"]}')
                mo = off['menu']
                if not mo['point'] or len(mo['calls']) != 1 or not mo['calls'][0]['empty']:
                    bad += 1
                    lines.append(f'    {d} {m}: right-click on empty space off: {mo}')
            ho, hn = res[f'{d}/hc/off'], res[f'{d}/hc/on']
            if ho['dom'] != hn['dom']:
                bad += 1
                lines.append(f'    {d}: high contrast DOM differs off vs on')
        if hues_checked[0] == 0:
            bad += 1
            lines.append('    no chromatic marks compared (the hue assertion cannot fail)')
        lines.insert(0, f'    {hues_checked[0]} forced-mode mark hues compared off vs on')
        return bad == 0, lines
    return specs, judge


PAGES = [('light', LIGHT_PAGE, LIGHT_FG), ('dark', DARK_PAGE, DARK_FG)]


def hue(css):
    """HSL hue in degrees of an rgb() string; None when achromatic (saturation < 0.15) or unparsable."""
    m = re.match(r'rgba?\((\d+),\s*(\d+),\s*(\d+)', css or '')
    if not m:
        return None
    h, l, s = colorsys.rgb_to_hls(*(int(v) / 255 for v in m.groups()))
    return None if s < 0.15 else h * 360


def hue_gap(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def case_g02():
    specs = {}
    for d in ('grid', 'A', 'B', 'C', 'landing'):
        for pname, page, fg in PAGES:
            for m in MODES:
                specs[f'{d}/{pname}/{m}'] = spec(d, merge(TITLE, mode_obj(m), OFF), page=page, fg=fg)
                specs[f'{d}/{pname}/{m}/narrow'] = spec(d, merge(TITLE, mode_obj(m), OFF), page=page, fg=fg, w=360, h=520)

    def judge(res):
        lines, bad = [], 0
        tmin, cmin, mmin, n, nmarks = 99, 99, {}, 0, 0
        for key, r in res.items():
            n += 1
            if r['hostBg'] not in ('rgba(0, 0, 0, 0)', 'transparent'):
                bad += 1
                lines.append(f'    {key}: fill painted {r["hostBg"]}')
            if not r['texts']:
                bad += 1
                lines.append(f'    {key}: no text measured')
            for t in r['texts']:
                tmin = min(tmin, t['ratio'])
                if t['ratio'] < 4.5:
                    bad += 1
                    lines.append(f'    {key}: text "{t["text"]}" ({t["cls"]}) {t["color"]} on {t["on"]} = {t["ratio"]}:1 < 4.5')
            for c in r['cards'] + r['chips']:
                if c.get('sign') in ('pos', 'neg'):
                    continue
                cmin = min(cmin, c['ratio'])
                if c['ratio'] < 1.3:
                    bad += 1
                    lines.append(f'    {key}: edge {c["color"]} on {c["on"]} = {c["ratio"]}:1 < 1.3')
            page_mode = '/'.join(key.split('/')[1:3])
            for mk in r['marks']:
                k = f'{mk["kind"]}@{page_mode}'
                mmin[k] = min(mmin.get(k, 99), mk['ratio'])
                if mk['ratio'] < 3.0:
                    bad += 1
                    lines.append(f'    {key}: default mark {mk["kind"]} {mk["color"]} on {mk["on"]} = {mk["ratio"]}:1 < 3.0')
            for tk in r['tracks']:
                k = f'track@{page_mode}'
                mmin[k] = min(mmin.get(k, 99), tk['ratio'])
                if tk['ratio'] < 1.3:
                    bad += 1
                    lines.append(f'    {key}: strip track {tk["color"]} on {tk["on"]} = {tk["ratio"]}:1 < 1.3')
            nmarks += len(r['marks'])
        if nmarks == 0:
            bad += 1
            lines.append('    no marks measured (the mark assertion cannot fail)')
        lines = lines[:40] + ([f'    ... {len(lines) - 40} more'] if len(lines) > 40 else [])
        lines.insert(0, f'    {n} renders; lowest text {tmin}:1, lowest edge {cmin}:1; {nmarks} default marks asserted >= 3:1')
        lines.insert(1, '    lowest ratio against what they sit on (marks >= 3.0, track >= 1.3): '
                     + ', '.join(f'{k} {v}' for k, v in sorted(mmin.items())))
        return bad == 0, lines
    return specs, judge


def case_g03():
    specs = {}
    for d in ('grid', 'A', 'B', 'C', 'landing'):
        # saved dark colour on a light page: inks equal a light-page render with no saved colour
        specs[f'{d}/saved'] = spec(d, merge(TITLE, SAVED_DARK_BG, OFF))
        specs[f'{d}/plain'] = spec(d, merge(TITLE, OFF))
        # palette foreground used where it reads, not where it does not
        specs[f'{d}/fgok'] = spec(d, merge(TITLE, OFF), page=DARK_PAGE, fg='#f0e0c0')
        specs[f'{d}/fgbad'] = spec(d, merge(TITLE, OFF), page=DARK_PAGE, fg='#202030')
        for pname, page, fg in PAGES:
            for m in MODES:
                specs[f'{d}/{pname}/{m}'] = spec(d, merge(TITLE, mode_obj(m), OFF), page=page, fg=fg)
            for m in FORCED:
                specs[f'{d}/{pname}/{m}/keep'] = spec(d, merge(TITLE, inks('#D13438'), mode_obj(m), OFF, KEEP), page=page, fg=fg)

    def ink_view(r):
        return {'title': r['title'], 'eye': r['eye'], 'val': r['val'], 'sub': r['sub'], 'cellBg': r['cellBg'],
                'texts': [(t['text'], t['color']) for t in r['texts'] if not t['cls'].startswith('kw-pill')],
                'edges': [c['raw'] for c in r['cards'] if c['sign'] in (None, 'none', 'zero')]}

    def judge(res):
        lines, bad = [], 0
        for d in ('grid', 'A', 'B', 'C', 'landing'):
            if ink_view(res[f'{d}/saved']) != ink_view(res[f'{d}/plain']):
                bad += 1
                a, b = ink_view(res[f'{d}/saved']), ink_view(res[f'{d}/plain'])
                k = next(k for k in a if a[k] != b[k])
                lines.append(f'    {d}: off with saved #123456 on a light page inks differently from no saved colour ({k}: {str(a[k])[:90]} vs {str(b[k])[:90]})')
            ok, no = res[f'{d}/fgok'], res[f'{d}/fgbad']
            if d != 'landing' and ok['title'] != ['rgb(240, 224, 192)']:
                bad += 1
                lines.append(f'    {d}: readable palette foreground #f0e0c0 not used for the title: {ok["title"]}')
            if d == 'landing':
                t = [x['color'] for x in ok['texts'] if 'empty-title' in x['cls']]
                if t != ['#f0e0c0']:
                    bad += 1
                    lines.append(f'    landing: readable palette foreground not used for the heading: {t}')
            low = [t for t in no['texts'] if t['ratio'] < 4.5]
            if any(x['color'] == '#202030' for x in no['texts']) or low:
                bad += 1
                lines.append(f'    {d}: unreadable palette foreground #202030 used or text under 4.5:1 ({low[:1]})')
            for pname, _, _ in PAGES:
                base = ink_view(res[f'{d}/{pname}/auto'])
                for m in ('light', 'dark', 'neon'):
                    got = ink_view(res[f'{d}/{pname}/{m}'])
                    # Neon's flare rides on the headline as a text-shadow only; inks compare equal.
                    if got != base:
                        k = next(k for k in got if got[k] != base[k])
                        bad += 1
                        lines.append(f'    {d} {pname} page {m} off: ink/chrome differs from Automatic off ({k}: {str(got[k])[:80]} vs {str(base[k])[:80]})')
                    kp = res[f'{d}/{pname}/{m}/keep']
                    sites = ('title', 'eye', 'val') + (('sub',) if d in ('grid', 'B') else ())
                    wrong = [v for s in sites for v in kp[s] if v != 'rgb(209, 52, 56)'] if d != 'landing' else \
                        [v for v in kp['title'] if v != 'rgb(209, 52, 56)']
                    if wrong:
                        bad += 1
                        lines.append(f'    {d} {pname} {m} off + keep: set colour not verbatim ({wrong[0]})')
        return bad == 0, lines
    return specs, judge


# User-set mark colours are painted verbatim with the fill off, even where they fail 3:1 (one each per page, chosen
# to sit almost on the page): a Card Signature custom colour in Automatic/Light/Dark, and a set Flare Colour under
# Neon (scope flare), which repaints the signature and every no-verdict accent (C columns: tiles default to Neutral).
LOWSET = {'light': '#dde6d5', 'dark': '#1c1c34'}


def case_g04():
    specs = {}
    for d in ('grid', 'C'):
        for pname, page, fg in PAGES:
            low = LOWSET[pname]
            for m in ('auto', 'light', 'dark'):
                sig = {'cardSignature': {'show': True, 'autoColor': False, 'color': solid(low)}}
                specs[f'{d}/{pname}/{m}/sig'] = spec(d, merge(mode_obj(m), sig, OFF), page=page, fg=fg)
            flare = merge(mode_obj('neon'), {'codexTheme': {'neonColor': solid(low)}}, {'cardSignature': {'show': True}}, OFF)
            specs[f'{d}/{pname}/neon/flare'] = spec(d, flare, page=page, fg=fg)

    def judge(res):
        lines, bad, n = [], 0, 0
        for key, r in res.items():
            d, pname = key.split('/')[0], key.split('/')[1]
            want = rgb(LOWSET[pname])
            # The colour of the border side each bracket draws (the mirrored corner has no top border).
            if len(r['sigColors']) != r['brackets'] or not r['sigColors'] or any(c != want for c in r['sigColors']):
                bad += 1
                lines.append(f'    {key}: user-set signature colour not verbatim: {r["sigColors"][:2]} of {r["brackets"]} want {want}')
            n += len(r['sigColors'])
            if key.endswith('/flare') and d == 'C':
                if not r['colFills'] or any(c != want for c in r['colFills']):
                    bad += 1
                    lines.append(f'    {key}: user-set Flare Colour columns not verbatim: {sorted(set(r["colFills"]))[:3]} want {want}')
                n += len(r['colFills'])
        lines.insert(0, f'    {n} user-set mark paints checked verbatim across {len(res)} fill-off renders')
        return bad == 0, lines
    return specs, judge


CASES = {'K01': case_k01, 'K02': case_k02, 'K03': case_k03, 'K04': case_k04, 'G01': case_g01, 'G02': case_g02, 'G03': case_g03, 'G04': case_g04}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--jobs', type=int, default=int(os.environ.get('KW_JOBS', '12')))
    ap.add_argument('--bundle', default=str(BUNDLE))
    ap.add_argument('--dump', default='', help='write every probe result to this JSON file')
    args = ap.parse_args()
    if not Path(args.bundle).exists():
        print(f'FXBG_CASES: HARNESS ERROR missing bundle {args.bundle}')
        sys.exit(2)
    only = [c for c in args.only.split(',') if c]
    chosen = {k: f() for k, f in CASES.items() if not only or k in only}
    items = [(f'{cid}|{key}', s) for cid, (specs, _) in chosen.items() for key, s in specs.items()]
    jobs = max(1, min(args.jobs, len(items)))
    results = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for part in pool.map(_run, [(items[i::jobs], args.bundle) for i in range(jobs)]):
            results.update(dict(part))
    if args.dump:
        Path(args.dump).write_text(json.dumps(results, indent=1))
    passed = failed = harness = 0
    for cid, (specs, judge) in chosen.items():
        res = {k: results[f'{cid}|{k}'] for k in specs}
        broken = [k for k, r in res.items() if r.get('exception') or r.get('errors') or r.get('failed')]
        if broken:
            harness += 1
            r = res[broken[0]]
            print(f'{cid} HARNESS ERROR in {len(broken)}/{len(res)} renders, e.g. {broken[0]}: '
                  f'{(r.get("exception") or r.get("errors") or r.get("failed"))}'[:400])
            continue
        try:
            ok, lines = judge(res)
        except Exception as error:
            harness += 1
            print(f'{cid} HARNESS ERROR in judge: {error!r}')
            continue
        print(f'{cid} {"PASS" if ok else "FAIL"} ({len(res)} renders)')
        for line in lines:
            print(line)
        if ok:
            passed += 1
        else:
            failed += 1
    print(f'FXBG_CASES: {len(chosen)} registered, {passed} passed, {failed} failed, {harness} harness errors')
    sys.exit(2 if harness else 1 if failed else 0)


if __name__ == '__main__':
    main()
