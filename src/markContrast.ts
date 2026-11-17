/*
 * Mark contrast with the fill off (suite roll 261116-fxb, round 2).
 *
 * With Background > Show Background off the wall paints nothing, so a mark
 * (accent bracket, lit strip segment, column, trend line, sign edge, the wall's
 * corner signature) sits on the bare page or on a cell surface that was chosen
 * for that page, while a forced Codex mode keeps its own mark tokens. A dark
 * mode's lime or cyan on a light page measured 1.09-1.28:1. WCAG 1.4.11 asks
 * 3:1 of a graphical object, so a DEFAULT mark colour is moved to >= 3:1
 * against everything it borders, keeping its hue and saturation: only the HSL
 * lightness moves, darker or lighter, whichever reaches the floor with the
 * smaller change. A user-set or conditional-formatting colour never comes
 * here (callers paint those verbatim), and nothing calls this with the fill on.
 */
import { contrastRatio } from "./shared/colorHelpers";

/** The floor and the target: the target leaves a margin above 3:1 so a value
 *  rounded on the way to the screen still clears it. */
export const MARK_MIN = 3;
const MARK_TARGET = 3.05;

function toHsl(hex: string): [number, number, number] {
    const n = parseInt(hex.slice(1), 16);
    const r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    const l = (max + min) / 2;
    if (max === min) return [0, 0, l];
    const d = max - min;
    const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [h / 6, s, l];
}

function fromHsl(h: number, s: number, l: number): string {
    const f = (p: number, q: number, t: number): number => {
        if (t < 0) t += 1;
        if (t > 1) t -= 1;
        if (t < 1 / 6) return p + (q - p) * 6 * t;
        if (t < 1 / 2) return q;
        if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
        return p;
    };
    let r = l, g = l, b = l;
    if (s > 0) {
        const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
        const p = 2 * l - q;
        r = f(p, q, h + 1 / 3); g = f(p, q, h); b = f(p, q, h - 1 / 3);
    }
    return "#" + [r, g, b].map(v => Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16).padStart(2, "0")).join("");
}

const worst = (hex: string, behind: string[]): number => Math.min(...behind.map(b => contrastRatio(hex, b)));

/** `hex` (a #rrggbb mark colour) unchanged when it already reaches 3:1 against
 *  every colour in `behind`; otherwise the same hue at the nearest lightness
 *  that reaches the target against all of them. If neither direction can (two
 *  backdrops that disagree), the better-contrasting extreme is returned. */
export function holdMarkContrast(hex: string, behind: string[]): string {
    if (!/^#[0-9a-f]{6}$/i.test(hex) || behind.length === 0) return hex;
    const plain = behind.filter(b => /^#[0-9a-f]{6}$/i.test(b));
    if (plain.length === 0 || worst(hex, plain) >= MARK_MIN) return hex;
    const [h, s, l] = toHsl(hex);
    let best = hex, bestRatio = worst(hex, plain);
    for (let step = 0.01; step <= 1.0001; step += 0.01) {
        for (const dl of [-step, step]) {
            const nl = l + dl;
            if (nl < 0 || nl > 1) continue;
            const c = fromHsl(h, s, nl);
            const r = worst(c, plain);
            if (r >= MARK_TARGET) return c;
            if (r > bestRatio) { best = c; bestRatio = r; }
        }
    }
    return best;
}
