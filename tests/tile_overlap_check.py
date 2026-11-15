#!/usr/bin/env python3
"""P10: overlap and clipping check for Geographic tiles.

Runs every fixture in tests/fixtures_tile.json (or --fixtures) in every style x light, dark (a REAL dark surface:
objects.background.backgroundColor, render.DARK_OBJECTS; a dark case whose surface is not dark is a finding) and high
contrast x narrow 360x520, wide 1024x560, 300x520 and 240x520 (HC at all four; plus one scrolled-to-middle HC
case per style at 180x520), mounted through the real bundle and mock host,
and asserts on the laid-out DOM:
  1. no text overlaps other text (per text node, client rects of a Range; 0.5px tolerance);
  2. no text is clipped by its own tile (every text rect inside the tile's border box);
  3. no word is split across lines (each word's Range has exactly one client rect);
  4. no rendered text equals a resource key from stringResources/en-US/resources.resjson;
  5. no NaN or Infinity in any SVG attribute;
  6. at wide, the map's box spans at least 95% of the root's width or height;
  7. in scroll mode, no text crosses the map's visible edge at rest.
State fixtures (no .kw-map) are checked for 1-5 only.

  python3 tests/tile_overlap_check.py [--fixtures a,b] [--jobs N] [--inject-css CSS]
--inject-css adds a stylesheet after mount: the sensitivity control (forced overlap, split words, clipping,
an under-filled map) must turn this check red; see tests/README.md.
Prints one line per finding and `OVERLAP: <cases> cases, <findings> findings`; exit 0 clean, 1 findings,
2 harness error (never reported as clean).
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render  # noqa: E402  (the harness's own page and config helpers)

STYLES = ('signedTrend', 'wallCards', 'sharedColumns')

CHECK_JS = r"""
(keys) => {
  const out = [];
  const root = document.querySelector('.codex-visual-root');
  const texts = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    const s = n.textContent;
    if (!s || !s.trim()) continue;
    const el = n.parentElement;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const range = document.createRange();
    range.selectNodeContents(n);
    let rects = Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0);
    // A line clamp hides lines beyond its box on purpose: only an element that also carries its full text in
    // `title` may do so; its hidden lines leave the overlap/clip checks (the visible ones stay in).
    if (cs.webkitLineClamp && cs.webkitLineClamp !== 'none' && cs.overflow === 'hidden') {
      if (el.title !== s && el.title.toUpperCase() !== s) out.push(`line clamp without the full text in title: "${s.trim().slice(0, 60)}"`);
      const b = el.getBoundingClientRect();
      rects = rects.filter(r => r.top < b.bottom - 0.5 && r.bottom > b.top + 0.5);
    }
    // An ellipsis is allowed only on an element that carries its full text in `title` (#1138 S12): its rects are
    // cut to the element's box and it leaves the overflow and word checks.
    const ellipsis = cs.textOverflow === 'ellipsis' && cs.overflow === 'hidden' && el.scrollWidth > el.clientWidth + 1;
    if (ellipsis) {
      if (el.title !== s) out.push(`ellipsis without the full text in title: "${s.trim().slice(0, 60)}"`);
      const b = el.getBoundingClientRect();
      rects = rects.map(r => new DOMRect(Math.max(r.left, b.left), r.top, Math.max(0, Math.min(r.right, b.right) - Math.max(r.left, b.left)), r.height)).filter(r => r.width > 0);
    }
    // The map region and the notices box scroll vertically when the visual is too short (#1138 Z1): text scrolled
    // out of their visible box is not on screen, so it leaves the text-over-text check (it stays in the others).
    let seen = rects;
    for (const box of [el.closest('.kw-map-body'), el.closest('.kw-map-notices')]) {
      if (!box || box.scrollHeight <= box.clientHeight + 1) continue;
      const b = box.getBoundingClientRect(), top = b.top + box.clientTop, bottom = top + box.clientHeight;
      seen = seen.map(r => new DOMRect(r.left, Math.max(r.top, top), r.width, Math.max(0, Math.min(r.bottom, bottom) - Math.max(r.top, top)))).filter(r => r.height > 0);
    }
    if (!rects.length) continue;
    texts.push({ node: n, el, s, rects, seen });
    if (keys.includes(s.trim())) out.push(`resource key rendered as text: ${s.trim()}`);
    // 3: one client rect per word
    const re = /\S+/g; let m;
    while (!ellipsis && (m = re.exec(s))) {
      const wr = document.createRange();
      wr.setStart(n, m.index); wr.setEnd(n, m.index + m[0].length);
      const wrs = Array.from(wr.getClientRects()).filter(r => r.width > 0 && r.height > 0);
      // Lines, not rects: Chromium reports a word on a clamped, ellipsised line twice at the same top.
      if (new Set(wrs.map(r => Math.round(r.top))).size > 1) out.push(`word split across lines: "${m[0]}" in "${s.trim().slice(0, 60)}"`);
    }
    // 2: clipped by its own tile
    const tile = el.closest('.kw-tile');
    if (tile) {
      const t = tile.getBoundingClientRect();
      for (const r of rects) {
        if (r.left < t.left - 0.5 || r.right > t.right + 0.5 || r.top < t.top - 0.5 || r.bottom > t.bottom + 0.5) {
          out.push(`text clipped by its tile: "${s.trim().slice(0, 60)}" rect ${[r.left, r.top, r.right, r.bottom].map(Math.round)} tile ${[t.left, t.top, t.right, t.bottom].map(Math.round)}`);
          break;
        }
      }
      // An ellipsis on an element that overflows is clipping too.
      if (!ellipsis && el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== 'visible')
        out.push(`text overflows its element: "${s.trim().slice(0, 60)}" (${el.scrollWidth} > ${el.clientWidth})`);
    }
  }
  // 1: text over text
  for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
    for (const a of texts[i].seen) for (const b of texts[j].seen) {
      const x = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (x > 0.5 && y > 0.5) { out.push(`text overlap: "${texts[i].s.trim().slice(0, 40)}" x "${texts[j].s.trim().slice(0, 40)}"`); }
    }
  }
  // 7: in scroll mode, no text crosses the map's visible edge at rest (#1138 S3/S5)
  const sm = root.querySelector('.kw-map.kw-map-scroll');
  if (sm) {
    const b = sm.getBoundingClientRect(), L = b.left + sm.clientLeft, R = L + sm.clientWidth;
    for (const t of texts) if (t.el.closest('.kw-map') === sm) for (const r of t.rects)
      if ((r.left < L - 0.5 && r.right > L + 0.5) || (r.left < R - 0.5 && r.right > R + 0.5)) { out.push(`text crosses the scroll edge: "${t.s.trim().slice(0, 40)}"`); break; }
  }
  // 8: the map region keeps at least one full tile row in view at rest, or the visual states that it is too small
  // (#1138 V1): never a sliver of tile headers.
  const body = root.querySelector('.kw-map-body');
  if (body && !root.querySelector('.kw-map-state')) {
    const b = body.getBoundingClientRect(), top = b.top + body.clientTop, bottom = top + body.clientHeight;
    const tiles = Array.from(body.querySelectorAll('.kw-tile')).map(t => t.getBoundingClientRect());
    if (tiles.length && !tiles.some(r => r.top >= top - 0.5 && r.bottom <= bottom + 0.5))
      out.push(`map region shows no whole tile row at rest (${Math.round(body.clientHeight)}px tall)`);
  }
  // 9: no text line is cut by a box edge at rest (#1138 V1): the visual root, the notices box, a state box and the map
  // region (vertically). Only the map region may cut a line at an edge that carries its scroll cue (kw-fade-t/-b, as
  // check 7 for the sideways edge, #1138 V3).
  for (const t of texts) {
    const boxes = [[root, 'root'], [t.el.closest('.kw-map-notices'), 'notices box'], [t.el.closest('.kw-map-state'), 'state box'],
                   [t.el.closest('.kw-map-body'), 'map region']];
    for (const [box, name] of boxes) {
      if (!box) continue;
      const b = box.getBoundingClientRect(), top = b.top + box.clientTop, bottom = top + box.clientHeight;
      const cueT = name === 'map region' && box.classList.contains('kw-fade-t'), cueB = name === 'map region' && box.classList.contains('kw-fade-b');
      // The root edge sees only what its scrollers leave visible (text scrolled out of the map region is not cut by it).
      const cut = (name === 'root' ? t.seen : t.rects).find(r => (!cueB && r.top < bottom - 0.5 && r.bottom > bottom + 0.5) || (!cueT && r.top < top - 0.5 && r.bottom > top + 0.5));
      if (cut) { out.push(`text line cut by the ${name} edge: "${t.s.trim().slice(0, 40)}"`); break; }
    }
  }
  // 5: SVG attributes
  for (const el of root.querySelectorAll('svg, svg *')) {
    for (const a of el.attributes) if (/NaN|Infinity/.test(a.value)) out.push(`SVG ${el.tagName} ${a.name}="${a.value.slice(0, 60)}"`);
  }
  // 6: fill
  const map = root.querySelector('.kw-map');
  const rr = root.getBoundingClientRect();
  const fill = map ? (() => { const m = map.getBoundingClientRect(); return { w: m.width / rr.width, h: m.height / rr.height }; })() : null;
  return { findings: Array.from(new Set(out)), fill, tiles: root.querySelectorAll('.kw-tile').length, texts: texts.length };
}
"""


# 10 (#1138 U1): checks 8 and 9 judge the rest position at the top only. Scroll the map region to its end and let it
# snap: a whole tile row is still in view, and no tile is cut by the region's top edge (the end rests on a row).
# The page is scrolled back to the top afterwards.
END_JS = r"""
async () => {
  const root = document.querySelector('.codex-visual-root'), body = root.querySelector('.kw-map-body');
  if (!body || root.querySelector('.kw-map-state') || body.scrollHeight <= body.clientHeight + 1) return [];
  const frames = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const settle = async () => { await frames(); await new Promise(r => setTimeout(r, 200)); await frames(); };
  body.scrollTo({ top: body.scrollHeight, behavior: 'instant' });
  await settle();
  const out = [];
  const b = body.getBoundingClientRect(), top = b.top + body.clientTop, bottom = top + body.clientHeight;
  const tiles = Array.from(body.querySelectorAll('.kw-tile')).map(t => [t, t.getBoundingClientRect()]);
  if (tiles.length && !tiles.some(([, r]) => r.top >= top - 0.5 && r.bottom <= bottom + 0.5))
    out.push(`map region scrolled to the end shows no whole tile row (scrollTop ${Math.round(body.scrollTop)})`);
  // 1px for sub-pixel row positions (a fractional row top snaps to a whole scrollTop).
  const cut = tiles.filter(([, r]) => r.top < top - 1 && r.bottom > top + 1);
  if (cut.length) out.push(`map region scrolled to the end rests mid-row: ${cut.length} tile(s) cut by its top edge, ` +
    `${Math.round(top - cut[0][1].top)}px hidden (scrollTop ${Math.round(body.scrollTop)})`);
  // Check 10b (#1138 W3): at the end nothing is left to scroll to, and the bottom cue is off when no tile
  // content remains below the view (an empty grid row or bottom padding is not content).
  const range = body.scrollHeight - body.clientHeight - body.scrollTop;
  if (range > 1) out.push(`map region scroll range runs ${Math.round(range)}px past its last rest position ` +
    `(rests at ${Math.round(body.scrollTop)} of ${body.scrollHeight - body.clientHeight})`);
  const lower = Array.from(body.querySelectorAll('.kw-tile, .kw-map-overflow-caption')).some(e => e.getBoundingClientRect().bottom > bottom + 1);
  if (body.classList.contains('kw-fade-b') && !lower)
    out.push(`map region bottom scroll cue on at its end with no tile content below (scrollTop ${Math.round(body.scrollTop)})`);
  body.scrollTo({ top: 0, behavior: 'instant' });
  await settle();
  return out;
}
"""


# Check 11 (#1138 W1): a capped notices box that does not show every notice in full starts with a summary
# line (how many notices, and to scroll), whole inside the box at rest, so no visible line is a fragment
# with nothing above it saying more exists.
NOTICES_JS = r"""
() => {
  const box = document.querySelector('.codex-visual-root .kw-map-notices.kw-map-notices-capped');
  if (!box || box.scrollHeight <= box.clientHeight + 1) return [];
  const first = box.querySelector('.kw-map-notice');
  if (!first || !first.classList.contains('kw-map-notice-summary'))
    return [`capped notices box hides notices with no summary line first (first line: "${(first && first.textContent || '').slice(0, 40)}")`];
  const b = box.getBoundingClientRect(), top = b.top + box.clientTop, bottom = top + box.clientHeight;
  const g = document.createRange(); g.selectNodeContents(first); const r = g.getBoundingClientRect();  // its text, as check 9 judges lines
  if (r.top < top - 0.5 || r.bottom > bottom + 0.5) return [`capped notices summary line is cut by its box (${Math.round(r.top - top)}..${Math.round(r.bottom - top)} of ${box.clientHeight}px)`];
  return [];
}
"""


# Relative luminance (WCAG) of the first tile's background, or of the visual's own surface for state fixtures.
SURFACE_JS = r"""
() => {
  const el = document.querySelector('.kw-tile') || document.getElementById('host');
  const m = (getComputedStyle(el).backgroundColor || '').match(/rgba?\((\d+), (\d+), (\d+)/);
  if (!m) return null;
  const lin = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  return 0.2126 * lin(+m[1]) + 0.7152 * lin(+m[2]) + 0.0722 * lin(+m[3]);
}
"""


def cases_for(fixtures, names):
    out = []
    for fx in names:
        styles = STYLES if fixtures[fx].get('objects', {}).get('tileMap', {}).get('mode') == 'tileMap' else (None,)
        for style in styles:
            for theme in ('light', 'dark', 'hc'):
                for vp in ('narrow', 'wide', 'w300', 'w240'):
                    out.append((fx, style, theme, vp))
    # The scrolled-to-middle captures of the review matrix (render.py --narrow-widths), in their own style.
    for fx in render.MID_FIXTURES:
        if fx in names:
            out.append((fx, fixtures[fx]['objects']['tileMap']['style'], 'hc', 'w180mid'))
    # The small and short sizes, in each fixture's own style (#1138 V1-V3).
    for fx in render.SMALL_FIXTURES:
        if fx in names:
            for theme in ('light', 'dark', 'hc'):
                for vp in render.SMALL_VPS:
                    out.append((fx, fixtures[fx]['objects']['tileMap']['style'], theme, vp))
    return out


def _worker(batch):
    from playwright.sync_api import sync_playwright
    cases, fixtures, bundle, keys, inject = batch
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for fx, style, theme, vp in cases:
            name = f'{fx}__{style or "-"}__{theme}__{vp}'
            width, height = render.VIEWPORTS[vp]
            overlay = {'tileMap': {'style': style}} if style else {}
            config = render.mount_config(fixtures[fx], theme, width, height, overlay, real_dark=True)
            context, page, errors = render.make_page(browser, width, height, Path(bundle))
            try:
                page.evaluate('c => KW.mountVisual(c)', config)
                page.evaluate('KW.settle()')
                if vp.endswith('mid'):
                    render.scroll_mid(page)
                if inject:
                    page.add_style_tag(content=inject)
                r = page.evaluate(CHECK_JS, keys)
                f = list(r['findings']) + list(page.evaluate(NOTICES_JS)) + list(page.evaluate(END_JS))
                if vp == 'wide' and r['fill'] is not None and max(r['fill']['w'], r['fill']['h']) < 0.95:
                    f.append(f"map fill {r['fill']['w']:.3f} x {r['fill']['h']:.3f} of root (< 0.95 on both)")
                if errors:
                    f.append(f'page errors: {errors[:2]}')
                # H0 guard: a dark case must actually render dark (the surface comes from objects.background).
                lum = page.evaluate(SURFACE_JS)
                if theme == 'dark' and not (lum is not None and lum < 0.2):
                    f.append(f'dark case rendered a light surface (relative luminance {lum})')
                results.append({'case': name, 'findings': f, 'fill': r['fill'], 'tiles': r['tiles'], 'texts': r['texts']})
            except Exception as error:
                results.append({'case': name, 'error': str(error)})
            finally:
                context.close()
        browser.close()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fixtures', default='')
    ap.add_argument('--fixture-file', default='fixtures_tile.json')
    ap.add_argument('--jobs', type=int, default=int(os.environ.get('KW_JOBS', '12')))
    ap.add_argument('--json', default='')
    ap.add_argument('--inject-css', default='')
    args = ap.parse_args()
    fixtures = render.load_fixtures(args.fixture_file)
    names = args.fixtures.split(',') if args.fixtures else list(fixtures.keys())
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        print(f'missing bundle {bundle}: run node tests/build.cjs first')
        sys.exit(2)
    keys = list(json.loads((HERE.parent / 'stringResources' / 'en-US' / 'resources.resjson').read_text(encoding='utf-8-sig')).keys())
    cases = cases_for(fixtures, names)
    jobs = max(1, min(args.jobs, len(cases)))
    results = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for part in pool.map(_worker, [(cases[i::jobs], fixtures, str(bundle), keys, args.inject_css) for i in range(jobs)]):
            results.extend(part)
    results.sort(key=lambda r: r['case'])
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1))
    errors = [r for r in results if 'error' in r]
    findings = sum(len(r.get('findings', [])) for r in results)
    for r in results:
        for f in r.get('findings', []):
            print(f"FINDING {r['case']}: {f}")
        if 'error' in r:
            print(f"ERROR {r['case']}: {r['error']}")
    print(f'OVERLAP: {len(results)} cases, {findings} findings, {len(errors)} harness errors')
    sys.exit(2 if errors else 1 if findings else 0)


if __name__ == '__main__':
    main()
