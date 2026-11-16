#!/usr/bin/env bash
# Keep report colours / Show Background round: can the fxbg cases fail? Every mutation is named, injected at an
# anchor that must match EXACTLY once, followed by a successful build, and must be CAUGHT by the named case
# (fxbg_cases.py exits 1). A mutation whose case still passes fails this script (exit 1); a build or harness error is
# exit 2 and never counts as caught; every target case must pass on the unmutated build first (else exit 2).
# Each file is restored with `git checkout -- <file>`; src must be clean before and after.
#   bash tests/fxbg_mutations.sh                 prints FXBG_MUTATIONS_EXIT 0 when every mutation was caught
#   KW_MUT_ONLY=MK1,MK2 bash tests/fxbg_mutations.sh   a subset (never the final evidence)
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
MK1-guardInk-ignores-keep @@ src/visual.ts @@ private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { @@ private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { return forcedInk(userHex, modeDefaultHex, codex, isDefault); @@ K01
MK2-guardChrome-ignores-keep @@ src/visual.ts @@ private guardChrome(userHex: string, modeTokenHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { @@ private guardChrome(userHex: string, modeTokenHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { return forcedChrome(userHex, modeTokenHex, codex, isDefault); @@ K03
MK3-keep-overrides-untouched-defaults @@ src/visual.ts @@ private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { @@ private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string { if (this.formattingSettings.codexTheme.keepsReportColours()) return userHex; @@ K01
MK4-tile-eyebrow-skips-keep @@ src/tileMapRenderers.ts @@ ctx.guardInk(labelInk, surfaceTokens(ctx.theme).muted, !labelInk) @@ ctx.guardInk(labelInk, surfaceTokens(ctx.theme).muted, true) @@ K02
MK5-title-loses-high-contrast @@ src/visual.ts @@ el.style.color = this.isHighContrast ? this.hcForeground : (c || ""); @@ el.style.color = (c || ""); @@ K01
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

[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
echo "FXBG_MUTATIONS: $caught/$total mutations caught by their named case"
code=$fail
[ $harness -ne 0 ] && code=2
echo "FXBG_MUTATIONS_EXIT $code"
exit $code
