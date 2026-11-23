#!/usr/bin/env bash
# Keep report colours / Show Background round: can the fxbg cases fail? Every mutation is named, injected at an
# anchor that must match EXACTLY once, followed by a successful build, and must be CAUGHT by the named case
# (fxbg_cases.py exits 1). A mutation whose case still passes fails this script (exit 1); a build or harness error is
# exit 2 and never counts as caught; every target case must pass on the unmutated build first (else exit 2).
# (An earlier MB6 dropped `&& !this.isHighContrast` from fillOff and survived: every high-contrast paint path checks
# isHighContrast before fillOff, so that guard is defence in depth and the mutant is equivalent. This MB6 lets
# Show Background off override the high-contrast backing, which G01's HC DOM identity must catch.)
# desk5 (2026-11-24): MK1/MK2 were Keep report colours mutants; the toggle is withdrawn, so they now put back the
# verbatim author colour that 6b39904 introduced (guardInk -> K01, guardChrome -> K03). MK3 (keep overrides untouched
# defaults) is retired with the toggle: no keep reader remains to mutate.
# desk7: MK6 judges tile text against the card surface again (the pre-fix guard); K04 catches it.
# desk8: MK7 judges the Card grid headline against the wall surface again (91b1521's guard); K04 catches it.
# Each file is restored with `git checkout -- <file>`; src must be clean before and after.
#   bash tests/fxbg_mutations.sh                 prints FXBG_MUTATIONS_EXIT 0 when every mutation was caught
#   KW_MUT_ONLY=MK1,MB2 bash tests/fxbg_mutations.sh   a subset (never the final evidence)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
mkdir -p "$KW_OUT"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
harness=0
caught=0
total=0

# name @@ file @@ anchor @@ replacement @@ target case   (' @@ ' separates)
MUTATIONS=$(sed 's/ @@ /\x1f/g' <<'EOF'
MK1-guardInk-verbatim @@ src/visual.ts @@ if (isDefault) return forcedInk(userHex, modeDefaultHex, codex, true); @@ if (!isDefault) return userHex; @@ K01
MK2-guardChrome-verbatim @@ src/visual.ts @@ if (isDefault) return forcedChrome(userHex, modeTokenHex, codex, true); @@ if (!isDefault) return userHex; @@ K03
MK4-tile-eyebrow-never-kept @@ src/tileMapRenderers.ts @@ ctx.guardInk(labelInk, surfaceTokens(ctx.theme).muted, !labelInk) @@ ctx.guardInk(labelInk, surfaceTokens(ctx.theme).muted, true) @@ K02
MK6-tile-ink-judged-on-the-card-surface @@ src/visual.ts @@ forcedInk(judged, modeDefaultHex, codex, false, surfaceHex ?? codex.surfaceHex) @@ forcedInk(judged, modeDefaultHex, codex, false) @@ K04
MK7-grid-headline-judged-on-the-card-surface @@ src/visual.ts @@ this.guardInk(valueInk, surf.text, codex, !valueInk, surf.card) @@ this.guardInk(valueInk, surf.text, codex, !valueInk) @@ K04
MK5-title-loses-high-contrast @@ src/visual.ts @@ el.style.color = this.isHighContrast ? this.hcForeground : (c || ""); @@ el.style.color = (c || ""); @@ K01
MB1-off-still-paints-fill @@ src/visual.ts @@ ? this.hcBackground : fillOff ? "transparent" : toRgba(codex.bgHex, codex.transparencyPct); @@ ? this.hcBackground : toRgba(codex.bgHex, codex.transparencyPct); @@ G01
MB2-saved-colour-steers-ink @@ src/visual.ts @@ const autoBgHex = fillOff ? behindHex : bgHex; @@ const autoBgHex = bgHex; @@ G03
MB3-edge-floor-removed @@ src/visual.ts @@ if (contrastRatio(seen, page) >= 1.3) return token; @@ return token; @@ G02
MB4-forced-off-keeps-codex-inks @@ src/visual.ts @@ const inkCodex: ResolvedCodexTheme = fillOff @@ const inkCodex: ResolvedCodexTheme = false @@ G03
MB5-unreadable-palette-fg-used @@ src/visual.ts @@ && contrastRatio(this.paletteFg, this.wallSurfaceHex) >= 4.5) return this.paletteFg; @@ ) return this.paletteFg; @@ G03
MB6-off-overrides-high-contrast-backing @@ src/visual.ts @@ this.target.style.background = this.isHighContrast @@ this.target.style.background = (this.isHighContrast && (background as KwBackgroundSettings).show?.value !== false) @@ G01
MB7-palette-fg-never-used @@ src/visual.ts @@ if (this.fillOff && !this.isHighContrast && /^#[0-9a-f]{6}$/i.test(this.paletteFg) @@ if (false && this.fillOff && !this.isHighContrast && /^#[0-9a-f]{6}$/i.test(this.paletteFg) @@ G03
MB8-marks-lose-forced-mode @@ src/visual.ts @@ this.markTheme = codex.theme; @@ this.markTheme = theme; @@ G01
MB9-edge-floor-stops-short @@ src/visual.ts @@ if (contrastRatio(edge, page) >= 1.35) break; @@ if (contrastRatio(edge, page) >= 1.0) break; @@ G02
MB10-marks-not-adjusted @@ src/visual.ts @@ return holdMarkContrast(hex, behind); @@ return hex; @@ G02
MB11-user-flare-adjusted @@ src/visual.ts @@ if (this.userFlareHex && hex.toLowerCase() === this.userFlareHex) return hex; @@ if (false && this.userFlareHex) return hex; @@ G04
MB12-track-floor-removed @@ src/visual.ts @@ this.floorChrome(surf.track, surf.card) @@ surf.track @@ G02
EOF
)

run_cases() {  # $1 = comma list -> exit code of tile_cases.py
  python3 "$HERE/fxbg_cases.py" --only "$1" > "$KW_OUT/fxbg-mut-case.log" 2>&1
  return $?
}

# Pre-flight: the unmutated build and every target case must pass.
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { cat "$KW_OUT/build.log"; echo "FXBG_MUTATIONS: base build failed"; echo "FXBG_MUTATIONS_EXIT 2"; exit 2; }
if [ -n "${KW_MUT_ONLY:-}" ]; then
  MUTATIONS=$(echo "$MUTATIONS" | awk -F$'\x1f' -v only=",$KW_MUT_ONLY," '{ split($1, a, "-"); if (index(only, "," a[1] ",")) print }')
  [ -n "$MUTATIONS" ] || { echo "FXBG_MUTATIONS: KW_MUT_ONLY matched nothing"; echo "FXBG_MUTATIONS_EXIT 2"; exit 2; }
  echo "SUBSET: $KW_MUT_ONLY"
fi
targets=$(echo "$MUTATIONS" | awk -F$'\x1f' '{print $NF}' | sort -u | paste -sd, -)
run_cases "$targets"; rc=$?
if [ $rc -ne 0 ]; then
  tail -20 "$KW_OUT/fxbg-mut-case.log"
  echo "FXBG_MUTATIONS: target cases do not pass on the unmutated build (exit $rc)"; echo "FXBG_MUTATIONS_EXIT 2"; exit 2
fi
echo "BASE: target cases $targets pass on the unmutated build"

mutate() {  # file anchor replacement
  local n; n=$(grep -cF -- "$2" "$1")
  if [ "$n" != "1" ]; then echo "  anchor matched $n times in $1 (need exactly 1): $2"; return 1; fi
  python3 - "$1" "$2" "$3" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
  echo "  anchor matched exactly once in $1"
}

while IFS=$'\x1f' read -r name file anchor replacement target; do
  [ -n "$name" ] || continue
  # A malformed row (wrong field count) must never pass as a mutation.
  if [ -z "$target" ] || [ -z "$replacement" ] || [[ "$target" == *" "* ]] || [ "$anchor" = "$replacement" ] \
     || [[ "$anchor" =~ (^[[:space:]|]|[[:space:]|]$) ]] || [[ "$replacement" =~ (^[[:space:]|]|[[:space:]|]$) ]]; then
    echo "MUTATION $name: MALFORMED ROW"; fail=1; continue
  fi
  total=$((total + 1))
  echo "MUTATION $name -> $target"
  if ! mutate "$file" "$anchor" "$replacement"; then echo "MUTATION $name: NOT INJECTED"; fail=1; continue; fi
  if ! node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1; then
    git checkout -- "$file"
    tail -5 "$KW_OUT/build.log"
    echo "MUTATION $name: BUILD FAILED (harness error, not caught)"; harness=1; continue
  fi
  run_cases "$target"; rc=$?
  git checkout -- "$file"
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: tree not clean after revert"; fail=1; }
  case $rc in
    1) caught=$((caught + 1)); echo "MUTATION $name: CAUGHT by $target"; grep -m 2 '^    ' "$KW_OUT/fxbg-mut-case.log" | sed 's/^/      /' ;;
    0) echo "MUTATION $name: NOT CAUGHT ($target still passes)"; fail=1 ;;
    *) echo "MUTATION $name: HARNESS ERROR in $target (exit $rc), not caught"; tail -5 "$KW_OUT/fxbg-mut-case.log"; harness=1 ;;
  esac
done <<< "$MUTATIONS"

# Leave the bundle built from the restored source (the last mutation's build would otherwise remain in $KW_OUT).
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { echo "final rebuild failed"; harness=1; }

[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
echo "FXBG_MUTATIONS: $caught/$total mutations caught by their named case"
code=$fail
[ $harness -ne 0 ] && code=2
echo "FXBG_MUTATIONS_EXIT $code"
exit $code
