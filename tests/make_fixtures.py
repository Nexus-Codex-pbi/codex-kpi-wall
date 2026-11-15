#!/usr/bin/env python3
"""Write tests/fixtures.json (the legacy Card grid control set) and tests/fixtures_defect.json (the three
scope section 4 legacy defects, captured from main BEFORE the Task 5 fix).

No fixture here binds Time axis: every saved report from before Geographic tiles binds none. The control
(tests/control.sh) overlays tileMap variants on top of these objects.
  python3 tests/make_fixtures.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FMT = {'value': '#,0.##', 'target': '#,0.##'}

BASE = [
    {'cardLabel': 'Revenue', 'value': 1250000, 'target': 1200000},
    {'cardLabel': 'Margin', 'value': 0.31, 'target': 0.35},
    {'cardLabel': 'Orders', 'value': 8420, 'target': 9000},
    {'cardLabel': 'Churn', 'value': 0.042, 'target': 0.05},
    {'cardLabel': 'NPS', 'value': 46, 'target': 40},
    {'cardLabel': 'Backlog', 'value': 132},
]


def fx(rows, objects=None, **extra):
    out = {'rows': rows, 'objects': objects or {}}
    out.update(extra)
    return out


def legacy():
    f = {}
    f['defaults'] = fx(BASE, formats=FMT)
    for c in '123456':
        f[f'cols-{c}'] = fx(BASE, {'layout': {'columnsMode': c}}, formats=FMT)
    f['minwidth-120'] = fx(BASE, {'layout': {'minCardWidth': 120}}, formats=FMT)
    f['minwidth-600'] = fx(BASE, {'layout': {'minCardWidth': 600}}, formats=FMT)
    f['gap-0'] = fx(BASE, {'layout': {'cardGap': 0}}, formats=FMT)
    f['gap-60'] = fx(BASE, {'layout': {'cardGap': 60}}, formats=FMT)
    f['accent-flat'] = fx(BASE, {'kpiWall': {'accentStyle': 'flatBar'}}, formats=FMT)
    f['accent-glass'] = fx(BASE, {'kpiWall': {'accentStyle': 'glassTube'}}, formats=FMT)
    f['accent-corner-one'] = fx(BASE, {'kpiWall': {'accentStyle': 'cornerBracket', 'corners': 'one'}}, formats=FMT)
    for key, name in (('showDot', 'dot'), ('showPill', 'pill'), ('showSub', 'sub'), ('showStrip', 'strip'), ('showAccent', 'cellaccent')):
        f[f'{name}-off'] = fx(BASE, {'kpiWall': {key: False}}, formats=FMT)
    f['fmt-number-2dp'] = fx(BASE, {'valueFormat': {'valueFormatType': 'number', 'decimalPlaces': 2}}, formats=FMT)
    f['fmt-percent-1dp'] = fx(BASE, {'valueFormat': {'valueFormatType': 'percent', 'decimalPlaces': 1}}, formats=FMT)
    f['fmt-currency-eur-2dp'] = fx(BASE, {'valueFormat': {'valueFormatType': 'currency', 'decimalPlaces': 2, 'currencySymbol': '€'}}, formats=FMT)
    f['fmt-currency-negative'] = fx([{'cardLabel': 'Loss', 'value': -1234.5}, {'cardLabel': 'Tiny', 'value': -0.001}],
                                    {'valueFormat': {'valueFormatType': 'currency', 'decimalPlaces': 2}})
    f['fmt-text'] = fx([{'cardLabel': 'Status', 'value': 'On call'}, {'cardLabel': 'Phase', 'value': 'Closed'},
                        {'cardLabel': 'Count', 'value': 42}, {'cardLabel': 'Blank', 'value': None}],
                       {'valueFormat': {'valueFormatType': 'text'}})
    f['fmt-model'] = fx(BASE, formats={'value': '0.0%', 'target': '$#,0'})
    dir_rows = [
        {'cardLabel': 'Above', 'value': 120, 'target': 100},
        {'cardLabel': 'Near', 'value': 95, 'target': 100},
        {'cardLabel': 'Below', 'value': 40, 'target': 100},
        {'cardLabel': 'ZeroTarget', 'value': 50, 'target': 0},
        {'cardLabel': 'NegTarget', 'value': 50, 'target': -10},
        {'cardLabel': 'NoTarget', 'value': 50},
        {'cardLabel': 'NoValue', 'value': None, 'target': 100},
    ]
    for d in ('upIsGood', 'downIsGood', 'neutral'):
        f[f'dir-{d}'] = fx(dir_rows, {'changeSettings': {'changeDirection': d}})
    ch_rows = [
        {'cardLabel': 'Up', 'value': 120, 'target': 100, 'changeValue': 0.18},
        {'cardLabel': 'Down', 'value': 80, 'target': 100, 'changeValue': -0.07},
        {'cardLabel': 'Flat', 'value': 100, 'target': 100, 'changeValue': 0},
        {'cardLabel': 'Missing', 'value': 100, 'target': 100, 'changeValue': None},
    ]
    f['change-nofmt'] = fx(ch_rows)
    f['change-fmt'] = fx(ch_rows, formats={'changeValue': '+0.0%;-0.0%;0.0%'})
    f['change-fmt-down'] = fx(ch_rows, {'changeSettings': {'changeDirection': 'downIsGood'}}, formats={'changeValue': '#,0.00'})
    f['change-label'] = fx([dict(r, changeLabel=l) for r, l in zip(ch_rows, ['+18% vs LY', '-7% vs LY', '   ', None])])
    f['highlight'] = fx([
        {'cardLabel': 'North', 'value': 120, 'valueHL': 40, 'target': 100, 'changeValue': 0.2, 'changeValueHL': -0.1, 'changeLabel': 'all', 'changeLabelHL': 'hl'},
        {'cardLabel': 'South', 'value': 90, 'valueHL': 0, 'target': 100, 'changeValue': 0.05, 'changeValueHL': 0},
        {'cardLabel': 'East', 'value': 70, 'valueHL': None, 'target': 100, 'changeValue': -0.3, 'changeValueHL': None},
        {'cardLabel': 'West', 'value': 55, 'valueHL': 55, 'target': 50},
    ], highlight=True, formats={'changeValue': '0%'})
    f['sort-blanks'] = fx([dict(r, sortOrder=s) for r, s in zip(BASE, [3, None, 1, 2, None, 0])], formats=FMT)
    f['tooltips-extra'] = fx([dict(r, tooltip1=0.1 * (i + 1), tooltip2=(i + 1) * 12 if i != 2 else None) for i, r in enumerate(BASE)],
                             formats=dict(FMT, tooltip1='0.0%', tooltip2='#,0'))
    f['theme-dark'] = fx(BASE, {'codexTheme': {'mode': 'dark'}}, formats=FMT)
    f['theme-light'] = fx(BASE, {'codexTheme': {'mode': 'light'}}, formats=FMT)
    f['theme-neon'] = fx(BASE, {'codexTheme': {'neon': True}}, formats=FMT)
    f['cellborder-on'] = fx(BASE, {'cellBorder': {'show': True, 'width': 3, 'radius': 4, 'color': {'solid': {'color': '#ff8800'}}}}, formats=FMT)
    f['title-on'] = fx(BASE, {'titleSettings': {'showTitle': True, 'titleText': 'Regional KPIs'}}, formats=FMT)
    f['bg-transparency'] = fx(BASE, {'background': {'backgroundColor': {'solid': {'color': '#1b1b3a'}}, 'transparency': 40}}, formats=FMT)
    f['selection-held'] = fx(BASE, hostSelection=['t.region=s:Orders'], formats=FMT)
    f['selection-reorder'] = fx([dict(r, sortOrder=s) for r, s in zip(BASE, [6, 5, 4, 3, 2, 1])], hostSelection=['t.region=s:Orders'], formats=FMT)
    battery = [None, '@@undef', '', '  ', 'North', 0, -1, '42', 1e12, '@@MAX', '@@-MAX']
    f['parser-battery'] = fx([{'cardLabel': f'p{i}', 'value': v, 'target': 10} for i, v in enumerate(battery)])
    f['two-labels'] = fx([dict(r, cardLabel2=f'{r["cardLabel"]}-2') for r in BASE], formats=FMT)
    f['two-values'] = fx([dict(r, value2=r['value'] * 2) for r in BASE], formats=FMT)
    f['empty-dataview'] = fx([], noDataView=True)
    f['no-rows'] = fx([])
    f['no-value'] = fx([{'cardLabel': r['cardLabel'], 'target': r.get('target', 1)} for r in BASE])
    f['no-label'] = fx([{'value': r['value'], 'target': r.get('target')} for r in BASE])
    f['licence-blocked'] = fx(BASE, licencePlans={'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': []}, formats=FMT)
    f['licence-warning'] = fx(BASE, licencePlans={'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': [{'state': 2, 'spIdentifier': 'grace'}]}, formats=FMT)
    f['cards-100'] = fx([{'cardLabel': f'K{i:03d}', 'value': (i * 37) % 101, 'target': 50} for i in range(100)])
    return f


def defect():
    f = {}
    ws = [{'cardLabel': 'Spaces', 'value': '  '}, {'cardLabel': 'Tab', 'value': '\t '},
          {'cardLabel': 'Text', 'value': 'On call'}, {'cardLabel': 'Empty', 'value': ''}]
    f['defect-ws-text'] = fx(ws, {'valueFormat': {'valueFormatType': 'text'}})
    f['defect-ws-model'] = fx(ws)
    f['defect-sort-1e16'] = fx([{'cardLabel': 'Huge', 'value': 1, 'sortOrder': 1e16},
                                {'cardLabel': 'Absent', 'value': 2},
                                {'cardLabel': 'Five', 'value': 3, 'sortOrder': 5}])
    for n in (101, 150):
        f[f'defect-cards-{n}'] = fx([{'cardLabel': f'K{i:03d}', 'value': (i * 37) % 101, 'target': 50} for i in range(n)])
    return f


if __name__ == '__main__':
    a, b = legacy(), defect()
    (HERE / 'fixtures.json').write_text(json.dumps(a, indent=1, ensure_ascii=False) + '\n')
    (HERE / 'fixtures_defect.json').write_text(json.dumps(b, indent=1, ensure_ascii=False) + '\n')
    print(f'fixtures.json: {len(a)} fixtures; fixtures_defect.json: {len(b)} fixtures')
