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
| `node tests/schema_check.cjs` | P2: the capabilities delta against main (roles 7 to 8, mappings 1 to 2, objects 14 to 15, every other key deep-equal) and ajv validity against the installed `powerbi-visuals-api` schema. | `SCHEMA: 18/18 checks pass` |
| `bash tests/defect_check.sh` | P4: the scope section 4 legacy-defect fixtures differ from `defect_baseline/` (main) exactly as `defect_expected.json` states (written before the fix), and nothing else moves. | `DEFECT_EXIT 0` |
| `python3 tests/tile_cases.py` | P8: the registered Geographic tiles cases: the plan's 55 (B01-B20, L01-L05, SA1-6/SB1-6/SC1-6, X01-X12) plus fix round 1 (H01-H02 dark and contrast, F01-F13 one per fix item, N01 the C floor tick), the S-cases of fix rounds 2-3, and fix round 4's W01 (B growth bounded by the visual's height; key line in view, `tile-b-target`), W02 (A/B trends on their own range; zero line and key only when zero is inside), W03 ("Display as" pane name), W05 (code said once in the screen-reader name), W06 (Region fallback and pill arrows from resources), W08 (tab order in map reading order); fix round 5's Z01 (notices + map + key line fit the visual's height in every style: the root never scrolls, tiles go compact before the map region alone scrolls; `tile-{a,b,c}-notices`, 300x200, state screens) and Z02 (the B key line names the change source and the trends' own scales; "dashed line is zero" only when a tile draws it); fix round 6's V01 (at 300x200/300x140/300x100 the map region keeps a whole tile row at rest, with the notices box capped to whole lines and a one-line key carrying its full text in `title`, or the too-small state; 300x100 is too small in every style), V02 (no region placed: the empty grid collapses, literal y positions for `tile-a-nomatch`; scrolling at 300x200/300x140 it rests at its top with the caption in view) and V03 (vertical scroll cue only on the side with hidden content, HC 3px foreground edge, rows snap). Z01's order check reads the notices box edge (a capped box scrolls its lines). W01 no longer skips a map that overflows at 21px. Fix round 7 (#1138 U1-U3, small sizes) adds U01 (scrolled to its end, the map region rests on a tile row: no tile cut by its top edge, the first visible row within the scroll padding, the rest position at the top unchanged; literal end position 194/8 for `tile-b-notices` light at 480x360, at least 20 scrolling cases judged), U02 (a one-line key shows the short resource variant, never an ellipsis that cuts its meaning or a number, with the full text in `title` and `aria-label`; literals for each style) and U03 (the too-small decision is the same in light, dark and HC at 300x140, 300x160, 300x180 and 300x200, with the same map region height, notices height and key mode, and monotonic in height). V01 now takes the U02 key assertion, and C is too small at 300x140 in every theme. Literal values (P5, P7), semantic colours as hex per theme, and agreement with `tile_reference.py`. B14 also measures P11 (update ms and per-tile node counts at 100 regions x 120 points and 30,000 rows; `--perf-json FILE` keeps them). Desktop-only cases (B01, and the Desktop half of B20/SA6/SB6/SC6) are listed, never counted as passed. `--only B12,X03` runs a subset; `--list` prints the register. | `TILE_CASES: <n> registered, ... 0 failed, 0 harness errors` |
| `bash tests/tile_mutations.sh` | P9: 17 named source mutations (endpoint choice, blank-endpoint fallback, text-sorted time, label-sorted overflow, identity from sorted index, change sign, blank operand skipped, C domain without overflow, A zero colour, HC opacity, Escape always consumed, wrong resource key, pane visibility, point cap, highlight population, point identity, alias whitespace) plus fix round 1's MT18-MT34 (one or more per H/F/N case; MT30 mutates style/visual.less), the S-case mutations of rounds 2-3 and fix round 4's MT69-MT79 (one or more per W case; MT77/MT78 move the A/C duplicate tag back under the headline, caught by S17) and fix round 5's MT80-MT87 (Z1: height skips compact, map region never scrolls, map region grows so the root scrolls, state box never scrolls, notices never give way; Z2: no trend clause, zero clause always, change source dropped) and fix round 6's MT88-MT99 (V1: map row never kept, notices cap cuts a line, too-small keeps slivers, one-line key loses its text; V2: empty map keeps its height, empty map never flagged; V3: cue below always, cue not updated on scroll, map region without a cue, HC cue fades, HC edge below the reserving rule's specificity, rows never snap) and MT100-MT101 (V2: the overflow caption is not a rest position, an empty map's whole row measured from the row track) and fix round 7's MT102-MT110 (U1: end not on a row, end spacer half height, no refit after the sideways notice; U2: one-line key ellipsises, A's short variant is the full key; U3: decision follows the theme, unlit strip outline not counted, reserving edge HC-only, notices cap ignores its frame), each at an anchor matching exactly once, rebuilt, and caught by its named case; plus the constant-identity host control that must turn B11 red (P6). | `TILE_MUTATIONS_EXIT 0` |
| `python3 tests/tile_overlap_check.py` | P10: every tile fixture x style x light/dark/HC x narrow/wide: no text overlap, no clipping, no split word, no resource key as text, no NaN/Infinity in SVG, map fills 95% at wide. A line-clamped label may hide lines only if its element carries the full text in `title`. Text scrolled out of a vertical scroller (the map region or the notices box, #1138 Z1) leaves the text-over-text comparison only. Fix round 6 (#1138 V1) adds the notice-heavy fixtures and `tile-a-nomatch` at 300x140, 300x200, 480x360 and 800x420 in their own style and two checks: the map region shows a whole tile row at rest (unless the too-small state is shown), and no text line is cut by the root, notices box, state box or map region edge at rest (a map region edge carrying its scroll cue is exempt). Fix round 7 (#1138 U1) adds 300x160 and 360x240 for those fixtures and check 10: the map region scrolled to its end shows a whole row and rests on a row boundary (1px tolerance), then scrolls back; checks 8 and 9 judge only the rest position at the top. `--inject-css` is the sensitivity control (forced overlap must turn it red). | `OVERLAP: <n> cases, 0 findings, 0 harness errors` |

`tile_reference.py` is the independent reference the cases compare against: exact `fractions.Fraction`
arithmetic, its own typed-time parsing and its own Australian alias table, written from the plan and the scope,
never imported from or generated by `src/`. `make_tile_fixtures.py` writes `fixtures_tile.json` (synthetic,
deterministic data; no external or ABS data).

L04 serves its page from a locally fulfilled https origin, so `crypto.subtle` exists and a forged suite-key
signature is rejected by the real ECDSA check. To reach the scope and expiry branches it then stubs
`crypto.subtle.verify` to pass: no issuer secret exists in this repository, so a genuinely signed grant cannot
be produced here.

Case matrix per fixture: light and dark at narrow 360x520 and wide 1024x560, plus high contrast at narrow
and wide.

Dark: the visual paints its own surface from the shared Background card, so a dark page alone renders the LIGHT
theme. The recorded legacy matrix (`control.sh`, `baselines/`) was captured that way, so its `dark` cases are
light-theme duplicates; it keeps that input forever (baselines are never re-recorded). Everything written for the
tiles uses a real dark surface (`objects.background.backgroundColor`, `render.DARK_OBJECTS`): `render.py
--real-dark`, `tile_overlap_check.py` (a dark case whose surface is not dark is a finding) and `tile_cases.py`
(Codex Dark plus the dark Background). H01 guards it (dark PNG differs from light and the tile surface is dark, for
every fixture, on the Auto and the forced-Codex path); H02 asserts WCAG contrast, text 4.5:1 and marks 3:1 against
the colour each sits on, in light and dark.

`bash tests/render_matrix.sh DIR` renders the review matrix: every tile fixture (light, real dark, HC; narrow,
wide, 300 and 240px; the notice-heavy fixtures and `tile-a-nomatch` also at 300x140, 300x160, 300x200, 360x240, 480x360 and 800x420, each also captured scrolled to the end of the map region as `<viewport>end`) plus Card grid captures from the control fixtures, so tiles and cards can be compared side by side. Fixtures come from `python3 tests/make_fixtures.py` (`fixtures.json` legacy set,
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
