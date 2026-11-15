#!/usr/bin/env bash
# P13: package a SCRATCH copy of HEAD (git archive) and inspect the .pbiviz. Never runs pbiviz in the working
# tree and never writes the repository's dist/.
#   * the scratch package builds (pbiviz package);
#   * the packaged bundle contains `tileMap` and `timeAxis` and NOT the harness sentinel;
#   * the GUID inside the package equals main's pbiviz.json GUID;
#   * the working tree's dist/ listing (minus the parent-directory line) and every .pbiviz sha256 are
#     unchanged across the run.
# Prints PACKAGE_EXIT: 0 pass, 1 a check failed, 2 build or harness error.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
SCR="$KW_OUT/pkg"
dist_state() { (cd "$REPO/dist" && ls -la | grep -v ' \.\.$' && sha256sum ./*.pbiviz); }
before="$(dist_state)"
rm -rf "$SCR"
mkdir -p "$SCR/src"
git -C "$REPO" archive HEAD | tar -x -C "$SCR/src" || { echo "PACKAGE: git archive failed"; echo "PACKAGE_EXIT 2"; exit 2; }
ln -s "$REPO/node_modules" "$SCR/src/node_modules"
echo "PACKAGE: scratch copy of $(git -C "$REPO" rev-parse --short HEAD) in $SCR/src"
(cd "$SCR/src" && pbiviz package) > "$SCR/package.log" 2>&1
rc=$?
if [ $rc -ne 0 ]; then tail -20 "$SCR/package.log"; echo "PACKAGE: pbiviz package failed (exit $rc)"; echo "PACKAGE_EXIT 2"; exit 2; fi
grep -iE "error|warn" "$SCR/package.log" | head -10 | sed 's/^/  pbiviz: /'
after="$(dist_state)"
pkg="$(ls -t "$SCR/src/dist/"*.pbiviz | head -1)"
main_guid="$(git -C "$REPO" show main:pbiviz.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["visual"]["guid"])')"
python3 - "$pkg" "$main_guid" <<'PY'
import json, re, sys, zipfile, hashlib
pkg, main_guid = sys.argv[1], sys.argv[2]
fail = 0
with zipfile.ZipFile(pkg) as z:
    names = z.namelist()
    res = [n for n in names if n.startswith('resources/') and n.endswith('.json')]
    if len(res) != 1:
        print(f'PACKAGE: expected one resources/*.json, found {res}'); sys.exit(2)
    doc = json.loads(z.read(res[0]).decode('utf-8-sig'))
js = doc['content']['js']
caps = json.dumps(doc.get('capabilities', {}))
guid = doc['visual']['guid']
print(f'PACKAGE: {pkg.rsplit("/", 1)[-1]} sha256 {hashlib.sha256(open(pkg, "rb").read()).hexdigest()} ({len(js)} bytes of js)')
checks = [
    ('bundle contains "tileMap"', 'tileMap' in js),
    ('bundle contains "timeAxis"', 'timeAxis' in js),
    ('capabilities carry the timeAxis role', '"timeAxis"' in caps),
    ('no harness sentinel KW_HARNESS_SENTINEL_4e7a', 'KW_HARNESS_SENTINEL_4e7a' not in js),
    (f'GUID {guid} equals main {main_guid}', guid == main_guid),
]
for what, ok in checks:
    print(f'PACKAGE: {"ok  " if ok else "FAIL"} {what}')
    fail |= not ok
for token in ('innerHTML', 'eval(', 'fetch(', 'XMLHttpRequest', 'setInterval'):
    print(f'PACKAGE: info occurrences of {token!r} in packaged js: {js.count(token)}')
sys.exit(1 if fail else 0)
PY
prc=$?
if [ "$before" = "$after" ]; then echo "PACKAGE: ok   working-tree dist/ listing and sha256 unchanged"
else echo "PACKAGE: FAIL working-tree dist/ changed"; diff <(echo "$before") <(echo "$after"); prc=1; fi
echo "PACKAGE_EXIT $prc"
exit $prc
