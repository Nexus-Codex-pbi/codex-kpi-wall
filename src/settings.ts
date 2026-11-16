"use strict";

import powerbi from "powerbi-visuals-api";
import { formattingSettings } from "powerbi-visuals-utils-formattingmodel";

import FormattingSettingsCard = formattingSettings.SimpleCard;
import FormattingSettingsSlice = formattingSettings.Slice;
import FormattingSettingsModel = formattingSettings.Model;

import { BackgroundSettings } from "./shared/backgroundSettings";
import { LicenceSettings } from "./shared/licenceSettings";
import { CodexThemeSettings } from "./shared/codexThemeSettings";
import { BorderSettings } from "./shared/borderSettings";
import { CardSignatureSettings } from "./shared/cardSignatureSettings";
import { alignSlice } from "./shared/textFormatting";

const ConstantOrRule = powerbi.VisualEnumerationInstanceKinds.ConstantOrRule;

export function textAlignFor(v: string | undefined): string {
    return v === "center" || v === "right" ? v : "left";
}

/** Horizontal placement for a flex child, expressed as auto margins — the same
 *  idiom KPI Card uses for its label/pill/subtitle rows. */
export function marginsFor(v: string | undefined): { left: string; right: string } {
    return {
        left: v === "left" || v === undefined ? "0" : "auto",
        right: v === "center" ? "auto" : "0",
    };
}

class TitleSettingsCard extends FormattingSettingsCard {
    showTitle = new formattingSettings.ToggleSwitch({ name: "showTitle", displayName: "Show Title", value: false });
    titleText = new formattingSettings.TextInput({ name: "titleText", displayName: "Title Text", placeholder: "Visual title", value: "" });
    titleFontFamily = new formattingSettings.FontPicker({ name: "titleFontFamily", displayName: "Font Family", value: "Segoe UI, sans-serif" });
    titleFontSize = new formattingSettings.NumUpDown({ name: "titleFontSize", displayName: "Font Size", value: 14 });
    titleBold = new formattingSettings.ToggleSwitch({ name: "titleBold", displayName: "Bold", value: true });
    titleItalic = new formattingSettings.ToggleSwitch({ name: "titleItalic", displayName: "Italic", value: false });
    titleUnderline = new formattingSettings.ToggleSwitch({ name: "titleUnderline", displayName: "Underline", value: false });
    titleFont = new formattingSettings.FontControl({
        name: "titleFont", displayName: "Font",
        fontFamily: this.titleFontFamily, fontSize: this.titleFontSize,
        bold: this.titleBold, italic: this.titleItalic, underline: this.titleUnderline
    });
    titleAlign = new formattingSettings.AlignmentGroup({
        name: "titleAlign", displayName: "Alignment",
        mode: powerbi.visuals.AlignmentGroupMode.Horizonal, value: "left"
    });
    titleColor = new formattingSettings.ColorPicker({
        name: "titleColor", displayName: "Font Color",
        value: { value: "#1a1a2e" }, instanceKind: ConstantOrRule
    });
    name = "titleSettings"; displayName = "Visual Title";
    slices: FormattingSettingsSlice[] = [this.showTitle, this.titleText, this.titleFont, this.titleAlign, this.titleColor];
}

class KpiWallCard extends FormattingSettingsCard {
    accentStyle = new formattingSettings.ItemDropdown({
        name: "accentStyle", displayName: "Accent style",
        items: [
            { displayName: "Flat bar", value: "flatBar" },
            { displayName: "Glass tube", value: "glassTube" },
            { displayName: "Corner bracket", value: "cornerBracket" },
        ],
        value: { displayName: "Corner bracket", value: "cornerBracket" },
    });
    corners = new formattingSettings.ItemDropdown({
        name: "corners", displayName: "Corners",
        items: [
            { displayName: "One corner", value: "one" },
            { displayName: "Two corners", value: "two" },
        ],
        value: { displayName: "Two corners", value: "two" },
    });
    showDot = new formattingSettings.ToggleSwitch({ name: "showDot", displayName: "Status dot", value: true });
    showPill = new formattingSettings.ToggleSwitch({ name: "showPill", displayName: "Delta pill", value: true });
    showSub = new formattingSettings.ToggleSwitch({ name: "showSub", displayName: "Target line", value: true });
    showStrip = new formattingSettings.ToggleSwitch({ name: "showStrip", displayName: "Target strip", value: true });
    // WALL vs CELL signature (NEXUS cycle-08 parity gap 7): turning off the
    // outer Card Signature never turned off each cell's own accent, and there
    // was no control that did. This is the CELL one; "Card Signature > Show"
    // remains the wall's own outer signature. Default true = today's render.
    showAccent = new formattingSettings.ToggleSwitch({
        name: "showAccent", displayName: "Cell accent",
        description: "The accent on each card. The wall's own outer signature is the separate Card Signature card.",
        value: true,
    });
    name = "kpiWall"; displayName = "KPI Wall";
    slices: FormattingSettingsSlice[] = [
        this.accentStyle, this.corners, this.showAccent,
        this.showDot, this.showPill, this.showSub, this.showStrip,
    ];
}

class LayoutCard extends FormattingSettingsCard {
    columnsMode = new formattingSettings.ItemDropdown({
        name: "columnsMode", displayName: "Columns",
        items: [
            { displayName: "Auto-fit", value: "auto" },
            { displayName: "1", value: "1" }, { displayName: "2", value: "2" },
            { displayName: "3", value: "3" }, { displayName: "4", value: "4" },
            { displayName: "5", value: "5" }, { displayName: "6", value: "6" },
        ],
        value: { displayName: "Auto-fit", value: "auto" },
    });
    minCardWidth = new formattingSettings.NumUpDown({
        name: "minCardWidth", displayName: "Min card width", value: 240,
        options: {
            minValue: { type: powerbi.visuals.ValidatorType.Min, value: 120 },
            maxValue: { type: powerbi.visuals.ValidatorType.Max, value: 600 },
        },
    });
    cardGap = new formattingSettings.NumUpDown({
        name: "cardGap", displayName: "Gap", value: 14,
        options: {
            minValue: { type: powerbi.visuals.ValidatorType.Min, value: 0 },
            maxValue: { type: powerbi.visuals.ValidatorType.Max, value: 60 },
        },
    });
    name = "layout"; displayName = "Layout";
    slices: FormattingSettingsSlice[] = [this.columnsMode, this.minCardWidth, this.cardGap];
}

// ─── Tile map (Geographic tiles, #1138) ─────────────────────────────────────
// ADDITIVE. Layout defaults to "grid" (Card grid), so a saved report that
// persists no tileMap object, or any mode other than exactly "tileMap", is the
// existing wall. Every other slice is shown only in Geographic tiles mode; the
// values it holds are preserved while hidden (visibility only, never a write).
export class TileMapCard extends FormattingSettingsCard {
    mode = new formattingSettings.ItemDropdown({
        // Display name only (#1138 W3): the Layout card (Columns, Min card
        // width, Gap) already uses "Layout". Property name "mode" unchanged.
        name: "mode", displayName: "Display as",
        items: [
            { displayName: "Card grid", value: "grid" },
            { displayName: "Geographic tiles", value: "tileMap" },
        ],
        value: { displayName: "Card grid", value: "grid" },
    });
    style = new formattingSettings.ItemDropdown({
        name: "style", displayName: "Style",
        items: [
            { displayName: "Signed trend tiles", value: "signedTrend" },
            { displayName: "Wall cards in place", value: "wallCards" },
            { displayName: "Shared-scale columns", value: "sharedColumns" },
        ],
        value: { displayName: "Signed trend tiles", value: "signedTrend" },
    });
    country = new formattingSettings.ItemDropdown({
        name: "country", displayName: "Country layout",
        items: [{ displayName: "Australia", value: "AU" }],
        value: { displayName: "Australia", value: "AU" },
    });
    showTrend = new formattingSettings.ToggleSwitch({ name: "showTrend", displayName: "Show trend", value: true });
    directionLogic = new formattingSettings.ItemDropdown({
        name: "directionLogic", displayName: "Direction logic (card and column styles)",
        items: [
            { displayName: "Neutral", value: "neutral" },
            { displayName: "Up is Good", value: "upIsGood" },
            { displayName: "Down is Good", value: "downIsGood" },
        ],
        value: { displayName: "Neutral", value: "neutral" },
    });
    changeSource = new formattingSettings.ItemDropdown({
        name: "changeSource", displayName: "Change source (card style)",
        items: [
            { displayName: "Change Value or previous period", value: "boundOrPrevious" },
            { displayName: "Change Value only", value: "boundOnly" },
        ],
        value: { displayName: "Change Value or previous period", value: "boundOrPrevious" },
    });
    name = "tileMap"; displayName = "Tile map";
    slices: FormattingSettingsSlice[] = [
        this.mode, this.style, this.country, this.showTrend, this.directionLogic, this.changeSource,
    ];
}

// ─── Content padding (#1147 padding round) ──────────────────────────────────
// ADDITIVE. The header toggle is the sentinel: off (the default, and every
// saved report from before this card) means AUTOMATIC, today's spacing in each
// mode and size, drawn by exactly the code that drew it before; on means the
// four numbers below inset the content, replacing the outer gutters the modes
// draw themselves. The visual's root stays edge to edge (Policy 1180.2.5):
// the inset is an inner wrapper's padding, so a right-click or click in the
// padding strip lands on the wrapper and bubbles to the existing handlers.
export const CONTENT_PADDING_DEFAULT = 14;
export const CONTENT_PADDING_MAX = 64;
const paddingSide = (name: string, displayName: string) => new formattingSettings.NumUpDown({
    name, displayName, value: CONTENT_PADDING_DEFAULT,
    options: {
        minValue: { type: powerbi.visuals.ValidatorType.Min, value: 0 },
        maxValue: { type: powerbi.visuals.ValidatorType.Max, value: CONTENT_PADDING_MAX },
    },
});
export class ContentPaddingCard extends FormattingSettingsCard {
    show = new formattingSettings.ToggleSwitch({ name: "show", displayName: "Content padding", value: false });
    top = paddingSide("top", "Top");
    right = paddingSide("right", "Right");
    bottom = paddingSide("bottom", "Bottom");
    left = paddingSide("left", "Left");
    topLevelSlice = this.show;
    name = "contentPadding"; displayName = "Content padding";
    slices: FormattingSettingsSlice[] = [this.top, this.right, this.bottom, this.left];
}

export interface ContentInset { top: number; right: number; bottom: number; left: number }

/** One side, clamped: a finite number rounds into 0..64; -Infinity is 0 and
 *  +Infinity 64; anything else (NaN, text, null, a missing value) is the
 *  card's default. Never throws. */
export function paddingValue(v: unknown): number {
    const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN;
    if (n === Infinity) return CONTENT_PADDING_MAX;
    if (n === -Infinity) return 0;
    if (!Number.isFinite(n)) return CONTENT_PADDING_DEFAULT;
    return Math.min(CONTENT_PADDING_MAX, Math.max(0, Math.round(n)));
}

/** null = automatic (toggle off or card absent): the caller draws exactly what
 *  it drew before. Only the exact boolean true turns the inset on. */
export function contentInsetOf(card: ContentPaddingCard | undefined): ContentInset | null {
    if (!card || card.show?.value !== true) return null;
    return {
        top: paddingValue(card.top?.value), right: paddingValue(card.right?.value),
        bottom: paddingValue(card.bottom?.value), left: paddingValue(card.left?.value),
    };
}

/** The three tile styles. A string union, never an enum (cert rule for new code). */
export type TileStyle = "signedTrend" | "wallCards" | "sharedColumns";

/** True only for the exact persisted value "tileMap"; absent, "grid", unknown
 *  strings and numbers all mean Card grid. */
export function tileMapModeOn(card: TileMapCard | undefined): boolean {
    return card?.mode?.value?.value === "tileMap";
}

/** Unknown or missing style falls back to A (Signed trend), without rewriting
 *  the saved value. */
export function tileStyleOf(card: TileMapCard | undefined): TileStyle {
    const v = card?.style?.value?.value;
    return v === "wallCards" || v === "sharedColumns" ? v : "signedTrend";
}

class ValueStyleCard extends FormattingSettingsCard {
    fontFamily = new formattingSettings.FontPicker({ name: "fontFamily", displayName: "Font Family", value: "Segoe UI, sans-serif" });
    fontSize = new formattingSettings.NumUpDown({ name: "fontSize", displayName: "Font Size", description: "0 = automatic (board 42)", value: 0 });
    bold = new formattingSettings.ToggleSwitch({ name: "bold", displayName: "Bold", value: true });
    italic = new formattingSettings.ToggleSwitch({ name: "italic", displayName: "Italic", value: false });
    underline = new formattingSettings.ToggleSwitch({ name: "underline", displayName: "Underline", value: false });
    font = new formattingSettings.FontControl({
        name: "valueFont", displayName: "Font",
        fontFamily: this.fontFamily, fontSize: this.fontSize, bold: this.bold, italic: this.italic,
        underline: this.underline
    });
    color = new formattingSettings.ColorPicker({
        name: "color", displayName: "Color",
        description: "Blank = automatic (theme token)",
        value: { value: "" }, instanceKind: ConstantOrRule,
    });
    name = "valueStyle"; displayName = "Value";
    slices: FormattingSettingsSlice[] = [this.font, this.color];
}

class LabelStyleCard extends FormattingSettingsCard {
    fontFamily = new formattingSettings.FontPicker({ name: "fontFamily", displayName: "Font Family", value: "Segoe UI, sans-serif" });
    fontSize = new formattingSettings.NumUpDown({ name: "fontSize", displayName: "Font Size", description: "0 = automatic (board 10.5)", value: 0 });
    bold = new formattingSettings.ToggleSwitch({ name: "bold", displayName: "Bold", value: false });
    italic = new formattingSettings.ToggleSwitch({ name: "italic", displayName: "Italic", value: false });
    underline = new formattingSettings.ToggleSwitch({ name: "underline", displayName: "Underline", value: false });
    font = new formattingSettings.FontControl({
        name: "labelFont", displayName: "Font",
        fontFamily: this.fontFamily, fontSize: this.fontSize, bold: this.bold, italic: this.italic,
        underline: this.underline
    });
    color = new formattingSettings.ColorPicker({
        name: "color", displayName: "Color",
        description: "Blank = automatic (theme token)",
        value: { value: "" }, instanceKind: ConstantOrRule,
    });
    uppercase = new formattingSettings.ToggleSwitch({ name: "uppercase", displayName: "Uppercase", value: true });
    labelAlign = alignSlice("labelAlign", "left");
    name = "labelStyle"; displayName = "Label";
    slices: FormattingSettingsSlice[] = [this.font, this.color, this.uppercase, this.labelAlign];
}

// ─── Value Format (KPI Card parity, NEXUS cycle-08 parity gap 4) ────────────
// Wall coerces to a number and renders the measure's own model format, with no
// format-pane equivalent of Card's format type / precision / currency, and no
// text headline at all. These are ADDITIVE: "Model format" is the default and
// is the wall's existing behaviour verbatim, so no saved report moves.
// Typography stays on the Value card — this one owns FORMAT and alignment, so
// there are never two controls for one thing.
class ValueFormatCard extends FormattingSettingsCard {
    valueFormatType = new formattingSettings.ItemDropdown({
        name: "valueFormatType", displayName: "Format",
        description: "Model format uses the measure's own format string — the wall's existing behaviour.",
        items: [
            { displayName: "Model format", value: "auto" },
            { displayName: "Number", value: "number" },
            { displayName: "Percent", value: "percent" },
            { displayName: "Currency", value: "currency" },
            { displayName: "Text", value: "text" },
        ],
        value: { displayName: "Model format", value: "auto" },
    });
    currencySymbol = new formattingSettings.TextInput({
        name: "currencySymbol", displayName: "Currency Symbol", placeholder: "$", value: "$",
    });
    decimalPlaces = new formattingSettings.NumUpDown({
        name: "decimalPlaces", displayName: "Decimal Places", value: 0,
        options: {
            minValue: { type: powerbi.visuals.ValidatorType.Min, value: 0 },
            maxValue: { type: powerbi.visuals.ValidatorType.Max, value: 6 },
        },
    });
    valueAlign = alignSlice("valueAlign", "left");
    name = "valueFormat"; displayName = "Value Format";
    slices: FormattingSettingsSlice[] = [
        this.valueFormatType, this.currencySymbol, this.decimalPlaces, this.valueAlign,
    ];
}

// ─── Change Indicator (KPI Card parity, NEXUS cycle-08 parity gaps 1/2/6) ───
// The pill was ALWAYS value/target-1 under a fixed higher-is-better rule, so a
// cost, defect or elapsed-time KPI could not read a fall as good, and an
// independent prior-period comparison could not be shown at all. Direction
// Logic mirrors Card's property name and values exactly; "Up is Good" is the
// default and reproduces the existing band law.
class ChangeSettingsCard extends FormattingSettingsCard {
    changeDirection = new formattingSettings.ItemDropdown({
        name: "changeDirection", displayName: "Direction Logic",
        description: "Up is Good: above target / a rise is success. Down is Good: below target / a fall is success (cost, defects, elapsed time).",
        items: [
            { displayName: "Up is Good", value: "upIsGood" },
            { displayName: "Down is Good", value: "downIsGood" },
            { displayName: "Neutral", value: "neutral" },
        ],
        value: { displayName: "Up is Good", value: "upIsGood" },
    });
    fontFamily = new formattingSettings.FontPicker({ name: "fontFamily", displayName: "Font Family", value: "Segoe UI, sans-serif" });
    fontSize = new formattingSettings.NumUpDown({ name: "fontSize", displayName: "Font Size", description: "0 = automatic (board 12.5)", value: 0 });
    bold = new formattingSettings.ToggleSwitch({ name: "bold", displayName: "Bold", value: true });
    italic = new formattingSettings.ToggleSwitch({ name: "italic", displayName: "Italic", value: false });
    underline = new formattingSettings.ToggleSwitch({ name: "underline", displayName: "Underline", value: false });
    font = new formattingSettings.FontControl({
        name: "changeFont", displayName: "Font",
        fontFamily: this.fontFamily, fontSize: this.fontSize, bold: this.bold, italic: this.italic,
        underline: this.underline
    });
    changeAlign = alignSlice("changeAlign", "left");
    name = "changeSettings"; displayName = "Change Indicator";
    slices: FormattingSettingsSlice[] = [this.changeDirection, this.font, this.changeAlign];
}

// ─── Subtitle (KPI Card parity, NEXUS cycle-08 parity gap 6) ────────────────
// The cell's footer line ("vs/to target N", or the Change Label) had FIXED
// typography — a Card composition could not be reproduced by copying settings.
// Every default below is the current computed style, so nothing moves.
class SubtitleStyleCard extends FormattingSettingsCard {
    fontFamily = new formattingSettings.FontPicker({ name: "fontFamily", displayName: "Font Family", value: "Segoe UI, sans-serif" });
    fontSize = new formattingSettings.NumUpDown({ name: "fontSize", displayName: "Font Size", description: "0 = automatic (board 12.5)", value: 0 });
    bold = new formattingSettings.ToggleSwitch({ name: "bold", displayName: "Bold", value: false });
    italic = new formattingSettings.ToggleSwitch({ name: "italic", displayName: "Italic", value: false });
    underline = new formattingSettings.ToggleSwitch({ name: "underline", displayName: "Underline", value: false });
    font = new formattingSettings.FontControl({
        name: "subtitleFont", displayName: "Font",
        fontFamily: this.fontFamily, fontSize: this.fontSize, bold: this.bold, italic: this.italic,
        underline: this.underline
    });
    subtitleColor = new formattingSettings.ColorPicker({
        name: "subtitleColor", displayName: "Subtitle Colour",
        description: "Blank = automatic (theme token)",
        value: { value: "" }, instanceKind: ConstantOrRule,
    });
    subtitleAlign = alignSlice("subtitleAlign", "left");
    name = "subtitleStyle"; displayName = "Subtitle";
    slices: FormattingSettingsSlice[] = [this.font, this.subtitleColor, this.subtitleAlign];
}

// ─── Card Border (NEXUS cycle-08 parity gap 7) ─────────────────────────────
// Neil, 2026-09-10: "border isn't per card but the whole block of cards, we
// need both". The shared Border card paints the OUTSIDE of the wall; this one
// paints EACH card. Same five properties, same shared resolver — only the
// object name and the pane label differ. OFF by default, so an untouched
// report keeps the theme-token cell border and the 10px stylesheet radius.
/** Keep report colours (suite roll 261116-fxb): the shared Codex Theme card extended in this repo, not in
 *  src/shared. A conditional-formatting rule result and a static swatch arrive on the same metadata.objects field,
 *  so the forced-mode guards (forcedInk, forcedChrome) cannot exempt a rule on their own; this opt-in keeps every
 *  colour the report set. Shown only when a mode is forced (the guards do nothing in Automatic). Absent or false =
 *  today's guards. */
/** Suite roll 261116-fxb: the shared Background card plus a top-level Show Background toggle (default on = today).
 *  Extended here so src/shared stays untouched. Off: no Background fill and no Codex surface in any mode; the
 *  wall inks against the host page the way Automatic does. */
export class KwBackgroundSettings extends BackgroundSettings {
    show = new formattingSettings.ToggleSwitch({
        name: "show",
        displayName: "Show Background",
        value: true
    });
    topLevelSlice = this.show;
}

export class KwCodexThemeSettings extends CodexThemeSettings {
    keepReportColours = new formattingSettings.ToggleSwitch({
        name: "keepReportColours",
        displayName: "Keep report colours",
        description: "In Dark, Light and Neon modes, keep every colour set in this report (including conditional formatting) instead of replacing low-contrast ones",
        value: false,
    });

    slices: FormattingSettingsSlice[] = [
        this.mode,
        this.surfaceTransparency,
        this.keepReportColours,
        this.neon,
        this.neonColor,
        this.neonScope,
        this.glowStrength,
    ];

    reveal(): void {
        super.reveal();
        this.keepReportColours.visible = this.currentMode() !== "auto";
    }

    /** True when an explicitly set colour must be kept under a forced mode. */
    keepsReportColours(): boolean {
        return this.currentMode() !== "auto" && this.keepReportColours.value === true;
    }
}

class CellBorderSettings extends BorderSettings {
    name = "cellBorder";
    displayName = "Card Border";
}

export class VisualFormattingSettingsModel extends FormattingSettingsModel {
    kpiWall = new KpiWallCard();
    layout = new LayoutCard();
    valueStyle = new ValueStyleCard();
    valueFormat = new ValueFormatCard();
    labelStyle = new LabelStyleCard();
    changeSettings = new ChangeSettingsCard();
    subtitleStyle = new SubtitleStyleCard();
    titleSettings = new TitleSettingsCard();
    background = new KwBackgroundSettings();
    codexTheme = new KwCodexThemeSettings();
    cardSignature = new CardSignatureSettings();
    cellBorder = new CellBorderSettings();
    visualBorder = new BorderSettings();

    licence = new LicenceSettings();
    tileMap = new TileMapCard();
    contentPadding = new ContentPaddingCard();

    cards = [
        this.kpiWall, this.layout, this.tileMap, this.contentPadding,
        this.valueStyle, this.valueFormat, this.labelStyle,
        this.changeSettings, this.subtitleStyle,
        this.titleSettings, this.background, this.codexTheme, this.cardSignature,
        this.cellBorder, this.visualBorder,

        this.licence
    ];
}

type Visibility = { visible?: boolean };
/** The visibility each managed control had BEFORE tile mode ever touched it,
 *  so Card grid restores exactly that (undefined for every legacy control) and
 *  the pane is byte-identical to main. Keyed by object, so a fresh model from
 *  the next update starts clean. */
const originalVisibility = new WeakMap<Visibility, boolean | undefined>();
function setShown(target: Visibility, shown: boolean): void {
    if (!originalVisibility.has(target)) originalVisibility.set(target, target.visible);
    target.visible = shown ? originalVisibility.get(target) : false;
}

/** Per-mode and per-style pane visibility (plan Decisions table). Recomputed
 *  from the CURRENT mode on every getFormattingModel call, so nothing sticks:
 *  Card grid hides nothing new; Geographic tiles hides what the active style
 *  does not honour. Values are never written. */
export function applyTileMapVisibility(m: VisualFormattingSettingsModel): void {
    const t = m.tileMap;
    const on = tileMapModeOn(t);
    const style = tileStyleOf(t);
    const a = on && style === "signedTrend";
    const b = on && style === "wallCards";
    const c = on && style === "sharedColumns";
    // Tile map card: Layout always; the rest only in Geographic tiles mode.
    setShown(t.style, on);
    setShown(t.country, on);
    setShown(t.showTrend, on && !c);
    setShown(t.directionLogic, b || c);
    setShown(t.changeSource, b);
    // Layout: Columns and Min card width have no meaning on a fixed map; Gap is the tile gap.
    setShown(m.layout.columnsMode, !on);
    setShown(m.layout.minCardWidth, !on);
    // KPI Wall card (accent, corners, cell accent, dot, pill, target line, strip): B only.
    setShown(m.kpiWall, !on || b);
    // Change Indicator: its Direction Logic is replaced by tileMap.directionLogic in every
    // style; its font/alignment drive B's pill only, so the whole card hides in A and C.
    setShown(m.changeSettings, !on || b);
    setShown(m.changeSettings.changeDirection, !on);
    // Subtitle (the target line): B only.
    setShown(m.subtitleStyle, !on || b);
}
