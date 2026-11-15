# Tests: Geographic tiles and legacy Card grid parity

Everything here runs the BUILT bundle (`node tests/build.cjs`) in headless Chromium through a mock host
(`host.js`). Nothing in this folder ships: it is not part of `src/`, the bundle or the `.pbiviz`
(`tests/package_check.sh` greps the package for the harness sentinel).

Output goes to `$KW_OUT` (default `/tmp/kw-tilemap-harness`). Needs Python 3 with Playwright, a Chrome
binary (`$KW_CHROME`, default `/usr/bin/google-chrome`) and the global `powerbi-visuals-tools`
toolchain (TypeScript, webpack, less). `$KW_JOBS` sets render workers (default 12).

| Script | What it proves | Pass line |
|---|---|---|
| `bash tests/control.sh` | Legacy parity: with Tile map absent, `mode="grid"`, bogus saved values, or grid with every other tile setting non-default, every legacy Card grid case draws identically to `baselines/` (recorded from main 857262a): DOM bytes, PNG sha256 and the host call log of a fixed interaction probe. The format pane is compared with main's, Tile map card excluded. | `CONTROL_EXIT 0` |
| `bash tests/mutation_check.sh` | The control can fail: a formatting-object positive control, two one-line legacy mutations (renderCard, parseCards) and a pane-label mutation must each change cases. Every anchor must match exactly once. | `MUTATION_EXIT 0` |

Case matrix per fixture: light and dark at narrow 360x520 and wide 1024x560, plus high contrast at narrow
and wide. Fixtures come from `python3 tests/make_fixtures.py` (`fixtures.json` legacy set,
`fixtures_defect.json` the scope section 4 legacy-defect set, captured from main before any fix).

What a baseline holds: `dom/<case>.txt` (normalised DOM, `normalize.js`), `calls/<case>.json` (the host
call log of `KW.probe()`: hover every card, focus, Escape, Enter, context menu, blur, background click;
rendering events, tooltip/selection/context-menu calls, `createLocalizationManager` calls) and
`manifest.json` (sha256 of every DOM, PNG and call log, plus Chrome and Playwright versions). PNG files are
not committed; their sha256 is the control. `make_manifest.py` refuses to record unless product source
equals main, and refuses to overwrite an existing baseline.

Exit codes: 0 pass, 1 a check failed, 2 a build or harness error (never treated as a pass).

Never re-record `baselines/` or `defect_baseline/` to make a run pass: a difference there is a finding
about the product, not about the baseline.
