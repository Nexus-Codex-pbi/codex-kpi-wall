#!/usr/bin/env bash
# THE CONTROL. Rebuild from the current source, render the legacy cases (tests/fixtures.json x light/dark x
# narrow/wide + high contrast narrow/wide) once per variant and compare each against tests/baselines
# (recorded from main 857262a): DOM bytes, PNG sha256 and the host call log. No fixture binds Time axis.
#   absent   no tileMap object (every saved report from before Geographic tiles)
#   grid     tileMap.mode = "grid"
#   bogus    tileMap.mode = "bogus", style = "bogus"   (invalid persisted values must fall back to Card grid)
#   hidden   mode = "grid" with EVERY other tileMap property at a non-default value
#   positive layout.cardGap = 20 (POSITIVE CONTROL: must DIFFER, proves the diff can see a formatting-object
#            change; used by tests/mutation_check.sh, never part of the default run)
# Prints "CONTROL <variant>: N/M identical" and, on the default run, the pane check (tests/pane_check.py:
# formatting models vs main's, Tile map card excluded). Exit 0 identical, 1 differs, 2 build or harness error
# (a harness error is never reported as "identical").
#   --expected FILE   (tests/control_register.json) the cases FILE lists under "cases" must differ, every other
#                     case must stay identical (registered changes, each with its commit and release note)
# Usage: bash tests/control.sh [--expected FILE] [variant ...]   (default: absent grid bogus hidden)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
mkdir -p "$KW_OUT"
EXPECTED=()
if [ "${1:-}" = "--expected" ]; then EXPECTED=(--expected "$2"); shift 2; fi
VARIANTS=("$@"); [ ${#VARIANTS[@]} -eq 0 ] && VARIANTS=(absent grid bogus hidden)
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { cat "$KW_OUT/build.log"; echo "CONTROL: build failed"; exit 2; }
echo "CONTROL source: $(git -C "$HERE/.." rev-parse --short HEAD) worktree-dirty-src=$( [ -n "$(git -C "$HERE/.." status --porcelain -- src capabilities.json style stringResources)" ] && echo yes || echo no)"
status=0
for v in "${VARIANTS[@]}"; do
  case "$v" in
    absent)   overlay='{}' ;;
    grid)     overlay='{"tileMap":{"mode":"grid"}}' ;;
    bogus)    overlay='{"tileMap":{"mode":"bogus","style":"bogus"}}' ;;
    hidden)   overlay='{"tileMap":{"mode":"grid","style":"sharedColumns","country":"NZ","showTrend":false,"directionLogic":"downIsGood","changeSource":"boundOnly"}}' ;;
    positive) overlay='{"layout":{"cardGap":20}}' ;;
    # Keep report colours / Show Background round: both new properties at their explicit defaults (run as
    # `bash tests/control.sh defaults`; the default run's four variants are unchanged).
    defaults) overlay='{"codexTheme":{"keepReportColours":false},"background":{"show":true}}' ;;
    *) echo "unknown variant $v"; exit 2 ;;
  esac
  rm -rf "$KW_OUT/control-$v"
  python3 "$HERE/render.py" --out "$KW_OUT/control-$v" --overlay "$overlay" > "$KW_OUT/control-$v.log" 2>&1 \
    || { cat "$KW_OUT/control-$v.log"; echo "CONTROL $v: render harness failed"; exit 2; }
  python3 "$HERE/compare.py" "$HERE/baselines" "$KW_OUT/control-$v" "CONTROL $v" "${EXPECTED[@]}"
  rc=$?
  [ $rc -eq 2 ] && exit 2
  [ $rc -ne 0 ] && status=1
done
# Format pane vs main (default run only; the positive control is about rendering)
if [ "$#" -eq 0 ]; then
  python3 "$HERE/pane_check.py"; rc=$?
  [ $rc -eq 2 ] && exit 2
  [ $rc -ne 0 ] && status=1
fi
echo "CONTROL_EXIT $status"
exit $status
