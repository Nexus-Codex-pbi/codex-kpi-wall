#!/usr/bin/env bash
# Review matrix for the finish reviewer: every Geographic tiles fixture (light, REAL dark, HC x narrow, wide, 300, 240;
# plus one scrolled-to-middle HC capture per style at 180px) and
# Card grid captures from the legacy control fixtures, rendered from the built bundle into DIR/tiles and DIR/grid.
#   bash tests/render_matrix.sh /tmp/kw-tilemap-harness/matrix-r1
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:?usage: render_matrix.sh DIR}"
[ -e "$OUT" ] && { echo "REFUSE: $OUT exists (render into a fresh directory)"; exit 2; }
node "$HERE/build.cjs" > /dev/null || { echo "build failed"; exit 2; }
python3 "$HERE/render.py" --out "$OUT/tiles" --fixture-file fixtures_tile.json --real-dark --narrow-widths || exit 2
python3 "$HERE/render.py" --out "$OUT/grid" --fixture-file fixtures.json --real-dark \
  --fixtures defaults,cols-3,fmt-currency-negative,dir-upIsGood,change-fmt,highlight,cellborder-on,title-on,theme-neon || exit 2
echo "MATRIX: $(ls "$OUT/tiles/png" | wc -l) tile PNGs, $(ls "$OUT/grid/png" | wc -l) Card grid PNGs in $OUT"
