#!/usr/bin/env python3
"""Write tests/fixtures_tile.json: Geographic tiles fixtures for screenshots, the overlap check and the
tile cases. Data is synthetic and deterministic (no external or ABS data): a "net new accounts" series
per Australian state or territory over 12 quarters.

  python3 tests/make_tile_fixtures.py
"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATES = ['NSW', 'VIC', 'QLD', 'SA', 'WA', 'TAS', 'NT', 'ACT']
# Scale and drift per state, so A shows both signs and C shows large and small flows.
SHAPE = {'NSW': (-1400, -60), 'VIC': (-600, 40), 'QLD': (2600, 30), 'SA': (-220, 15),
         'WA': (900, -55), 'TAS': (60, -12), 'NT': (-140, 4), 'ACT': (0, 0)}
QUARTERS = [f'@@date:{2023 + (m // 12)}-{m % 12 + 1:02d}-01' for m in range(3, 3 + 36, 3)]
FMT = {'value': '#,0', 'target': '#,0', 'changeValue': '#,0'}
TYPES = {'timeAxis': 'dateTime'}


def series(code):
    base, drift = SHAPE[code]
    out = []
    for i in range(len(QUARTERS)):
        wobble = math.sin(i * 1.3 + len(code)) * (abs(base) * 0.35 + 40)
        out.append(int(round(base + drift * i + wobble)))
    if code == 'ACT':
        out[-1] = 0  # a zero latest period: no sign, muted
    return out


def trend_rows(codes=STATES, label=lambda c: c, target=None):
    rows = []
    for c in codes:
        for q, v in zip(QUARTERS, series(c)):
            row = {'cardLabel': label(c), 'timeAxis': q, 'value': v}
            if target and c in target:
                row['target'] = target[c]
            rows.append(row)
    return rows


def tile(style, **extra):
    obj = {'tileMap': {'mode': 'tileMap', 'style': style}}
    for k, v in extra.items():
        obj['tileMap'][k] = v
    return obj


def fixtures():
    f = {}
    for style, short in (('signedTrend', 'a'), ('wallCards', 'b'), ('sharedColumns', 'c')):
        f[f'tile-{short}'] = {'rows': trend_rows(), 'objects': tile(style), 'formats': FMT, 'types': TYPES}
        static = [{'cardLabel': c, 'value': series(c)[-1]} for c in STATES]
        f[f'tile-{short}-static'] = {'rows': static, 'objects': tile(style), 'formats': FMT}
        over = trend_rows(['NSW', 'VIC', 'QLD', 'WA'], label=lambda c: {'NSW': 'New South Wales', 'VIC': 'AU-VIC'}.get(c, c))
        extra_regions = []
        for name, code in (('NSW', 'NSW'), ('New Zealand', 'SA'), ('Jervis Bay Territory and other external territories', 'TAS')):
            for q, v in zip(QUARTERS, series(code)):
                extra_regions.append({'cardLabel': name, 'timeAxis': q, 'value': v})
        f[f'tile-{short}-overflow'] = {'rows': over + extra_regions, 'objects': tile(style), 'formats': FMT, 'types': TYPES}
        capped = []
        for c in ('NSW', 'QLD', 'WA'):
            for t in range(130):
                capped.append({'cardLabel': c, 'timeAxis': t + 1, 'value': int(round(math.sin(t / 9 + len(c)) * 500 + (t - 60) * 3))})
        f[f'tile-{short}-capped'] = {'rows': capped, 'objects': tile(style), 'formats': FMT, 'types': {'timeAxis': 'numeric'}, 'segment': True}
        f[f'tile-{short}-long'] = {'rows': trend_rows(label=lambda c: f'  {c.lower()}  '), 'objects': tile(style),
                                    'formats': {'value': '#,0.00'}, 'types': TYPES}
    # B with targets and a bound Change Value (+ label on one region).
    rows = trend_rows(target={'NSW': 500, 'QLD': 2000, 'WA': 1200, 'SA': 100})
    for r in rows:
        r['changeValue'] = r['value'] // 10
        if r['cardLabel'] == 'QLD':
            r['changeLabel'] = 'strong'
    f['tile-b-bound'] = {'rows': rows, 'objects': tile('wallCards', directionLogic='upIsGood'), 'formats': FMT, 'types': TYPES}
    # B with a zero target on two regions: "Target 0" is rendered (#1138 S14).
    f['tile-b-zero-target'] = {'rows': trend_rows(target={'NSW': 0, 'TAS': 0, 'QLD': 2000}), 'objects': tile('wallCards'),
                               'formats': FMT, 'types': TYPES}
    # B with a Target on every region and no Change Value (so the change is computed and the B key line shows),
    # Up is Good: all-positive monthly orders, 12 month starts. The guide writer's g-b data (fictional), which at
    # 1024x560 pushed the key line below the visual at 7f25e85 (#1138 W1). All-positive, so its trends also
    # carry W2 (no zero inside any tile's range).
    months = [f'@@date:{2025 + (m // 12)}-{m % 12 + 1:02d}-01' for m in range(10, 22)]
    orders = {
        'NSW': (4200, [3902, 3995, 3944, 4095, 4036, 4143, 4082, 4210, 4210, 4300, 4310, 4380]),
        'VIC': (3650, [3372, 3436, 3384, 3493, 3435, 3508, 3447, 3538, 3525, 3585, 3580, 3510]),
        'QLD': (2800, [2565, 2632, 2603, 2709, 2674, 2751, 2715, 2807, 2812, 2878, 2890, 2960]),
        'WA': (1750, [1676, 1689, 1649, 1684, 1640, 1658, 1614, 1640, 1617, 1629, 1610, 1640]),
        'SA': (1000, [983, 1005, 990, 1026, 1009, 1034, 1017, 1047, 1044, 1065, 1065, 1080]),
        'TAS': (340, [314, 319, 314, 323, 316, 322, 316, 323, 321, 325, 324, 318]),
        'ACT': (280, [270, 276, 272, 281, 276, 283, 278, 286, 285, 290, 290, 296]),
        'NT': (175, [168, 169, 165, 167, 163, 164, 160, 162, 159, 160, 158, 151]),
    }
    target_rows = [{'cardLabel': c, 'timeAxis': t, 'value': v, 'target': tg}
                   for c, (tg, vals) in orders.items() for t, v in zip(months, vals)]
    f['tile-b-target'] = {'rows': target_rows, 'objects': tile('wallCards', directionLogic='upIsGood'), 'formats': FMT, 'types': TYPES}
    # The same with-Target data in A and C (captures in every style, #1138 Z1/Z2), and with three notices stacked
    # above the map: host reduction (segment), one repeated region and period row (a second NSW 2026-10 row, after
    # the first) and one Time axis value that is not a valid date (VIC 2026-02-30). The guide writer's g-quality-b
    # data, which at 1024x560 was 598px tall in B at 96e3a2c, its key line below the visual (#1138 Z1).
    noisy = target_rows + [{'cardLabel': 'NSW', 'timeAxis': '@@date:2026-10-01', 'value': 4400, 'target': 4200},
                           {'cardLabel': 'VIC', 'timeAxis': '2026-02-30', 'value': 3500, 'target': 3650}]
    for style, short in (('signedTrend', 'a'), ('wallCards', 'b'), ('sharedColumns', 'c')):
        if short != 'b':
            f[f'tile-{short}-target'] = {'rows': target_rows, 'objects': tile(style, directionLogic='upIsGood'),
                                         'formats': FMT, 'types': TYPES}
        f[f'tile-{short}-notices'] = {'rows': noisy, 'objects': tile(style, directionLogic='upIsGood'),
                                      'formats': FMT, 'types': TYPES, 'segment': True}
    # No region matches the layout (#1138 V2): five compass regions over 12 quarters, the guide writer's g-nomatch
    # data (fictional). At 84ccb8a the empty map grid kept its full height and pushed "Not on the layout" out of a
    # 480x360 visual.
    compass = {
        'North': [210, 188, 230, 244, 226, 251, 239, 262, 248, 270, 255, 268],
        'South': [120, 145, 170, 160, 198, 220, 236, 251, 270, 288, 301, 312],
        'East': [380, 410, 352, 298, 260, 214, 170, 122, 64, 18, -40, -85],
        'West': [95, 80, 62, 70, 41, 30, 12, -5, -18, -22, -31, -46],
        'Central': [22, 30, 18, 35, 41, 38, 46, 44, 52, 49, 55, 58],
    }
    compass_q = [f'@@date:{2023 + (m // 12)}-{m % 12 + 1:02d}-01' for m in range(9, 9 + 36, 3)]
    f['tile-a-nomatch'] = {'rows': [{'cardLabel': c, 'timeAxis': q, 'value': v}
                                    for c, vals in compass.items() for q, v in zip(compass_q, vals)],
                           'objects': tile('signedTrend'), 'formats': {'value': '#,0'}, 'types': TYPES}
    # Cross-highlight: TAS and NT do not contribute.
    rows = trend_rows()
    for r in rows:
        if r['cardLabel'] not in ('TAS', 'NT'):
            r['valueHL'] = int(r['value'] * 0.6)
    for style, short in (('signedTrend', 'a'), ('wallCards', 'b'), ('sharedColumns', 'c')):
        f[f'tile-{short}-highlight'] = {'rows': rows, 'objects': tile(style), 'formats': FMT, 'types': TYPES, 'highlight': True}
    # C: every value zero.
    f['tile-c-zero'] = {'rows': [dict(r, value=0) for r in trend_rows()], 'objects': tile('sharedColumns'), 'formats': FMT, 'types': TYPES}
    # States.
    f['tile-state-texttime'] = {'rows': [{'cardLabel': 'NSW', 'timeAxis': 'Q1', 'value': 1}, {'cardLabel': 'VIC', 'timeAxis': 'Q2', 'value': 2}],
                                'objects': tile('signedTrend'), 'types': {'timeAxis': 'text'}}
    f['tile-state-mismatch'] = {'rows': trend_rows(['NSW', 'VIC']), 'objects': {}, 'formats': FMT, 'types': TYPES}
    return f


def main():
    out = HERE / 'fixtures_tile.json'
    out.write_text(json.dumps(fixtures(), indent=1, sort_keys=True) + '\n')
    print(f'wrote {out.name}: {len(fixtures())} fixtures')


if __name__ == '__main__':
    main()
