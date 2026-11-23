#!/usr/bin/env python3
"""Forced-mode author text ink (owner rule 2026-11-23, registered SW-forced-text-ink). Codex Theme Dark / Light / Neon
flips author TEXT that would be dark on dark or light on light (the shared forcedInk, 4.5:1 on the mode surface); text
that still reads stays as set; card fills, accents, status dots and data colours stay as set. Reuses the mount and
probe of tests/fxbg_cases.py; expected values are literals.

  W01  Card grid and Geographic tiles A / B / C, every author text ink (title, card label, headline, subtitle) set:
       forced Dark with #101018 -> no site painted #101018 and every such text >= 4.5:1 on what it sits on; forced
       Dark with #ff8c00 and with the name Orange -> painted exactly as set; forced Light with #f4f4f4 -> no site
       painted #f4f4f4 and >= 4.5:1; Automatic with #101018 -> painted as set; forced Dark #101018: card fills,
       accent bars, column fills and corner brackets equal the same render with no ink set.

  python3 tests/forced_ink_cases.py [--bundle PATH]     # prints FORCED_INK: 1/1 passed
Exit 0 pass, 1 fail, 2 harness error. One Chromium (jobs 1).
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fxbg_cases as fx  # noqa: E402

DISPLAYS = ['grid', 'A', 'B', 'C']
SITES = ('title', 'eye', 'val', 'sub')
TEXT_CLASSES = ('codex-visual-title', 'kw-eye', 'kw-val', 'kw-tile-val', 'kw-sub')


def specs():
    out = {}
    for d in DISPLAYS:
        out[f'{d}/dark/#101018'] = fx.spec(d, fx.merge(fx.TITLE, fx.inks('#101018'), fx.mode_obj('dark')))
        out[f'{d}/dark/#ff8c00'] = fx.spec(d, fx.merge(fx.TITLE, fx.inks('#ff8c00'), fx.mode_obj('dark')))
        out[f'{d}/dark/Orange'] = fx.spec(d, fx.merge(fx.TITLE, fx.inks('Orange'), fx.mode_obj('dark')))
        out[f'{d}/light/#f4f4f4'] = fx.spec(d, fx.merge(fx.TITLE, fx.inks('#f4f4f4'), fx.mode_obj('light')))
        out[f'{d}/auto/#101018'] = fx.spec(d, fx.merge(fx.TITLE, fx.inks('#101018')))
        out[f'{d}/dark/none'] = fx.spec(d, fx.merge(fx.TITLE, fx.mode_obj('dark')))
    return out


def judge(res):
    bad, lines, flipped, kept = [], [], 0, 0
    for d in DISPLAYS:
        def sites(r):
            return {s: r[s] for s in SITES if not (s == 'sub' and d in ('A', 'C'))}
        for key, colour, want_kept in (('dark/#101018', '#101018', False), ('dark/#ff8c00', '#ff8c00', True),
                                       ('dark/Orange', 'Orange', True), ('light/#f4f4f4', '#f4f4f4', False),
                                       ('auto/#101018', '#101018', True)):
            r = res[f'{d}/{key}']
            want = fx.rgb(colour)
            for site, vals in sites(r).items():
                if not vals:
                    bad.append(f'{d} {key}: no {site} element')
                    continue
                if want_kept:
                    wrong = [v for v in vals if v != want]
                    if wrong:
                        bad.append(f'{d} {key}: {site} painted {wrong[0]} ({len(wrong)}/{len(vals)}), want {want} as set')
                    else:
                        kept += len(vals)
                else:
                    same = [v for v in vals if v == want]
                    if same:
                        bad.append(f'{d} {key}: {site} painted {want} as set ({len(same)}/{len(vals)}), want the mode ink')
                    else:
                        flipped += len(vals)
            if not want_kept:
                low = [t for t in r['texts'] if any(c in t['cls'].split() for c in TEXT_CLASSES) and t['ratio'] < 4.5]
                if low:
                    bad.append(f"{d} {key}: {len(low)} author-ink texts under 4.5:1, e.g. {low[0]}")
        a, b = res[f'{d}/dark/#101018'], res[f'{d}/dark/none']
        for k in ('cellBg', 'bars', 'colFills', 'sigColors'):
            if a[k] != b[k]:
                bad.append(f'{d} dark: {k} moved with the text ink set ({a[k][:1]} vs {b[k][:1]})')
    lines.append(f'    {flipped} text paints flipped to the mode ink, {kept} kept as set')
    lines += [f'    {x}' for x in bad[:12]]
    return not bad, lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(fx.BUNDLE))
    args = ap.parse_args()
    if not Path(args.bundle).exists():
        print(f'FORCED_INK: HARNESS ERROR missing bundle {args.bundle}')
        sys.exit(2)
    sp = specs()
    results = dict(fx._run((list(sp.items()), args.bundle)))
    broken = [k for k, r in results.items() if r.get('exception') or r.get('errors') or r.get('failed')]
    if broken:
        r = results[broken[0]]
        print(f'W01 HARNESS ERROR in {len(broken)}/{len(results)} renders, e.g. {broken[0]}: '
              f'{(r.get("exception") or r.get("errors") or r.get("failed"))}'[:400])
        sys.exit(2)
    ok, lines = judge(results)
    print(f'W01 {"PASS" if ok else "FAIL"} ({len(results)} renders)')
    for line in lines:
        print(line)
    print(f'FORCED_INK: {1 if ok else 0}/1 passed')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
