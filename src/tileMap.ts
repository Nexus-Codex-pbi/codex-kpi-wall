"use strict";

/* ─── Geographic tiles: the region-series model (#1138) ──────────────────────
 * Pure TypeScript, no DOM. Turns a categorical dataView (legacy mapping 0, or
 * mapping 1's joint Card label x Time axis rows) into regions with typed,
 * time-sorted observations, endpoints, bounds, B's change contract, C's
 * shared domain and A's per-tile domain, placed on a bundled tile layout.
 *
 * Contracts (plan 261115-kw1, Decisions):
 * - Columns are found by source.roles, never by array position.
 * - A region is the Card label column's per-row identity key; with no key, a
 *   type-tagged raw value (number 1, text "1" and null stay apart).
 * - Time is typed: a finite Date or strict ISO-8601 string on a dateTime
 *   column, or a finite number on a numeric column. Anything else is rejected
 *   and counted. Observations sort by typed time only.
 * - A duplicate region-period keeps the FIRST delivered row; never summed.
 * - Every observation carries its original delivered row index; identities
 *   are built from it by the caller, never from a sorted position.
 * - The endpoint is the latest valid bucket; a blank there is No data, never
 *   an older nonblank bucket.
 * - The model computes no sums.
 */

import powerbi from "powerbi-visuals-api";
import DataView = powerbi.DataView;
import DataViewCategoryColumn = powerbi.DataViewCategoryColumn;
import DataViewValueColumn = powerbi.DataViewValueColumn;
import PrimitiveValue = powerbi.PrimitiveValue;
import { TileLayout, TileRegion, lookupRegion } from "./tileLayouts";
import { formatModelNumber } from "./shared/numberFormat";

/** A label or change label: a number prints through the shared formatter with its column format (with none, a
 *  plain ungrouped number); anything else prints as itself. Identity keys (identityKeyOf) stay raw. */
function captionOf(raw: PrimitiveValue, format: string | null | undefined, locale: string | undefined): string {
    return typeof raw === "number" && isFinite(raw) ? formatModelNumber(raw, format ?? null, locale) : String(raw);
}

export const TILE_INPUT_ROW_CAP = 30000;
export const TILE_REGION_CAP = 100;
export const TILE_POINT_CAP = 120;

export type TileModelState = "ok" | "missing" | "timeText" | "timeInvalid" | "lengths";
export type TimeKind = "date" | "number";
export type ChangeSource = "boundOrPrevious" | "boundOnly";

export interface TileObservation {
    /** Original delivered row index (identities and tooltips use THIS). */
    row: number;
    /** Sort key: epoch ms for a date, the number itself for a numeric axis;
     *  null when no Time axis is bound (static tiles). */
    time: number | null;
    timeRaw: PrimitiveValue | null;
    value: number | null;
    highlight: number | null;
    /** True when a cross-highlight is active AND this row carries a highlight. */
    highlighting: boolean;
    /** The displayed population: the highlight when highlighting, else the value. */
    reading: number | null;
    /** The raw headline on the displayed population (Text format). */
    rawReading: PrimitiveValue | null;
    target: number | null;
    /** Bound Change Value on the same population. */
    change: number | null;
    changeLabel: string | null;
    sortOrder: number | null;
}

export interface TileChange {
    /** bound: Change Value is bound (its blank included); computed: latest minus the
     *  immediately preceding supplied bucket; outOfRange: that subtraction is not
     *  finite; none: nothing to show. */
    kind: "bound" | "computed" | "outOfRange" | "none";
    value: number | null;
    label: string | null;
    latest: TileObservation | null;
    previous: TileObservation | null;
    reason: "" | "disabled" | "noPrior" | "blankOperand";
}

export interface TileRegionModel {
    key: string;
    label: string;
    rawLabel: PrimitiveValue | null;
    /** Position in delivered order among retained regions. */
    delivered: number;
    firstRow: number;
    obs: TileObservation[];
    endpoint: TileObservation | null;
    /** False only under an active cross-highlight with no highlighted bucket. */
    contributes: boolean;
    place: TileRegion | null;
    overflow: boolean;
    /** The canonical code an earlier region already holds, for a duplicate. */
    duplicateOf: string | null;
    change: TileChange;
    /** A and B trends: [min(s), max(s)] over finite readings, the trend's own
     *  data range (zero is not forced in, #1138 W2); null when none. */
    aDomain: [number, number] | null;
}

export interface TileNotices {
    inputRows: number;
    droppedRows: number;
    totalRegions: number;
    droppedRegions: number;
    cappedRegions: number;
    droppedPoints: number;
    rejectedTime: number;
    duplicates: number;
    slotClipped: number;
    segment: boolean;
}

export interface TileModel {
    state: TileModelState;
    timeBound: boolean;
    timeKind: TimeKind | null;
    regions: TileRegionModel[];
    placed: TileRegionModel[];
    /** Overflow row order: Sort Order (null last), then delivered order. */
    overflow: TileRegionModel[];
    noMatch: boolean;
    changeBound: boolean;
    /** C: the sorted union of period keys (latest TILE_POINT_CAP kept). */
    slots: number[];
    /** C: M = max |reading| over every drawn point of every retained region. */
    cDomain: { M: number; zero: boolean; denom: number };
    notices: TileNotices;
    layout: TileLayout;
}

export interface TileModelOptions {
    highlightActive: boolean;
    changeSource: ChangeSource;
    layout: TileLayout;
    /** The report locale, for numeric labels and change labels printed through the shared formatter. */
    locale?: string;
}

/** The legacy numeric reading rule (visual.ts parseCards `num`), verbatim. */
export function tileNum(raw: PrimitiveValue | undefined): number | null {
    if (typeof raw === "string" && raw.trim() === "") return null;
    const n = typeof raw === "number" ? raw : (raw == null ? NaN : Number(raw));
    return isFinite(n) ? n : null;
}

/** number 1, text "1", null, a Date and a boolean get distinct keys. */
export function typedKey(v: unknown): string {
    if (v === null || v === undefined) return "null";
    if (v instanceof Date) return `d:${v.getTime()}`;
    if (typeof v === "number") return `n:${v}`;
    if (typeof v === "string") return `s:${v}`;
    return `${typeof v}:${String(v)}`;
}

const ISO = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?(Z|[+-]\d{2}:\d{2})?)?$/;

/** Epoch ms of a strict ISO-8601 date or date-time string, else null. The
 *  calendar date must exist (2026-02-30 is rejected, not rolled forward).
 *  A string WITH an offset (Z or +hh:mm) keeps its instant. A string with no
 *  offset is read as UTC wall-clock from its own components, never through
 *  Date.parse: Date.parse reads an offset-less date-time in the VIEWER's
 *  zone, so the same report picked a different endpoint in Adelaide than in
 *  New York (Codex finding 2). Date objects from the host are unchanged
 *  (timeOf). Whether Desktop ever delivers such strings is Desktop-only. */
export function parseIsoStrict(s: string): number | null {
    const m = ISO.exec(s);
    if (!m) return null;
    const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    const probe = new Date(Date.UTC(y, mo - 1, d));
    if (probe.getUTCFullYear() !== y || probe.getUTCMonth() !== mo - 1 || probe.getUTCDate() !== d) return null;
    const h = Number(m[4] ?? 0), mi = Number(m[5] ?? 0), sec = Number(m[6] ?? 0);
    if (h > 23 || mi > 59 || sec > 59) return null;
    const frac = m[7] ? Number(m[7].padEnd(3, "0")) : 0;
    const ms = m[8] ? Date.parse(s) : Date.UTC(y, mo - 1, d, h, mi, sec, frac);
    return isFinite(ms) ? ms : null;
}

function timeKindOf(col: DataViewCategoryColumn): TimeKind | "text" {
    const t = col.source?.type;
    if (t?.dateTime) return "date";
    if (t?.numeric || t?.integer) return "number";
    return "text";
}

function timeOf(raw: PrimitiveValue | undefined, kind: TimeKind): number | null {
    if (kind === "date") {
        if (raw instanceof Date) { const ms = raw.getTime(); return isFinite(ms) ? ms : null; }
        if (typeof raw === "string") return parseIsoStrict(raw);
        return null;
    }
    return typeof raw === "number" && isFinite(raw) ? raw : null;
}

function identityKeyOf(col: DataViewCategoryColumn, i: number): string {
    const id = (col.identity as unknown as Array<{ key?: unknown }> | undefined)?.[i];
    const key = id && typeof id === "object" ? id.key : undefined;
    return typeof key === "string" && key !== "" ? `id:${key}` : `v:${typedKey(col.values?.[i])}`;
}

/** Sort Order, explicit null-last; ties keep delivered order. */
export function nullLastThenDelivered(a: number | null, ad: number, b: number | null, bd: number): number {
    if (a == null && b == null) return ad - bd;
    if (a == null) return 1;
    if (b == null) return -1;
    if (a < b) return -1;
    if (a > b) return 1;
    return ad - bd;
}

function emptyNotices(segment: boolean): TileNotices {
    return { inputRows: 0, droppedRows: 0, totalRegions: 0, droppedRegions: 0, cappedRegions: 0,
        droppedPoints: 0, rejectedTime: 0, duplicates: 0, slotClipped: 0, segment };
}

function stateOnly(state: TileModelState, layout: TileLayout, segment: boolean, timeBound: boolean): TileModel {
    return { state, timeBound, timeKind: null, regions: [], placed: [], overflow: [], noMatch: false,
        changeBound: false, slots: [], cDomain: { M: 0, zero: true, denom: 1 }, notices: emptyNotices(segment), layout };
}

export function buildTileModel(dv: DataView | undefined, o: TileModelOptions): TileModel {
    const segment = !!dv?.metadata?.segment;
    const cats = dv?.categorical?.categories || [];
    const vals = dv?.categorical?.values || [];
    const labelCol = cats.find(c => c.source?.roles?.["cardLabel"]);
    const timeCol = cats.find(c => c.source?.roles?.["timeAxis"]) || null;
    const find = (role: string): DataViewValueColumn | undefined => vals.find(v => v.source?.roles?.[role]);
    const valueCol = find("value");
    const targetCol = find("target");
    const sortCol = find("sortOrder");
    const changeCol = find("changeValue");
    const changeLabelCol = find("changeLabel");
    const timeBound = !!timeCol;
    if (!labelCol || !valueCol) return stateOnly("missing", o.layout, segment, timeBound);
    let kind: TimeKind | null = null;
    if (timeCol) {
        const k = timeKindOf(timeCol);
        if (k === "text") return stateOnly("timeText", o.layout, segment, timeBound);
        kind = k;
    }
    const n = labelCol.values?.length ?? 0;
    if ((timeCol && (timeCol.values?.length ?? 0) !== n) || (valueCol.values?.length ?? 0) !== n) {
        return stateOnly("lengths", o.layout, segment, timeBound);
    }
    const notices = emptyNotices(segment);
    notices.inputRows = n;
    const limit = Math.min(n, TILE_INPUT_ROW_CAP);
    notices.droppedRows = n - limit;

    // Group rows by region identity, first delivered first.
    const all: string[] = [];
    const rowsOf = new Map<string, number[]>();
    for (let i = 0; i < limit; i++) {
        const key = identityKeyOf(labelCol, i);
        let list = rowsOf.get(key);
        if (!list) { list = []; rowsOf.set(key, list); all.push(key); }
        list.push(i);
    }
    // Keep TILE_REGION_CAP regions. Over the cap, the first region delivered
    // for each layout code is kept before any other, so the cap never drops a
    // region the map can place in favour of an overflow label; the rest fill
    // the remaining room in delivered order (#1138 S8). Kept regions stay in
    // delivered order.
    let order = all;
    if (all.length > TILE_REGION_CAP) {
        const first = new Set<string>();
        const codes = new Set<string>();
        for (const key of all) {
            const place = lookupRegion(o.layout, labelCol.values?.[(rowsOf.get(key) as number[])[0]] ?? null);
            if (place && !codes.has(place.code)) { codes.add(place.code); first.add(key); }
        }
        let room = TILE_REGION_CAP - first.size;
        order = all.filter(key => first.has(key) || room-- > 0);
    }
    notices.totalRegions = all.length;
    notices.droppedRegions = all.length - order.length;

    const observe = (i: number, time: number | null): TileObservation => {
        const value = tileNum(valueCol.values?.[i]);
        const highlight = tileNum(valueCol.highlights?.[i]);
        const highlighting = o.highlightActive && highlight != null;
        const rawChangeLabel = highlighting ? changeLabelCol?.highlights?.[i] : changeLabelCol?.values?.[i];
        return {
            row: i, time, timeRaw: timeCol ? (timeCol.values?.[i] ?? null) : null,
            value, highlight, highlighting,
            reading: highlighting ? highlight : value,
            rawReading: highlighting ? (valueCol.highlights?.[i] ?? null) : (valueCol.values?.[i] ?? null),
            target: tileNum(targetCol?.values?.[i]),
            change: highlighting ? tileNum(changeCol?.highlights?.[i]) : tileNum(changeCol?.values?.[i]),
            changeLabel: rawChangeLabel == null || String(rawChangeLabel).trim() === "" ? null : captionOf(rawChangeLabel, changeLabelCol?.source?.format, o.locale),
            sortOrder: tileNum(sortCol?.values?.[i]),
        };
    };

    let anyValidTime = !timeBound;
    const regions: TileRegionModel[] = order.map((key, delivered) => {
        const rows = rowsOf.get(key) as number[];
        let obs: TileObservation[] = [];
        if (!timeBound) {
            obs = [observe(rows[0], null)];
            notices.duplicates += rows.length - 1;
        } else {
            const byTime = new Set<number>();
            for (const i of rows) {
                const t = timeOf(timeCol!.values?.[i], kind as TimeKind);
                if (t == null) { notices.rejectedTime++; continue; }
                anyValidTime = true;
                if (byTime.has(t)) { notices.duplicates++; continue; }
                byTime.add(t);
                obs.push(observe(i, t));
            }
            obs.sort((a, b) => (a.time as number) - (b.time as number));
            if (obs.length > TILE_POINT_CAP) {
                notices.cappedRegions++;
                notices.droppedPoints += obs.length - TILE_POINT_CAP;
                obs = obs.slice(obs.length - TILE_POINT_CAP);
            }
        }
        const raw = labelCol.values?.[rows[0]] ?? null;
        const endpoint = obs.length ? obs[obs.length - 1] : null;
        let lo = Infinity, hi = -Infinity;
        for (const p of obs) {
            if (p.reading == null) continue;
            if (p.reading < lo) lo = p.reading;
            if (p.reading > hi) hi = p.reading;
        }
        return {
            key, label: raw == null ? "" : captionOf(raw, labelCol.source?.format, o.locale), rawLabel: raw, delivered, firstRow: rows[0], obs, endpoint,
            contributes: !o.highlightActive || obs.some(p => p.highlighting),
            place: null, overflow: false, duplicateOf: null,
            change: { kind: "none", value: null, label: null, latest: null, previous: null, reason: "" },
            aDomain: lo <= hi ? [lo, hi] : null,
        };
    });
    if (timeBound && !anyValidTime) return Object.assign(stateOnly("timeInvalid", o.layout, segment, timeBound), { notices });

    // B's change contract.
    const changeBound = !!changeCol;
    for (const r of regions) r.change = changeFor(r, changeBound, timeBound, o.changeSource);

    // Placement: first region (delivered order) resolving to a code takes the slot.
    const taken = new Map<string, TileRegionModel>();
    for (const r of regions) {
        const place = lookupRegion(o.layout, r.rawLabel);
        if (place && !taken.has(place.code)) { taken.set(place.code, r); r.place = place; }
        else { r.overflow = true; r.duplicateOf = place ? place.code : null; }
    }
    const placed = regions.filter(r => !r.overflow);
    const overflow = regions.filter(r => r.overflow).sort((a, b) => nullLastThenDelivered(
        a.endpoint?.sortOrder ?? null, a.delivered, b.endpoint?.sortOrder ?? null, b.delivered));

    // C: shared period slots and the symmetric shared domain over drawn points.
    let slots: number[] = [];
    if (timeBound) {
        const all = new Set<number>();
        for (const r of regions) for (const p of r.obs) all.add(p.time as number);
        slots = Array.from(all).sort((a, b) => a - b);
        if (slots.length > TILE_POINT_CAP) slots = slots.slice(slots.length - TILE_POINT_CAP);
    }
    const kept = new Set(slots);
    let M = 0;
    for (const r of regions) {
        for (const p of r.obs) {
            if (timeBound && !kept.has(p.time as number)) { notices.slotClipped++; continue; }
            if (p.reading != null && Math.abs(p.reading) > M) M = Math.abs(p.reading);
        }
    }
    const zero = !(M > 0);
    return {
        state: "ok", timeBound, timeKind: kind, regions, placed, overflow,
        noMatch: regions.length > 0 && placed.length === 0, changeBound, slots,
        cDomain: { M, zero, denom: zero ? 1 : M }, notices, layout: o.layout,
    };
}

/** B: bound Change Value (its blank included) takes precedence under
 *  boundOrPrevious; boundOnly never computes. The computed change is ONE IEEE
 *  subtraction of the two raw delivered readings: the latest bucket minus the
 *  immediately preceding supplied bucket. A blank in either is not skipped to
 *  manufacture a prior. */
export function changeFor(r: TileRegionModel, changeBound: boolean, timeBound: boolean, source: ChangeSource): TileChange {
    const none = (reason: TileChange["reason"], latest: TileObservation | null = null, previous: TileObservation | null = null): TileChange =>
        ({ kind: "none", value: null, label: null, latest, previous, reason });
    const e = r.endpoint;
    if (changeBound) return { kind: "bound", value: e ? e.change : null, label: e ? e.changeLabel : null, latest: e, previous: null, reason: "" };
    if (source === "boundOnly") return none("disabled");
    const k = r.obs.length;
    if (!timeBound || k < 2) return none("noPrior");
    const latest = r.obs[k - 1], previous = r.obs[k - 2];
    if (latest.reading == null || previous.reading == null) return none("blankOperand", latest, previous);
    const d = latest.reading - previous.reading;
    if (!isFinite(d)) return { kind: "outOfRange", value: null, label: null, latest, previous, reason: "" };
    return { kind: "computed", value: d, label: null, latest, previous, reason: "" };
}
