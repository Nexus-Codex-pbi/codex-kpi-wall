#!/usr/bin/env python3
"""P4: judge a render of tests/fixtures_defect.json against tests/defect_baseline (main 857262a) using ONLY
tests/defect_expected.json (written before the Task 5 fix).

  python3 tests/defect_check.py <render-dir>

For every case of every fixture:
  * the `main` block of defect_expected.json is first checked against the BASELINE DOM (so the file cannot
    misstate what main did);
  * differs=false: DOM, PNG sha256 and host call log must equal the baseline;
  * differs=true: the case must differ from the baseline AND match every assertion in `expected`.
Exit 0 all as expected, 1 a mismatch, 2 harness error.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cards_of(dom):
    """(name, aria-label, is-no-data) per card in DOM order, from the normalised DOM."""
    out = []
    for m in re.finditer(r'<div aria-label="([^"]*)" aria-pressed="[^"]*" class="(kw-card[^"]*)"', dom):
        label = m.group(1)
        out.append((label.split(':', 1)[0], label, 'kw-nd' in m.group(2)))
    return out


def notice_of(dom):
    m = re.search(r'class="kw-grid-notice"[^>]*>\s*\n\s*"([^"]*)"', dom)
    return m.group(1) if m else None


def assert_block(block, dom, calls, where):
    errs = []
    cards = cards_of(dom)
    names = [c[0] for c in cards]
    if 'card_order' in block and names != block['card_order']:
        errs.append(f'{where}: card order {names} != {block["card_order"]}')
    if 'no_data_cards' in block:
        nd = [c[0] for c in cards if c[2]]
        if nd != block['no_data_cards']:
            errs.append(f'{where}: no-data cards {nd} != {block["no_data_cards"]}')
    if 'aria_labels' in block and [c[1] for c in cards] != block['aria_labels']:
        errs.append(f'{where}: aria labels {[c[1] for c in cards]} != {block["aria_labels"]}')
    if 'cards' in block and len(cards) != block['cards']:
        errs.append(f'{where}: {len(cards)} cards != {block["cards"]}')
    if 'first' in block and (not names or names[0] != block['first']):
        errs.append(f'{where}: first card {names[:1]} != {block["first"]}')
    if 'last' in block and (not names or names[-1] != block['last']):
        errs.append(f'{where}: last card {names[-1:]} != {block["last"]}')
    if 'notice' in block and notice_of(dom) != block['notice']:
        errs.append(f'{where}: notice {notice_of(dom)!r} != {block["notice"]!r}')
    if 'localization_managers' in block and calls is not None and calls.get('localizationManagers') != block['localization_managers']:
        errs.append(f'{where}: localizationManagers {calls.get("localizationManagers")} != {block["localization_managers"]}')
    return errs


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    run = Path(sys.argv[1])
    base = HERE / 'defect_baseline'
    expected = json.loads((HERE / 'defect_expected.json').read_text())['cases']
    manifest = json.loads((base / 'manifest.json').read_text())
    try:
        results = {r['case']: r for r in json.loads((run / 'results.json').read_text())}
    except (OSError, ValueError) as error:
        print(f'DEFECT: harness error: {error}')
        sys.exit(2)
    errs, counts = [], {}
    for case in sorted(manifest['domSha256']):
        fx = case.split('__')[0]
        spec = expected.get(fx)
        if spec is None:
            errs.append(f'{case}: fixture {fx} has no entry in defect_expected.json')
            continue
        r = results.get(case)
        if r is None or r.get('exception') or r.get('pageErrors'):
            print(f'DEFECT: harness error in {case}: {r and (r.get("exception") or r.get("pageErrors"))}')
            sys.exit(2)
        base_dom = (base / 'dom' / f'{case}.txt').read_text()
        errs += assert_block(spec['main'], base_dom, None, f'{case} [main baseline]')
        dom = (run / 'dom' / f'{case}.txt').read_text()
        calls_text = (run / 'calls' / f'{case}.json').read_text()
        calls = json.loads(calls_text)
        same = (sha(dom.encode()) == manifest['domSha256'][case] and r.get('pngSha256') == manifest['pngSha256'][case]
                and sha(calls_text.encode()) == manifest['callsSha256'][case])
        if spec['differs']:
            if same:
                errs.append(f'{case}: expected to differ from main but is identical')
            errs += assert_block(spec['expected'], dom, calls, case)
        elif not same:
            errs.append(f'{case}: expected identical to main but differs')
        counts[fx] = counts.get(fx, 0) + 1
    for e in errs:
        print('MISMATCH', e)
    n = sum(counts.values())
    print(f'DEFECT: {n} cases over {len(counts)} fixtures, {len(errs)} mismatches against defect_expected.json')
    sys.exit(1 if errs else 0)


if __name__ == '__main__':
    main()
