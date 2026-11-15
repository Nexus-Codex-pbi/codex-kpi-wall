"use strict";

/* ─── Bundled tile layouts for Geographic tiles (#1138) ──────────────────────
 * A hand-authored data table: no external source, no geocoding, no network.
 * Positions are (column, row) on an equal-tile grid, taken from the approved
 * drawing (pbi-variants-2026-11-14/1138, its POS table). One country today:
 * Australia's eight states and territories. Further countries each need their
 * own reviewed layout and alias fixture.
 *
 * Aliases are matched case-insensitively after trimming and collapsing
 * whitespace: the canonical code, the ISO 3166-2 code (AU-XX) and the full
 * English name. ABS numeric state codes (1-8) are deliberately NOT aliases:
 * they are indistinguishable from an arbitrary numeric category.
 */

export interface TileRegion {
    code: string;
    name: string;
    col: number;
    row: number;
    aliases: string[];
}

export interface TileLayout {
    country: string;
    countryName: string;
    cols: number;
    rows: number;
    regions: TileRegion[];
}

export const AU_LAYOUT: TileLayout = {
    country: "AU",
    countryName: "Australia",
    cols: 4,
    rows: 4,
    regions: [
        { code: "NT", name: "Northern Territory", col: 1, row: 0, aliases: ["AU-NT"] },
        { code: "QLD", name: "Queensland", col: 2, row: 0, aliases: ["AU-QLD"] },
        { code: "WA", name: "Western Australia", col: 0, row: 1, aliases: ["AU-WA"] },
        { code: "SA", name: "South Australia", col: 1, row: 1, aliases: ["AU-SA"] },
        { code: "NSW", name: "New South Wales", col: 2, row: 1, aliases: ["AU-NSW"] },
        { code: "ACT", name: "Australian Capital Territory", col: 3, row: 1, aliases: ["AU-ACT"] },
        { code: "VIC", name: "Victoria", col: 2, row: 2, aliases: ["AU-VIC"] },
        { code: "TAS", name: "Tasmania", col: 2, row: 3, aliases: ["AU-TAS"] },
    ],
};

export const TILE_LAYOUTS: Record<string, TileLayout> = { AU: AU_LAYOUT };

/** Upper-case, trimmed, internal whitespace collapsed to one space. */
export function normaliseRegionLabel(label: string): string {
    return label.trim().replace(/\s+/g, " ").toUpperCase();
}

/** The region a delivered label names, or null. Only TEXT labels can match:
 *  a number, a date or a blank is never an alias. */
export function lookupRegion(layout: TileLayout, raw: unknown): TileRegion | null {
    if (typeof raw !== "string") return null;
    const key = normaliseRegionLabel(raw);
    if (key === "") return null;
    for (const r of layout.regions) {
        if (key === r.code || key === r.name.toUpperCase() || r.aliases.indexOf(key) >= 0) return r;
    }
    return null;
}
