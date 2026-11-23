"use strict";

/* ─── Geographic tiles: renderers (#1138) ────────────────────────────────────
 * Draws a TileModel (src/tileMap.ts) as three styles:
 *   A Signed trend tiles   (sign of the latest period on outline, trend, dot)
 *   B Wall cards in place  (the Wall's own card chrome plus a trend row)
 *   C Shared-scale columns (one symmetric scale shared by every tile)
 * Everything visual.ts owns (formatting helpers, identities, the host's
 * tooltip/selection services, the per-cell registers) reaches this module
 * through a TileCtx built in visual.ts, so renderCard is neither called nor
 * changed. Marks are batched per tile (one SVG path per series kind), so the
 * node count grows with tiles, never with points. No innerHTML anywhere.
 */

import powerbi from "powerbi-visuals-api";
import DataView = powerbi.DataView;
import DataViewCategoryColumn = powerbi.DataViewCategoryColumn;
import DataViewValueColumn = powerbi.DataViewValueColumn;
import ISelectionId = powerbi.visuals.ISelectionId;
import VisualTooltipDataItem = powerbi.extensibility.VisualTooltipDataItem;
import { TileModel, TileRegionModel, TileObservation } from "./tileMap";
import { Band, Theme, bandColor, accentToken, directionColor } from "./shared/bandEngine";
import { surfaceTokens, mix } from "./shared/designTokens";
import { toRgba, compositeOver, contrastInk } from "./shared/colorHelpers";
import { neonColorFor, neonShadow, ResolvedCodexTheme } from "./shared/codexThemeSettings";
import { statusGlyph } from "./shared/highContrast";
import { formatModelNumber } from "./shared/numberFormat";
import { VisualFormattingSettingsModel, TileStyle, marginsFor } from "./settings";

/** A change or target ratio with no format of its own prints as a percentage to one decimal, through the shared
 *  formatter so the decimal point is the report locale's (it was toFixed(1): "18.0%" in de-DE too). */
export const FALLBACK_PERCENT_FORMAT = "0.0%";

const SVG_NS = "http://www.w3.org/2000/svg";

/** Minimum tile size per style, from the approved drawing (px). */
/** The tile's CSS corner radius (style/visual.less .kw-map .kw-tile) when no cell-border radius is set. */
const TILE_RADIUS = 8;

export const TILE_MIN: Record<TileStyle, { w: number; h: number }> = {
    signedTrend: { w: 92, h: 52 },
    wallCards: { w: 92, h: 84 },
    sharedColumns: { w: 92, h: 68 },
};

/** The widest a measured tile may make its column: a very long headline
 *  (1e308, a long text value) ellipsises inside it, with the full text in its
 *  title and the tooltip, and never widens the map (#1138 S12). */
export const TILE_MAX_W = 240;

export type TileDirection = "neutral" | "upIsGood" | "downIsGood";

export interface TileTip {
    items: VisualTooltipDataItem[];
    identities: ISelectionId[];
    /** Horizontal position of this point across the trend, 0..1; -1 static. */
    x: number;
}

export interface TileWire {
    regionId: ISelectionId;
    ariaLabel: string;
    /** Number of points (one tooltip each). */
    tipCount: number;
    /** Horizontal position of each point across the trend, 0..1; -1 static. */
    tipX: number[];
    /** C only: the shared period slot count. The pointer then answers the slot
     *  under it (a blank observation too, as "No data"), and an empty slot
     *  shows no tooltip; 0 = nearest drawn point (A, B) (#1138 S7). */
    tipSlots: number;
    /** The tooltip at point i, built on first show and kept: building every
     *  point's tooltip up front cost seconds at 100 regions x 120 points. */
    tip: (i: number) => TileTip | null;
    /** The endpoint tooltip (focus and pointer-off-trend show this one). */
    endTip: number;
    focusRing: string;
    baseBorder: string;
    baseShadow: string;
    /** Non-contributing under an active cross-highlight. */
    dim: boolean;
    trend: SVGSVGElement | null;
}

type Typo = { fontFamily?: { value?: string }; fontSize?: { value?: number };
    bold?: { value?: boolean }; italic?: { value?: boolean }; underline?: { value?: boolean } };

export interface TileCtx {
    theme: Theme;
    /** The resolved mode's theme for accent and mark colours only; differs from `theme` only when Show Background
     *  is off under a forced mode (suite roll 261116-fxb). */
    markTheme: Theme;
    codex: ResolvedCodexTheme;
    hc: boolean;
    fg: string;
    bg: string;
    s: VisualFormattingSettingsModel;
    style: TileStyle;
    showTrend: boolean;
    direction: TileDirection;
    highlightActive: boolean;
    /** The forced-mode ink guard: an explicitly set colour is drawn as set; an untouched default takes the mode ink. */
    guardInk(userHex: string, modeDefaultHex: string, isDefault: boolean): string;
    /** A default mark colour, held at >= 3:1 against `behind` when Show Background is off (else as given). */
    markInk(hex: string, behind: string[]): string;
    /** The 1.3:1 chrome floor against `behind` when Show Background is off (else the token). */
    floorChrome(token: string, behind: string): string;
    /** What the wall shows behind the tiles (the page when Show Background is off). */
    pageHex: string;
    /** Wall-level inks (notices, key lines, overflow caption). */
    wallInk: string;
    wallMuted: string;
    /** hcWidth: the tile border width high contrast uses at the same settings
     *  (the too-small decision reserves it in every theme, #1138 U3). */
    border: { width: number; hcWidth: number; color: string; radius: number | null };
    gap: number;
    /** Content padding on (#1147): the tile root carries the outer inset, so
     *  the map, overflow row and text rows draw no outer gutter of their own. */
    inset?: boolean;
    locale: string | undefined;
    text(key: string, vars?: Record<string, string | number>): string;
    formatModel(n: number, format: string | null): string;
    formatExplicit(n: number, type: string): string;
    formatChangeBound(cv: number, format: string | null): string;
    valueFormatType(): string;
    applyTypography(el: HTMLElement, style: Typo, weights: { on: string; off: string }): void;
    targetBand(reading: number, target: number, direction: string): Band;
    selectionId(cols: DataViewCategoryColumn[], row: number): ISelectionId;
    keyOf(id: ISelectionId): string;
    wire(el: HTMLDivElement, w: TileWire): void;
}

interface Cols {
    label: DataViewCategoryColumn;
    time: DataViewCategoryColumn | null;
    value: DataViewValueColumn;
    target: DataViewValueColumn | undefined;
    change: DataViewValueColumn | undefined;
    tooltips: DataViewValueColumn[];
    valueFmt: string | null;
    targetFmt: string | null;
    changeFmt: string | null;
}

function colsOf(dv: DataView): Cols {
    const cats = dv.categorical?.categories || [];
    const vals = dv.categorical?.values || [];
    const find = (role: string) => vals.find(v => v.source?.roles?.[role]);
    const value = find("value") as DataViewValueColumn;
    const target = find("target");
    const change = find("changeValue");
    return {
        label: cats.find(c => c.source?.roles?.["cardLabel"]) as DataViewCategoryColumn,
        time: cats.find(c => c.source?.roles?.["timeAxis"]) || null,
        value, target, change,
        tooltips: vals.filter(v => v.source?.roles?.["tooltips"]),
        valueFmt: value?.source?.format ?? null,
        targetFmt: target?.source?.format ?? null,
        changeFmt: change?.source?.format ?? null,
    };
}

function div(cls: string, parent?: HTMLElement): HTMLDivElement {
    const el = document.createElement("div");
    el.className = cls;
    if (parent) parent.appendChild(el);
    return el;
}

function svgEl<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string>, parent?: Element): SVGElementTagNameMap[K] {
    const el = document.createElementNS(SVG_NS, tag);
    for (const k of Object.keys(attrs)) el.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(el);
    return el;
}

/** Fixed 3-decimal coordinates; a non-finite coordinate is never written. */
function c3(n: number): string {
    return isFinite(n) ? (Math.round(n * 1000) / 1000).toString() : "0";
}

/** A trend SVG in a 0..100 x 0..100 box, stretched to the tile. Strokes keep
 *  their width through vector-effect; the end dot is a zero-length round-capped
 *  segment, so it stays round however the box is stretched. */
function trendSvg(cls: string): SVGSVGElement {
    return svgEl("svg", { class: cls, viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false" });
}

function strokePath(svg: SVGSVGElement, d: string, stroke: string, width: number, extra: Record<string, string> = {}): void {
    if (d === "") return;
    svgEl("path", Object.assign({ d, fill: "none", stroke, "stroke-width": String(width), "vector-effect": "non-scaling-stroke",
        "stroke-linejoin": "round", "stroke-linecap": "round" }, extra), svg);
}

/** Point positions along a trend: index spacing across the region's own
 *  retained buckets (first at 0, last at 1). */
function xOf(i: number, n: number): number {
    return n <= 1 ? 1 : i / (n - 1);
}

/** One path for the series (a blank bucket breaks the line, never bridged),
 *  one for the dashed zero line, one dot at the endpoint. Domain [lo, hi] is
 *  the trend's own data range (#1138 W2): all-positive data uses the tile's
 *  full height instead of a flat stroke far above a forced zero. The dashed
 *  zero line is drawn only when zero lies inside [lo, hi]; returns whether it
 *  was. A constant series is a flat line mid-tile; all zeros draw the zero
 *  line only (no invented trend). */
function drawTrend(svg: SVGSVGElement, obs: TileObservation[], domain: [number, number] | null, ink: string, zeroInk: string, hc: boolean, zeroLine: boolean): boolean {
    const n = obs.length;
    const lo = domain ? domain[0] : 0, hi = domain ? domain[1] : 0;
    // Value Format Text draws no number, so it draws no zero line either (zeroLine false).
    const zeroIn = zeroLine && lo <= 0 && hi >= 0;
    // Normalise by the largest magnitude BEFORE taking the span: hi - lo of
    // finite readings overflows to Infinity at [-1e308, 1e308], which drew
    // every point on the bottom pad (Codex finding 3). Divided first, the span
    // is at most 2 and every coordinate stays finite.
    const scale = Math.max(Math.abs(lo), Math.abs(hi));
    const nlo = scale > 0 ? lo / scale : 0, nhi = scale > 0 ? hi / scale : 0;
    const span = nhi - nlo;
    const pad = 8;
    const y = (v: number) => span > 0 ? (100 - pad) - (v / scale - nlo) / span * (100 - 2 * pad) : 50;
    let zeroDrawn = false;
    if (zeroIn) {
        const zy = y(0);
        if (!isFinite(zy)) return false;
        strokePath(svg, `M0 ${c3(zy)}H100`, zeroInk, 1, { "stroke-dasharray": "2 2", class: "kw-trend-zero" });
        zeroDrawn = true;
    }
    if (!(scale > 0)) return zeroDrawn;
    let d = "";
    let pen = false;
    for (let i = 0; i < n; i++) {
        const v = obs[i].reading;
        if (v == null) { pen = false; continue; }
        const px = xOf(i, n) * 100, py = y(v);
        if (!isFinite(px) || !isFinite(py)) { pen = false; continue; }
        d += `${pen ? "L" : "M"}${c3(px)} ${c3(py)}`;
        pen = true;
    }
    strokePath(svg, d, ink, hc ? 2 : 1.6, { class: "kw-trend-line" });
    const end = obs[n - 1];
    if (end && end.reading != null) {
        const ex = xOf(n - 1, n) * 100, ey = y(end.reading);
        // An invalid coordinate draws no dot (c3 would have written it as 0).
        if (isFinite(ex) && isFinite(ey)) strokePath(svg, `M${c3(ex)} ${c3(ey)}h0`, ink, 5, { class: "kw-trend-dot" });
    }
    return zeroDrawn;
}

export interface TileRenderResult {
    /** Wall-level text shown below the map. */
    keyLines: string[];
}

/** What the tiles drew, for the key line: a computed change, a dashed zero
 *  line, a B trend (#1138 W2, Z2). */
interface TileKeyState { computed: boolean; zero: boolean; trend: boolean }

export function renderTileMap(ctx: TileCtx, dv: DataView, model: TileModel, wrap: HTMLDivElement): TileRenderResult {
    const cols = colsOf(dv);
    const notices = noticeLines(ctx, model);
    if (notices.length) {
        const box = div("kw-map-notices", wrap);
        box.setAttribute("role", "status");
        for (const line of notices) {
            const p = div("kw-map-notice", box);
            p.style.color = ctx.hc ? ctx.fg : ctx.wallMuted;
            p.textContent = line;
        }
    }

    // The map region: the map and its overflow row, between the notices (top)
    // and the key line (bottom). It takes the height left over and is the only
    // vertical scroller, so the root never scrolls and the notices and key line
    // stay in view (#1138 Z1).
    const body = div("kw-map-body", wrap);
    // High contrast: the vertical scroll cue is a solid edge, reserved before layout (#1138 V3).
    body.classList.toggle("kw-vcue-hc", ctx.hc);
    if (ctx.hc) body.style.setProperty("--kw-edge", ctx.fg);
    const map = div(`kw-map kw-map-${ctx.style}`, body);
    map.classList.toggle("kw-map-hc", ctx.hc);
    // No region placed: the empty grid collapses, so the overflow row sits
    // directly under the notices (#1138 V2).
    map.classList.toggle("kw-map-empty", model.placed.length === 0);
    map.style.gap = `${ctx.gap}px`;
    map.style.padding = `${Math.max(8, ctx.gap)}px`;
    map.setAttribute("role", "group");
    map.setAttribute("aria-label", ctx.text("TileMap_Map_Label", { country: model.layout.countryName }));
    const keyState: TileKeyState = { computed: false, zero: false, trend: false };
    const tiles: HTMLDivElement[] = [];
    // Tab order is the map's reading order: row by row, left to right, then
    // the overflow row (#1138 W8). Grid placement is explicit (gridRow and
    // gridColumn), so DOM order moves focus only, never a tile's position.
    const at = (r: TileRegionModel): { row: number; col: number } => r.place as { row: number; col: number };
    const reading = model.placed.slice().sort((p, q) => (at(p).row - at(q).row) || (at(p).col - at(q).col));
    for (const r of reading) {
        const tile = renderTile(ctx, cols, model, r, keyState);
        tile.style.gridColumn = String((r.place as { col: number }).col + 1);
        tile.style.gridRow = String((r.place as { row: number }).row + 1);
        map.appendChild(tile);
        tiles.push(tile);
    }

    let over: HTMLDivElement | null = null;
    const overTiles: HTMLDivElement[] = [];
    if (model.overflow.length) {
        const section = div("kw-map-overflow", body);
        const cap = div("kw-map-overflow-caption", section);
        cap.style.color = ctx.hc ? ctx.fg : ctx.wallMuted;
        cap.textContent = ctx.text("TileMap_Overflow_Caption", { count: model.overflow.length, country: model.layout.countryName });
        over = div(`kw-map-overflow-row kw-map-${ctx.style}`, section);
        over.classList.toggle("kw-map-hc", ctx.hc);
        over.style.gap = `${ctx.gap}px`;
        over.style.padding = `0 ${Math.max(8, ctx.gap)}px ${Math.max(8, ctx.gap)}px`;
        for (const r of model.overflow) {
            const tile = renderTile(ctx, cols, model, r, keyState);
            over.appendChild(tile);
            overTiles.push(tile);
        }
    }

    const keyLines: string[] = [];
    // Each key line's short variants (resources), longest first: what a
    // one-line key shows instead of an ellipsis that would cut its meaning or a
    // number (#1138 U2). While a dashed zero line is drawn, the short forms name
    // it; `plain` is the line (and its short forms) for the same tiles without
    // zero lines, used when no form naming it fits (#1138 W2).
    const keyShort: string[][] = [];
    const keyPlain: ([string, string[]] | null)[] = [];
    // "dashed line is zero" only when a tile drew one: trends use their own
    // range, so all-positive or all-negative data draws none (#1138 W2).
    if (ctx.style === "signedTrend") {
        const plainShort = [ctx.text("TileMap_Key_A_Short"), ctx.text("TileMap_Key_A_Tiny")];
        keyLines.push(ctx.text(keyState.zero ? "TileMap_Key_A" : "TileMap_Key_A_NoZero"));
        keyShort.push(keyState.zero ? [ctx.text("TileMap_Key_A_Short_Zero")] : plainShort);
        keyPlain.push(keyState.zero ? [ctx.text("TileMap_Key_A_NoZero"), plainShort] : null);
    }
    if (ctx.style === "sharedColumns") {
        const text = ctx.valueFormatType() === "text", M = text || model.cDomain.zero ? "" : headlineOf(ctx, model.cDomain.M, null, cols);
        keyLines.push(text ? ctx.text("TileMap_Key_C_Text")
            : model.cDomain.zero ? ctx.text("TileMap_Key_C_Zero")
            : ctx.text("TileMap_Key_C", { M }));
        keyShort.push([text ? ctx.text("TileMap_Key_C_Text_Short")
            : model.cDomain.zero ? ctx.text("TileMap_Key_C_Zero_Short")
            : ctx.text("TileMap_Key_C_Short", { M })]);
        keyPlain.push(null);
    }
    // B: what the change pill compares (a computed change only), then that each
    // trend has its own scale, with "dashed line is zero" only when a tile drew
    // one, as for A (#1138 Z2). One line of resource sentences.
    if (ctx.style === "wallCards") {
        const parts: string[] = [];
        if (keyState.computed) parts.push(ctx.text("TileMap_Key_B"));
        if (keyState.trend) parts.push(ctx.text(keyState.zero ? "TileMap_Key_B_Trend" : "TileMap_Key_B_TrendNoZero"));
        if (parts.length) {
            const both = keyState.computed && keyState.trend;
            const plainShort = both ? [ctx.text("TileMap_Key_B_Short"), ctx.text("TileMap_Key_B_Tiny")]
                : keyState.trend ? [ctx.text("TileMap_Key_B_TrendNoZero")] : [parts[0]];
            keyLines.push(parts.join(" "));
            const zero = keyState.trend && keyState.zero;
            keyShort.push(!zero ? plainShort : [ctx.text(both ? "TileMap_Key_B_Short_Zero" : "TileMap_Key_B_Trend_Short_Zero")]);
            keyPlain.push(!zero ? null : [both ? `${parts[0]} ${ctx.text("TileMap_Key_B_TrendNoZero")}` : ctx.text("TileMap_Key_B_TrendNoZero"), plainShort]);
        }
    }
    if (keyLines.length) {
        const key = div("kw-map-key", wrap);
        keyLines.forEach((line, i) => {
            const p = div("kw-map-key-line", key);
            p.style.color = ctx.hc ? ctx.fg : ctx.wallMuted;
            p.textContent = line;
            // Variants are one resource sentence each (no newline in any), joined by one.
            p.dataset.short = keyShort[i].join("\n");
            const plain = keyPlain[i];
            if (plain) {
                p.dataset.plain = plain[0];
                p.dataset.plainShort = plain[1].join("\n");
            }
        });
    }

    let laid = fitTracks(ctx, model, body, map, tiles, over, overTiles);
    if (laid.fit === "scroll") {
        enableScroll(ctx, wrap, body, map);
        // The sideways notice now sits above the map: under content padding it
        // takes the separation an edge map dropped.
        if (ctx.inset) padMap(ctx, body, map, over, laid.pad, true);
        // The sideways notice takes height from the map region after the fit:
        // fit again, so the region scrolls rather than hiding its last row (#1138 U1).
        if (!body.classList.contains("kw-map-vscroll") && body.scrollHeight > body.clientHeight + 1) {
            laid = fitTracks(ctx, model, body, map, tiles, over, overTiles);
        }
    }
    if (!keepMapRow(ctx, wrap, body, map, laid)) {
        renderTooSmall(ctx, wrap);
        return { keyLines };
    }
    viewOnRows(body);
    endOnRow(body);
    enableVCue(body);
    return { keyLines };
}

/** K09 (coordinator ruling 2026-11-23): the scrolling map region's viewport holds whole tile rows. At rest at the top
 *  its bottom edge fell inside a row (VIC half cut at 400x250); the viewport now ends at the top of the first row it
 *  cannot hold whole, so that row's tiles stay below the edge, in the DOM, and scroll in. The height it gives up stays
 *  under the key line. Row pitch is uniform, so every snap position (a row top at the scroll padding) rests the same. */
function viewOnRows(body: HTMLDivElement): void {
    if (!body.classList.contains("kw-map-vscroll")) return;
    const origin = body.getBoundingClientRect().top + body.clientTop - body.scrollTop;
    const items = Array.from(body.querySelectorAll(".kw-tile, .kw-map-overflow-caption")) as HTMLElement[];
    if (!items.length) return;
    const view = body.clientHeight;
    const boxes = items.map(e => { const r = e.getBoundingClientRect(); return { top: r.top - origin, bottom: r.bottom - origin }; });
    // The first item reaching past the viewport's bottom edge; its top is where the whole rows end.
    const cut = boxes.filter(b => b.bottom > view + 0.5 && b.top < view - 0.5).sort((a, b) => a.top - b.top)[0];
    if (!cut) return;
    // Never above the bottom of a row that is already held whole (an item that starts higher but ends lower).
    const held = Math.max(0, ...boxes.filter(b => b.bottom <= view + 0.5).map(b => b.bottom));
    const end = Math.max(held, cut.top);
    if (end <= 0 || view - end < 0.5) return;
    const box = body.offsetHeight - (view - end);
    body.style.flex = "0 0 auto";
    body.style.boxSizing = "border-box";
    body.style.height = `${box}px`;
}

/** Each bound overflows into its own notice; host reduction is separate. */
/** A count-bearing line: the "_One" resource when the count is exactly 1. */
function plural(ctx: TileCtx, key: string, count: number, vars: Record<string, string | number>): string {
    return ctx.text(count === 1 ? `${key}_One` : key, vars);
}

function noticeLines(ctx: TileCtx, model: TileModel): string[] {
    const n = model.notices;
    const out: string[] = [];
    if (n.segment) out.push(ctx.text("TileMap_Notice_Segment"));
    if (n.droppedRows > 0) out.push(ctx.text("TileMap_Notice_Rows", { shown: n.inputRows - n.droppedRows, total: n.inputRows }));
    if (n.droppedRegions > 0) out.push(ctx.text("TileMap_Notice_Regions", { shown: n.totalRegions - n.droppedRegions, total: n.totalRegions, country: model.layout.countryName }));
    if (n.cappedRegions > 0) out.push(plural(ctx, "TileMap_Notice_Points", n.cappedRegions,
        { regions: n.cappedRegions, hidden: plural(ctx, "TileMap_Notice_PointsHidden", n.droppedPoints, { dropped: n.droppedPoints }) }));
    if (n.slotClipped > 0 && ctx.style === "sharedColumns") out.push(plural(ctx, "TileMap_Notice_Slots", n.slotClipped, { dropped: n.slotClipped }));
    if (n.duplicates > 0) out.push(plural(ctx, "TileMap_Notice_Duplicates", n.duplicates, { count: n.duplicates }));
    if (n.rejectedTime > 0) out.push(plural(ctx, "TileMap_Notice_Rejected", n.rejectedTime, { count: n.rejectedTime }));
    // Rows past the row cap were never read: say so rather than claim no region matched (#1138 S8).
    if (model.noMatch) out.push(n.droppedRows > 0
        ? ctx.text("TileMap_Notice_NoMatchRows", { shown: n.inputRows - n.droppedRows, country: model.layout.countryName })
        : ctx.text("TileMap_Notice_NoMatch", { country: model.layout.countryName }));
    return out;
}

/** The headline of a reading: Text format prints the delivered value; Model
 *  format uses the Value's own format; an explicit format overrides. */
function headlineOf(ctx: TileCtx, n: number, raw: powerbi.PrimitiveValue | null | undefined, cols: Cols): string {
    const text = headlineFull(ctx, n, raw, cols);
    return ctx.valueFormatType() === "text" && raw !== undefined ? text : fitNumber(ctx, text);
}

/** The headline text unabbreviated (the tooltip's form of it). */
function headlineFull(ctx: TileCtx, n: number, raw: powerbi.PrimitiveValue | null | undefined, cols: Cols): string {
    const type = ctx.valueFormatType();
    if (type === "text" && raw !== undefined) return raw == null ? "" : captionText(ctx, raw, cols.valueFmt);
    const fmt = (x: number): string => type === "text" ? textModeNumber(ctx, x, cols.valueFmt)
        : type === "auto" ? ctx.formatModel(x, cols.valueFmt) : ctx.formatExplicit(x, type);
    const text = fmt(n);
    // A reading that rounds to zero at the displayed precision prints as the
    // format's own zero: never "-0" or "-0.0%" (#1138 S11).
    return n !== 0 && !shownNonZero(text) ? fmt(0) : text;
}

/** The target as the tile's target line and screen-reader name print it: through the headline's format.
 *  An explicit Value Format (Currency: "$" and its decimals) applies to the target too (coordinator ruling
 *  2026-11-23); Model format keeps the Target's own model format (NEXUS cycle-08 §6). Text mode prints the
 *  target as the Card grid does (visual.ts targetLineText): it used the model format here and the Value Format
 *  there, so one report's tooltip read "1000" on a tile and "1,000.40" on a card. */
function targetFull(ctx: TileCtx, n: number, cols: Cols): string {
    const type = ctx.valueFormatType();
    return type === "auto" ? ctx.formatModel(n, cols.targetFmt ?? cols.valueFmt) : ctx.formatExplicit(n, type);
}

/** A printed number with 16 or more integer digits (1e308 prints 309) is
 *  abbreviated to three significant digits and an exponent, keeping the
 *  format's own sign, symbol, brackets and suffix: "$1.00E308", "(1.00E20)",
 *  "1.00E310%". The tooltip keeps the full text (#1138 S12). */
function fitNumber(ctx: TileCtx, text: string): string {
    return fitNumberText(text, ctx.locale);
}

/** fitNumber for a caller without a tile context (the Card grid's pill). */
export function fitNumberText(text: string, locale: string | undefined): string {
    if (text.length <= 18) return text;
    const dec = (1.5).toLocaleString(locale).replace(/\d/g, "");
    const m = /^([^0-9]*)([0-9][^]*[0-9]|[0-9])([^0-9]*)$/.exec(text);
    if (!m) return text;
    const body = m[2];
    const at = dec ? body.indexOf(dec) : -1;
    const intDigits = (at >= 0 ? body.slice(0, at) : body).replace(/[^0-9]/g, "");
    if (intDigits.length < 16) return text;
    const digits = body.replace(/[^0-9]/g, "").replace(/^0+/, "");
    const mantissa = `${digits.charAt(0)}${dec || "."}${(digits.slice(1, 3) + "00").slice(0, 2)}`;
    return `${m[1]}${mantissa}E${intDigits.length - 1}${m[3]}`;
}

/** Whether printed number text shows any non-zero digit (ASCII digits, as
 *  the model and explicit formatters print them). */
function shownNonZero(text: string): boolean {
    return /[1-9]/.test(text);
}

/** The full-precision value for the tooltip when the shown text rounded it to zero: 15 significant digits, as
 *  before, printed through the shared formatter with a plain pattern of exactly the places that rounding needs
 *  (no grouping comma, the host locale's decimal point); exponent form past 20 places. It was toLocaleString,
 *  which grouped ("400,100.5") outside the shared formatter. */
function exactText(ctx: TileCtx, v: number): string {
    const r = Number(v.toPrecision(15));
    const shortest = String(r);
    const m = /^-?(\d)(?:\.(\d+))?e([+-]\d+)$/i.exec(shortest);
    const mantissa = m ? (m[2] || "").length : Math.max(0, shortest.replace(/^-?0*\.?0*/, "").replace(".", "").length - 1);
    const places = m ? Math.max(0, mantissa - Number(m[3])) : (shortest.split(".")[1] || "").length;
    const plain = (d: number): string => d > 0 ? `0.${"0".repeat(d)}` : "0";
    // Plain only where the formatter's plain digits read back as the same number (1e-20 at 20 places printed
    // all zeros); otherwise the exponent form keeps every digit ("1E-20", "3.33333333333333E-5").
    if (places <= 20 && Number(formatModelNumber(r, plain(places), "en-US")) === r) return ctx.formatModel(r, plain(places));
    return ctx.formatModel(r, `${plain(mantissa)}E+0`);
}

function textReading(ctx: TileCtx, cols: Cols, p: TileObservation | null): string | null {
    if (!p) return null;
    const raw = p.highlighting ? p.highlight : p.rawReading;
    return raw == null || String(raw).trim() === "" ? null : captionText(ctx, raw, cols.valueFmt);
}

/** A Text-mode reading: a real string stays text; a number prints through the column's format. */
function captionText(ctx: TileCtx, raw: powerbi.PrimitiveValue, format: string | null): string {
    return typeof raw === "number" && isFinite(raw) ? textModeNumber(ctx, raw, format) : String(raw);
}

/** A plain digit pattern: no format, General, or only 0 # , . ("0", "#,0", "0.00"). */
const PLAIN_DIGIT_FORMAT = /^\s*(?:general\s*|[0#,.]+)?$/i;

/** A Text-mode number through the column's format. From 1e15 up a plain digit pattern printed every digit of the
 *  double (309 for 1e308, past the 15th invented); it prints in exponent notation through the shared formatter's
 *  no-format rule instead ("1.5E+308"), as the KPI Sparkline Card does. A custom currency format from 1e21 up prints
 *  an exponent at its own decimals ("$1.50E+308", currencyExponentFormat). Other formats (percent, literals, an
 *  exponent of their own) print as before. */
function textModeNumber(ctx: TileCtx, n: number, format: string | null): string {
    return ctx.formatModel(n, captionFormat(n, format));
}

/** The format a caption number prints through: none (the shared exponent rule) for a plain digit pattern from
 *  1e15 up, else the column's own. Shared with the Card grid's captions (visual.ts captionOf). */
export function captionFormat(n: number, format: string | null): string | null {
    if (Math.abs(n) >= 1e15 && PLAIN_DIGIT_FORMAT.test(format ?? "")) return null;
    if (Math.abs(n) >= 1e21 && format) return currencyExponentFormat(format) ?? format;
    return format;
}

/** A currency sign in a custom section ($, the cent/pound/currency/yen signs, the Unicode currency block) or a
 *  locale tag ("[$€-407]"). */
const CURRENCY_SIGN = /[$¢-¥₠-⃏]/;

/** K07 (coordinator ruling 2026-11-23): from 1e21 a custom currency format printed every digit of the double
 *  ("$#,0.00" gave 415 characters for 1e308). As Now vs Then 919926c ("$0.00E+0" from 1e21) the format's digit body
 *  in each section becomes an exponent at the format's own decimals, keeping its symbol, literals and sections:
 *  "$#,0.00" -> "$0.00E+0" ("$1.50E+308"), "#,0.00 €" -> "0.00E+0 €". null when the format is not a custom
 *  currency format or already carries an exponent. */
export function currencyExponentFormat(format: string): string | null {
    if (/e[+-]*[0#]+/i.test(format.replace(/"[^"]*"|\\./g, "")) || !CURRENCY_SIGN.test(format.replace(/\[\$-[^\]]*\]/g, ""))) return null;
    let out = "", quote = "", bracket = false, done = false;
    for (let i = 0; i < format.length; i++) {
        const c = format[i];
        if (quote) { out += c; if (c === quote) quote = ""; continue; }
        if (bracket) { out += c; if (c === "]") bracket = false; continue; }
        if (c === "\\") { out += c + (format[i + 1] ?? ""); i++; continue; }
        if (c === '"' || c === "'") { quote = c; out += c; continue; }
        if (c === "[") { bracket = true; out += c; continue; }
        if (c === ";") { done = false; out += c; continue; }
        if (!done && /[0#]/.test(c)) {
            let j = i;
            while (j < format.length && /[0#,.]/.test(format[j])) j++;
            const run = format.slice(i, j);
            const dot = run.indexOf(".");
            const frac = dot >= 0 ? run.slice(dot + 1).replace(/,/g, "") : "";
            out += "0" + (frac ? "." + frac : "") + "E+0";
            done = true;
            i = j - 1;
            continue;
        }
        out += c;
    }
    return out;
}

function periodText(ctx: TileCtx, cols: Cols, p: TileObservation): string {
    const raw = p.timeRaw;
    if (raw instanceof Date || (typeof raw === "string" && p.time != null && cols.time?.source?.type?.dateTime)) {
        // Printing only; sorting and the endpoint stay by instant (#1138 S1).
        // 1. A Date object at LOCAL midnight is a date-only value (Desktop
        //    builds dates in the viewer's zone): its local calendar date.
        // 2. Otherwise an instant at UTC midnight is date-only: its UTC date.
        // 3. Otherwise date and 24-hour time, always in UTC and labelled so.
        const d = raw instanceof Date ? raw : new Date(p.time as number);
        const date: Intl.DateTimeFormatOptions = { year: "numeric", month: "short", day: "numeric" };
        if (raw instanceof Date && d.getHours() === 0 && d.getMinutes() === 0 && d.getSeconds() === 0 && d.getMilliseconds() === 0) {
            return d.toLocaleDateString(ctx.locale, date);
        }
        const utc = new Date(p.time as number);
        if (utc.getUTCHours() === 0 && utc.getUTCMinutes() === 0 && utc.getUTCSeconds() === 0 && utc.getUTCMilliseconds() === 0) {
            return utc.toLocaleDateString(ctx.locale, Object.assign({ timeZone: "UTC" }, date));
        }
        return utc.toLocaleString(ctx.locale, Object.assign({ timeZone: "UTC", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" }, date) as Intl.DateTimeFormatOptions);
    }
    if (typeof raw === "number") {
        // A bare integer period (a year, a week number) is a label: with no model
        // format the shared formatter prints it without grouping (#1138 S6).
        return ctx.formatModel(raw, cols.time?.source?.format ?? null);
    }
    return String(raw ?? "");
}

function regionTitle(ctx: TileCtx, r: TileRegionModel): string {
    if (!r.place) return shownLabel(ctx, r);
    return r.label.trim().toUpperCase() !== r.place.name.toUpperCase() ? `${r.label} (${r.place.name})` : r.label;
}

/** An unplaced region's label as shown (eyebrow, title, aria, tooltip): a
 *  blank, null or whitespace label reads as the "(Blank)" resource; a date
 *  as its calendar date; a number as itself, ungrouped (#1138 S10). */
function shownLabel(ctx: TileCtx, r: TileRegionModel): string {
    const raw = r.rawLabel;
    if (raw == null || String(raw).trim() === "") return ctx.text("TileMap_Label_Blank");
    if (raw instanceof Date) {
        const local = raw.getHours() === 0 && raw.getMinutes() === 0 && raw.getSeconds() === 0 && raw.getMilliseconds() === 0;
        return raw.toLocaleDateString(ctx.locale, Object.assign({ year: "numeric", month: "short", day: "numeric" }, local ? {} : { timeZone: "UTC" }) as Intl.DateTimeFormatOptions);
    }
    return r.label;
}

/** The tooltip at one bucket: region, period, reading on the displayed
 *  population (and the unfiltered total under a highlight), target, change
 *  (B: supplied or computed with both operands), C's shared scale, extra
 *  tooltip measures. All at THIS bucket's original row. */
function tipFor(ctx: TileCtx, cols: Cols, model: TileModel, r: TileRegionModel, p: TileObservation, isEnd: boolean): TileTip {
    const items: VisualTooltipDataItem[] = [{ displayName: cols.label.source.displayName || ctx.text("TileMap_Tip_Region"), value: regionTitle(ctx, r) }];
    if (r.duplicateOf) items.push({ displayName: ctx.text("TileMap_Tip_Placement"), value: ctx.text("TileMap_Duplicate", { code: r.duplicateOf }) });
    if (cols.time && p.time != null) items.push({ displayName: cols.time.source.displayName || ctx.text("TileMap_Tip_Period"), value: periodText(ctx, cols, p) });
    const vName = cols.value.source.displayName;
    const textMode = ctx.valueFormatType() === "text";
    // Every style's tooltip reads in the headline's format (C's column key, #1138 S9): under an explicit Value
    // Format the A/B tooltip used the model format and read "1235" under a drawn "1,234.57".
    const valueText = (v: number): string => headlineFull(ctx, v, undefined, cols);
    // A value shown as zero but not zero: the format's zero, then the true value (#1138 S11).
    const pushValue = (name: string, v: number): void => {
        const t = valueText(v);
        if (v !== 0 && !shownNonZero(t)) {
            items.push({ displayName: name, value: valueText(0) });
            items.push({ displayName: ctx.text("TileMap_Tip_Exact", { name }), value: exactText(ctx, v) });
        } else {
            items.push({ displayName: name, value: t });
        }
    };
    if (textMode) {
        const t = textReading(ctx, cols, p);
        items.push({ displayName: vName, value: t ?? ctx.text("TileMap_NoData") });
    } else if (p.reading != null) {
        pushValue(vName, p.reading);
    } else {
        items.push({ displayName: vName, value: ctx.text("TileMap_NoData") });
    }
    if (p.highlighting && p.value != null && p.value !== p.highlight) {
        pushValue(ctx.text("TileMap_Tip_Unfiltered", { name: vName }), p.value);
    }
    if (p.target != null && cols.target) items.push({ displayName: cols.target.source.displayName, value: targetFull(ctx, p.target, cols) });
    // Value Format Text draws no number and no change pill, so the tooltip states no computed change or operands.
    if (ctx.style === "wallCards" && isEnd) {
        const ch = r.change;
        if (ch.kind === "bound" && ch.value != null && cols.change) {
            const name = cols.change.source.displayName;
            const fmt = (x: number): string => ctx.formatModel(x, cols.changeFmt ?? FALLBACK_PERCENT_FORMAT);
            const t = fmt(ch.value);
            if (ch.label == null && ch.value !== 0 && !shownNonZero(t)) {
                items.push({ displayName: name, value: fmt(0) });
                items.push({ displayName: ctx.text("TileMap_Tip_Exact", { name }), value: exactText(ctx, ch.value) });
            } else {
                items.push({ displayName: name, value: ch.label ?? (ch.value === 0 ? fmt(0) : t) });
            }
        } else if (ch.kind === "computed" && ch.latest && ch.previous && !textMode) {
            items.push({ displayName: ctx.text("TileMap_Tip_ChangeComputed"), value: signed(ctx, ch.value as number, cols) });
            if (ch.value !== 0 && !shownNonZero(ctx.formatModel(ch.value as number, cols.valueFmt))) {
                items.push({ displayName: ctx.text("TileMap_Tip_Exact", { name: ctx.text("TileMap_Tip_ChangeComputed") }), value: exactText(ctx, ch.value as number) });
            }
            items.push({ displayName: ctx.text("TileMap_Tip_Operands"), value: ctx.text("TileMap_Tip_OperandsValue", {
                latest: ctx.formatModel(ch.latest.reading as number, cols.valueFmt),
                previous: ctx.formatModel(ch.previous.reading as number, cols.valueFmt),
                period: periodText(ctx, cols, ch.previous) }) });
        } else if (ch.kind === "outOfRange" && !textMode) {
            items.push({ displayName: ctx.text("TileMap_Tip_ChangeComputed"), value: ctx.text("TileMap_OutOfRange") });
        }
    }
    // Text values draw no columns, so there is no scale to state.
    if (ctx.style === "sharedColumns" && !textMode) {
        items.push({ displayName: ctx.text("TileMap_Tip_Scale"), value: model.cDomain.zero
            ? ctx.text("TileMap_Tip_ScaleZero") : ctx.text("TileMap_Tip_ScaleValue", { M: headlineFull(ctx, model.cDomain.M, null, cols) }) });
    }
    for (const tc of cols.tooltips) {
        const tv = tc.values?.[p.row];
        if (tv != null) items.push({ displayName: tc.source.displayName, value: typeof tv === "number" ? ctx.formatModel(tv, tc.source.format ?? null) : String(tv) });
    }
    // Joint identity for a trend point; the region's own identity when static.
    const ids = cols.time ? ctx.selectionId([cols.label, cols.time], p.row) : ctx.selectionId([cols.label], p.row);
    return { items, identities: [ids], x: -1 };
}

/** A signed value: the formatter prints the number itself (its own minus,
 *  parentheses or explicit sign); "+" is added only to a positive the format
 *  printed unsigned. -0 prints as 0. Never a hand-built minus (#1138 F8).
 *  Decision (#1138 W9, fix round 4): PLAN.md:187 asks for U+2212; the
 *  format's own minus is kept instead, because the report's locale and model
 *  format own the negative form (hyphen-minus, U+2212 or parentheses) and the
 *  headline must match the tooltip and the Card grid. MT27 pins it. */
function withSign(v: number, format: (n: number) => string): string {
    const n = v === 0 ? 0 : v;
    const text = format(n);
    // Rounds to zero at the shown precision: the format's zero, unsigned (#1138 S11).
    if (!shownNonZero(text)) return format(0);
    return n > 0 && !text.trimStart().startsWith("+") ? `+${text}` : text;
}

/** A signed change in the Value's own model format (tooltip). */
function signed(ctx: TileCtx, v: number, cols: Cols): string {
    return withSign(v, n => ctx.formatModel(n, cols.valueFmt));
}

function renderTile(ctx: TileCtx, cols: Cols, model: TileModel, r: TileRegionModel, keyState: TileKeyState): HTMLDivElement {
    const hc = ctx.hc;
    const surf = surfaceTokens(ctx.theme);
    const el = document.createElement("div");
    const letter = ctx.style === "signedTrend" ? "a" : ctx.style === "wallCards" ? "b" : "c";
    el.className = `kw-card kw-tile kw-tile-${letter}`;
    el.classList.toggle("kw-hc", hc);
    if (r.overflow) el.classList.add("kw-tile-over");
    el.style.background = hc ? ctx.bg : surf.card;
    el.style.border = `${ctx.border.width}px solid ${ctx.border.color}`;
    if (ctx.border.radius != null) el.style.borderRadius = `${ctx.border.radius}px`;

    const e = r.endpoint;
    const textMode = ctx.valueFormatType() === "text";
    const textValue = textMode ? textReading(ctx, cols, e) : null;
    const reading = e ? e.reading : null;
    const isEmpty = textMode ? textValue == null : reading == null;
    const headline = isEmpty ? "" : textMode ? (textValue as string) : headlineOf(ctx, reading as number, undefined, cols);

    const out = { baseShadow: "", baseBorder: ctx.border.color, trend: null as SVGSVGElement | null };
    if (ctx.style === "signedTrend") drawA(ctx, cols, el, r, isEmpty, textMode, out, keyState);
    else if (ctx.style === "wallCards") drawB(ctx, cols, el, r, isEmpty, textMode, headline, out, keyState);
    else drawC(ctx, el, r, model, isEmpty, headline, out);

    const dim = ctx.highlightActive && !r.contributes;
    // HC never uses opacity: a dashed inner outline marks a dimmed tile instead.
    if (r.duplicateOf) {
        const tag = document.createElement("div");
        tag.className = "kw-tile-dup";
        tag.style.color = hc ? ctx.fg : surf.muted;
        tag.textContent = ctx.text("TileMap_Duplicate", { code: r.duplicateOf });
        // Directly under the label in every style (#1138 T2 for B, W7 for A
        // and C). A duplicate is always in the overflow row (its code's slot
        // is taken): there the label clamps to one line and the tag takes the
        // label box's second line (CSS .kw-tile-dupe), so the headline keeps
        // the row's shared baseline with no blank band. B's head holds the
        // label and dot, so the tag follows the head; A's and C's head also
        // holds the headline, so the tag goes inside it, straight after the
        // label, and the headline wraps below the tag.
        const bOver = ctx.style === "wallCards" && r.overflow;
        if (r.overflow) {
            el.classList.add("kw-tile-dupe");
            tag.title = tag.textContent;
        }
        const eye = !bOver && r.overflow ? el.querySelector(".kw-tile-head > .kw-tile-eye") : null;
        const anchor = (bOver ? null : el.querySelector(".kw-tile-val-b")) || el.querySelector(".kw-tile-head");
        if (eye) eye.insertAdjacentElement("afterend", tag);
        else if (anchor && anchor.nextSibling) el.insertBefore(tag, anchor.nextSibling); else el.appendChild(tag);
    }
    if (dim) { if (hc) el.classList.add("kw-tile-dim"); else el.style.opacity = "0.35"; }

    const tipX = pointerXs(ctx, model, r, !!cols.time);
    const tipCache: Array<TileTip | undefined> = [];
    const tip = (i: number): TileTip | null => {
        if (i < 0 || i >= r.obs.length) return null;
        let t = tipCache[i];
        if (!t) {
            t = tipFor(ctx, cols, model, r, r.obs[i], i === r.obs.length - 1);
            t.x = tipX[i];
            tipCache[i] = t;
        }
        return t;
    };
    // The code is said once (#1138 W5): a label that is the code itself adds
    // only the place name ("NSW, New South Wales", not "NSW, NSW (New South
    // Wales)"); any other label keeps its own title.
    const name = !r.place ? shownLabel(ctx, r)
        : r.label.trim().toUpperCase() === r.place.code.toUpperCase() ? `${r.place.code}, ${r.place.name}`
        : `${r.place.code}, ${regionTitle(ctx, r)}`;
    const shown = isEmpty ? ctx.text("TileMap_NoData") : (ctx.style === "signedTrend" && !textMode ? signedHeadline(ctx, reading as number, cols) : headline);
    let aria = `${name}: ${shown}`;
    if (!isEmpty && !textMode && e && e.target != null && cols.target) aria += `, ${ctx.text("TileMap_Aria_Target", { target: targetFull(ctx, e.target, cols) })}`;
    if (r.duplicateOf) aria += `, ${ctx.text("TileMap_Duplicate", { code: r.duplicateOf })}`;
    ctx.wire(el, {
        regionId: ctx.selectionId([cols.label], r.firstRow),
        ariaLabel: aria,
        tipCount: r.obs.length,
        tipX,
        tipSlots: ctx.style === "sharedColumns" && cols.time ? Math.max(1, model.slots.length) : 0,
        tip,
        endTip: r.obs.length - 1,
        focusRing: hc ? ctx.fg : accentToken(ctx.markTheme),
        baseBorder: out.baseBorder,
        baseShadow: out.baseShadow,
        dim,
        trend: out.trend,
    });
    el.style.boxShadow = out.baseShadow;
    return el;
}

/** Where each observation sits across the tile's mark area, 0..1, for the
 *  pointer: A and B draw point i at xOf(i, n) over the region's own buckets;
 *  C draws every column in its SHARED period slot (centre of the slot), so a
 *  sparse region's bars are not evenly spaced across its own observations;
 *  a blank C observation keeps its slot (the pointer answers "No data" there,
 *  #1138 S7). An observation outside the shared slots is -1 and is never
 *  picked by the pointer. Static tiles are all -1. */
function pointerXs(ctx: TileCtx, model: TileModel, r: TileRegionModel, timeBound: boolean): number[] {
    if (!timeBound) return r.obs.map(() => -1);
    if (ctx.style !== "sharedColumns") return r.obs.map((_, i) => xOf(i, r.obs.length));
    const n = Math.max(1, model.slots.length);
    const at = new Map<number, number>();
    model.slots.forEach((t, i) => at.set(t, i));
    return r.obs.map(p => {
        const i = at.get(p.time as number);
        return i === undefined ? -1 : (i + 0.5) / n;
    });
}

/** Style A's headline: B's headline formatting, with an explicit "+" on a positive. */
function signedHeadline(ctx: TileCtx, v: number, cols: Cols): string {
    return withSign(v, n => headlineOf(ctx, n, undefined, cols));
}

/** The eyebrow: the canonical code on the map; the delivered label (wrapping
 *  to two lines) in the overflow row. Label ink as visual.ts:757-759. */
function eyebrow(ctx: TileCtx, r: TileRegionModel, parent: HTMLElement): HTMLSpanElement {
    const ls = ctx.s.labelStyle;
    const eye = document.createElement("span");
    eye.className = r.overflow ? "kw-eye kw-tile-eye kw-tile-eye-wrap" : "kw-eye kw-tile-eye";
    const label = r.place ? r.place.code : shownLabel(ctx, r);
    eye.textContent = ls.uppercase.value ? label.toUpperCase() : label;
    // Overflow labels clamp to two lines (CSS); the full delivered label stays
    // in the title and the tile's aria-label (#1138 F11).
    if (r.overflow) eye.title = label;
    ctx.applyTypography(eye, ls, { on: "700", off: "600" });
    const labelInk = ls.color.value?.value ?? "";
    eye.style.color = ctx.hc ? ctx.fg : ctx.guardInk(labelInk, surfaceTokens(ctx.theme).muted, !labelInk);
    parent.appendChild(eye);
    return eye;
}

/** The headline: text ink in every style (value ink as visual.ts:809-817). */
function headlineEl(ctx: TileCtx, text: string, isEmpty: boolean, parent: HTMLElement, cls: string): HTMLDivElement {
    const vs = ctx.s.valueStyle;
    const surf = surfaceTokens(ctx.theme);
    const val = div(`kw-tile-val ${cls}`, parent);
    if (isEmpty) {
        val.classList.add("kw-tile-nd");
        val.style.color = ctx.hc ? ctx.fg : surf.muted;
        val.textContent = ctx.text("TileMap_NoData");
        return val;
    }
    val.textContent = text;
    ctx.applyTypography(val, vs, { on: "700", off: "500" });
    const valueInk = vs.color.value?.value ?? "";
    val.style.color = ctx.hc ? ctx.fg : ctx.guardInk(valueInk, surf.text, !valueInk);
    val.style.textShadow = ctx.codex.neon && !ctx.hc ? neonShadow(neonColorFor(val.style.color, ctx.codex), ctx.codex.glow) : "";
    return val;
}

/* ── A: signed trend tiles ── */
function drawA(ctx: TileCtx, cols: Cols, el: HTMLDivElement, r: TileRegionModel, isEmpty: boolean, textMode: boolean,
    out: { baseShadow: string; baseBorder: string; trend: SVGSVGElement | null }, keyState: TileKeyState): void {
    const hc = ctx.hc;
    const surf = surfaceTokens(ctx.theme);
    const reading = isEmpty || textMode ? null : (r.endpoint as TileObservation).reading;
    // A reading that rounds to zero at the displayed precision is zero (#1138 S11).
    const v = reading == null ? null : shownNonZero(headlineOf(ctx, reading, undefined, cols)) ? reading : 0;
    // Zero has no sign: a zero (or blank, or text) latest takes the muted token.
    const tileBg = mix(surf.card, surf.track, 0.6);
    // The sign edge borders the page outside and the tile inside: held against both (fill off only).
    const signInk = ctx.markInk(v == null || v === 0 ? surf.muted : directionColor(v, ctx.markTheme), [ctx.pageHex, tileBg]);
    el.style.background = hc ? ctx.bg : tileBg;
    if (hc) {
        el.style.borderColor = ctx.fg;
        // Zero has neither sign cue: a 1px solid outline, no glyph.
        el.style.borderWidth = v != null && v !== 0 ? "2px" : "1px";
        el.style.borderStyle = v != null && v < 0 ? "dashed" : "solid";
        out.baseBorder = ctx.fg;
    } else {
        el.style.borderColor = signInk;
        out.baseBorder = signInk;
        if (ctx.codex.neon && v != null && v !== 0) out.baseShadow = neonShadow(signInk, ctx.codex.glow);
    }
    el.dataset.sign = v == null ? "none" : v > 0 ? "pos" : v < 0 ? "neg" : "zero";
    const head = div("kw-head kw-tile-head", el);
    eyebrow(ctx, r, head);
    const text = isEmpty ? "" : textMode ? (textReading(ctx, cols, r.endpoint) as string) : signedHeadline(ctx, v as number, cols);
    const val = headlineEl(ctx, text, isEmpty, head, "kw-tile-val-a");
    if (hc && v != null && v !== 0) {
        const g = document.createElement("span");
        g.className = "kw-tile-glyph";
        g.setAttribute("aria-hidden", "true");
        g.textContent = statusGlyph(v > 0 ? "up" : "down");
        val.insertBefore(g, val.firstChild);
    }
    if (ctx.showTrend && r.obs.length > 1) {
        const svg = trendSvg("kw-trend kw-trend-a");
        if (drawTrend(svg, r.obs, r.aDomain, hc ? ctx.fg : signInk, hc ? ctx.fg : surf.muted, hc, !textMode)) keyState.zero = true;
        el.appendChild(svg);
        out.trend = svg;
    }
}

/* ── B: wall cards in place ── */
function drawB(ctx: TileCtx, cols: Cols, el: HTMLDivElement, r: TileRegionModel, isEmpty: boolean, textMode: boolean, headline: string,
    out: { baseShadow: string; baseBorder: string; trend: SVGSVGElement | null }, keyState: TileKeyState): void {
    const hc = ctx.hc;
    const kw = ctx.s.kpiWall;
    const cs = ctx.s.changeSettings;
    const ss = ctx.s.subtitleStyle;
    const surf = surfaceTokens(ctx.theme);
    const theme = ctx.theme;
    const codex = ctx.codex;
    const e = r.endpoint;
    const accentStyle = String(kw.accentStyle.value?.value || "cornerBracket");
    const twoCorners = accentStyle === "cornerBracket" && String(kw.corners.value?.value || "two") === "two";
    el.classList.add(`kw-${accentStyle}`);
    const reading = e ? e.reading : null;
    const target = e ? e.target : null;
    const hasTarget = !textMode && !isEmpty && target != null && target > 0;
    // A zero target has no ratio and no verdict (never divided by), but it is a
    // supplied value: a plain caption distinguishes it from a missing target (#1138 F12).
    const zeroTarget = !textMode && !isEmpty && target === 0;
    const direction = ctx.direction;
    const verdict: Band | null = hasTarget && direction !== "neutral" ? ctx.targetBand(reading as number, target as number, direction) : null;
    const bandHex = hc ? ctx.fg : isEmpty ? surf.muted : verdict ? bandColor(verdict, ctx.markTheme) : accentToken(ctx.markTheme);
    const glow = !hc && theme === "dark" && !isEmpty;
    const glowPct = codex.neon ? codex.glow : 40;
    const accentHex = ctx.markInk((verdict || isEmpty) ? bandHex : neonColorFor(bandHex, codex), [surf.card]);
    if (glow && codex.neon) out.baseShadow = neonShadow(accentHex, codex.glow);

    // Corner marks sit in the padding box: their outer radius is the tile's
    // INNER radius (outer radius minus border), so they hug the border's curve
    // instead of leaving a crescent between them (#1138 F13; notched in HC).
    const innerRadius = `${Math.max(0, (ctx.border.radius ?? TILE_RADIUS) - ctx.border.width)}px`;
    if (kw.showAccent.value !== false) {
        const bar = div("kw-bar", el);
        if (accentStyle === "cornerBracket") {
            bar.style.borderColor = accentHex;
            bar.style.borderTopLeftRadius = innerRadius;
            if (glow) bar.style.filter = `drop-shadow(0 0 4px ${toRgba(accentHex, glowPct)})`;
        } else {
            bar.style.background = hc ? ctx.fg :
                `linear-gradient(180deg, ${mix("#ffffff", accentHex, 0.55)}, ${accentHex} 45%, ${mix("#000000", accentHex, 0.70)})`;
            if (glow) bar.style.boxShadow = `0 0 8px ${toRgba(accentHex, glowPct)}`;
        }
        if (twoCorners) {
            const c2 = div("kw-corner2", el);
            c2.style.borderColor = accentHex;
            c2.style.borderBottomRightRadius = innerRadius;
            if (glow) c2.style.filter = `drop-shadow(0 0 4px ${toRgba(accentHex, glowPct)})`;
        }
    }
    const head = div("kw-head kw-tile-head", el);
    eyebrow(ctx, r, head);
    if (kw.showDot.value) {
        const dot = document.createElement("span");
        dot.className = "kw-dot kw-tile-dot";
        dot.style.background = hc ? ctx.fg
            : `radial-gradient(circle at 35% 30%, ${mix("#ffffff", accentHex, 0.35)}, ${accentHex} 55%, ${mix("#000000", accentHex, 0.55)})`;
        if (glow) dot.style.boxShadow = `0 0 6px ${toRgba(accentHex, glowPct)}`;
        head.appendChild(dot);
    }
    headlineEl(ctx, headline, isEmpty, el, "kw-tile-val-b");

    const ch = r.change;
    const showChange = kw.showPill.value && !isEmpty && !textMode;
    const subOn = kw.showSub.value && (hasTarget || zeroTarget);
    if ((showChange && ch.kind !== "none") || subOn) {
        const foot = div("kw-foot kw-tile-foot", el);
        if (showChange && (ch.kind === "bound" || ch.kind === "computed") && ch.value != null) {
            // -0 is zero. A zero change has no direction: no arrow, the muted
            // token, never good or bad; HC marks it with a dashed outline (#1138 F7).
            // A change that rounds to zero at the shown precision is zero too (#1138 S11).
            const magnitude = (x: number): string => ch.kind === "bound" ? ctx.formatChangeBound(x, cols.changeFmt) : ctx.formatModel(Math.abs(x), cols.valueFmt);
            const cv = ch.value === 0 || (ch.label == null && !shownNonZero(magnitude(ch.value))) ? 0 : ch.value;
            const zero = cv === 0;
            const good = direction === "upIsGood" ? cv > 0 : cv < 0;
            const pillHex = hc ? ctx.fg : direction === "neutral" || zero ? surf.muted : bandColor(good ? "success" : "danger", ctx.markTheme);
            const pill = document.createElement("span");
            pill.className = zero ? "kw-pill kw-tile-pill kw-tile-pill-zero" : "kw-pill kw-tile-pill";
            const amount = ch.kind === "bound"
                ? (ch.label != null ? ch.label : ctx.formatChangeBound(cv, cols.changeFmt))
                : fitNumber(ctx, ctx.formatModel(Math.abs(cv), cols.valueFmt));
            // The arrow and its spacing are resource strings (#1138 W6); a zero change has none.
            pill.textContent = zero ? amount : ctx.text(cv > 0 ? "TileMap_Pill_Up" : "TileMap_Pill_Down", { change: amount });
            const pillSurface = compositeOver(pillHex, 85, surf.card);
            pill.style.color = hc ? ctx.fg : contrastInk(pillSurface, pillHex, surf.text);
            pill.style.background = hc ? "transparent" : toRgba(pillHex, 85);
            if (!hc && codex.neon) pill.style.boxShadow = neonShadow(pillHex, codex.glow);
            if (hc) pill.style.border = `1px ${zero ? "dashed" : "solid"} ${ctx.fg}`;
            // High contrast outlines the pill (1px a side), so its row is 2px taller
            // there: the too-small decision counts it in every theme (#1138 U3).
            el.dataset.hcGrow = String(Number(el.dataset.hcGrow || 0) + 2);
            ctx.applyTypography(pill, cs, { on: "700", off: "500" });
            const m = marginsFor(String(cs.changeAlign?.value ?? "left"));
            pill.style.marginLeft = m.left;
            pill.style.marginRight = m.right;
            foot.appendChild(pill);
            if (ch.kind === "computed") {
                keyState.computed = true;
                const src = document.createElement("span");
                src.className = "kw-sub kw-tile-src";
                src.style.color = hc ? ctx.fg : surf.muted;
                src.textContent = ctx.text("TileMap_Change_Previous");
                foot.appendChild(src);
            }
        } else if (showChange && ch.kind === "outOfRange") {
            const note = document.createElement("span");
            note.className = "kw-sub kw-tile-src";
            note.style.color = hc ? ctx.fg : surf.muted;
            note.textContent = ctx.text("TileMap_OutOfRange");
            foot.appendChild(note);
        }
        if (subOn) {
            const sub = document.createElement("span");
            sub.className = "kw-sub kw-tile-sub";
            const subInk = ss.subtitleColor.value?.value ?? "";
            sub.style.color = hc ? ctx.fg : ctx.guardInk(subInk, surf.muted, !subInk);
            ctx.applyTypography(sub, ss, { on: "700", off: "400" });
            const targetText = fitNumber(ctx, targetFull(ctx, target as number, cols));
            sub.textContent = zeroTarget ? ctx.text("TileMap_Target_Zero", { target: targetText })
                : ctx.text((reading as number) / (target as number) - 1 >= 0 ? "TileMap_Target_Vs" : "TileMap_Target_To", { target: targetText });
            foot.appendChild(sub);
        }
    }
    if (hasTarget && kw.showStrip.value) {
        const strip = div("kw-strip kw-tile-strip", el);
        const lit = Math.round(Math.max(0, Math.min((reading as number) / (target as number), 1)) * 10);
        for (let s = 0; s < 10; s++) {
            const seg = document.createElement("span");
            if (s < lit) seg.style.background = accentHex;
            else {
                seg.style.background = hc ? "transparent" : ctx.floorChrome(surf.track, surf.card);
                if (hc) seg.style.border = `1px solid ${ctx.fg}`;
            }
            strip.appendChild(seg);
        }
        // An unlit segment is outlined in high contrast (#1138 U3, as the pill).
        if (lit < 10) el.dataset.hcGrow = String(Number(el.dataset.hcGrow || 0) + 2);
    }
    if (ctx.showTrend && r.obs.length > 1) {
        const svg = trendSvg("kw-trend kw-trend-b");
        if (drawTrend(svg, r.obs, r.aDomain, hc ? ctx.fg : ctx.markInk(neonColorFor(accentToken(ctx.markTheme), codex), [surf.card]), hc ? ctx.fg : surf.muted, hc, !textMode)) keyState.zero = true;
        keyState.trend = true;
        el.appendChild(svg);
        out.trend = svg;
    }
}

/* ── C: shared-scale columns ── */
function drawC(ctx: TileCtx, el: HTMLDivElement, r: TileRegionModel, model: TileModel, isEmpty: boolean, headline: string,
    out: { baseShadow: string; baseBorder: string; trend: SVGSVGElement | null }): void {
    const hc = ctx.hc;
    const surf = surfaceTokens(ctx.theme);
    const colBg = mix(surf.card, surf.track, 0.45);
    el.style.background = hc ? ctx.bg : colBg;
    const head = div("kw-head kw-tile-head", el);
    eyebrow(ctx, r, head);
    headlineEl(ctx, headline, isEmpty, head, "kw-tile-val-c");

    const svg = trendSvg("kw-trend kw-cols");
    // Slots: the shared period union (latest 120), or one column when static.
    const slots = model.timeBound ? model.slots : [0];
    const n = Math.max(1, slots.length);
    const at = new Map<number, number>();
    slots.forEach((t, i) => at.set(t, i));
    const step = 100 / n;
    const bw = step * 0.78;
    const half = 46;
    const denom = model.cDomain.denom;
    const accent = hc ? ctx.fg : ctx.markInk(neonColorFor(accentToken(ctx.markTheme), ctx.codex), [colBg]);
    const inkFor = (v: number): string => {
        if (hc || ctx.direction === "neutral") return accent;
        const good = ctx.direction === "upIsGood" ? v >= 0 : v < 0;
        return ctx.markInk(bandColor(good ? "success" : "danger", ctx.markTheme), [colBg]);
    };
    // Up to four batched paths: {history, latest} x {ink}. One subpath per column.
    const paths = new Map<string, string>();
    // A floor tick per non-zero column: a 1.5px (non-scaling) ink mark on the
    // zero line, so a small region on the shared scale never reads as empty.
    // The latest column's tick is 3px, so a latest value of exactly 0 (no
    // tick, only the thin zero line) reads apart from a small non-zero one
    // (#1138 S14). The bars themselves stay exactly proportional.
    const floors = new Map<string, string>();
    const end = r.endpoint;
    for (const p of r.obs) {
        if (p.reading == null) continue;
        const i = model.timeBound ? at.get(p.time as number) : 0;
        if (i === undefined) continue;
        const h = Math.abs(p.reading) / denom * half;
        if (!isFinite(h)) continue;
        const x = i * step + (step - bw) / 2;
        const y = p.reading >= 0 ? 50 - h : 50;
        const kind = `${p === end ? "latest" : "history"}|${inkFor(p.reading)}`;
        paths.set(kind, (paths.get(kind) || "") + `M${c3(x)} ${c3(y)}h${c3(bw)}v${c3(h)}h${c3(-bw)}Z`);
        if (p.reading !== 0) {
            const key = `${p === end ? "3" : "1.5"}|${hc ? ctx.fg : inkFor(p.reading)}`;
            floors.set(key, (floors.get(key) || "") + `M${c3(x)} 50h${c3(bw)}`);
        }
    }
    paths.forEach((d, kind) => {
        const [which, ink] = kind.split("|");
        const latest = which === "latest";
        const attrs: Record<string, string> = { d, class: latest ? "kw-col-latest" : "kw-col-history" };
        if (hc) {
            // HC: no fill opacity. Latest is solid foreground; history is outlined.
            attrs.fill = latest ? ctx.fg : "none";
            attrs.stroke = ctx.fg;
            attrs["stroke-width"] = "1";
            attrs["vector-effect"] = "non-scaling-stroke";
        } else if (latest) {
            attrs.fill = ink;
        } else {
            // History: a light tint inside a full-ink 1px edge. A 70% tint alone
            // measured 2.56:1 on the light C surface (WCAG 1.4.11 needs 3:1);
            // the edge carries the shape at the ink's own contrast and the tint
            // keeps history visibly lighter than the solid latest column.
            attrs.fill = toRgba(ink, 60);
            attrs.stroke = ink;
            attrs["stroke-width"] = "1";
            attrs["vector-effect"] = "non-scaling-stroke";
        }
        svgEl("path", attrs, svg);
    });
    strokePath(svg, "M0 50H100", hc ? ctx.fg : surf.muted, 1, { class: "kw-cols-zero" });
    // Over the zero line, so the tick is never hidden by it.
    floors.forEach((d, key) => {
        const [width, ink] = key.split("|");
        svgEl("path", { d, class: "kw-col-floor", fill: "none", stroke: ink, "stroke-width": width, "vector-effect": "non-scaling-stroke" }, svg);
    });
    el.appendChild(svg);
    out.trend = model.timeBound ? svg : null;
}

/** Padding and gap of a compact map: narrow widths give the space to tiles. */
const COMPACT_SPACE = 8;

/** The map's and overflow row's padding. Automatic: `pad` all round (the
 *  overflow row: sides and bottom), as before. Content padding on (#1147): no
 *  side padding (the tile root's inset is the edge), and none at the top or
 *  bottom where nothing sits above or below the map region either, so the
 *  inset is the whole distance from the visual's edge to the content (a map
 *  scrolling sideways keeps its side gutter, see below). */
function padMap(ctx: TileCtx, body: HTMLDivElement, map: HTMLDivElement, over: HTMLDivElement | null, pad: number, scroll = false): void {
    if (!ctx.inset) {
        map.style.padding = `${pad}px`;
        if (over) over.style.padding = `0 ${pad}px ${pad}px`;
        return;
    }
    const above = body.previousElementSibling ? pad : 0;
    const below = body.nextElementSibling ? pad : 0;
    // A map that scrolls sideways keeps its side gutter: its edge fades and
    // snap rests live in it (#1138 S3), so no tile is faded at rest.
    const side = scroll ? pad : 0;
    map.style.padding = `${above}px ${side}px ${over ? pad : below}px`;
    if (over) over.style.padding = `0 0 ${below}px`;
}

/** The content state the starvation rule keeps (#1147): what changes what a
 *  reader can see, never a continuous size. TILE_STATE_FULL is a map that laid
 *  out at its normal size with nothing scrolled, capped or shortened. */
export const TILE_STATE_FULL = "normal|-|-|-|-|-";
export function tileStateOf(wrap: HTMLElement): string {
    const map = wrap.querySelector(".kw-map");
    const fit = !map ? "none" : map.classList.contains("kw-map-scroll") ? "scroll" : map.classList.contains("kw-map-compact") ? "compact" : "normal";
    const flag = (sel: string, on: string): string => wrap.querySelector(sel) ? on : "-";
    const head = [fit, flag(".kw-map-vscroll", "vscroll"), flag(".kw-map-state", "state"),
        flag(".kw-map-notices-capped", "capped"), flag(".kw-map-key-one", "keyOne"), flag(".kw-map-notice-summary", "summary")].join("|");
    if (head === TILE_STATE_FULL) return head;
    const keys = Array.from(wrap.querySelectorAll(".kw-map-key-line")).map(e => e.textContent).join("/");
    return `${head}|${keys}|${wrap.querySelectorAll(".kw-trend-zero").length}`;
}
type TileFit = "normal" | "compact" | "scroll";
/** The fit, the row height and the map padding fitTracks settled on. */
interface TileLaid { fit: TileFit; rowH: number; pad: number }

/** Fit the grid: measure every tile's natural size once, then raise the
 *  style's minimum column width and row height to fit the widest headline row
 *  and the tallest content, so nothing is ellipsised or clipped; the map
 *  stretches to fill (1fr). When the widest tile does not fit the columns'
 *  share of the width, or the rows do not fit the map region's height, tiles go
 *  compact (captions dropped, smaller headline, stacked head) and are measured
 *  again. If compact still does not fit the width, the map alone scrolls
 *  sideways (enableScroll); if it does not fit the height, the map region
 *  (`body`) alone scrolls vertically, between the notices and the key line,
 *  which stay in view: the root never scrolls (#1138 Z1). Geography never
 *  moves (#1138 F9). */
function fitTracks(ctx: TileCtx, model: TileModel, body: HTMLDivElement, map: HTMLDivElement, tiles: HTMLDivElement[],
    over: HTMLDivElement | null, overTiles: HTMLDivElement[]): TileLaid {
    const all = tiles.concat(overTiles);
    // A map with no trend (static A/B) has nothing to flex into a tall row:
    // rows hug the tallest tile's content and the map centres in its space,
    // rather than stretching every tile around a blank body (#1138 F10).
    const hug = !all.some(t => t.querySelector(".kw-trend"));
    const cols = model.layout.cols;
    // Side padding the tracks give up: none under content padding (#1147).
    const sides = (pad: number): number => ctx.inset && fit !== "scroll" ? 0 : 2 * pad;
    const share = (pad: number, gap: number): number => (map.clientWidth - sides(pad) - (cols - 1) * gap) / cols;
    let pad = Math.max(8, ctx.gap), gap = ctx.gap;
    if (ctx.inset) padMap(ctx, body, map, over, pad);
    let size = measureTiles(ctx, model, map, tiles, over, overTiles, hug, false);
    let fit: TileFit = "normal";
    const goCompact = (): void => {
        fit = "compact";
        pad = COMPACT_SPACE;
        gap = Math.min(ctx.gap, COMPACT_SPACE);
        for (const box of over ? [map, over] : [map]) box.classList.add("kw-map-compact");
        map.style.gap = `${gap}px`;
        if (over) over.style.gap = `${gap}px`;
        padMap(ctx, body, map, over, pad);
        size = measureTiles(ctx, model, map, tiles, over, overTiles, hug, true);
    };
    const rowsAt = (rh: number): void => {
        map.style.gridTemplateRows = hug ? `repeat(${model.layout.rows}, ${rh}px)` : `repeat(${model.layout.rows}, minmax(${rh}px, 1fr))`;
        if (over) over.style.gridAutoRows = `minmax(${rh}px, auto)`;
    };
    const tracks = (): void => {
        const { w, h } = size;
        map.style.gridTemplateColumns = `repeat(${cols}, minmax(${w}px, 1fr))`;
        if (fit === "scroll") {
            // Whole tiles at rest (#1138 S3): tiles snap to the left edge, and the
            // columns widen so a whole number of them, with the gap as the padding
            // on each side, fills the viewport exactly. Both visible edges then fall
            // in a gap at every resting position, never across a value.
            pad = gap = COMPACT_SPACE;
            map.classList.add("kw-map-scroll");
            map.style.gap = `${gap}px`;
            if (ctx.inset) padMap(ctx, body, map, over, pad, true); else map.style.padding = `${pad}px`;
            const view = map.clientWidth;
            const k = Math.max(1, Math.min(cols, Math.floor((view - sides(pad) + gap) / (w + gap))));
            const col = (view - sides(pad) - (k - 1) * gap) / k;
            map.style.gridTemplateColumns = `repeat(${cols}, ${Math.max(w, col)}px)`;
        }
        rowsAt(h);
        if (over) {
            // Overflow labels are free text: a wider minimum keeps them to a few
            // lines (clamped to two, never clipped mid-word); never wider than the row.
            const room = Math.max(w, Math.floor(over.clientWidth - sides(pad)));
            over.style.gridTemplateColumns = `repeat(auto-fill, minmax(${Math.min(Math.max(w, 150), room)}px, 1fr))`;
        }
    };
    // The map region holds everything at the current track sizes.
    const fitsHeight = (): boolean => body.scrollHeight <= body.clientHeight;
    // Compact still too wide: the map alone scrolls sideways.
    const widthScroll = (): void => { if (fit === "compact" && size.w > share(pad, gap)) fit = "scroll"; };
    if (size.w > share(pad, gap)) goCompact();
    widthScroll();
    // A static map (A or B) sits at the top of its space like C and the Card
    // grid (#1138 S14 for B, T1 for A; reverses F10's centring).
    map.style.alignContent = hug ? "start" : "";
    tracks();
    // Height first shrinks the tiles to their compact minimum (#1138 Z1).
    if (fit === "normal" && !fitsHeight()) {
        goCompact();
        widthScroll();
        tracks();
    }
    if (!fitsHeight()) {
        // Last resort for height: the map region scrolls vertically. Its
        // scrollbar gutter is reserved before the columns are sized again, so
        // no column passes under it.
        body.classList.add("kw-map-vscroll");
        widthScroll();
        tracks();
    }
    if (fit === "normal") {
        // Growth only into vertical room: the map region must still hold every
        // row and the overflow row after the rows take on the added height, so
        // the key line below it is never pushed out of view (#1138 W1, Z1).
        const h = size.h;
        growHeadlines(ctx, map, over, all, (grown: number): boolean => {
            rowsAt(h + grown);
            return fitsHeight();
        });
    }
    markCut(all);
    return { fit, rowH: size.h, pad };
}

/** B's headline at its CSS size, and the most it may grow to. */
const HEAD_B = 21;
const HEAD_B_MAX = 32;

/** B on a wide map: the headline grows into the room its tile has, by one
 *  shared factor (every tile the same size), up to HEAD_B_MAX; an author's
 *  own Value font size is never overridden. The rows take on the added line
 *  height (#1138 S13), and `fits(added)` applies that row height and says
 *  whether the visual still holds everything: growth is bounded by the
 *  available height as well as the width, so the key line is never pushed
 *  out of view (#1138 W1). The largest half-pixel size that fits is kept;
 *  none fitting (or 21px already overflowing) keeps the CSS size. */
function growHeadlines(ctx: TileCtx, map: HTMLDivElement, over: HTMLDivElement | null, tiles: HTMLDivElement[],
    fits: (added: number) => boolean): void {
    if (ctx.style !== "wallCards" || ctx.s.valueStyle.fontSize?.value) return;
    const vals = tiles.map(t => t.querySelector(".kw-tile-val-b:not(.kw-tile-nd)") as HTMLElement | null).filter((v): v is HTMLElement => !!v);
    if (!vals.length) return;
    let scale = HEAD_B_MAX / HEAD_B;
    for (const v of vals) {
        const range = document.createRange();
        range.selectNodeContents(v);
        const text = range.getBoundingClientRect().width;
        const tile = v.parentElement as HTMLElement;
        const cs = getComputedStyle(tile);
        const room = tile.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
        if (text > 0) scale = Math.min(scale, room / text);
    }
    const size = Math.floor(HEAD_B * scale * 2) / 2;
    if (size <= HEAD_B) return;
    const boxes = over ? [map, over] : [map];
    const before = vals[0].getBoundingClientRect().height;
    if (!fits(0)) return;
    // Try a size: set it, let the rows take on its added height, test the fit.
    const tryAt = (px: number): boolean => {
        for (const box of boxes) box.style.setProperty("--kw-head-b", `${px}px`);
        return fits(Math.ceil(vals[0].getBoundingClientRect().height - before));
    };
    if (tryAt(size)) return;
    // Binary search over half-pixel steps in (HEAD_B, size): the added height
    // grows with the size, so the fitting sizes form a prefix.
    let lo = 0, hi = Math.round((size - HEAD_B) * 2);   // step counts: lo fits (0 = CSS size), hi does not
    while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (tryAt(HEAD_B + mid / 2)) lo = mid; else hi = mid;
    }
    if (lo > 0) { tryAt(HEAD_B + lo / 2); return; }
    for (const box of boxes) box.style.removeProperty("--kw-head-b");
    fits(0);
}

/** A tile text that does not fit its capped tile ellipsises, and carries its
 *  full text in its title (the tooltip has it too) (#1138 S12). */
function markCut(tiles: HTMLDivElement[]): void {
    for (const t of tiles) {
        for (const el of Array.from(t.querySelectorAll(".kw-tile-val, .kw-tile-src, .kw-tile-sub")) as HTMLElement[]) {
            if (el.scrollWidth > el.clientWidth + 1) {
                el.classList.add("kw-cut");
                el.title = el.textContent || "";
            }
        }
    }
}

/** One measuring pass: trends leave the flow (an SVG's intrinsic 300x150 would
 *  otherwise size the tile); each tile with a trend adds the trend's minimum
 *  height back. Compact tiles take no style minimum width (they are already
 *  the smallest legible form). */
function measureTiles(ctx: TileCtx, model: TileModel, map: HTMLDivElement, tiles: HTMLDivElement[],
    over: HTMLDivElement | null, overTiles: HTMLDivElement[], hug: boolean, compact: boolean): { w: number; h: number } {
    const min = TILE_MIN[ctx.style];
    map.classList.add("kw-measuring");
    if (over) over.classList.add("kw-measuring");
    map.style.gridTemplateColumns = `repeat(${model.layout.cols}, max-content)`;
    map.style.gridTemplateRows = `repeat(${model.layout.rows}, max-content)`;
    if (over) over.style.gridTemplateColumns = `repeat(${Math.max(1, overTiles.length)}, max-content)`;
    const trendMin = ctx.style === "sharedColumns" ? 34 : 18;
    let w = compact ? 0 : min.w, h = hug ? 0 : min.h;
    // Map tiles set both tracks. Overflow tiles only widen the column (their
    // wrapping label is out of the measure); their rows grow with content.
    for (const t of tiles.concat(overTiles)) {
        const rect = t.getBoundingClientRect();
        const extra = t.querySelector(".kw-trend") ? trendMin + 4 : 0;
        if (rect.width > w) w = rect.width;
        if (tiles.indexOf(t) >= 0 && rect.height + extra > h) h = rect.height + extra;
    }
    map.classList.remove("kw-measuring");
    if (over) over.classList.remove("kw-measuring");
    return { w: Math.ceil(Math.min(w, Math.max(TILE_MAX_W, compact ? 0 : min.w))), h: Math.ceil(h) };
}

/** One whole tile row stays in the map region (#1138 V1): when the region is
 *  shorter than the top padding plus one row (the overflow caption too when no
 *  region is placed), the notices box is capped to whole lines (at least one;
 *  the rest scroll in its own box, with its cue), then the key line goes to
 *  one line (its short variant when the full one does not fit, #1138 U2) with
 *  its full text in its title. False when even that leaves
 *  no whole row: the caller states that the visual is too small. */
function keepMapRow(ctx: TileCtx, wrap: HTMLDivElement, body: HTMLDivElement, map: HTMLDivElement, laid: TileLaid): boolean {
    // An empty map's first row is the overflow row, under its caption: measure
    // its offset in the region's content (at any scroll position) and its height
    // (the overflow row's tiles hug their content, not the map's row track).
    const first = map.classList.contains("kw-map-empty") ? body.querySelector(".kw-map-overflow-row .kw-tile") as HTMLElement | null : null;
    const offset = first ? first.getBoundingClientRect().top - body.getBoundingClientRect().top - body.clientTop + body.scrollTop : laid.pad;
    // Theme-independent (#1138 U3): a row is as tall as its high-contrast tile
    // (a wider border, and the pill and unlit strip outlines its tiles mark), so
    // switching theme never changes the decision.
    const hcGrow = Math.max(0, ...(Array.from(body.querySelectorAll(".kw-tile")) as HTMLElement[]).map(t => Number(t.dataset.hcGrow || 0)));
    const hcExtra = ctx.hc ? 0 : 2 * Math.max(0, ctx.border.hcWidth - ctx.border.width) + hcGrow;
    const need = offset + (first ? Math.max(laid.rowH, first.getBoundingClientRect().height) : laid.rowH) + hcExtra;
    const short = (): boolean => body.clientHeight + 0.5 < need;
    if (!short()) return true;
    const notices = wrap.querySelector(".kw-map-notices") as HTMLDivElement | null;
    if (notices) {
        notices.classList.add("kw-map-notices-capped");
        notices.classList.toggle("kw-vcue-hc", ctx.hc);
        if (ctx.hc) notices.style.setProperty("--kw-edge", ctx.fg);
        const budget = notices.getBoundingClientRect().height - (need - body.clientHeight);
        capLines(notices, budget);
        // A box that hides notices starts with a summary line (how many, and
        // that the box scrolls), so no visible line is a fragment with nothing
        // saying more exists (#1138 W1). It takes the place of the list's first
        // line within the same budget, never the map's row (V1); the full text
        // stays in the list and in the box title.
        const data = (Array.from(notices.querySelectorAll(".kw-map-notice")) as HTMLElement[]).filter(e => !e.classList.contains("kw-map-notice-scroll"));
        if (data.length && notices.scrollHeight > notices.clientHeight + 1) {
            const sum = document.createElement("div");
            sum.className = "kw-map-notice kw-map-notice-summary";
            sum.style.color = ctx.hc ? ctx.fg : ctx.wallMuted;
            sum.textContent = ctx.text(data.length === 1 ? "TileMap_Notices_Summary_One" : "TileMap_Notices_Summary", { count: String(data.length) });
            notices.insertBefore(sum, notices.firstChild);
            notices.title = data.map(e => e.textContent || "").join("\n");
            capLines(notices, budget);
        }
        enableVCue(notices);
    }
    if (short()) {
        const key = wrap.querySelector(".kw-map-key") as HTMLDivElement | null;
        if (key) {
            key.classList.add("kw-map-key-one");
            for (const line of Array.from(key.querySelectorAll(".kw-map-key-line")) as HTMLElement[]) {
                // The full text stays in the title and the accessible name; an
                // ellipsis would cut the meaning or a number, so the short
                // variant shows instead when the full line does not fit (#1138 U2).
                const full = line.textContent || "";
                line.title = full;
                line.setAttribute("role", "note");
                line.setAttribute("aria-label", full);
                const fits = (): boolean => line.scrollWidth <= line.clientWidth + 1;
                // The longest variant that fits; the last one (ellipsised) when none does.
                const tiers = (v: string | undefined): boolean => {
                    for (const t of (v || "").split("\n").filter(x => x)) {
                        line.textContent = t;
                        if (fits()) return true;
                    }
                    return false;
                };
                if (!fits() && !tiers(line.dataset.short) && line.dataset.plain) {
                    // No short form naming the dashed zero line fits: the zero lines
                    // are not drawn at this size, so the key never leaves a mark
                    // unexplained (#1138 W2); the key reads the no-zero form.
                    for (const z of Array.from(body.querySelectorAll(".kw-trend-zero"))) z.remove();
                    const plain = line.dataset.plain;
                    line.title = plain;
                    line.setAttribute("aria-label", plain);
                    line.textContent = plain;
                    if (!fits()) tiers(line.dataset.plainShort);
                }
            }
        }
    }
    return !short();
}

/** The end of vertical scroll rests on a tile row (#1138 U1): when the
 *  region's largest scroll position falls inside a row, an end spacer
 *  stretches it to the next snap position (a tile or the overflow caption at
 *  the scroll padding), so every resting position is a row boundary. */
function endOnRow(body: HTMLDivElement): void {
    if (!body.classList.contains("kw-map-vscroll")) return;
    let max = body.scrollHeight - body.clientHeight;
    if (max <= 1) return;
    const pad = parseFloat(getComputedStyle(body).scrollPaddingTop) || 0;
    const origin = body.getBoundingClientRect().top + body.clientTop - body.scrollTop;
    const items = Array.from(body.querySelectorAll(".kw-tile, .kw-map-overflow-caption")) as HTMLElement[];
    if (!items.length) return;
    const all = items.map(e => e.getBoundingClientRect().top - origin - pad);
    const last = Math.max(...all);
    // The range ends at the last row's rest position (#1138 W3): space below
    // it with no content (an empty grid row, the bottom padding) is cut from
    // the region's last block, so the end is never past the last row.
    const block = (Array.from(body.children) as HTMLElement[]).filter(e => !e.classList.contains("kw-map-endpad")).pop();
    const bottom = Math.max(...items.map(e => e.getBoundingClientRect().bottom - origin));
    const cut = Math.min(max - last, body.scrollHeight - bottom);
    if (block && cut > 0.5) {
        block.style.flex = "0 0 auto";
        block.style.height = `${block.getBoundingClientRect().height - cut}px`;
        max = body.scrollHeight - body.clientHeight;
    }
    const stops = all.filter(y => y >= max - 0.5).sort((a, b) => a - b);
    if (!stops.length || stops[0] - max <= 0.5) return;
    const spacer = div("kw-map-endpad", body);
    spacer.setAttribute("aria-hidden", "true");
    spacer.style.height = `${stops[0] - max}px`;
}

/** Cap a scrolling text box to whole lines within `budget` px (never fewer
 *  than its first line), so no line is cut mid-glyph at rest (#1138 V1). */
function capLines(box: HTMLDivElement, budget: number): void {
    const top = box.getBoundingClientRect().top + box.clientTop;
    const bottoms: number[] = [];
    const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const range = document.createRange();
        range.selectNodeContents(n);
        for (const r of Array.from(range.getClientRects())) if (r.height > 0) bottoms.push(r.bottom - top);
    }
    if (!bottoms.length) return;
    bottoms.sort((a, b) => a - b);
    let h = bottoms[0];
    // The budget is the whole box: its top and bottom borders count (#1138 U3).
    const frame = box.offsetHeight - box.clientHeight;
    for (const b of bottoms) if (b + frame <= budget) h = b;
    box.style.maxHeight = `${h + box.clientTop + (box.offsetHeight - box.clientHeight - box.clientTop)}px`;
}

/** Below the size that holds one whole tile row: a stated state, never slivers
 *  of tiles (#1138 V1). The same box as visual.ts renderTileState. */
function renderTooSmall(ctx: TileCtx, wrap: HTMLDivElement): void {
    for (const el of Array.from(wrap.children)) if (!el.classList.contains("codex-visual-title")) el.remove();
    const box = div("kw-map-state", wrap);
    box.setAttribute("role", "status");
    const h = div("kw-map-state-title", box);
    h.style.color = ctx.hc ? ctx.fg : ctx.wallInk;
    h.textContent = ctx.text("TileMap_State_Heading");
    const p = div("kw-map-state-body", box);
    p.style.color = ctx.hc ? ctx.fg : ctx.wallMuted;
    p.textContent = ctx.text("TileMap_State_TooSmall");
    // Never clipped text: where the heading and message do not fit the box's content area (inside its padding,
    // clear of the corner accents at the visual's edges), the heading goes and the message takes its short
    // wording, stepping down from 12px to no less than 8px only if that still does not fit. Fewer lines at a
    // readable size first: a smaller full message at 160x100 still needs six lines. The full text stays in the
    // box's title and screen-reader name.
    if (!overflows(box)) return;
    const full = `${h.textContent}. ${p.textContent}`;
    box.setAttribute("title", full);
    box.setAttribute("aria-label", full);
    h.remove();
    p.textContent = ctx.text("TileMap_State_TooSmallShort");
    for (let px = 12; px > 8 && overflows(box); px--) p.style.fontSize = `${px - 1}px`;
}

/** Whether a box's text runs outside its content area (inside its padding): a child past the top or bottom, or a
 *  word wider than the box. */
function overflows(box: HTMLElement): boolean {
    const r = box.getBoundingClientRect(), cs = getComputedStyle(box);
    const top = r.top + box.clientTop + parseFloat(cs.paddingTop);
    const bottom = r.top + box.clientTop + box.clientHeight - parseFloat(cs.paddingBottom);
    return Array.from(box.children).some(c => {
        const cr = c.getBoundingClientRect();
        return cr.top < top - 0.5 || cr.bottom > bottom + 0.5 || c.scrollWidth > c.clientWidth + 0.5;
    });
}

/** A vertical scroll cue (#1138 V3): an edge fade on the side with hidden
 *  content (high contrast, which allows no opacity: a solid 3px foreground
 *  edge, reserved by .kw-vcue-hc), updated as the box scrolls. */
function enableVCue(box: HTMLDivElement): void {
    // The bottom cue reads the content left below the view, not the scroll
    // range: an empty grid row or padding below the last row is not more to see
    // (#1138 W3). Content positions are fixed once laid out.
    const origin = box.getBoundingClientRect().top + box.clientTop - box.scrollTop;
    const items = Array.from(box.querySelectorAll(".kw-tile, .kw-map-overflow-caption, .kw-map-notice")) as HTMLElement[];
    const end = items.length ? Math.max(...items.map(e => e.getBoundingClientRect().bottom - origin)) : box.scrollHeight;
    const edges = (): void => {
        const top = box.scrollTop, rest = Math.min(box.scrollHeight, end) - box.clientHeight - box.scrollTop;
        box.classList.toggle("kw-fade-t", top > 1);
        box.classList.toggle("kw-fade-b", rest > 1);
    };
    box.classList.add("kw-vcue");
    edges();
    box.addEventListener("scroll", edges, { passive: true });
}

/** Last resort below the compact width: the map (only) scrolls sideways, with
 *  a persistent cue — a resource notice, an edge on each side that has more
 *  (a fade over the gap; high contrast, which allows no opacity: a solid 3px
 *  foreground edge), and a chevron chip in the notice row on the side with
 *  more to see (#1138 S4). Keyboard focus scrolls the focused tile into view. */
function enableScroll(ctx: TileCtx, wrap: HTMLDivElement, body: HTMLDivElement, map: HTMLDivElement): void {
    // fitTracks has already made the map the scroller (.kw-map-scroll).
    if (ctx.hc) map.style.setProperty("--kw-edge", ctx.fg);
    let box = wrap.querySelector(".kw-map-notices") as HTMLDivElement | null;
    if (!box) {
        box = document.createElement("div");
        box.className = "kw-map-notices";
        box.setAttribute("role", "status");
        wrap.insertBefore(box, body);
    }
    const ink = ctx.hc ? ctx.fg : ctx.wallMuted;
    const line = div("kw-map-notice kw-map-notice-scroll", box);
    line.style.color = ink;
    // Chips are drawn chevrons (no text), so the notice reads as its sentence alone.
    const chip = (side: string): HTMLSpanElement => {
        const c = document.createElement("span");
        c.className = `kw-scroll-chip kw-scroll-chip-${side}`;
        c.setAttribute("aria-hidden", "true");
        c.style.borderColor = ink;
        c.style.setProperty("--kw-chev", ink);
        return c;
    };
    const chipL = chip("l");
    const text = document.createElement("span");
    text.className = "kw-map-notice-text";
    text.textContent = ctx.text("TileMap_Notice_Scroll");
    const chipR = chip("r");
    line.append(chipL, text, chipR);
    const edges = (): void => {
        const left = map.scrollLeft, right = map.scrollWidth - map.clientWidth - map.scrollLeft;
        map.classList.toggle("kw-fade-l", left > 1);
        map.classList.toggle("kw-fade-r", right > 1);
        chipL.classList.toggle("kw-on", left > 1 && left > right);
        chipR.classList.toggle("kw-on", right > 1 && right >= left);
    };
    edges();
    map.addEventListener("scroll", edges, { passive: true });
    map.addEventListener("focusin", (e: FocusEvent) => {
        const t = (e.target as Element | null)?.closest?.(".kw-tile") as HTMLElement | null;
        if (t) t.scrollIntoView({ block: "nearest", inline: "nearest" });
        edges();
    });
}
