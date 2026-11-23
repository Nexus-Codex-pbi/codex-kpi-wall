"use strict";

/* ─── Codex KPI Wall — v2 rebuild ───────────────────────────────────────────
 * Chop-and-restart 2026-07-18 (Neil: the mid-build was never deployed for a
 * reason). Cell design ported from the normative KPI Card v2 board:
 * docs/design-session-2026-07-09/Codex KPI Card v2.dc.html — the whole card
 * runs on the value-vs-target band engine: ONE colour drives the accent,
 * status dot, delta pill and quantised target strip. The delta pill is
 * value/target-1 (band law), NOT a separate change measure — that is what
 * collapsed the well set from 11 to 5.
 */

import powerbi from "powerbi-visuals-api";
import { FormattingSettingsService } from "powerbi-visuals-utils-formattingmodel";
import "./../style/visual.less";

import VisualConstructorOptions = powerbi.extensibility.visual.VisualConstructorOptions;
import VisualUpdateOptions = powerbi.extensibility.visual.VisualUpdateOptions;
import IVisual = powerbi.extensibility.visual.IVisual;
import IVisualHost = powerbi.extensibility.visual.IVisualHost;
import IVisualEventService = powerbi.extensibility.IVisualEventService;
import ISelectionManager = powerbi.extensibility.ISelectionManager;
import ISelectionId = powerbi.visuals.ISelectionId;
import ITooltipService = powerbi.extensibility.ITooltipService;
import VisualTooltipDataItem = powerbi.extensibility.VisualTooltipDataItem;
import ISandboxExtendedColorPalette = powerbi.extensibility.ISandboxExtendedColorPalette;
import DataView = powerbi.DataView;

import { VisualFormattingSettingsModel, KwBackgroundSettings, textAlignFor, marginsFor, tileMapModeOn, tileStyleOf, applyTileMapVisibility, contentInsetOf, ContentInset } from "./settings";

import { toRgba, compositeOver, contrastInk, contrastRatio, mutedInk } from "./shared/colorHelpers";
import { Band, Theme, band, bandColor, accentToken } from "./shared/bandEngine";
import { surfaceTokens, mix } from "./shared/designTokens";
import { holdMarkContrast } from "./markContrast";
import { makeCornerBrackets, CardSignatureHandle } from "./shared/cardSignature";
import {
    resolveCodexTheme, neonColorFor, neonShadow, ResolvedCodexTheme, flareHexFor, forcedInk, forcedChrome } from "./shared/codexThemeSettings";
import { applyCardSignature } from "./shared/cardSignatureSettings";
import { applyBorder, resolveBorder, ResolvedBorder } from "./shared/borderSettings";
import { LicenseGate } from "./shared/licensing";
import { formatModelNumber, formatModelNumberInUnitsCompact } from "./shared/numberFormat";
import { buildTileModel, TileModel, ChangeSource } from "./tileMap";
import { TILE_LAYOUTS, AU_LAYOUT } from "./tileLayouts";
import { renderTileMap, TileCtx, TileWire, TileDirection, tileStateOf, TILE_STATE_FULL, FALLBACK_PERCENT_FORMAT, fitNumberText, captionFormat, currencyExponentFormat, overflows } from "./tileMapRenderers";

/** Luminance theme pick off the shared Background card (suite idiom). */
function themeFor(hex: string): Theme {
    const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})/i.exec(hex || "");
    if (!m) return "light";
    const r = parseInt(m[1], 16), g = parseInt(m[2], 16), b = parseInt(m[3], 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255 < 0.5 ? "dark" : "light";
}

/** Any CSS colour (a name such as "Orange", #rgb, rgb(), hsl()) as #rrggbb, read back through a 2D context's
 *  fillStyle; null when the browser does not parse it. Used only to JUDGE an author ink's contrast. */
let colourProbe: CanvasRenderingContext2D | null | undefined;
function cssColourHex(css: string): string | null {
    if (!css) return null;
    if (/^#[0-9a-f]{6}$/i.test(css)) return css.toLowerCase();
    if (colourProbe === undefined) colourProbe = document.createElement("canvas").getContext("2d");
    if (!colourProbe) return null;
    colourProbe.fillStyle = "#010203";
    colourProbe.fillStyle = css;
    const seen = String(colourProbe.fillStyle);
    if (seen === "#010203" && css.trim().toLowerCase() !== "#010203") return null;
    if (/^#[0-9a-f]{6}$/i.test(seen)) return seen.toLowerCase();
    const m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(seen);
    return m ? "#" + [m[1], m[2], m[3]].map(v => Number(v).toString(16).padStart(2, "0")).join("") : null;
}

const STRIP_SEGMENTS = 10;
/** Value Format "Currency" with Decimal Places never saved prints this many decimals (owner rule 2026-11-22). */
const CURRENCY_DEFAULT_DECIMALS = 2;
const GRID_CARD_CAP = 100;   // scope §4: Card grid draws at most 100 cards, with a notice   // board: 10-segment quantised target strip

// Must match the DECLARED default of titleSettings.titleColor in settings.ts.
// A drift between the two would make the title adapt when the user HAD set a
// colour, or refuse to adapt when they had not.
const TITLE_DEFAULT_INK = "#1a1a2e";

// Must match the DECLARED default of BorderSettings.color in shared/borderSettings.ts
// (the shared Border card, reused verbatim by CellBorderSettings). #819 rule 2 keys
// forcedChrome's `isDefault` off it: an untouched swatch takes the forced mode's
// border token, one the author actually picked survives while it still separates.
const BORDER_DEFAULT_HEX = "#8f8ab8";
// Must match the DECLARED default of codexTheme.neonColor (src/shared/codexThemeSettings.ts): a Flare Colour
// left at it is the mode default (a default mark); any other value is the report's own colour.
const FLARE_DEFAULT_HEX = "#ac74da";

interface CardData {
    label: string;
    value: number | null;
    target: number | null;
    highlight: number | null;
    sortOrder: number | null;
    valueFormat: string | null;
    /** The headline exactly as the model delivered it, kept so a TEXT status
     *  card ("On call") can render instead of the no-data cell that numeric
     *  coercion produced (NEXUS cycle-08 parity gap 4). */
    rawValue: powerbi.PrimitiveValue | null;
    /** Target's OWN model format. CardData kept only Value's, and the footer
     *  used it for the target: value 0.8 as `0.00` beside target 0.9 as `0.0%`
     *  printed "to target 0.90" while the tooltip correctly said 90.0%
     *  (NEXUS cycle-08 §6). */
    targetFormat: string | null;
    /** An INDEPENDENT comparison (e.g. vs prior period), when the optional
     *  Change Value well is bound. Distinct from the value/target ratio: a card
     *  can be below target AND improving, and Wall could express neither
     *  separately (NEXUS cycle-08 parity gap 1). */
    changeValue: number | null;
    changeBound: boolean;
    changeHighlight: number | null;
    changeLabel: string | null;
    changeFormat: string | null;
    selectionId: ISelectionId;
    tooltipItems: VisualTooltipDataItem[];
}

/** K09: the smallest headline size a Card grid value steps down to before it changes its text. */
const VALUE_MIN_PX = 16;

/** An exponent-form number with one fraction digit fewer in its mantissa ("$1.50E+308" -> "$1.5E+308" ->
 *  "$2E+308"), or null when it has none to drop or is not in exponent form. The exponent is kept whole. */
function shorterMantissa(text: string): string | null {
    const m = /^([^0-9]*)(\d)([.,])(\d+)(E[+-]?\d+.*)$/.exec(text);
    if (!m) return null;
    const keep = m[4].length - 1;
    const v = Number(`${m[2]}.${m[4]}`).toFixed(keep);
    if (Number(v) >= 10) return null;
    return `${m[1]}${v.replace(".", m[3])}${m[5]}`;
}

export class Visual implements IVisual {
    private host: IVisualHost;
    private target: HTMLElement;
    private rootDiv: HTMLDivElement;
    private events: IVisualEventService;
    private selectionManager: ISelectionManager;
    private tooltipService: ITooltipService;
    private formattingSettings = new VisualFormattingSettingsModel();
    private formattingSettingsService: FormattingSettingsService;
    private isHighContrast = false;
    private hcForeground = "";
    private hcBackground = "";
    private cornerSignature: CardSignatureHandle | null = null;
    /** The Codex theme resolved by the CURRENT update (#819). Held as a field
     *  only because the selection ring is redrawn from a host callback that is
     *  outside the render pass; every render path is handed the same object as
     *  a parameter so nothing resolves the theme twice. */
    private codex: ResolvedCodexTheme | null = null;
    private highlightActive = false;
    private cardEls: HTMLDivElement[] = [];
    /** Selection state is held by IDENTITY. Grid indices are re-keyed by every
     *  sort, so a Set of indices made the ring follow a POSITION: select Alpha,
     *  reorder to Bravo/Charlie/Alpha, and Bravo lit up while the host's
     *  selection was still Alpha (NEXUS cycle-08 §2). Held as the ids themselves and matched with equals(): a bookmark
     *  restore hands back ids rebuilt from the saved selectors, EQUAL to the cards' own ids but with a different
     *  getKey() text, so a getKey() match held nothing (the Desktop class fixed in Variance Waterfall 25aa359). */
    private selectedIds: ISelectionId[] = [];
    /** The selection key of each rendered cell, in render order. */
    private cardKeys: string[] = [];
    /** Card grid headlines that print a number: fitted after the grid is laid out (fitCardValues). */
    private valueFits: Array<{ el: HTMLDivElement; n: number; format: string | null }> = [];
    /** Each rendered cell's OWN border colour, so deselecting can put it back
     *  instead of leaving the selection accent behind (NEXUS cycle-08 §3). */
    private cardBaseBorder: string[] = [];
    /** Each rendered cell's OWN box-shadow (the Neon border halo, "" otherwise).
     *  The selection ring is drawn into the same slot, so it composes with this
     *  instead of wiping it — a deselect used to leave the cell with no halo. */
    private cardBaseShadow: string[] = [];
    /** DERIVED from selectedIds against the current render order — never the
     *  store. Kept as a field because it is the thing the ring is drawn from. */
    private selectedIdx = new Set<number>();

    private licenseGate: LicenseGate;

    private lastUpdateOptions: VisualUpdateOptions | null = null;
    private disposed = false;
    private cardEvents = new AbortController();

    /** Held so destroy() can unregister the SAME function objects. */
    private onRootClick: (e: MouseEvent) => void;
    private onContextMenu: (e: MouseEvent) => void;
    /** Each rendered cell's selection identity, in render order — the context
     *  menu and the keyboard path both resolve a cell through this. */
    private cardIds: ISelectionId[] = [];
    /** The PER-CARD border, resolved once per update. The shared Border card
     *  paints the outside of the WALL; this one paints each cell (Neil,
     *  2026-09-10: "border isn't per card but the whole block of cards, we need
     *  both"). Null when the card is off — the theme-token cell border and the
     *  stylesheet's 10px radius then stand, exactly as today. */
    private cellBorderPaint: ResolvedBorder | null = null;
    /** The colour a viewer actually SEES behind the wall's own chrome: the
     *  Background card's fill composited over whatever the host reports behind
     *  it. WALL-level text is judged against this. Cell surfaces are opaque
     *  theme tokens and keep their own decision (NEXUS cycle-08 §7). */
    private wallSurfaceHex = "#ffffff";
    /** Show Background (suite roll 261116-fxb). Off (and not high contrast): no fill, no Codex surface; the wall
     *  inks against colorPalette.background as Automatic does, and `markTheme` keeps the resolved mode for the
     *  accent and mark colours (band, direction, accent, signature) only. On: markTheme === the ink theme. */
    private fillOff = false;
    private markTheme: Theme = "light";
    private paletteFg = "";
    /** A Flare Colour the report set (Neon, scope flare): a user colour, so never contrast-adjusted. */
    private userFlareHex = "";

    /** Geographic tiles (#1138). Reset to false at the START of every update,
     *  before dispatch, so a Card grid render can never take the tile ring. */
    private tileMapActive = false;
    /** "" for Card grid; otherwise the tile-mode state/style key of the last
     *  update. A CHANGE of key away from a tile key hides any open tooltip, so
     *  grid-to-grid updates make no new host call. */
    private lastTileKey = "";
    /** The last tile-mode region-series model (null on the Card grid path). */
    private tileModel: TileModel | null = null;
    /** Created lazily on the tile-mode path only, so the legacy host call log
     *  is unchanged (no createLocalizationManager call in Card grid). */
    private localization: powerbi.extensibility.ILocalizationManager | null = null;
    /** Per tile, in register order: dimmed by a cross-highlight it does not
     *  contribute to (the ring must not undo that). */
    private tileDim: boolean[] = [];
    /** Content padding (#1147): null = automatic (today's layout, untouched);
     *  otherwise the inset, drawn as the padding of an inner wrapper (padHost)
     *  so the root stays edge to edge (Policy 1180.2.5). */
    private contentInset: ContentInset | null = null;
    private padHost: HTMLDivElement | null = null;
    /** True while a tooltip this visual opened (pointer or keyboard) may be
     *  showing, so Escape is consumed ONLY when it dismissed something. */
    private tileTipOpen = false;


    constructor(options: VisualConstructorOptions) {

        // NO FREE TIER — an unlicensed user gets the whole visual blocked.

        // The check is async, so re-run the last update once it resolves.

        this.licenseGate = new LicenseGate(options.host, () => {

            if (this.lastUpdateOptions) this.update(this.lastUpdateOptions);

        }, "kpi-wall");
        this.host = options.host;
        this.target = options.element;
        this.target.style.margin = "0";
        this.target.style.padding = "0";
        this.target.style.overflow = "hidden";
        this.events = options.host.eventService;
        this.selectionManager = this.host.createSelectionManager();
        this.tooltipService = options.host.tooltipService;
        this.formattingSettingsService = new FormattingSettingsService();

        // Single context menu listener — Policy 1180.2.5 (MS sample BarChart pattern).
        // It passed `{}` for EVERY click, so right-clicking a card handed the
        // host no category at all and the menu had nothing to act on, while
        // ordinary selection and tooltips did carry it (NEXUS cycle-08 §8).
        // Resolve the clicked cell; `{}` is reserved for the wall background.
        this.onContextMenu = (e: MouseEvent) => {
            const node = e.target as HTMLElement | null;
            const cell = node && typeof node.closest === "function"
                ? (node.closest(".kw-card") as HTMLDivElement | null) : null;
            const index = cell ? this.cardEls.indexOf(cell) : -1;
            const identity = index >= 0 ? this.cardIds[index] : null;
            this.selectionManager.showContextMenu(identity ?? {}, { x: e.clientX, y: e.clientY });
            e.preventDefault();
        };
        this.target.addEventListener("contextmenu", this.onContextMenu);

        this.rootDiv = document.createElement("div");
        this.rootDiv.className = "codex-visual-root";
        this.target.appendChild(this.rootDiv);

        // Corner-bracket card signature (suite kit) — overlays the tile,
        // pointer-events:none, refreshed per render.
        this.cornerSignature = makeCornerBrackets(
            this.target,
            accentToken("dark"),
            { variant: "cornerBracket", mirror: true }
        );

        // The host reporting a selection change (bookmark, another visual, a
        // page filter) used to CLEAR the local set, so an externally-selected
        // card ended up with no ring at all. Rebuild from the identities the
        // host is actually holding (NEXUS cycle-08 §2).
        // The ids the callback hands over are applied directly (a bookmark restore); the next update re-reads
        // getSelectionIds() (syncSelectionFromHost).
        this.selectionManager.registerOnSelectCallback((ids: ISelectionId[]) => {
            this.setSelectedKeys(ids);
        });

        this.onRootClick = () => {
            if (this.selectedIds.length) {
                this.selectionManager.clear();
                this.selectedIds = [];
                this.applySelectionRing();
            }
        };
        this.rootDiv.addEventListener("click", this.onRootClick);
    }

    public update(options: VisualUpdateOptions): void {
        // A torn-down visual renders nothing and reports nothing. Cancelling the
        // licence promise stops the known replay, but any other late caller
        // (a queued host update, a resize) would otherwise reach the style write
        // that sits ABOVE the try/catch and throw a live renderingFailed
        // (NEXUS cycle-08 §10). Guarded before renderingStarted so a disposed
        // instance cannot open a render it will never finish.
        if (this.disposed || !this.target || !this.rootDiv) return;
        this.events.renderingStarted(options);
        this.lastUpdateOptions = options;
        this.tileMapActive = false;

        if (this.licenseGate.blockedThisFrame(options.dataViews)) {
            this.target.style.display = "none";
            this.events.renderingFinished(options);
            return;
        }
        this.target.style.display = "";
        try {
            const colorPalette = this.host.colorPalette as ISandboxExtendedColorPalette;
            this.isHighContrast = !!colorPalette.isHighContrast;
            if (this.isHighContrast) {
                this.hcForeground = colorPalette.foreground.value;
                this.hcBackground = colorPalette.background.value;
            }

            const dv: DataView | undefined = options.dataViews?.[0];
            this.formattingSettings = this.formattingSettingsService
                .populateFormattingSettingsModel(VisualFormattingSettingsModel, dv);
            // Owner rule (2026-11-22, "Currency should always be 2 decimal"): Format "Currency" with Decimal Places
            // never saved prints 2 decimals, and the pane shows that 2; a saved count, 0 included, is the author's
            // and is kept (the shared formatter's KEEP_AUTHOR_CURRENCY_DECIMALS). The pane default 0 is told apart
            // from a saved 0 by the property's presence in the saved objects.
            const vfSaved = dv?.metadata?.objects?.valueFormat as powerbi.DataViewObject | undefined;
            if (this.valueFormatType() === "currency" && vfSaved?.decimalPlaces === undefined) {
                this.formattingSettings.valueFormat.decimalPlaces.value = CURRENCY_DEFAULT_DECIMALS;
            }

            const focusedIndex = this.cardEls.indexOf(this.target.ownerDocument.activeElement as HTMLDivElement);
            const focusedKey = focusedIndex >= 0 ? this.cardKeys[focusedIndex] : null;
            this.cardEvents.abort();
            this.cardEvents = new AbortController();
            while (this.rootDiv.firstChild) this.rootDiv.removeChild(this.rootDiv.firstChild);
            // The per-cell registers are rebuilt together with the cells — a
            // stale identity or border colour left over from the previous
            // render would be attributed to whatever now sits at that index.
            this.cardEls = [];
            this.cardIds = [];
            this.cardBaseBorder = [];
            this.cardBaseShadow = [];
            this.cardKeys = [];

            // ── Theme + suite chrome ──
            const background = this.formattingSettings.background;
            const bgHex = background.backgroundColor.value?.value ?? "#ffffff";
            const bgTransparencyPct = background.transparency.value ?? 100;
            // The wall's own backing, as SEEN. The title's ink was picked from
            // the stored fill, so white at 100% transparency over a dark page
            // still chose dark ink and 95%-transparent black over white chose
            // light ink — in both cases judged against a colour nobody sees
            // (NEXUS cycle-08 §7). An invisible fill is not evidence of the
            // backdrop: composite it over what the host says is behind, then
            // judge the result. `theme` above is UNCHANGED and still governs
            // the cells, which are opaque theme-token surfaces.
            // LIMIT: colorPalette.background is the only backdrop the host
            // exposes — a page image or a shape under the visual is not
            // readable from here, and an explicit ink override remains the
            // answer for those reports.
            const behindHex = colorPalette?.background?.value || "#ffffff";
            // Show Background off (suite roll 261116-fxb): the wall paints nothing, so the backdrop the viewer
            // sees IS the host page; Automatic resolves against it (fill = page, opaque), never against a saved
            // colour that is no longer painted. On: exactly the stored fill, as before. HC is unaffected.
            const fillOff = (background as KwBackgroundSettings).show?.value === false && !this.isHighContrast;
            this.fillOff = fillOff;
            this.paletteFg = colorPalette?.foreground?.value || "";
            const autoBgHex = fillOff ? behindHex : bgHex;
            const autoPct = fillOff ? 0 : bgTransparencyPct;
            const autoTheme: Theme = themeFor(autoBgHex);
            // Nexus Codex Theme (#819): ONE switch above the wall's own theme
            // pick, resolved ONCE here and routed into every cell — the wall
            // must not re-derive a theme per cell or the grid could disagree
            // with its own chrome. Auto returns exactly the values derived
            // above (surfaceHex IS compositeOver(bgHex, transparency, behind)),
            // so an untouched report renders byte-for-byte as before; Dark,
            // Light and Neon force the token set and paint the Codex surface at
            // the card's own Surface Transparency. HC already collapsed to Auto
            // inside the resolver, so no HC branch is added here.
            const codex = resolveCodexTheme(this.formattingSettings.codexTheme, {
                hcActive: this.isHighContrast, autoTheme, autoBgHex,
                autoTransparencyPct: autoPct, behindHex,
            });
            this.codex = codex;
            // Off, a forced mode keeps ONLY its accent and mark colours (codex, markTheme, neon flare/glow);
            // surfaces, inks, chrome and every guard resolve exactly as Automatic against the page (inkCodex).
            const inkCodex: ResolvedCodexTheme = fillOff
                ? { ...codex, mode: "auto", theme: autoTheme, bgHex: autoBgHex, transparencyPct: autoPct, surfaceHex: behindHex }
                : codex;
            const theme: Theme = inkCodex.theme;
            this.markTheme = codex.theme;
            this.userFlareHex = codex.neon && codex.neonScope === "flare" && /^#[0-9a-f]{6}$/i.test(codex.neonColor)
                && codex.neonColor.toLowerCase() !== FLARE_DEFAULT_HEX ? codex.neonColor.toLowerCase() : "";
            this.wallSurfaceHex = this.isHighContrast
                ? this.hcBackground
                : inkCodex.surfaceHex;
            this.target.style.background = this.isHighContrast
                ? this.hcBackground : fillOff ? "transparent" : toRgba(codex.bgHex, codex.transparencyPct);
            applyBorder(this.target, this.formattingSettings.visualBorder, {
                hcActive: this.isHighContrast,
                hcColor: this.hcForeground,
                palette: this.host.colorPalette,
                metadataObjects: undefined,
            });
            // #819 rule 2, GUARDED (pass 2) — the wall's own frame is chrome, not
            // data, but the Border card has a PICKER behind it, so a forced mode
            // must not make that picker inert. forcedChrome keeps an author's
            // deliberate frame colour while it still SEPARATES from the Codex
            // surface (≥ 1.3:1 — a frame has to be visible, not readable) and
            // falls back to the mode's border token when the swatch is untouched
            // or the colour would vanish into the surface. Auto and HC are
            // untouched; when the Border card is off applyBorder has already
            // cleared border-style, so a colour alone paints nothing.
            const wallBorder = this.formattingSettings.visualBorder;
            if (inkCodex.mode !== "auto" && !this.isHighContrast && wallBorder) {
                const wallBorderHex = wallBorder.color.value?.value ?? "";
                const wallChrome = this.guardChrome(
                    wallBorderHex, surfaceTokens(theme).border, inkCodex,
                    wallBorderHex.toLowerCase() === BORDER_DEFAULT_HEX);
                // Transparency is the author's too: when their hex survives, repaint
                // it at the same alpha applyBorder used, not as a flat hex.
                this.target.style.borderColor = wallChrome === wallBorderHex
                    ? toRgba(wallBorderHex, wallBorder.transparency.value ?? 0)
                    : wallChrome;
            }
            this.cellBorderPaint = resolveBorder(this.formattingSettings.cellBorder, {
                hcActive: this.isHighContrast,
                hcColor: this.hcForeground,
            });
            applyCardSignature(this.cornerSignature, this.formattingSettings.cardSignature, {
                // Fill off: the default corner colour holds 3:1 on the page; a custom colour (Auto Color off,
                // resolved inside the shared card) and a set Flare Colour are painted verbatim.
                autoHex: this.markInk(neonColorFor(accentToken(this.markTheme), codex), [this.wallSurfaceHex]),
                flareHex: (() => { const f = flareHexFor(codex); return f ? this.markInk(f, [this.wallSurfaceHex]) : f; })(),
                hcActive: this.isHighContrast,
                hcColor: this.hcForeground,
                mirror: true,
                glowMix: this.isHighContrast ? 0
                    : codex.neon ? codex.glow
                    : (theme === "dark" ? 55 : 0),
                muted: false,
            });

            this.renderTitle(theme, inkCodex);
            this.contentInset = contentInsetOf(this.formattingSettings.contentPadding);
            this.padHost = null;

            this.highlightActive = !!dv?.categorical?.values?.find(
                v => v.source.roles && v.source.roles["value"])?.highlights;

            // ── Geographic tiles (#1138) ──
            // Card grid with no Time axis bound falls straight through to the
            // existing parse/sort/layout/render path below, untouched.
            const tileKey = this.tileModeKey(dv);
            if (tileKey !== this.lastTileKey) {
                if (this.lastTileKey !== "") this.tooltipService.hide({ isTouchEvent: false, immediately: true });
                this.tileTipOpen = false;
                this.lastTileKey = tileKey;
            }
            if (tileKey !== "") {
                this.renderTileMode(dv, tileKey, theme, inkCodex, focusedKey);
                this.events.renderingFinished(options);
                return;
            }

            const cards = dv ? this.parseCards(dv) : [];
            if (this.contentInset) this.padHost = this.gridPadHost(cards.length === 0);
            if (cards.length === 0) {
                this.renderEmpty(theme);
                this.events.renderingFinished(options);
                return;
            }

            this.valueFits = [];
            this.renderGrid(cards, theme, inkCodex);
            if (this.padHost) this.fitGridInset(this.padHost);
            if (this.gridTooSmall()) {
                this.renderGridTooSmall();
                this.events.renderingFinished(options);
                return;
            }
            this.fitCardValues();
            this.syncSelectionFromHost();
            if (focusedKey != null) {
                const focusedCard = this.cardKeys.indexOf(focusedKey);
                if (focusedCard >= 0) this.cardEls[focusedCard].focus({ preventScroll: true });
            }

            this.events.renderingFinished(options);
        } catch (e) {
            this.events.renderingFailed(options, String(e));
        }
    }

    // ─── Data ──────────────────────────────────────────────────

    private parseCards(dv: DataView): CardData[] {
        const cat = dv.categorical;
        if (!cat?.categories?.length) return [];
        const labels = cat.categories[0];
        const valuesArr = cat.values || [];
        const findCol = (role: string) => valuesArr.find(v => v.source.roles && v.source.roles[role]);
        const valueCol = findCol("value");
        const targetCol = findCol("target");
        const sortCol = findCol("sortOrder");
        const changeCol = findCol("changeValue");
        const changeLabelCol = findCol("changeLabel");
        const tooltipCols = valuesArr.filter(v => v.source.roles && v.source.roles["tooltips"]);
        if (!valueCol) return [];

        const num = (raw: powerbi.PrimitiveValue | undefined): number | null => {
            if (typeof raw === "string" && raw.trim() === "") return null;
            const n = typeof raw === "number" ? raw : (raw == null ? NaN : Number(raw));
            return isFinite(n) ? n : null;
        };

        const out: CardData[] = [];
        const n = labels.values?.length ?? 0;
        for (let i = 0; i < n; i++) {
            const label = this.captionOf(labels.values[i], labels.source.format);
            const value = num(valueCol.values?.[i]);
            const target = num(targetCol?.values?.[i]);
            const highlight = num(valueCol.highlights?.[i]);
            const highlighting = this.highlightActive && highlight != null;
            const sortOrder = num(sortCol?.values?.[i]);
            const changeValue = num(changeCol?.values?.[i]);
            // The change measure follows the SAME population as the headline
            // under a cross-highlight (NEXUS cycle-08 §1) — one cell, one
            // reading, everywhere.
            const changeHighlight = num(changeCol?.highlights?.[i]);
            const rawChangeLabel = highlighting ? changeLabelCol?.highlights?.[i] : changeLabelCol?.values?.[i];
            const changeLabel = rawChangeLabel == null || String(rawChangeLabel).trim() === ""
                ? null : this.captionOf(rawChangeLabel, changeLabelCol?.source.format);
            const changeFormat = changeCol?.source.format ?? null;

            const selectionId = this.host.createSelectionIdBuilder()
                .withCategory(labels, i)
                .createSelectionId();

            const fmt = valueCol.source.format ?? null;
            const targetFormat = targetCol?.source.format ?? null;
            const tooltipItems: VisualTooltipDataItem[] = [
                { displayName: labels.source.displayName || "Card", value: label },
            ];
            // Under a cross-highlight the cell is rendered from the HIGHLIGHTED
            // reading (see readingOf), so the tooltip must report that same
            // population — it used to report the unfiltered total beside a
            // highlighted headline, labelling two different populations as the
            // same reading (NEXUS cycle-08 §1). The total is still available,
            // under its own explicit name.
            const reading = highlighting ? highlight : value;
            const rawValue = valueCol.values?.[i] ?? null;
            if (this.valueFormatType() === "text") {
                const text = this.textOf({ rawValue, highlight, valueFormat: fmt });
                if (text != null) tooltipItems.push({ displayName: valueCol.source.displayName, value: text });
            } else if (reading != null) {
                tooltipItems.push({ displayName: valueCol.source.displayName, value: this.headlineNumberText(reading, fmt) });
            }
            if (highlighting && value != null && value !== highlight) {
                tooltipItems.push({ displayName: `${valueCol.source.displayName} (unfiltered)`, value: this.headlineNumberText(value, fmt) });
            }
            // The tooltip prints the same text as the drawn headline / target line: under an explicit Value Format
            // it used the model format and read "1235" under a drawn "1,234.57" (tooltip coarser than the card).
            if (target != null) tooltipItems.push({ displayName: targetCol!.source.displayName, value: this.targetLineText(target, targetFormat, fmt) });
            const changeReading = highlighting ? changeHighlight : changeValue;
            if (changeReading != null) {
                tooltipItems.push({
                    displayName: changeCol!.source.displayName,
                    value: changeLabel ?? (changeFormat
                        ? this.formatValue(changeReading, changeFormat)
                        : this.formatValue(changeReading, FALLBACK_PERCENT_FORMAT)),
                });
            }
            for (const tc of tooltipCols) {
                const tv = tc.values?.[i];
                if (tv != null) tooltipItems.push({ displayName: tc.source.displayName, value: this.formatValue(tv as number, tc.source.format ?? null) });
            }

            out.push({
                label, value, target, highlight, sortOrder, valueFormat: fmt, targetFormat,
                rawValue,
                changeValue, changeBound: !!changeCol, changeHighlight, changeLabel, changeFormat,
                selectionId, tooltipItems,
            });
        }

        if (out.some(c => c.sortOrder != null)) {
            // Explicit null-last (scope §4): a MAX_SAFE_INTEGER sentinel put a
            // blank rank BEFORE a finite rank above 2^53. Ties keep delivered
            // order (Array.prototype.sort is stable).
            out.sort((a, b) => a.sortOrder == null ? (b.sortOrder == null ? 0 : 1)
                : b.sortOrder == null ? -1
                : a.sortOrder < b.sortOrder ? -1 : a.sortOrder > b.sortOrder ? 1 : 0);
        }
        return out;
    }

    /** The ONE number a cell is rendered from. Under an active cross-highlight
     *  that is the highlighted reading; a card the highlight does not
     *  contribute to keeps its own value and dims (NEXUS cycle-08 §1). */
    private readingOf(card: CardData): number | null {
        return (this.highlightActive && card.highlight != null) ? card.highlight : card.value;
    }

    /** The independent comparison for a cell, on the same population. */
    private changeOf(card: CardData): number | null {
        return (this.highlightActive && card.highlight != null) ? card.changeHighlight : card.changeValue;
    }

    private textOf(card: Pick<CardData, "rawValue" | "highlight" | "valueFormat">): string | null {
        const raw = this.highlightActive && card.highlight != null ? card.highlight : card.rawValue;
        // Whitespace-only text is no data, not a blank headline (scope §4).
        // A real string stays text; a number prints through the column's format.
        return raw == null || String(raw).trim() === "" ? null : this.captionOf(raw, card.valueFormat);
    }

    /** A caption, label or Text-mode headline: a number prints through the shared formatter with its column
     *  format (with none, a plain ungrouped number); anything else prints as itself. Identity keys stay raw. */
    private captionOf(raw: powerbi.PrimitiveValue | undefined, format: string | null | undefined): string {
        // From 1e15 up a plain digit pattern prints in exponent notation ("1.5E+308"), not 309 digits (tile captions alike).
        if (typeof raw === "number" && isFinite(raw)) return formatModelNumber(raw, captionFormat(raw, format ?? null), this.host?.locale);
        return String(raw ?? "");
    }

    /** The report's Direction Logic. "Up is Good" is the declared default and
     *  is the wall's original fixed higher-is-better rule verbatim. */
    private directionPolicy(): string {
        return String(this.formattingSettings?.changeSettings?.changeDirection?.value?.value || "upIsGood");
    }

    /** The verdict band for a value against a target UNDER the direction
     *  policy. Higher-is-better is the shipped ratio; lower-is-better inverts
     *  it, so a cost of 80 against a budget of 100 reads as success instead of
     *  danger (NEXUS cycle-08 parity gap 2). Neutral has no verdict at all and
     *  is handled by the caller. */
    private targetBand(reading: number, target: number, direction: string): Band {
        return direction === "downIsGood" ? band(target, reading) : band(reading, target);
    }

    /** The Value Format card's explicit override, or null for "Model format" —
     *  the default, which is the wall's existing model-format behaviour and is
     *  what every saved report gets (NEXUS cycle-08 parity gap 4). */
    private valueFormatType(): string {
        return String(this.formattingSettings?.valueFormat?.valueFormatType?.value?.value || "auto");
    }

    /** The headline text under an explicit Value Format. Percent is a plain
     *  x100 at every magnitude — KPI Card's percent helper changes
     *  interpretation above 1 and this review says not to copy that. Currency
     *  puts the sign OUTSIDE the symbol, matching shared/numberFormat.ts. */
    /** A numeric headline as the card draws it: Model format through the column's format, an explicit Value
     *  Format through formatExplicit. The tooltip prints this same text, so it is never coarser than the card. */
    private headlineNumberText(n: number, valueFormat: string | null): string {
        const type = this.valueFormatType();
        // Text draws the model's own value, never this; its unfiltered tooltip line keeps the model format.
        return type === "auto" || type === "text" ? this.formatValue(n, valueFormat) : this.formatExplicit(n, type);
    }

    /** The target as the target line draws it (and so the tooltip and screen-reader name): through the headline's
     *  format; Model format keeps the Target's own model format (NEXUS cycle-08 §6). */
    private targetLineText(n: number, targetFormat: string | null, valueFormat: string | null): string {
        const type = this.valueFormatType();
        return type === "auto" ? this.formatValue(n, targetFormat ?? valueFormat) : this.formatExplicit(n, type);
    }

    private formatExplicit(n: number, type: string): string {
        const vf = this.formattingSettings.valueFormat;
        const digits = Math.max(0, Math.min(6, vf.decimalPlaces.value ?? 0));
        // Every number prints through the shared formatter (owner rule), with the format string equivalent to the
        // pane: Percent "0.0%" (x100, ungrouped), Number and the Currency body "#,0.00" (grouped).
        const frac = digits > 0 ? `.${"0".repeat(digits)}` : "";
        const locale = this.host?.locale;
        if (type === "percent") {
            return formatModelNumber(n, `0${frac}%`, locale);
        }
        if (type === "currency") {
            const symbol = (vf.currencySymbol.value || "$").trim();
            const body = formatModelNumber(Math.abs(n), `#,0${frac}`, locale);
            const sign = n < 0 && /[1-9]/.test(body) ? "-" : "";
            return `${sign}${symbol}${body}`;
        }
        return formatModelNumber(n, `#,0${frac}`, locale);
    }

    /** Font/typography application shared by every text surface on a cell.
     *  A size of 0 means "automatic" — the stylesheet's own value — which is
     *  the idiom the Value and Label cards already use. */
    private applyTypography(
        el: HTMLElement,
        style: { fontFamily?: { value?: string }; fontSize?: { value?: number };
                 bold?: { value?: boolean }; italic?: { value?: boolean }; underline?: { value?: boolean } },
        weights: { on: string; off: string }
    ): void {
        if (style.fontFamily?.value) el.style.fontFamily = style.fontFamily.value;
        if (style.fontSize?.value) el.style.fontSize = `${style.fontSize.value}px`;
        el.style.fontWeight = style.bold?.value ? weights.on : weights.off;
        el.style.fontStyle = style.italic?.value ? "italic" : "normal";
        el.style.textDecoration = style.underline?.value ? "underline" : "none";
    }

    /** The pill's number when no Change Label is bound. The arrow carries the
     *  sign, so the magnitude prints unsigned. A change measure with its own
     *  model format is rendered through it; otherwise it is read as a fraction
     *  and printed as a percentage to one decimal — the wall's existing pill
     *  style. Deliberately NOT switched by magnitude: that is KPI Card's old
     *  defect and this review says not to copy it. */
    private formatChange(cv: number, format: string | null): string {
        const abs = Math.abs(cv);
        // A format whose positive section prints a literal "+" ("+0.0%;-0.0%")
        // would read "▼ +7.0%": the arrow already carries the sign.
        if (format) return formatModelNumber(abs, format, this.host.locale).replace(/^\+/, "");
        return this.fallbackPercent(abs);
    }

    /** A ratio with no format of its own, as the pill prints it: one-decimal percent through the shared formatter
     *  (the locale's separator), a 16+ digit integer part abbreviated as the tiles do ("1.79E309%"); toFixed
     *  printed "Infinity%" there. The tooltip keeps the full text (#1138 S12). */
    private fallbackPercent(x: number): string {
        const locale = this.host?.locale;
        return fitNumberText(formatModelNumber(x, FALLBACK_PERCENT_FORMAT, locale), locale);
    }

    // ─── Render ────────────────────────────────────────────────

    private renderGrid(cards: CardData[], theme: Theme, codex: ResolvedCodexTheme): void {
        const layout = this.formattingSettings.layout;
        const colsMode = String(layout.columnsMode.value?.value || "auto");
        const minWidth = layout.minCardWidth.value ?? 240;
        const gap = layout.cardGap.value ?? 14;

        const grid = document.createElement("div");
        grid.className = "kw-grid";
        grid.style.gap = `${gap}px`;
        grid.style.padding = `${Math.max(8, gap)}px`;
        // Content padding on: the wrapper draws the outer inset, so the grid
        // keeps only its separation from a title or notice above it.
        const host: HTMLElement = this.padHost ?? this.rootDiv;
        if (this.padHost) grid.style.padding = `${host.firstElementChild ? Math.max(8, gap) : 0}px 0 0`;
        // Policy 1180.2.2 — a fixed column count used minmax(0, 1fr), which lets
        // columns collapse to nothing: at small widths the cards squashed to
        // unreadable slivers instead of overflowing, so no horizontal scrollbar
        // ever appeared. Honour minCardWidth in both modes — if the user asked for
        // N columns, give them N columns at a readable width and let the root
        // scroll, rather than silently shrinking the content away.
        grid.style.gridTemplateColumns = colsMode === "auto"
            ? `repeat(auto-fit, minmax(${minWidth}px, 1fr))`
            : `repeat(${colsMode}, minmax(${minWidth}px, 1fr))`;

        // More than 100 cards: the first 100 in display order, with a stated
        // notice (scope §4). Only that input reaches this branch.
        const shown = cards.length > GRID_CARD_CAP ? cards.slice(0, GRID_CARD_CAP) : cards;
        if (shown !== cards) {
            const notice = document.createElement("div");
            notice.className = "kw-grid-notice";
            notice.setAttribute("role", "status");
            notice.style.color = this.isHighContrast ? this.hcForeground
                : mutedInk(this.wallInk(surfaceTokens("light").text), this.wallSurfaceHex);
            notice.textContent = this.tileText("Grid_Notice_Capped", { shown: GRID_CARD_CAP, total: cards.length });
            host.appendChild(notice);
        }
        this.cardKeys = shown.map(c => this.keyOf(c.selectionId));
        shown.forEach((card, i) => grid.appendChild(this.renderCard(card, i, theme, codex)));
        host.appendChild(grid);
    }

    /** K11 (owner Desktop 2026-11-23): when a card cannot show, the Card grid states it is too small instead of
     *  scrolling slivers of a card (Desktop showed both scrollbars and part of the first card at 160x100). A card
     *  cannot show when the first one is cut sideways (the grid never scrolls sideways for a card it has room for)
     *  or its headline is not whole at rest. A wall whose first headline shows scrolls down to the rest as before. */
    private gridTooSmall(): boolean {
        const first = this.rootDiv.querySelector<HTMLElement>(".kw-grid > *");
        if (!first) return false;
        const root = this.rootDiv.getBoundingClientRect();
        const right = root.left + this.rootDiv.clientLeft + this.rootDiv.clientWidth;
        const bottom = root.top + this.rootDiv.clientTop + this.rootDiv.clientHeight;
        const r = first.getBoundingClientRect();
        const head = (first.querySelector<HTMLElement>(".kw-val") ?? first).getBoundingClientRect();
        return r.right > right + 0.5 || head.bottom > bottom + 0.5;
    }

    /** The Card grid's too-small state: the title stays; the message fills the rest in the tile map's state box (which
     *  never makes the root scroll), short wording when the full one does not fit, as K08 does for the tile map. */
    private renderGridTooSmall(): void {
        const title = this.rootDiv.querySelector(".codex-visual-title");
        if (title) this.rootDiv.appendChild(title);
        for (const el of Array.from(this.rootDiv.children)) if (el !== title) el.remove();
        this.rootDiv.scrollTop = 0;
        this.rootDiv.scrollLeft = 0;
        this.cardEls = [];
        this.cardKeys = [];
        this.valueFits = [];
        this.padHost = null;
        const wrap = this.tileRoot();
        if (this.contentInset) {
            // CP03 (9d4aa71 dropped the .kw-pad host here): the message sits inside the Content padding, as the tile
            // map's state screens do (no starvation search: a stated problem is already the content state).
            const i = this.contentInset;
            wrap.classList.add("kw-pad");
            wrap.style.padding = `${i.top}px ${i.right}px ${i.bottom}px ${i.left}px`;
        }
        const box = document.createElement("div");
        box.className = "kw-map-state";
        box.setAttribute("role", "status");
        const p = document.createElement("div");
        p.className = "kw-map-state-body";
        p.style.color = this.isHighContrast ? this.hcForeground : mutedInk(this.wallInk(surfaceTokens("light").text), this.wallSurfaceHex);
        p.textContent = this.tileText("Grid_State_TooSmall");
        box.appendChild(p);
        wrap.appendChild(box);
        if (!overflows(box)) return;
        // desk8: under Content padding the padding gives way (each side proportionally, rounded down) before the
        // wording or the text size does, as the grid's own starvation rule (fitGridInset); at 160x100 with padding 32
        // the message was cut at the top of its box.
        const inset = this.contentInset;
        if (inset) {
            for (const k of [0.75, 0.5, 0.25, 0]) {
                wrap.style.padding = `${Math.floor(inset.top * k)}px ${Math.floor(inset.right * k)}px ${Math.floor(inset.bottom * k)}px ${Math.floor(inset.left * k)}px`;
                if (!overflows(box)) return;
            }
        }
        box.setAttribute("title", p.textContent);
        box.setAttribute("aria-label", p.textContent);
        p.textContent = this.tileText("Grid_State_TooSmallShort");
        for (let px = 12; px > 8 && overflows(box); px--) p.style.fontSize = `${px - 1}px`;
        // A titled 120x80 wall leaves under 20px inside the 16px padding: the padding gives way before the text scrolls.
        if (overflows(box)) box.style.padding = "4px 6px";
    }

    /** K09 (owner Desktop 2026-11-23): a Card grid headline that prints a number is never ellipsized ("$1.50E+3…" at
     *  600x500). When it does not fit its card: the font steps down to VALUE_MIN_PX; then the number prints in compact
     *  units ("$12.5K", or the exponent form from 1e15 up) at the card's size again, stepping down as before; then an
     *  exponent's mantissa drops fraction digits, and only then the font goes below the minimum. The exponent is never
     *  cut; the tooltip keeps the full text. A headline that fits is untouched. */
    private fitCardValues(): void {
        const fits = (el: HTMLElement): boolean => el.scrollWidth <= el.clientWidth + 0.5;
        for (const { el, n, format } of this.valueFits) {
            if (!el.isConnected || el.clientWidth <= 0 || fits(el)) continue;
            const inline = el.style.fontSize;
            const base = parseFloat(getComputedStyle(el).fontSize);
            // From the card's own size (the Value font size the report set, or the stylesheet's), down to `floor`.
            const step = (floor: number): void => {
                el.style.fontSize = inline;
                if (fits(el)) return;
                const size = Math.max(floor, Math.min(base - 1, Math.floor(base * el.clientWidth / el.scrollWidth)));
                el.style.fontSize = `${size}px`;
                for (let px = size - 1; px >= floor && !fits(el); px--) el.style.fontSize = `${px}px`;
            };
            step(VALUE_MIN_PX);
            if (fits(el)) continue;
            const compact = this.compactValueText(n, format);
            if (compact && compact !== el.textContent) { el.textContent = compact; step(VALUE_MIN_PX); }
            for (let text = shorterMantissa(el.textContent || ""); !fits(el) && text; text = shorterMantissa(text)) {
                el.textContent = text;
                step(VALUE_MIN_PX);
            }
            if (!fits(el) && /E[+-]?\d/.test(el.textContent || "")) step(1);
        }
    }

    /** The compact form of a headline number: display units by magnitude (K/M/B/T) through the shared formatter's
     *  in-chart form, or from 1e15 up the exponent form (a currency format keeps its symbol and decimals). */
    private compactValueText(n: number, format: string | null): string | null {
        const type = this.valueFormatType();
        if (type !== "auto" && type !== "text") return null;
        const locale = this.host?.locale;
        const abs = Math.abs(n);
        if (abs >= 1e15) {
            const cap = captionFormat(n, format);
            const expFmt = cap !== format ? cap : (format ? currencyExponentFormat(format) : null) ?? "0.##E+0";
            return formatModelNumber(n, expFmt, locale);
        }
        const unit = abs >= 1e12 ? [1e12, "T"] : abs >= 1e9 ? [1e9, "B"] : abs >= 1e6 ? [1e6, "M"] : abs >= 1e3 ? [1e3, "K"] : null;
        return unit ? formatModelNumberInUnitsCompact(n, format, unit[0] as number, unit[1] as string, locale) : null;
    }

    private renderCard(card: CardData, index: number, theme: Theme, codex: ResolvedCodexTheme): HTMLDivElement {
        const kw = this.formattingSettings.kpiWall;
        const vs = this.formattingSettings.valueStyle;
        const ls = this.formattingSettings.labelStyle;
        const cs = this.formattingSettings.changeSettings;
        const ss = this.formattingSettings.subtitleStyle;
        const hc = this.isHighContrast;
        const surf = surfaceTokens(theme);
        const accentStyle = String(kw.accentStyle.value?.value || "cornerBracket");
        const twoCorners = accentStyle === "cornerBracket" && String(kw.corners.value?.value || "two") === "two";

        // ONE reading drives the WHOLE cell. The headline used to come from the
        // highlight while the band colour, delta pill, target strip and tooltip
        // all came from the unfiltered value: a 120/100 card highlighted at 40
        // rendered "40" beside a green "▲ 20.0%" with ten lit segments
        // (NEXUS cycle-08 §1). Recompute everything from the highlighted
        // reading; a card with no highlight keeps its own value and dims.
        const reading = this.readingOf(card);
        // A TEXT headline has no ratio, so it carries no verdict, pill or strip
        // — but it is not "no data" either. Numeric coercion used to send every
        // text status card to the no-data cell (NEXUS cycle-08 parity gap 4).
        // Only reachable when the report explicitly selects Format: Text.
        const formatType = this.valueFormatType();
        const textMode = formatType === "text";
        const textValue = textMode ? this.textOf(card) : null;
        const isEmpty = textMode ? textValue == null : reading == null;
        const hasTarget = !textMode && card.target != null && card.target > 0;
        // Band law: no target reads neutral — the brand accent, not a verdict.
        // A MISSING value is not a missed target: band() was being handed NaN
        // and returning "danger", so a no-data cell kept a danger-coloured
        // corner that read as a failed KPI (NEXUS cycle-08 §4). No reading ->
        // the muted token, and no glow, the same "muted" treatment the shared
        // card signature uses for an absent value.
        // Direction Logic (NEXUS cycle-08 parity gap 2). "Up is Good" is the
        // default and is band(reading, target) — the original fixed rule.
        // "Down is Good" inverts the ratio so a cost/defect/elapsed-time wall
        // can read a figure under target as success. "Neutral" states no
        // verdict and falls back to the brand accent.
        const direction = this.directionPolicy();
        const verdict: Band | null = (!isEmpty && hasTarget && direction !== "neutral")
            ? this.targetBand(reading as number, card.target as number, direction)
            : null;
        const bandHex = hc ? this.hcForeground
            : isEmpty ? surf.muted
            : verdict ? bandColor(verdict, this.markTheme)
            : accentToken(this.markTheme);
        const glow = !hc && theme === "dark" && !isEmpty;
        // The glow BUDGET. Every site below already glowed on a dark theme at a
        // fixed 40% — under Neon that constant becomes the card's own Glow
        // Strength, so one slider drives the whole wall.
        const glowPct = codex.neon ? codex.glow : 40;
        // The cell's OWN signature (accent bar, second bracket, status dot, lit
        // strip segments) takes the flare colour under Neon scope "flare" ONLY
        // while it is an accent. #819 rule 1: once a target gives the cell a
        // verdict, that hue MEANS success/warning/danger — it is data, and the
        // flare must not repaint it; it keeps its own hue and glows in it. A
        // no-data cell is the same case in reverse: its muted token says
        // "absent", which the flare would also overwrite. The delta pill was
        // already exempt for the same reason.
        const accentHex = this.markInk((verdict || isEmpty) ? bandHex : neonColorFor(bandHex, codex), [surf.card]);
        // Keyboard focus ring colour — a painted surface, so it takes the
        // system foreground slot under high contrast (NEXUS cycle-08 §9).
        const focusRing = hc ? this.hcForeground : accentToken(this.markTheme);

        const el = document.createElement("div");
        el.className = `kw-card kw-${accentStyle}`;
        el.classList.toggle("kw-hc", hc);
        el.style.background = hc ? this.hcBackground : surf.card;
        // Per-card border (NEXUS cycle-08 parity gap 7). Off by default, so an
        // untouched report keeps the theme token and the stylesheet's radius —
        // the wall-level Border card is untouched and still paints the outside.
        // #819 rule 2, GUARDED (pass 2) — the cell border is chrome, not data, but
        // the Card Border card has its own picker, so the same guard applies:
        // untouched swatch → the forced mode's border token; a colour the author
        // picked survives while it separates from the Codex surface at ≥ 1.3:1.
        // Auto is the user's colour verbatim (with their transparency) and HC keeps
        // the system foreground. Width and radius are geometry, not tone, and stay
        // the user's in every mode. Card off → the theme token, as before.
        const cellBorder = this.cellBorderPaint;
        const cellBorderHex = this.formattingSettings.cellBorder?.color.value?.value ?? "";
        const cellChrome = this.guardChrome(
            cellBorderHex, surf.border, codex,
            cellBorderHex.toLowerCase() === BORDER_DEFAULT_HEX);
        const baseBorderColor = hc ? this.hcForeground
            : !cellBorder ? this.defaultCellEdge(surf.border)
            : cellChrome === cellBorderHex ? cellBorder.colorCss
            : cellChrome;
        el.style.border = `${cellBorder ? cellBorder.width : (hc ? 2 : 1)}px solid ${baseBorderColor}`;
        if (cellBorder) el.style.borderRadius = `${cellBorder.radius}px`;
        // Neon: a halo on the cell's own border — the cell IS the wall's
        // primary mark. A no-data cell is excluded, the same way its accent and
        // dot stay muted: an absent value flaring would read as a live one.
        this.cardBaseShadow[index] = (glow && codex.neon) ? neonShadow(accentHex, codex.glow) : "";
        el.style.boxShadow = this.cardBaseShadow[index];
        this.cardEls[index] = el;
        this.cardBaseBorder[index] = baseBorderColor;
        this.cardIds[index] = card.selectionId;

        if (this.highlightActive && card.highlight == null) el.style.opacity = "0.35";

        // Accent (board .k2bar): flat = gradient bar, glassTube = rounded
        // gradient tube + CSS highlight, cornerBracket = border corners.
        //
        // This is the CELL accent. Turning off the wall's own Card Signature
        // never turned it off and nothing else did either, so the two
        // signatures could not be told apart in the pane (NEXUS cycle-08 parity
        // gap 7). "Cell accent" is that control; it defaults ON.
        const showAccent = kw.showAccent.value !== false;
        let bar: HTMLDivElement | null = null;
        if (showAccent) {
            bar = document.createElement("div");
            bar.className = "kw-bar";
            if (accentStyle === "cornerBracket") {
                bar.style.borderColor = accentHex;
                if (glow) bar.style.filter = `drop-shadow(0 0 6px ${toRgba(accentHex, glowPct)})`;
            } else {
                bar.style.background = hc ? this.hcForeground :
                    `linear-gradient(180deg, ${mix("#ffffff", accentHex, 0.55)}, ${accentHex} 45%, ${mix("#000000", accentHex, 0.70)})`;
                if (glow) bar.style.boxShadow = `0 0 10px ${toRgba(accentHex, glowPct)}`;
            }
            el.appendChild(bar);
            if (twoCorners) {
                const c2 = document.createElement("div");
                c2.className = "kw-corner2";
                c2.style.borderColor = accentHex;
                if (glow) c2.style.filter = `drop-shadow(0 0 6px ${toRgba(accentHex, glowPct)})`;
                el.appendChild(c2);
            }
        }

        // Head: eyebrow label + beveled status dot. Built BEFORE the empty
        // branch — it used to be built after it, so a cell whose value was
        // missing in the current filter lost its category name entirely and
        // rendered only "— — / No data in current filter" while its tooltip
        // still knew the category (NEXUS cycle-08 §4).
        const head = document.createElement("div");
        head.className = "kw-head";
        const eye = document.createElement("span");
        eye.className = "kw-eye";
        eye.textContent = ls.uppercase.value ? card.label.toUpperCase() : card.label;
        this.applyTypography(eye, ls, { on: "700", off: "600" });
        // #819 rule 3 — an ink the user set explicitly survives a forced mode
        // while it still reads on that mode's surface; a blank swatch (the
        // declared default, "automatic") always takes the mode token. Auto is
        // the pane value verbatim, exactly as before.
        // desk8: "that mode's surface" is the card's own fill (surf.card), as
        // 0a46531 did for tiles; codex.surfaceHex is the page showing through
        // under Surface transparency, so #101018 stayed on a dark card.
        const labelInk = ls.color.value?.value ?? "";
        eye.style.color = hc ? this.hcForeground
            : this.guardInk(labelInk, surf.muted, codex, !labelInk, surf.card);
        const labelMargins = marginsFor(String(ls.labelAlign?.value ?? "left"));
        eye.style.marginLeft = labelMargins.left;
        eye.style.marginRight = labelMargins.right;
        head.appendChild(eye);
        if (kw.showDot.value) {
            const dot = document.createElement("span");
            dot.className = "kw-dot";
            dot.style.background = hc ? this.hcForeground
                : `radial-gradient(circle at 35% 30%, ${mix("#ffffff", accentHex, 0.35)}, ${accentHex} 55%, ${mix("#000000", accentHex, 0.55)})`;
            if (glow) dot.style.boxShadow = `0 0 8px ${toRgba(accentHex, glowPct)}`;
            head.appendChild(dot);
        }
        el.appendChild(head);

        // Per-cell empty state (board .k2.nd) — value missing in the filter.
        if (isEmpty) {
            el.classList.add("kw-nd");
            if (bar) {
                bar.style.background = hc ? this.hcForeground : surf.muted;
                bar.style.opacity = hc ? "1" : "0.35";
                bar.style.boxShadow = "none";
            }
            const ndv = document.createElement("div");
            ndv.className = "kw-ndv";
            ndv.style.color = hc ? this.hcForeground : surf.muted;
            if (hc) ndv.style.opacity = "1";
            ndv.textContent = "— —";
            const ndt = document.createElement("div");
            ndt.className = "kw-ndt";
            ndt.style.color = hc ? this.hcForeground : surf.muted;
            ndt.textContent = "No data in current filter";
            el.appendChild(ndv);
            el.appendChild(ndt);
            this.wireCard(el, index, card, `${card.label}: no data in current filter`, focusRing);
            return el;
        }

        // Value — cross-highlight shows the highlighted number, and so does
        // every verdict below it (see `reading`).
        const val = document.createElement("div");
        val.className = "kw-val";
        // "Model format" (the default) is the wall's existing behaviour; an
        // explicit Format overrides it, and Text renders the model's own value.
        val.textContent = textMode
            ? (textValue as string)
            : this.headlineNumberText(reading as number, card.valueFormat);
        this.applyTypography(val, vs, { on: "700", off: "500" });
        const valueInk = vs.color.value?.value ?? "";
        val.style.color = hc ? this.hcForeground
            : this.guardInk(valueInk, surf.text, codex, !valueInk, surf.card);
        // Neon: the headline flares in its own ink (or the flare colour when
        // scoped to it) — the pilot's rule. Nothing smaller than the headline
        // glows, and never under high contrast.
        val.style.textShadow = codex.neon && !hc
            ? neonShadow(neonColorFor(val.style.color, codex), codex.glow)
            : "";
        // Alignment is textAlign only: align-self would shrink the block to its
        // content and defeat the stylesheet's ellipsis on a narrow cell.
        val.style.textAlign = textAlignFor(String(this.formattingSettings.valueFormat.valueAlign?.value ?? "left"));
        el.appendChild(val);
        const rawNumber = textMode ? (this.highlightActive && card.highlight != null ? card.highlight : card.rawValue) : reading;
        if (typeof rawNumber === "number" && isFinite(rawNumber)) this.valueFits.push({ el: val, n: rawNumber, format: card.valueFormat });

        // Foot: the comparison pill + target line + quantised strip.
        //
        // The pill used to be value/target-1 ALWAYS, so a card could not show
        // "improving vs prior" while still being under target — the two are
        // different questions and neither should silently replace the other
        // (NEXUS cycle-08 parity gap 1). When the optional Change Value well is
        // bound the pill reports THAT, coloured by Direction Logic, and Target
        // keeps the band colour, target line and strip. With no Change Value
        // bound this is the original target ratio, unchanged.
        // The target prints through the headline's format: under an explicit Value Format (Currency: "$" and its
        // decimals) the target line used the model format and read "vs target 1,200,000" under "$1,234,567.89"
        // (coordinator ruling 2026-11-23). Model format keeps the Target's own model format (NEXUS cycle-08 §6).
        const targetText = hasTarget ? this.targetLineText(card.target as number, card.targetFormat, card.valueFormat) : "";
        const changeReading = this.changeOf(card);
        const hasChange = changeReading != null;
        const pillOn = kw.showPill.value && (card.changeBound ? hasChange : hasTarget);
        const subOn = kw.showSub.value && hasTarget;
        const footWrap = document.createElement("div");
        if (pillOn || subOn) {
            const foot = document.createElement("div");
            foot.className = "kw-foot";
            const delta = hasTarget ? (reading as number) / (card.target as number) - 1 : 0;
            if (pillOn) {
                const pill = document.createElement("span");
                pill.className = "kw-pill";
                let pillHex = bandHex;
                let pillText: string;
                if (hasChange) {
                    const cv = changeReading as number;
                    // A change is a DIRECTION read, judged by the policy — not
                    // the target ratio. Neutral states no verdict.
                    const good = direction === "upIsGood" ? cv >= 0 : cv < 0;
                    pillHex = hc ? this.hcForeground
                        : direction === "neutral" ? surf.muted
                        : bandColor(good ? "success" : "danger", this.markTheme);
                    const arrow = cv >= 0 ? "▲" : "▼";
                    pillText = card.changeLabel != null
                        ? `${arrow} ${card.changeLabel}`
                        : `${arrow} ${this.formatChange(cv, card.changeFormat)}`;
                } else {
                    pillText = `${delta >= 0 ? "▲" : "▼"} ${this.fallbackPercent(Math.abs(delta))}`;
                }
                const pillSurface = compositeOver(pillHex, 85, surf.card);
                pill.style.color = hc ? this.hcForeground : contrastInk(pillSurface, pillHex, surf.text);
                pill.style.background = hc ? "transparent" : toRgba(pillHex, 85);
                // Neon: the chip flares in its OWN verdict hue at the card's
                // glow budget. Its fill and ink are untouched, so the contrast
                // pick above still holds against the surface a viewer reads.
                if (!hc && codex.neon) pill.style.boxShadow = neonShadow(pillHex, codex.glow);
                if (hc) pill.style.border = `1px solid ${this.hcForeground}`;
                pill.textContent = pillText;
                // Pill typography/alignment — it was FIXED, so a KPI Card
                // composition could not be reproduced (NEXUS cycle-08 parity
                // gap 6). Defaults are the stylesheet's own values.
                this.applyTypography(pill, cs, { on: "700", off: "500" });
                const pillMargins = marginsFor(String(cs.changeAlign?.value ?? "left"));
                pill.style.marginLeft = pillMargins.left;
                pill.style.marginRight = pillMargins.right;
                foot.appendChild(pill);
            }
            if (subOn) {
                const sub = document.createElement("span");
                sub.className = "kw-sub";
                const subInk = ss.subtitleColor.value?.value ?? "";
                sub.style.color = hc ? this.hcForeground
                    : this.guardInk(subInk, surf.muted, codex, !subInk, surf.card);
                this.applyTypography(sub, ss, { on: "700", off: "400" });
                const subMargins = marginsFor(String(ss.subtitleAlign?.value ?? "left"));
                sub.style.marginLeft = subMargins.left;
                sub.style.marginRight = subMargins.right;
                sub.textContent = `${delta >= 0 ? "vs" : "to"} target ${targetText}`;
                foot.appendChild(sub);
            }
            footWrap.appendChild(foot);
        }
        if (hasTarget && kw.showStrip.value) {
            const strip = document.createElement("div");
            strip.className = "kw-strip";
            const lit = Math.round(Math.max(0, Math.min((reading as number) / (card.target as number), 1)) * STRIP_SEGMENTS);
            for (let s = 0; s < STRIP_SEGMENTS; s++) {
                const seg = document.createElement("span");
                if (s < lit) {
                    seg.style.background = accentHex;
                    if (glow) seg.style.boxShadow = `0 0 5px ${toRgba(accentHex, glowPct)}`;
                } else {
                    seg.style.background = hc ? "transparent" : this.floorChrome(surf.track, surf.card);
                    if (hc) seg.style.border = `1px solid ${this.hcForeground}`;
                }
                strip.appendChild(seg);
            }
            footWrap.appendChild(strip);
        }
        el.appendChild(footWrap);

        // A named focus target: the screen-reader name carries the same three
        // facts the cell shows — category, reading, and the target it is
        // judged against.
        const ariaLabel = hasTarget
            ? `${card.label}: ${val.textContent}, target ${targetText}`
            : `${card.label}: ${val.textContent}`;
        this.wireCard(el, index, card, ariaLabel, focusRing);
        return el;
    }

    private wireCard(el: HTMLDivElement, index: number, card: CardData, ariaLabel: string, focusRing: string): void {
        const signal = this.cardEvents.signal;
        const selectionComplete = (ids: ISelectionId[]) => {
            if (!signal.aborted) this.setSelectedKeys(ids);
        };
        // ─── Keyboard path (NEXUS cycle-08 §9) ─────────────────────────
        // capabilities.json advertises supportsKeyboardFocus and the README
        // promises card navigation, but the wall had pointer handlers ONLY:
        // Tab skipped from the button before the wall to the one after it with
        // zero card focus targets, and Enter selected nothing. Each cell is now
        // a named focus target with a visible focus ring and Enter/Space/menu
        // parity with the pointer. The focus colour is resolved by the caller,
        // so it takes the system foreground under high contrast.
        el.tabIndex = 0;
        el.setAttribute("role", "button");
        el.setAttribute("aria-label", ariaLabel);
        el.style.outlineColor = focusRing;
        el.addEventListener("keydown", (e: KeyboardEvent) => {
            const key = e.key;
            if (key === "Enter" || key === " " || key === "Spacebar") {
                e.preventDefault();
                e.stopPropagation();
                this.selectionManager.select(card.selectionId, e.ctrlKey || e.metaKey || e.shiftKey)
                    .then(selectionComplete);
            } else if (key === "ContextMenu" || (e.shiftKey && key === "F10")) {
                e.preventDefault();
                e.stopPropagation();
                const rect = el.getBoundingClientRect();
                this.selectionManager.showContextMenu(card.selectionId, {
                    x: rect.left + rect.width / 2,
                    y: rect.top + rect.height / 2,
                });
            }
        }, { signal });
        // Keyboard focus must show the tooltip's information too — a focus move
        // is the keyboard equivalent of the hover below.
        el.addEventListener("focus", () => {
            const rect = el.getBoundingClientRect();
            this.tooltipService.show({
                coordinates: [rect.left + rect.width / 2, rect.top + rect.height / 2],
                isTouchEvent: false,
                dataItems: card.tooltipItems,
                identities: [card.selectionId],
            });
        }, { signal });
        el.addEventListener("blur", () => {
            this.tooltipService.hide({ isTouchEvent: false, immediately: false });
        }, { signal });

        el.addEventListener("mousemove", (e: MouseEvent) => {
            this.tooltipService.show({
                coordinates: [e.clientX, e.clientY],
                isTouchEvent: false,
                dataItems: card.tooltipItems,
                identities: [card.selectionId],
            });
        }, { signal });
        el.addEventListener("mouseleave", () => {
            this.tooltipService.hide({ isTouchEvent: false, immediately: false });
        }, { signal });
        el.addEventListener("click", (e: MouseEvent) => {
            const multi = e.ctrlKey || e.metaKey || e.shiftKey;
            // The selection manager's answer is authoritative — the old
            // index bookkeeping re-derived it and drifted as soon as the rows
            // were sorted (NEXUS cycle-08 §2).
            this.selectionManager.select(card.selectionId, multi).then(selectionComplete);
            e.stopPropagation();
        }, { signal });
    }

    /** A stable, sort-independent key for a selection identity. */
    private keyOf(id: ISelectionId | null | undefined): string {
        if (!id) return "";
        try {
            if (typeof id.getKey === "function") return String(id.getKey());
            return JSON.stringify(id.getSelector());
        } catch {
            return "";
        }
    }

    private setSelectedKeys(ids: ISelectionId[] | null | undefined): void {
        if (this.disposed) return;
        this.selectedIds = (ids || []).filter(id => !!id);
        this.applySelectionRing();
    }

    /** Whether the rendered cell at `i` is selected: one held id EQUALS its id (Power BI's own comparison). */
    private heldAt(i: number): boolean {
        const id = this.cardIds[i];
        return !!id && this.selectedIds.some(s => id.equals(s));
    }

    /** Rebuild local selection from whatever the host currently holds. */
    private syncSelectionFromHost(): void {
        if (this.disposed) return;
        let ids: ISelectionId[] = [];
        try {
            ids = (this.selectionManager.getSelectionIds() as ISelectionId[]) || [];
        } catch {
            ids = [];
        }
        this.setSelectedKeys(ids);
    }

    /** Board .k2.sel — accent ring on selected cards, others untouched. */
    private applySelectionRing(): void {
        if (this.tileMapActive) { this.applyTileRing(); return; }
        // The theme the LAST update resolved — never a second derivation. A
        // ring drawn before the first render has no cells to draw on, so the
        // fallback is only ever reached with an empty register.
        const codex = this.codex;
        const theme: Theme = codex ? codex.theme
            : themeFor(this.formattingSettings?.background?.backgroundColor?.value?.value ?? "#ffffff");
        const accToken = accentToken(theme);
        const acc = this.isHighContrast ? this.hcForeground
            : codex ? neonColorFor(accToken, codex) : accToken;
        // The ring's own glow takes the card's budget under Neon (70 otherwise,
        // the shipped value).
        const ringGlow = codex?.neon ? codex.glow : 70;
        // Re-derive positions from identities EVERY time the ring is drawn —
        // this is what survives a sort (NEXUS cycle-08 §2).
        this.selectedIdx = new Set<number>();
        this.cardEls.forEach((_el, i) => {
            if (this.heldAt(i)) this.selectedIdx.add(i);
        });
        const any = this.selectedIdx.size > 0;
        this.cardEls.forEach((el, i) => {
            if (!el) return;
            const sel = this.selectedIdx.has(i);
            // The cell's own Neon halo is the BASE of this slot, so a deselect
            // puts the halo back instead of clearing the cell's only glow.
            const base = this.cardBaseShadow[i] ?? "";
            el.style.boxShadow = sel
                ? `0 0 0 1px ${acc}${theme === "dark" && !this.isHighContrast ? `, 0 0 18px ${toRgba(acc, ringGlow)}` : ""}${base ? `, ${base}` : ""}`
                : base;
            // The selected branch used to set borderColor and the unselected
            // branch never put it back, so a deselected card kept the cyan
            // accent border for the rest of the session (NEXUS cycle-08 §3).
            // Shadow and opacity already reset; the border now does too.
            el.style.borderColor = sel ? acc : (this.cardBaseBorder[i] ?? "");
            // The ring is a colour-only cue; a keyboard/AT user needs the state
            // in the accessibility tree too (NEXUS cycle-08 §9).
            el.setAttribute("aria-pressed", sel ? "true" : "false");
            if (!this.highlightActive) el.style.opacity = any && !sel ? "0.55" : "1";
        });
    }

    // ─── Geographic tiles (#1138) ──────────────────────────────

    /** "" = Card grid, the legacy path. Otherwise the tile-mode key: "mismatch"
     *  when a Time axis is bound while the layout is Card grid (repeated
     *  region-period rows must never reach parseCards), else "tile:<style>". */
    private tileModeKey(dv: DataView | undefined): string {
        const timeBound = !!dv?.categorical?.categories?.some(c => c.source?.roles?.["timeAxis"]);
        const on = tileMapModeOn(this.formattingSettings.tileMap);
        if (!on && !timeBound) return "";
        if (!on) return "mismatch";
        return `tile:${tileStyleOf(this.formattingSettings.tileMap)}`;
    }

    /** A resource string (stringResources/en-US/resources.resjson) with {name}
     *  placeholders filled. The localisation manager is created on first use,
     *  which only the tile-mode path reaches. */
    private tileText(key: string, vars?: Record<string, string | number>): string {
        if (!this.localization) this.localization = this.host.createLocalizationManager();
        let text = this.localization.getDisplayName(key);
        if (vars) for (const name of Object.keys(vars)) text = text.split(`{${name}}`).join(String(vars[name]));
        return text;
    }

    /** The tile-mode root: a flex column that fills the visual (title, notices,
     *  map, overflow row, key line). Built INSIDE rootDiv, so rootDiv itself is
     *  never restyled and a later Card grid update starts from main's state. */
    private tileRoot(): HTMLDivElement {
        const wrap = document.createElement("div");
        wrap.className = "kw-map-root";
        // The title (rendered before dispatch) moves into the column so the map
        // fills the root MINUS the title.
        const title = this.rootDiv.querySelector(".codex-visual-title");
        if (title) wrap.appendChild(title);
        this.rootDiv.appendChild(wrap);
        return wrap;
    }

    /** Content padding on, Card grid (#1147): the wrapper that carries the
     *  inset, inside rootDiv (which stays edge to edge and keeps the scroll,
     *  the click and, through the target, the context menu). The title moves
     *  in so it sits inside the inset too. `fill`: the landing state, which
     *  centres in the whole padded box. */
    private gridPadHost(fill: boolean): HTMLDivElement {
        const host = document.createElement("div");
        host.className = fill ? "kw-pad kw-pad-fill" : "kw-pad";
        const i = this.contentInset as ContentInset;
        host.style.padding = `${i.top}px ${i.right}px ${i.bottom}px ${i.left}px`;
        const title = this.rootDiv.querySelector(".codex-visual-title");
        if (title) host.appendChild(title);
        this.rootDiv.appendChild(host);
        return host;
    }

    /** The starvation rule, Card grid: padding yields toward 0 (each pair
     *  proportionally, rounded down) before it alone would change what the
     *  wall shows: vertically, before it alone makes the wall scroll; across,
     *  before the columns' minimum width no longer fits, which would hide
     *  cards behind a sideways scroll. */
    private fitGridInset(host: HTMLDivElement): void {
        const want = this.contentInset as ContentInset;
        let { top, right, bottom, left } = want;
        const apply = (): void => { host.style.padding = `${top}px ${right}px ${bottom}px ${left}px`; };
        const yieldPair = (a: number, b: number, room: number): [number, number] => {
            const sum = a + b;
            if (sum <= room) return [a, b];
            const k = Math.max(0, room) / sum;
            return [Math.floor(a * k), Math.floor(b * k)];
        };
        const root = this.rootDiv;
        const contentH = host.offsetHeight - top - bottom;
        if (contentH <= root.clientHeight) {
            [top, bottom] = yieldPair(top, bottom, root.clientHeight - contentH);
            apply();
        }
        const layout = this.formattingSettings.layout;
        const colsMode = String(layout.columnsMode.value?.value || "auto");
        const minWidth = layout.minCardWidth.value ?? 240;
        const gap = layout.cardGap.value ?? 14;
        const cols = colsMode === "auto" ? 1 : Math.max(1, parseInt(colsMode, 10) || 1);
        const need = cols * minWidth + (cols - 1) * gap;
        if (need <= root.clientWidth) {
            [left, right] = yieldPair(left, right, root.clientWidth - need);
            apply();
        }
    }

    /** Content padding on, Geographic tiles (#1147): the tile root carries the
     *  inset and the renderers drop their own outer gutters (ctx.inset). The
     *  starvation rule: padding yields toward 0 before it changes the content
     *  state (compact tiles, a scrolling map or region, capped notices, a
     *  one-line key, the too-small state). A map that lays out at full size
     *  with none of those is final; otherwise the state at zero padding is the
     *  reference and the largest padding that keeps it is found by halving,
     *  vertical first (most states are about height), then across. */
    private drawTileInset(ctx: TileCtx, dv: DataView, model: TileModel, wrap: HTMLDivElement, inset: ContentInset): void {
        const F = 16;
        const part = (x: number, k: number): number => Math.floor(x * k / F);
        const draw = (v: number, h: number): string => {
            for (const el of Array.from(wrap.children)) if (!el.classList.contains("codex-visual-title")) el.remove();
            this.cardEls = [];
            this.cardIds = [];
            this.cardKeys = [];
            this.cardBaseBorder = [];
            this.cardBaseShadow = [];
            this.tileDim = [];
            wrap.style.padding = `${part(inset.top, v)}px ${part(inset.right, h)}px ${part(inset.bottom, v)}px ${part(inset.left, h)}px`;
            renderTileMap(ctx, dv, model, wrap);
            return tileStateOf(wrap);
        };
        const full = draw(F, F);
        if (full === TILE_STATE_FULL) return;
        const zero = draw(0, 0);
        let v = F, h = F;
        if (full !== zero) {
            let lo = 0, hi = F;
            const vertical = draw(0, F) === zero;
            if (!vertical) v = 0;
            while (hi - lo > 1) {
                const mid = (lo + hi) >> 1;
                if ((vertical ? draw(mid, F) : draw(0, mid)) === zero) lo = mid; else hi = mid;
            }
            if (vertical) v = lo; else h = lo;
        }
        draw(v, h);
        // desk9: the too-small state box, as the Card grid's (e25070f): the padding gives way (each side
        // proportionally, rounded down) before the wording or the text size does; at 160x100 with padding 32 its first
        // line was cut at the top of the box. A box that took the short wording (title set) or still overflows yields.
        // Where none of the steps holds it, the state draws as with Content padding off (the box and title keep their
        // own clearance from the edges and corner accents; under .kw-pad they have none).
        const cut = (): boolean => {
            const box = wrap.querySelector<HTMLElement>(".kw-map-state");
            return !!box && (box.hasAttribute("title") || overflows(box));
        };
        if (!cut()) return;
        for (const q of [0.75, 0.5, 0.25]) { draw(Math.floor(v * q), Math.floor(h * q)); if (!cut()) return; }
        wrap.classList.remove("kw-pad");
        draw(0, 0);
        wrap.style.padding = "";
    }

    /** A stated configuration problem: resource-backed text, never an accidental
     *  render. Wall-level text, so it takes the wall's composited ink. */
    private renderTileState(wrap: HTMLDivElement, key: string, vars?: Record<string, string | number>): void {
        const box = document.createElement("div");
        box.className = "kw-map-state";
        box.setAttribute("role", "status");
        const ink = this.wallInk(surfaceTokens("light").text);
        const h = document.createElement("div");
        h.className = "kw-map-state-title";
        h.style.color = this.isHighContrast ? this.hcForeground : ink;
        h.textContent = this.tileText("TileMap_State_Heading");
        const p = document.createElement("div");
        p.className = "kw-map-state-body";
        p.style.color = this.isHighContrast ? this.hcForeground : mutedInk(ink, this.wallSurfaceHex);
        p.textContent = this.tileText(key, vars);
        box.appendChild(h);
        box.appendChild(p);
        wrap.appendChild(box);
    }

    private renderTileMode(dv: DataView | undefined, tileKey: string, theme: Theme, codex: ResolvedCodexTheme, focusedKey: string | null): void {
        this.tileMapActive = true;
        this.tileModel = null;
        // Every Tile redraw (state screens included) first dismisses a tooltip
        // this visual opened: its anchor is about to be replaced (#1138 F4).
        this.dismissTileTip();
        const wrap = this.tileRoot();
        if (this.contentInset) {
            // State screens sit inside the inset too (no starvation search:
            // a stated problem is already the content state).
            const i = this.contentInset;
            wrap.classList.add("kw-pad");
            wrap.style.padding = `${i.top}px ${i.right}px ${i.bottom}px ${i.left}px`;
        }
        if (tileKey === "mismatch") {
            this.renderTileState(wrap, "TileMap_State_Mismatch");
            return;
        }
        const t = this.formattingSettings.tileMap;
        const country = String(t?.country?.value?.value ?? "AU");
        const changeSource: ChangeSource = t?.changeSource?.value?.value === "boundOnly" ? "boundOnly" : "boundOrPrevious";
        const model = buildTileModel(dv, {
            highlightActive: this.highlightActive,
            changeSource,
            layout: TILE_LAYOUTS[country] || AU_LAYOUT,
            locale: this.host?.locale,
        });
        this.tileModel = model;
        if (model.state !== "ok") {
            const key = model.state === "missing" ? "TileMap_State_Missing"
                : model.state === "timeText" ? "TileMap_State_TimeText"
                : model.state === "timeInvalid" ? (model.notices.rejectedTime === 1 ? "TileMap_State_TimeInvalid_One" : "TileMap_State_TimeInvalid")
                : "TileMap_State_Lengths";
            this.renderTileState(wrap, key, { rejected: model.notices.rejectedTime });
            return;
        }
        if (model.regions.length === 0) {
            this.renderTileState(wrap, "TileMap_State_NoRows");
            return;
        }
        this.tileDim = [];
        if (this.contentInset) {
            wrap.classList.add("kw-pad");
            this.drawTileInset(this.tileCtx(theme, codex), dv as DataView, model, wrap, this.contentInset);
        } else {
            renderTileMap(this.tileCtx(theme, codex), dv as DataView, model, wrap);
        }
        // Escape, tile mode only (#1138 S15): listened for at the visual's own
        // document on the cardEvents signal, so it works wherever focus sits in
        // the visual's frame (a pointer tooltip leaves focus on the body, not
        // in the root). In order: a tooltip this visual opened, then the tile
        // selection; otherwise it is not consumed and goes to the host. The
        // Card grid installs no such listener (unchanged).
        this.rootDiv.ownerDocument.addEventListener("keydown", (e: KeyboardEvent) => {
            if (e.key !== "Escape" || e.defaultPrevented) return;
            if (!this.tileTipOpen && !this.selectedIds.length) return;
            if (this.tileTipOpen) {
                this.tooltipService.hide({ isTouchEvent: false, immediately: true });
                this.tileTipOpen = false;
            } else {
                this.selectionManager.clear();
                this.selectedIds = [];
                this.applySelectionRing();
            }
            e.preventDefault();
            e.stopPropagation();
        }, { signal: this.cardEvents.signal });
        this.syncSelectionFromHost();
        if (focusedKey != null) {
            const focused = this.cardKeys.indexOf(focusedKey);
            if (focused >= 0) this.cardEls[focused].focus({ preventScroll: true });
        }
    }

    /** Everything the tile renderers need from the visual, built once per
     *  render. The helpers are the Card grid's own (formatValue,
     *  formatExplicit, formatChange, applyTypography, targetBand), reached
     *  through this object so renderCard is never called with altered state. */
    private tileCtx(theme: Theme, codex: ResolvedCodexTheme): TileCtx {
        const t = this.formattingSettings.tileMap;
        const hc = this.isHighContrast;
        const surf = surfaceTokens(theme);
        const dir = String(t?.directionLogic?.value?.value ?? "neutral");
        // The per-cell border, resolved exactly as renderCard resolves it.
        const cellBorder = this.cellBorderPaint;
        const cellBorderHex = this.formattingSettings.cellBorder?.color.value?.value ?? "";
        const cellChrome = this.guardChrome(cellBorderHex, surf.border, codex, cellBorderHex.toLowerCase() === BORDER_DEFAULT_HEX);
        const borderColor = hc ? this.hcForeground
            : !cellBorder ? this.defaultCellEdge(surf.border)
            : cellChrome === cellBorderHex ? cellBorder.colorCss
            : cellChrome;
        const ink = this.wallInk(surfaceTokens("light").text);
        return {
            theme, markTheme: this.markTheme, codex, hc, fg: this.hcForeground, bg: this.hcBackground,
            s: this.formattingSettings,
            style: tileStyleOf(t),
            showTrend: t?.showTrend?.value !== false,
            direction: (dir === "upIsGood" || dir === "downIsGood" ? dir : "neutral") as TileDirection,
            highlightActive: this.highlightActive,
            guardInk: (userHex, modeDefaultHex, isDefault, surfaceHex) => this.guardInk(userHex, modeDefaultHex, codex, isDefault, surfaceHex),
            markInk: (hex, behind) => this.markInk(hex, behind),
            floorChrome: (token, behind) => this.floorChrome(token, behind),
            pageHex: this.wallSurfaceHex,
            wallInk: ink,
            wallMuted: mutedInk(ink, this.wallSurfaceHex),
            border: { width: cellBorder ? cellBorder.width : (hc ? 2 : 1), hcWidth: cellBorder ? cellBorder.width : 2, color: borderColor, radius: cellBorder ? cellBorder.radius : null },
            gap: this.formattingSettings.layout.cardGap.value ?? 14,
            inset: !!this.contentInset,
            locale: this.host?.locale,
            text: (key, vars) => this.tileText(key, vars),
            formatModel: (n, format) => this.formatValue(n, format),
            formatExplicit: (n, type) => this.formatExplicit(n, type),
            formatChangeBound: (cv, format) => this.formatChange(cv, format),
            valueFormatType: () => this.valueFormatType(),
            applyTypography: (el, style, weights) => this.applyTypography(el, style, weights),
            targetBand: (reading, target, direction) => this.targetBand(reading, target, direction),
            selectionId: (columns, row) => {
                let b = this.host.createSelectionIdBuilder();
                for (const c of columns) b = b.withCategory(c, row);
                return b.createSelectionId();
            },
            keyOf: id => this.keyOf(id),
            wire: (el, w) => this.wireTile(el, w),
        };
    }

    /** Registers a tile in the per-cell registers (so the context-menu
     *  resolver and the root click work unchanged) and wires pointer,
     *  keyboard and tooltip behaviour. Points are not separately selectable:
     *  clicks, Enter and Space select the REGION. */
    private wireTile(el: HTMLDivElement, w: TileWire): void {
        this.cardEls.push(el);
        this.cardIds.push(w.regionId);
        this.cardKeys.push(this.keyOf(w.regionId));
        this.cardBaseBorder.push(w.baseBorder);
        this.cardBaseShadow.push(w.baseShadow);
        this.tileDim.push(w.dim);
        const signal = this.cardEvents.signal;
        const selectionComplete = (ids: ISelectionId[]) => {
            if (!signal.aborted) this.setSelectedKeys(ids);
        };
        let cur = w.endTip;
        const show = (i: number, x: number, y: number) => {
            const tip = w.tip(i);
            if (!tip) return;
            this.tileTipOpen = true;
            this.tooltipService.show({ coordinates: [x, y], isTouchEvent: false, dataItems: tip.items, identities: tip.identities });
        };
        const hide = () => {
            this.tileTipOpen = false;
            this.tooltipService.hide({ isTouchEvent: false, immediately: false });
        };
        const centre = (): [number, number] => {
            const rect = el.getBoundingClientRect();
            return [rect.left + rect.width / 2, rect.top + rect.height / 2];
        };
        el.tabIndex = 0;
        el.setAttribute("role", "button");
        el.setAttribute("aria-label", w.ariaLabel);
        el.style.outlineColor = w.focusRing;
        el.style.setProperty("--kw-ring", w.focusRing);
        el.addEventListener("keydown", (e: KeyboardEvent) => {
            const key = e.key;
            if (key === "Enter" || key === " " || key === "Spacebar") {
                e.preventDefault();
                e.stopPropagation();
                this.selectionManager.select(w.regionId, e.ctrlKey || e.metaKey || e.shiftKey).then(selectionComplete);
            } else if (key === "ContextMenu" || (e.shiftKey && key === "F10")) {
                e.preventDefault();
                e.stopPropagation();
                const [x, y] = centre();
                this.selectionManager.showContextMenu(w.regionId, { x, y });
            } else if (w.tipCount > 1 && (key === "ArrowLeft" || key === "ArrowRight" || key === "Home" || key === "End")) {
                // Step the tooltip through the periods; consumed only when the
                // tile has more than one point.
                e.preventDefault();
                e.stopPropagation();
                cur = key === "Home" ? 0 : key === "End" ? w.tipCount - 1
                    : key === "ArrowLeft" ? Math.max(0, cur - 1) : Math.min(w.tipCount - 1, cur + 1);
                const [x, y] = centre();
                show(cur, x, y);
            }
        }, { signal });
        el.addEventListener("focus", () => {
            cur = w.endTip;
            const [x, y] = centre();
            show(cur, x, y);
        }, { signal });
        el.addEventListener("blur", hide, { signal });
        el.addEventListener("mousemove", (e: MouseEvent) => {
            let i = w.endTip;
            if (w.trend && w.tipCount > 1) {
                const r = w.trend.getBoundingClientRect();
                if (r.width > 0 && e.clientY >= r.top - 6 && e.clientY <= r.bottom + 6) {
                    const f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
                    if (w.tipSlots > 0) {
                        // C: the slot under the pointer, or nothing over an empty slot (#1138 S7).
                        const n = w.tipSlots;
                        const centre = (Math.min(n - 1, Math.floor(f * n)) + 0.5) / n;
                        i = w.tipX.findIndex(x => x >= 0 && Math.abs(x - centre) < 1e-9);
                        if (i < 0) { if (this.tileTipOpen) hide(); return; }
                    } else {
                        let best = Infinity;
                        // x < 0: the observation draws nothing; never picked.
                        w.tipX.forEach((x, k) => { if (x < 0) return; const d = Math.abs(x - f); if (d < best) { best = d; i = k; } });
                    }
                }
            }
            show(i, e.clientX, e.clientY);
        }, { signal });
        el.addEventListener("mouseleave", hide, { signal });
        el.addEventListener("click", (e: MouseEvent) => {
            this.selectionManager.select(w.regionId, e.ctrlKey || e.metaKey || e.shiftKey).then(selectionComplete);
            e.stopPropagation();
        }, { signal });
    }

    /** The tile-mode selection ring, reached only through applySelectionRing's
     *  early branch while tileMapActive. */
    private applyTileRing(): void {
        const codex = this.codex;
        const theme: Theme = codex ? codex.theme : "light";
        const hc = this.isHighContrast;
        const accToken = accentToken(theme);
        const acc = hc ? this.hcForeground : codex ? neonColorFor(accToken, codex) : accToken;
        const ringGlow = codex?.neon ? codex.glow : 70;
        const sel = this.cardEls.map((_el, i) => this.heldAt(i));
        const any = sel.some(x => x);
        this.cardEls.forEach((el, i) => {
            if (!el) return;
            const on = sel[i];
            const base = this.cardBaseShadow[i] ?? "";
            const dimmed = !!this.tileDim[i] || (!this.highlightActive && any && !on);
            if (hc) {
                // High contrast: never opacity. Selection is a 3px foreground
                // outline; a dimmed tile gets a dashed inner outline.
                el.style.outline = on ? `3px solid ${this.hcForeground}` : "";
                el.style.outlineOffset = on ? "2px" : "";
                el.classList.toggle("kw-tile-dim", dimmed && !on);
            } else {
                el.style.boxShadow = on
                    ? `0 0 0 1px ${acc}${theme === "dark" ? `, 0 0 14px ${toRgba(acc, ringGlow)}` : ""}${base ? `, ${base}` : ""}`
                    : base;
                el.style.borderColor = on ? acc : (this.cardBaseBorder[i] ?? "");
                if (!this.highlightActive) el.style.opacity = any && !on ? "0.55" : "1";
            }
            el.setAttribute("aria-pressed", on ? "true" : "false");
        });
    }

    // ─── Title / landing ───────────────────────────────────────

    /** Every author TEXT ink (title, card label, headline, subtitle; Card grid and Geographic tiles) goes through
     *  the shared forcedInk (owner rule 2026-11-23, registered SW-forced-text-ink): Automatic paints it as set; a
     *  forced Light / Dark / Neon keeps it while it reads at 4.5:1 on the mode surface, else the mode ink. 6b39904
     *  returned a set colour verbatim, so #101018 on forced Dark stayed dark on dark. A colour name or any CSS form
     *  is judged by its #rrggbb (the guard reads hex only and took a name for black); when it is kept it is painted
     *  exactly as set. Card fills, accents, status dots and borders do not come through here. Callers keep high
     *  contrast ahead of this. */
    private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean, surfaceHex?: string): string {
        if (isDefault) return forcedInk(userHex, modeDefaultHex, codex, true);
        const judged = cssColourHex(userHex) ?? userHex;
        const ink = forcedInk(judged, modeDefaultHex, codex, false, surfaceHex ?? codex.surfaceHex);
        return ink === judged ? userHex : ink;
    }

    /** A set Card Border / Visual Border colour goes through the shared forcedChrome (owner rule 2026-11-23, the
     *  chrome half of SW-forced-text-ink): Automatic paints it as set; a forced Light / Dark / Neon keeps it while it
     *  separates from the mode surface at 1.3:1, else the mode's border token. 6b39904 returned a set colour
     *  verbatim, so #14142e on forced Dark drew a border that vanished into the surface. A colour name is judged by
     *  its #rrggbb and, when kept, painted exactly as set. */
    private guardChrome(userHex: string, modeTokenHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string {
        if (isDefault) return forcedChrome(userHex, modeTokenHex, codex, true);
        const judged = cssColourHex(userHex) ?? userHex;
        const chrome = forcedChrome(judged, modeTokenHex, codex, false);
        return chrome === judged ? userHex : chrome;
    }

    /** The default cell / tile edge (no Card Border set). Fill on: the theme's rgba wash, as before. Fill off the
     *  cells sit on the bare page, where the wash can vanish (the Now vs Then lesson: 1.22:1 here at f9ad9b6), so
     *  the wash is judged as it composites over the page and, under the suite's 1.3:1 chrome floor, replaced by
     *  the page mixed toward the wall ink until it reaches 1.35:1. */
    private defaultCellEdge(token: string): string {
        return this.floorChrome(token, this.wallSurfaceHex);
    }

    /** The same 1.3:1 chrome floor against any backdrop (`page`): the bare page for a cell edge, the cell for
     *  an unlit strip segment. Fill on: the token, as before. */
    private floorChrome(token: string, page: string): string {
        if (!this.fillOff || this.isHighContrast) return token;
        const wash = /^rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$/.exec(token);
        const seen = wash ? compositeOver("#" + [wash[1], wash[2], wash[3]].map(v => Number(v).toString(16).padStart(2, "0")).join(""),
            (1 - Number(wash[4])) * 100, page) : token;
        if (contrastRatio(seen, page) >= 1.3) return token;
        const ink = this.wallInk(surfaceTokens("light").text);
        let edge = token;
        for (let t = 0.1; t <= 1.001; t += 0.05) {
            edge = mix(page, ink, t);
            if (contrastRatio(edge, page) >= 1.35) break;
        }
        return edge;
    }

    /** A DEFAULT mark colour (accent, band, direction, flare default) with the fill off: held at >= 3:1 against
     *  everything in `behind`, same hue (src/markContrast.ts). Fill on, high contrast, or a user-set Flare Colour:
     *  the colour as given. User-set colours never reach this (custom signature colour, fx rules). */
    private markInk(hex: string, behind: string[]): string {
        if (!this.fillOff || this.isHighContrast) return hex;
        if (this.userFlareHex && hex.toLowerCase() === this.userFlareHex) return hex;
        return holdMarkContrast(hex, behind);
    }

    private wallInk(darkInk: string): string {
        // Fill off: the host's own foreground on its own page, when it reads (>= 4.5:1), as Automatic would.
        if (this.fillOff && !this.isHighContrast && /^#[0-9a-f]{6}$/i.test(this.paletteFg)
            && contrastRatio(this.paletteFg, this.wallSurfaceHex) >= 4.5) return this.paletteFg;
        const ink = contrastInk(this.wallSurfaceHex, darkInk, surfaceTokens("dark").text);
        return contrastRatio(ink, this.wallSurfaceHex) >= 4.5
            ? ink : contrastInk(this.wallSurfaceHex, "#000000", "#ffffff");
    }

    private renderTitle(theme: Theme, codex: ResolvedCodexTheme): void {
        const t = this.formattingSettings.titleSettings;
        if (!t?.showTitle?.value || !t?.titleText?.value) return;
        const el = document.createElement("div");
        el.className = "codex-visual-title";
        el.textContent = t.titleText.value;
        if (t.titleFontFamily?.value) el.style.fontFamily = t.titleFontFamily.value;
        if (t.titleFontSize?.value) el.style.fontSize = `${t.titleFontSize.value}px`;
        el.style.fontWeight = t.titleBold?.value ? "700" : "400";
        el.style.fontStyle = t.titleItalic?.value ? "italic" : "normal";
        el.style.textDecoration = t.titleUnderline?.value ? "underline" : "none";
        el.style.textAlign = textAlignFor(t.titleAlign?.value as string);
        // Only the UNTOUCHED swatch adapts — a title colour the user actually
        // set is a deliberate choice and is handed through unchanged. The
        // surface judged is the COMPOSITED one, not the stored fill, and the
        // ink is the higher-contrast of the two candidates rather than a
        // luminance bucket (NEXUS cycle-08 §7).
        // A FORCED Codex mode extends that rule through the ONE suite guard
        // (#819 rule 3): the wall surface is now the Codex one, so an untouched
        // swatch takes the adapted ink, and a title colour the user DID set is
        // kept while it still reads ≥ 4.5:1 on that surface — only an
        // illegible one is flipped. forcedInk judges against codex.surfaceHex,
        // which IS this.wallSurfaceHex whenever a mode is forced.
        const set = t.titleColor?.value?.value;
        const titleIsDefault = !set || String(set).toLowerCase() === TITLE_DEFAULT_INK;
        const c = this.guardInk(String(set ?? ""), this.wallInk(TITLE_DEFAULT_INK), codex, titleIsDefault);
        el.style.color = this.isHighContrast ? this.hcForeground : (c || "");
        this.rootDiv.appendChild(el);
    }

    // Landing state — fills the body so right-click reaches our DOM
    // regardless of which region the cert reviewer hits.
    private renderEmpty(theme: Theme): void {
        // The landing prompt is wall-level text on the wall's own backing, so
        // it takes the same composited decision the title does (§7). There are
        // no cells here, so no cell-surface decision is affected.
        const ink = this.wallInk(surfaceTokens("light").text);
        const wrap = document.createElement("div");
        wrap.className = "codex-visual-empty";
        const h = document.createElement("div");
        h.className = "codex-visual-empty-title";
        h.style.color = this.isHighContrast ? this.hcForeground : ink;
        h.textContent = "Codex KPI Wall";
        const p = document.createElement("div");
        p.className = "codex-visual-empty-body";
        p.style.color = this.isHighContrast ? this.hcForeground : mutedInk(ink, this.wallSurfaceHex);
        p.textContent = "Add a Card label and a Value measure. Optional: Target (drives the band colour, delta pill and target strip) and Sort order.";
        wrap.appendChild(h);
        wrap.appendChild(p);
        (this.padHost ?? this.rootDiv).appendChild(wrap);
    }

    private formatValue(n: number, format: string | null): string {
        if (n == null || !isFinite(n)) return String(n ?? "");
        // Optional `#` digits are honoured: a single derived count used as both
        // min and max rendered `0.##` 12.34 as "12" (NEXUS cycle-02 F3).
        // The HOST LOCALE is passed too — it was omitted, so grouping and the
        // decimal separator were the JS engine default rather than the
        // report's, which is the other half of "complete model-format
        // handling" (NEXUS cycle-08 §5). KPI Card already passes it.
        return formatModelNumber(n, format, this.host?.locale);
    }

    public getFormattingModel(): powerbi.visuals.FormattingModel {
        this.formattingSettings.codexTheme.reveal();
        applyTileMapVisibility(this.formattingSettings);
        this.nameContentPadding();
        return this.formattingSettingsService.buildFormattingModel(this.formattingSettings);
    }

    /** The Content padding card's names come from resources (with the
     *  capabilities text as the fallback when a key is missing). */
    private nameContentPadding(): void {
        const card = this.formattingSettings?.contentPadding;
        if (!card) return;
        if (!this.localization) this.localization = this.host.createLocalizationManager();
        const loc = this.localization;
        const name = (key: string, fallback: string): string => {
            const v = loc.getDisplayName(key);
            return v && v !== key ? v : fallback;
        };
        card.displayName = name("ContentPadding_Card", "Content padding");
        card.show.displayName = card.displayName;
        card.top.displayName = name("ContentPadding_Top", "Top");
        card.right.displayName = name("ContentPadding_Right", "Right");
        card.bottom.displayName = name("ContentPadding_Bottom", "Bottom");
        card.left.displayName = name("ContentPadding_Left", "Left");
    }

    /** Hides the host tooltip only when a tile opened it; idle redraws make no host call. */
    private dismissTileTip(): void {
        if (!this.tileTipOpen) return;
        this.tileTipOpen = false;
        this.tooltipService.hide({ isTouchEvent: false, immediately: true });
    }

    public destroy(): void {
        // Drop the in-flight licence check FIRST: its redraw callback replays
        // update() against a torn-down target otherwise (NEXUS lifecycle finding).
        this.licenseGate.dispose();
        this.disposed = true;
        this.cardEvents.abort();

        // Unregister the listeners this visual OWNS, using the same function
        // objects it registered — an inline arrow is unremovable, which is why
        // a destroyed wall still answered a right-click on the root and a
        // background click still reached the selection manager. Guarded because
        // destroy() must not throw whatever state the host is in.
        try {
            this.target?.removeEventListener("contextmenu", this.onContextMenu);
            this.rootDiv?.removeEventListener("click", this.onRootClick);
        } catch { /* nothing left to unregister */ }

        // Drop the caches those callbacks read, so nothing can replay a render
        // or attribute a stale identity, and retract any tooltip open at the
        // moment of teardown.
        this.lastUpdateOptions = null;
        this.cardEls = [];
        this.cardIds = [];
        this.cardKeys = [];
        this.cardBaseBorder = [];
        this.selectedIds = [];
        this.selectedIdx.clear();
        try {
            this.tooltipService?.hide({ isTouchEvent: false, immediately: true });
        } catch { /* host service already gone */ }

        // destroy() removed the cells but left the two outer signature elements
        // attached to the host element (NEXUS cycle-08 §10, receipt
        // `afterDestroy.signatures: 2`). The signature handle owns them.
        try {
            this.cornerSignature?.destroy();
        } catch { /* already detached */ }
        this.cornerSignature = null;

        while (this.rootDiv && this.rootDiv.firstChild) this.rootDiv.removeChild(this.rootDiv.firstChild);
        this.rootDiv?.remove();
        this.rootDiv = null;
        this.target = null;
    }
}
