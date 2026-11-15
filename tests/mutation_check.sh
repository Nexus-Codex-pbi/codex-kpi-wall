#!/usr/bin/env bash
# Can the legacy control fail? One formatting-object POSITIVE control plus one-line source mutations to
# legacy code (renderCard border geometry, the parseCards highlight population rule) and one to a legacy
# format-pane label; each must make the control (or the pane check) report a NON-zero difference. Every
# anchor must match EXACTLY once (new code can duplicate a legacy line; an anchor that matches twice
# silently stops injecting where you meant). A build or harness error (exit 2) is a FAILURE of this
# script, never a pass. Each file is restored with `git checkout -- <file>`; src must be clean before/after.
#   bash tests/mutation_check.sh       prints MUTATION_EXIT 0 when every mutation was seen
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
count_changed() {  # $1 = control output, $2 = variant -> "changed total" (empty when the line is missing)
  local line
  line=$(echo "$1" | sed -n "s/^CONTROL $2: \([0-9]*\)\/\([0-9]*\) identical.*/\1 \2/p")
  [ -n "$line" ] || { echo ""; return; }
  set -- $line
  echo $(( $2 - $1 )) "$2"
}
# P0: formatting-object positive control (cardGap 14 -> 20), no source change
out=$(bash "$HERE/control.sh" positive); rc=$?
read changed total <<< "$(count_changed "$out" positive)"
if [ $rc -eq 2 ] || [ -z "${changed:-}" ]; then echo "POSITIVE: HARNESS OR BUILD ERROR (exit $rc)"; echo "$out" | tail -5; fail=1
else
  echo "POSITIVE cardGap=20: $changed/$total cases changed (control exit $rc)"
  [ "$changed" -gt 0 ] || { echo "POSITIVE: BASELINE CANNOT SEE A FORMATTING-OBJECT CHANGE"; fail=1; }
fi
mutate() {  # file anchor replacement
  local n; n=$(grep -cF -- "$2" "$1")
  if [ "$n" != "1" ]; then echo "anchor matched $n times in $1 (need exactly 1): $2"; return 1; fi
  python3 - "$1" "$2" "$3" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
  echo "  anchor matched exactly once in $1: $2"
}
run_mutation() {  # name file anchor replacement
  local name="$1" file="$2"
  mutate "$file" "$3" "$4" || { echo "MUTATION $name: NOT INJECTED"; fail=1; return; }
  out=$(bash "$HERE/control.sh" absent); rc=$?
  git checkout -- "$file"
  read changed total <<< "$(count_changed "$out" absent)"
  if [ $rc -eq 2 ] || [ -z "${changed:-}" ]; then echo "MUTATION $name: HARNESS OR BUILD ERROR (exit $rc)"; echo "$out" | tail -5; fail=1; return; fi
  echo "MUTATION $name: $changed/$total cases changed (control exit $rc)"
  if [ "$changed" -eq 0 ]; then echo "MUTATION $name: BASELINE CANNOT SEE THIS CHANGE"; fail=1; fi
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: tree not clean after revert"; fail=1; }
}
# renderCard: legacy cell border width 1px -> 1.5px (geometry only)
run_mutation M1-renderCard-border src/visual.ts ': (hc ? 2 : 1)}px solid ${baseBorderColor}`;' ': (hc ? 2 : 1.5)}px solid ${baseBorderColor}`;'
# parseCards: drop the per-card highlight population rule (a non-contributing card would read highlighted)
run_mutation M2-parseCards-population src/visual.ts 'const highlighting = this.highlightActive && highlight != null;' 'const highlighting = this.highlightActive;'
# Pane sensitivity: a one-line label change in a legacy card must make the pane check differ.
if mutate src/settings.ts 'name: "minCardWidth", displayName: "Min card width",' 'name: "minCardWidth", displayName: "Min Card Width",'; then
  node "$HERE/build.cjs" > /dev/null 2>&1 || { echo "M3: build failed"; fail=1; }
  out=$(python3 "$HERE/pane_check.py"); rc=$?
  git checkout -- src/settings.ts
  echo "MUTATION M3-pane-label: $(echo "$out" | head -1) (pane exit $rc)"
  [ $rc -eq 1 ] || { echo "MUTATION M3-pane-label: PANE CHECK DID NOT REPORT A DIFFERENCE"; fail=1; }
else
  echo "MUTATION M3-pane-label: NOT INJECTED"; fail=1
fi
# leave the bundle matching the (restored) source
node "$HERE/build.cjs" > /dev/null 2>&1 || { echo "final rebuild failed"; fail=1; }
[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
echo "MUTATION_EXIT $fail"
exit $fail
