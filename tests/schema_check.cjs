// P2: capabilities.json against main AND against the scope section 1 fragment
// (docs/research/2026-11-14-enhancement-scope-pbiKpiWall.md, embedded below as a literal).
// dataRoles 7 -> 8 (timeAxis appended, Grouping, no requiredTypes; first seven deep-equal main);
// dataViewMappings 1 -> 2 (mapping 0 categorical deep-equal main's; mapping 0 conditions = main's plus
// exactly timeAxis {max: 0}; mapping 1 deep-equal the fragment); objects 14 -> 16 (tileMap with 6
// properties deep-equal the fragment; contentPadding, the padding round #1147, with 5 properties deep-equal its
// literal below; every pre-existing object deep-equal main); every other top-level
// key deep-equal main; at most one role with min >= 1 per condition; ajv against the installed schema.
// Usage: node tests/schema_check.cjs [baseRef=main]
const { execSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const assert = require('assert');
const repo = path.resolve(__dirname, '..');
const ref = process.argv[2] || 'main';
const before = JSON.parse(execSync(`git show ${ref}:capabilities.json`, { cwd: repo }).toString());
const after = JSON.parse(fs.readFileSync(path.join(repo, 'capabilities.json'), 'utf8'));
const same = (a, b) => { try { assert.deepStrictEqual(a, b); return true; } catch { return false; } };
const checks = [];
const check = (name, ok, detail = '') => { checks.push(ok); console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' ' + detail : ''}`); };

const values = { select: [
    { bind: { to: 'value' } }, { bind: { to: 'target' } }, { bind: { to: 'sortOrder' } },
    { bind: { to: 'changeValue' } }, { bind: { to: 'changeLabel' } }, { for: { in: 'tooltips' } }] };
const FRAGMENT = {
    // description added in fix round 4 (#1138 W4): the fragment had none; text only, the role is otherwise unchanged.
    role: { name: 'timeAxis', displayName: 'Time axis', kind: 'Grouping',
        description: 'Optional. A date or a number (one point per period) for Geographic tiles: set Tile map > Display as to Geographic tiles. Leave empty for Card grid.' },
    mapping0Conditions: [{ cardLabel: { max: 1 }, value: { max: 1 }, target: { max: 1 }, sortOrder: { max: 1 },
        changeValue: { max: 1 }, changeLabel: { max: 1 }, timeAxis: { max: 0 } }],
    mapping1: {
        conditions: [{ cardLabel: { max: 1 }, value: { max: 1 }, target: { max: 1 }, sortOrder: { max: 1 },
            changeValue: { max: 1 }, changeLabel: { max: 1 }, timeAxis: { min: 1, max: 1 } }],
        categorical: {
            categories: { select: [{ for: { in: 'cardLabel' } }, { for: { in: 'timeAxis' } }],
                dataReductionAlgorithm: { top: { count: 30000 } } },
            values,
        },
    },
    tileMap: { displayName: 'Tile map', properties: {
        style: { displayName: 'Style', type: { enumeration: [
            { value: 'signedTrend', displayName: 'Signed trend tiles' },
            { value: 'wallCards', displayName: 'Wall cards in place' },
            { value: 'sharedColumns', displayName: 'Shared-scale columns' }] } },
        // Display text differs from the scope fragment ('Layout'): renamed in fix round 4 (#1138 W3), names unchanged.
        mode: { displayName: 'Display as', type: { enumeration: [
            { value: 'grid', displayName: 'Card grid' }, { value: 'tileMap', displayName: 'Geographic tiles' }] } },
        country: { displayName: 'Country layout', type: { enumeration: [{ value: 'AU', displayName: 'Australia' }] } },
        showTrend: { displayName: 'Show trend', type: { bool: true } },
        directionLogic: { displayName: 'Direction logic (card and column styles)', type: { enumeration: [
            { value: 'neutral', displayName: 'Neutral' }, { value: 'upIsGood', displayName: 'Up is Good' },
            { value: 'downIsGood', displayName: 'Down is Good' }] } },
        changeSource: { displayName: 'Change source (card style)', type: { enumeration: [
            { value: 'boundOrPrevious', displayName: 'Change Value or previous period' },
            { value: 'boundOnly', displayName: 'Change Value only' }] } },
    } },
    // Content padding (#1147 padding round): written from the brief before the capabilities edit.
    contentPadding: { displayName: 'Content padding', displayNameKey: 'ContentPadding_Card', properties: {
        show: { displayName: 'Content padding', displayNameKey: 'ContentPadding_Card', type: { bool: true } },
        top: { displayName: 'Top', displayNameKey: 'ContentPadding_Top', type: { numeric: true } },
        right: { displayName: 'Right', displayNameKey: 'ContentPadding_Right', type: { numeric: true } },
        bottom: { displayName: 'Bottom', displayNameKey: 'ContentPadding_Bottom', type: { numeric: true } },
        left: { displayName: 'Left', displayNameKey: 'ContentPadding_Left', type: { numeric: true } },
    } },
};

const rb = before.dataRoles, ra = after.dataRoles;
check('dataRoles count 7 -> 8', rb.length === 7 && ra.length === 8, `${rb.length} -> ${ra.length}`);
check('first seven dataRoles deep-equal main', same(rb, ra.slice(0, rb.length)));
check('appended role deep-equals the fragment (timeAxis, Grouping, no requiredTypes)', same(ra[7], FRAGMENT.role), JSON.stringify(ra[7]));

const mb = before.dataViewMappings, ma = after.dataViewMappings;
check('dataViewMappings 1 -> 2', mb.length === 1 && ma.length === 2, `${mb.length} -> ${ma.length}`);
check('mapping 0 categorical deep-equals main sole mapping', same(mb[0].categorical, ma[0].categorical));
check('mapping 0 has no other keys than main', same(Object.keys(mb[0]).sort(), Object.keys(ma[0]).sort()));
const plusTime = (mb[0].conditions || []).map(c => Object.assign({}, c, { timeAxis: { max: 0 } }));
check('mapping 0 conditions = main conditions plus exactly timeAxis {max: 0}', same(ma[0].conditions, plusTime), JSON.stringify(ma[0].conditions));
check('mapping 0 conditions deep-equal the fragment', same(ma[0].conditions, FRAGMENT.mapping0Conditions));
check('mapping 1 deep-equals the fragment', same(ma[1], FRAGMENT.mapping1));
check('mapping 1 values deep-equal main values', same(ma[1] && ma[1].categorical.values, mb[0].categorical.values));
const allConds = ma.flatMap(m => m.conditions || []);
const minRoles = allConds.map(c => Object.entries(c).filter(([, r]) => (r.min || 0) >= 1).map(([k]) => k));
check('every condition has at most one role with min >= 1', minRoles.every(n => n.length <= 1), JSON.stringify(minRoles));

const ob = Object.keys(before.objects), oa = Object.keys(after.objects);
const added = oa.filter(k => !ob.includes(k));
const removed = ob.filter(k => !oa.includes(k));
const changed = ob.filter(k => oa.includes(k) && !same(before.objects[k], after.objects[k]));
check('objects 14 -> 16, +tileMap +contentPadding', ob.length === 14 && oa.length === 16 && added.length === 2 && added[0] === 'tileMap' && added[1] === 'contentPadding', `${ob.length} -> ${oa.length}; added [${added}]`);
check('no object removed', removed.length === 0, `[${removed}]`);
// Suite roll 261116-fxb (Keep report colours / Show Background): properties added to pre-existing objects. Folded
// into this one check so the count (19, read by tile_cases B03) does not move: each added property must be absent
// on main and deep-equal its literal here, inserted at the listed position (after `after`, or first), and once
// they are taken out every pre-existing object must deep-equal main WITH main's property order.
const ADDED_PROPS = [
    { obj: 'codexTheme', prop: 'keepReportColours', after: 'surfaceTransparency', want: { displayName: 'Keep report colours',
        description: 'In Dark, Light and Neon modes, keep every colour set in this report (including conditional formatting) instead of replacing low-contrast ones',
        type: { bool: true } } },
    { obj: 'background', prop: 'show', after: null, want: { displayName: 'Show Background', type: { bool: true } } },
];
const stripAdded = (k, o) => {
    if (!o || !o.properties) return o;
    const props = {};
    for (const [p, v] of Object.entries(o.properties)) if (!ADDED_PROPS.some(a => a.obj === k && a.prop === p)) props[p] = v;
    return { ...o, properties: props };
};
const addedBad = ADDED_PROPS.filter(a => {
    const was = ((before.objects[a.obj] || {}).properties || {})[a.prop];
    const keys = Object.keys(((after.objects[a.obj] || {}).properties) || {});
    const at = keys.indexOf(a.prop);
    const pos = a.after ? keys[at - 1] === a.after : at === 0;
    return was !== undefined || at < 0 || !pos || !same(after.objects[a.obj].properties[a.prop], a.want);
}).map(a => `${a.obj}.${a.prop}`);
const changedStrict = ob.filter(k => oa.includes(k) && (!same(before.objects[k], stripAdded(k, after.objects[k]))
    || !same(Object.keys(before.objects[k].properties || {}), Object.keys(stripAdded(k, after.objects[k]).properties || {}))));
check('all 14 pre-existing objects deep-equal main (order kept) once the fxb added properties are out; each added property absent on main, literal, in place',
    changedStrict.length === 0 && addedBad.length === 0,
    `changed [${changedStrict}] added-wrong [${addedBad}] added [${ADDED_PROPS.map(a => a.obj + '.' + a.prop)}]`);
check('tileMap deep-equals the fragment (6 properties)', same(after.objects.tileMap, FRAGMENT.tileMap)
    && Object.keys(after.objects.tileMap.properties).length === 6, JSON.stringify(Object.keys((after.objects.tileMap || {}).properties || {})));
check('contentPadding deep-equals its literal (5 properties)', same(after.objects.contentPadding, FRAGMENT.contentPadding),
    JSON.stringify(Object.keys((after.objects.contentPadding || {}).properties || {})));
const top = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter(k => !['objects', 'dataRoles', 'dataViewMappings'].includes(k) && !same(before[k], after[k]));
check('every other top-level key deep-equals main', top.length === 0, `[${top}] of [${Object.keys(after).filter(k => !['objects', 'dataRoles', 'dataViewMappings'].includes(k))}]`);

const Ajv = require(path.join(repo, 'node_modules', 'ajv'));
const ajv = new (Ajv.default || Ajv)({ strict: false, allErrors: true, logger: false });
const schema = require(path.join(repo, 'node_modules', 'powerbi-visuals-api', 'schema.capabilities.json'));
const valid = ajv.validate(schema, after);
check('ajv valid against installed powerbi-visuals-api schema', valid, valid ? '' : JSON.stringify(ajv.errors).slice(0, 800));
// Sensitivity: the same validator must REJECT a known-bad variant (requiredTypes dateTime on timeAxis,
// which the scope recorded as rejected), so "valid" above is not a validator that accepts anything.
const bad = JSON.parse(JSON.stringify(after));
bad.dataRoles[7].requiredTypes = [{ dateTime: true }];
const badValid = ajv.validate(schema, bad);
check('ajv rejects requiredTypes dateTime on timeAxis (validator sensitivity)', !badValid);
const n = checks.filter(Boolean).length;
console.log(`SCHEMA: ${n}/${checks.length} checks pass`);
process.exitCode = n === checks.length ? 0 : 1;
