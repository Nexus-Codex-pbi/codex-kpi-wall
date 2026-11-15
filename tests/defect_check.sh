#!/usr/bin/env bash
# P4: rebuild from the current source, render tests/fixtures_defect.json and judge it against
# tests/defect_baseline (main 857262a) using ONLY tests/defect_expected.json. Prints DEFECT_EXIT.
# Exit 0 as expected, 1 mismatch, 2 build or harness error.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
mkdir -p "$KW_OUT"
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { cat "$KW_OUT/build.log"; echo "DEFECT: build failed"; echo "DEFECT_EXIT 2"; exit 2; }
rm -rf "$KW_OUT/defect-run"
python3 "$HERE/render.py" --out "$KW_OUT/defect-run" --fixture-file fixtures_defect.json > "$KW_OUT/defect-run.log" 2>&1 \
  || { cat "$KW_OUT/defect-run.log"; echo "DEFECT: render harness failed"; echo "DEFECT_EXIT 2"; exit 2; }
python3 "$HERE/defect_check.py" "$KW_OUT/defect-run"
rc=$?
echo "DEFECT_EXIT $rc"
exit $rc
