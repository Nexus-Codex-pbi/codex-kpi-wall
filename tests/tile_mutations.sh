#!/usr/bin/env bash
# P9: can the tile cases fail? Every mutation is named, injected at an anchor that must match EXACTLY once,
# followed by a successful build, and must be CAUGHT by the named case it targets (that case exits 1).
#   * a mutation whose target case still passes is a failure of this script (exit 1);
#   * a build or harness error is exit 2 and never counts as caught;
#   * before any mutation, every target case must pass on the unmutated build (else exit 2);
#   * a host-level negative control (constant selection identity) must turn B11 red (P6).
# Each file is restored with `git checkout -- <file>`; src must be clean before and after.
#   bash tests/tile_mutations.sh       prints TILE_MUTATIONS_EXIT 0 when every mutation was caught
#   KW_MUT_ONLY=MT18,MT19 bash tests/tile_mutations.sh   runs only those mutations (and their targets' pre-flight);
#   a subset run is never the final evidence: the full run is.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
export KW_OUT="${KW_OUT:-/tmp/kw-tilemap-harness}"
mkdir -p "$KW_OUT"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
harness=0
caught=0
total=0

# name @@ file @@ anchor @@ replacement @@ target case   (' @@ ' separates; anchors may contain '|')
MUTATIONS=$(sed 's/ @@ /\x1f/g' <<'EOF'
MT01-endpoint-first @@ src/tileMap.ts @@ const endpoint = obs.length ? obs[obs.length - 1] : null; @@ const endpoint = obs.length ? obs[0] : null; @@ B12
MT02-blank-endpoint-fallback @@ src/tileMap.ts @@ const endpoint = obs.length ? obs[obs.length - 1] : null; @@ const endpoint = obs.length ? (obs.slice().reverse().find(p => p.reading != null) || obs[obs.length - 1]) : null; @@ B12
MT03-time-sorted-as-text @@ src/tileMap.ts @@ obs.sort((a, b) => (a.time as number) - (b.time as number)); @@ obs.sort((a, b) => String(a.timeRaw) < String(b.timeRaw) ? -1 : String(a.timeRaw) > String(b.timeRaw) ? 1 : 0); @@ B12
MT04-overflow-sorted-by-label @@ src/tileMap.ts @@ a.endpoint?.sortOrder ?? null, a.delivered, b.endpoint?.sortOrder ?? null, b.delivered)); @@ a.label < b.label ? -1 : 1, 0, 0, 0)); @@ B08
MT05-identity-from-sorted-index @@ src/tileMapRenderers.ts @@ regionId: ctx.selectionId([cols.label], r.firstRow), @@ regionId: ctx.selectionId([cols.label], r.delivered), @@ SA4
MT06-change-sign @@ src/tileMap.ts @@ const d = latest.reading - previous.reading; @@ const d = previous.reading - latest.reading; @@ X03
MT07-blank-operand-skipped @@ src/tileMap.ts @@ if (latest.reading == null || previous.reading == null) return none("blankOperand", latest, previous); @@ const prior = r.obs.slice(0, k - 1).reverse().find(p => p.reading != null); if (latest.reading == null || !prior) return none("blankOperand", latest, previous); if (previous.reading == null) return { kind: "computed", value: latest.reading - (prior.reading as number), label: null, latest, previous: prior, reason: "" }; @@ X04
MT08-C-domain-excludes-overflow @@ src/tileMap.ts @@ if (p.reading != null && Math.abs(p.reading) > M) M = Math.abs(p.reading); @@ if (p.reading != null && !r.overflow && Math.abs(p.reading) > M) M = Math.abs(p.reading); @@ X06
MT09-A-zero-takes-sign-colour @@ src/tileMapRenderers.ts @@ v == null || v === 0 ? surf.muted : directionColor(v, ctx.markTheme) @@ v == null ? surf.muted : directionColor(v, ctx.markTheme) @@ X01
MT10-HC-uses-opacity @@ src/tileMapRenderers.ts @@ if (dim) { if (hc) el.classList.add("kw-tile-dim"); else el.style.opacity = "0.35"; } @@ if (dim) { el.style.opacity = "0.35"; if (hc) el.classList.add("kw-tile-dim"); } @@ SA3
MT11-Escape-always-consumed @@ src/visual.ts @@ if (!this.tileTipOpen && !this.selectedKeys.size) return; @@ if (false) return; @@ SA5
MT12-resource-key-wrong @@ src/tileMapRenderers.ts @@ cap.textContent = ctx.text("TileMap_Overflow_Caption", @@ cap.textContent = ctx.text("TileMap_Overflow_Caption_Missing", @@ B15
MT13-pane-change-source-in-every-style @@ src/settings.ts @@ setShown(t.changeSource, b); @@ setShown(t.changeSource, on); @@ SA6
MT14-point-cap-keeps-oldest @@ src/tileMap.ts @@ obs = obs.slice(obs.length - TILE_POINT_CAP); @@ obs = obs.slice(0, TILE_POINT_CAP); @@ B10
MT15-highlight-population-ignored @@ src/tileMap.ts @@ reading: highlighting ? highlight : value, @@ reading: value, @@ B07
MT16-point-identity-region-only @@ src/tileMapRenderers.ts @@ const ids = cols.time ? ctx.selectionId([cols.label, cols.time], p.row) : ctx.selectionId([cols.label], p.row); @@ const ids = ctx.selectionId([cols.label], p.row); @@ B16
MT17-alias-whitespace-not-collapsed @@ src/tileLayouts.ts @@ return label.trim().replace(/\s+/g, " ").toUpperCase(); @@ return label.trim().toUpperCase(); @@ B15
MT18-tiles-ignore-theme @@ src/visual.ts @@ renderTileMap(this.tileCtx(theme, codex), dv as DataView, model, wrap); @@ renderTileMap(this.tileCtx("light", codex), dv as DataView, model, wrap); @@ H01
MT19-history-tint-without-edge @@ src/tileMapRenderers.ts @@ attrs.stroke = ink; @@ attrs.stroke = "none"; @@ H02
MT20-C-pointer-from-own-observations @@ src/tileMapRenderers.ts @@ if (ctx.style !== "sharedColumns") return r.obs.map((_, i) => xOf(i, r.obs.length)); @@ return r.obs.map((_, i) => xOf(i, r.obs.length)); @@ F01
MT21-mousemove-returns-immediately @@ src/visual.ts @@ let i = w.endTip; @@ if (e) return; let i = w.endTip; @@ F05
MT22-offset-less-through-Date-parse @@ src/tileMap.ts @@ const ms = m[8] ? Date.parse(s) : Date.UTC(y, mo - 1, d, h, mi, sec, frac); @@ const ms = Date.parse(s); @@ F02
MT23-span-before-normalising @@ src/tileMapRenderers.ts @@ const scale = Math.max(Math.abs(lo), Math.abs(hi)); @@ const scale = 1; @@ F03
MT24-no-dismiss-before-tile-redraw @@ src/visual.ts @@ if (!this.tileTipOpen) return; @@ return; @@ F04
MT25-plural-always-many @@ src/tileMapRenderers.ts @@ return ctx.text(count === 1 ? `${key}_One` : key, vars); @@ return ctx.text(key, vars); @@ F06
MT26-zero-change-takes-a-direction @@ src/tileMapRenderers.ts @@ const zero = cv === 0; @@ const zero = false; @@ F07
MT27-hand-built-minus @@ src/tileMapRenderers.ts @@ const text = format(n); @@ const text = n < 0 ? "\u2212" + format(-n) : format(n); @@ F08
MT28-zero-target-reads-as-missing @@ src/tileMapRenderers.ts @@ const zeroTarget = !textMode && !isEmpty && target === 0; @@ const zeroTarget = false; @@ F12
MT29-bracket-keeps-css-radius @@ src/tileMapRenderers.ts @@ bar.style.borderTopLeftRadius = innerRadius; @@ void innerRadius; @@ F13
MT30-overflow-label-unclamped @@ style/visual.less @@ -webkit-line-clamp: 2; @@ -webkit-line-clamp: none; @@ F11
MT31-static-rows-stretch @@ src/tileMapRenderers.ts @@ const hug = !all.some(t => t.querySelector(".kw-trend")); @@ const hug = false; @@ F10
MT32-no-compact-tiles @@ src/tileMapRenderers.ts @@ if (size.w > share(pad, gap)) goCompact(); @@ if (size.w < 0) goCompact(); @@ F09
MT33-scroll-without-scroller @@ src/tileMapRenderers.ts @@ map.classList.add("kw-map-scroll"); @@ void map; @@ F09
MT34-no-floor-tick @@ src/tileMapRenderers.ts @@ if (p.reading !== 0) { @@ if (p.reading !== p.reading) { @@ N01
MT35-no-local-midnight-date @@ src/tileMapRenderers.ts @@ if (raw instanceof Date && d.getHours() === 0 @@ if (raw === null && d.getHours() === 0 @@ S01
MT36-tooltip-column-from-endpoint @@ src/tileMapRenderers.ts @@ const tv = tc.values?.[p.row]; @@ const tv = tc.values?.[(r.endpoint as TileObservation).row]; @@ S02
MT37-scroll-columns-not-whole @@ src/tileMapRenderers.ts @@ repeat(${cols}, ${Math.max(w, col)}px) @@ repeat(${cols}, ${Math.max(w, col) + 0 * col + w * 0.13}px) @@ S03
MT38-scroll-no-snap @@ style/visual.less @@ .kw-map-scroll .kw-tile { scroll-snap-align: start; } @@ .kw-map-scroll .kw-tile { scroll-snap-align: none; } @@ S03
MT39-hc-edge-dashed @@ style/visual.less @@ border-right: 3px solid transparent; @@ border-right: 3px dashed transparent; @@ S04
MT40-chip-ignores-side @@ src/tileMapRenderers.ts @@ chipR.classList.toggle("kw-on", right > 1 && right >= left); @@ chipR.classList.toggle("kw-on", right > 1); @@ S04
MT41-hc-fades @@ style/visual.less @@ .kw-map-hc.kw-map-scroll.kw-fade-l, .kw-map-hc.kw-map-scroll.kw-fade-r { -webkit-mask-image: none; mask-image: none; } @@ .kw-map-hc.kw-map-scroll.kw-fade-x { -webkit-mask-image: none; } @@ S04
MT42-overlap-skips-240 @@ tests/tile_overlap_check.py @@ for vp in ('narrow', 'wide', 'w300', 'w240'): @@ for vp in ('narrow', 'wide', 'w300'): @@ S05
MT43-no-scroll-edge-check @@ tests/tile_overlap_check.py @@ if (sm) { @@ if (sm && sm.x) { @@ S05
MT44-matrix-skips-240 @@ tests/render.py @@ for vp in ('w300', 'w240'): @@ for vp in ('w300',): @@ S05
MT45-integer-period-grouped @@ src/tileMapRenderers.ts @@ return ctx.formatModel(raw, cols.time?.source?.format ?? null); @@ return ctx.formatModel(raw, cols.time?.source?.format ?? "#,0"); @@ S06
MT46-c-pointer-nearest @@ src/tileMapRenderers.ts @@ tipSlots: ctx.style === "sharedColumns" && cols.time ? Math.max(1, model.slots.length) : 0, @@ tipSlots: 0, @@ S07
MT47-c-null-slot-unpickable @@ src/tileMapRenderers.ts @@ return i === undefined ? -1 : (i + 0.5) / n; @@ return i === undefined || p.reading == null ? -1 : (i + 0.5) / n; @@ S07
MT48-cap-delivered-order-only @@ src/tileMap.ts @@ order = all.filter(key => first.has(key) || room-- > 0); @@ order = all.slice(0, TILE_REGION_CAP + 0 * room); @@ S08
MT49-no-match-ignores-row-cap @@ src/tileMapRenderers.ts @@ if (model.noMatch) out.push(n.droppedRows > 0 @@ if (model.noMatch) out.push(n.droppedRows < 0 @@ S08
MT50-c-tooltip-model-format @@ src/tileMapRenderers.ts @@ const valueText = (v: number): string => headlineFull(ctx, v, undefined, cols); @@ const valueText = (v: number): string => ctx.style === "sharedColumns" ? ctx.formatModel(v, cols.valueFmt) : headlineFull(ctx, v, undefined, cols); @@ S09
MT51-c-text-key-zero-claim @@ src/tileMapRenderers.ts @@ const text = ctx.valueFormatType() === "text", M = @@ const text = ctx.valueFormatType() === "textX", M = @@ S09
MT52-blank-label-empty @@ src/tileMapRenderers.ts @@ if (raw == null || String(raw).trim() === "") return ctx.text("TileMap_Label_Blank"); @@ if (raw == null) return r.label; @@ S10
MT53-rounded-zero-keeps-minus @@ src/tileMapRenderers.ts @@ return n !== 0 && !shownNonZero(text) ? fmt(0) : text; @@ return text; @@ S11
MT54-A-rounded-zero-signed @@ src/tileMapRenderers.ts @@ shownNonZero(headlineOf(ctx, reading, undefined, cols)) ? reading : 0; @@ shownNonZero("1") ? reading : 0; @@ S11
MT55-pill-rounded-zero-arrow @@ src/tileMapRenderers.ts @@ (ch.label == null && !shownNonZero(magnitude(ch.value))) ? 0 : ch.value; @@ (ch.label == null && magnitude(ch.value) === "") ? 0 : ch.value; @@ S11
MT56-no-exact-value @@ src/tileMapRenderers.ts @@ items.push({ displayName: ctx.text("TileMap_Tip_Exact", { name }), value: exactText(ctx, v) }); @@ void name; @@ S11
MT57-no-number-abbreviation @@ src/tileMapRenderers.ts @@ if (text.length <= 18) return text; @@ if (text.length > 0) return text; @@ S12
MT58-no-ellipsis-mark @@ src/tileMapRenderers.ts @@ if (el.scrollWidth > el.clientWidth + 1) { @@ if (el.scrollWidth < 0) { @@ S12
MT59-compact-eyebrow-9.5px @@ style/visual.less @@ .kw-map-compact .kw-tile .kw-tile-eye { font-size: 10.5px; @@ .kw-map-compact .kw-tile .kw-tile-eye { font-size: 9.5px; @@ S13
MT60-no-headline-growth @@ src/tileMapRenderers.ts @@ const HEAD_B_MAX = 32; @@ const HEAD_B_MAX = 21; @@ S13
MT61-growth-ignores-room @@ src/tileMapRenderers.ts @@ if (text > 0) scale = Math.min(scale, room / text); @@ if (text < 0) scale = Math.min(scale, room / text); @@ S13
MT62-latest-tick-thin @@ src/tileMapRenderers.ts @@ const key = `${p === end ? "3" : "1.5"} @@ const key = `${p === end ? "1.5" : "1.5"} @@ S14
MT63-static-b-centred @@ src/tileMapRenderers.ts @@ map.style.alignContent = hug ? "start" : ""; @@ map.style.alignContent = hug ? (ctx.style === "wallCards" ? "center" : "start") : ""; @@ S14
MT64-zero-target-hidden @@ src/tileMapRenderers.ts @@ const zeroTarget = !textMode && !isEmpty && target === 0; @@ const zeroTarget = !textMode && !isEmpty && target === -1; @@ S14
MT65-escape-on-root-only @@ src/visual.ts @@ this.rootDiv.ownerDocument.addEventListener("keydown" @@ this.rootDiv.addEventListener("keydown" @@ S15
MT66-escape-skips-selection @@ src/visual.ts @@ if (!this.tileTipOpen && !this.selectedKeys.size) return; @@ if (!this.tileTipOpen) return; @@ S15
MT67-static-a-centred @@ src/tileMapRenderers.ts @@ map.style.alignContent = hug ? "start" : ""; @@ map.style.alignContent = hug ? (ctx.style === "signedTrend" ? "center" : "start") : ""; @@ S16
MT68-b-dup-under-headline @@ src/tileMapRenderers.ts @@ const anchor = (bOver ? null : el.querySelector(".kw-tile-val-b")) || el.querySelector(".kw-tile-head"); @@ const anchor = el.querySelector(".kw-tile-val-b") || el.querySelector(".kw-tile-head"); @@ S17
MT69-growth-ignores-height @@ src/tileMapRenderers.ts @@ return fitsHeight(); @@ return true || fitsHeight(); @@ W01
MT70-zero-line-always @@ src/tileMapRenderers.ts @@ const zeroIn = lo <= 0 && hi >= 0; @@ const zeroIn = true || lo > hi; @@ W02
MT71-key-always-claims-zero @@ src/tileMapRenderers.ts @@ ctx.text(keyState.zero ? "TileMap_Key_A" : "TileMap_Key_A_NoZero") @@ ctx.text(keyState.zero || true ? "TileMap_Key_A" : "TileMap_Key_A_NoZero") @@ W02
MT72-domain-forces-zero @@ src/tileMap.ts @@ aDomain: lo <= hi ? [lo, hi] : null, @@ aDomain: lo <= hi ? [Math.min(lo, 0), Math.max(hi, 0)] : null, @@ W02
MT73-mode-named-layout @@ src/settings.ts @@ name: "mode", displayName: "Display as", @@ name: "mode", displayName: "Layout", @@ W03
MT74-aria-code-twice @@ src/tileMapRenderers.ts @@ : r.label.trim().toUpperCase() === r.place.code.toUpperCase() ? @@ : r.label === "\u0000" ? @@ W05
MT75-region-literal @@ src/tileMapRenderers.ts @@ cols.label.source.displayName || ctx.text("TileMap_Tip_Region") @@ cols.label.source.displayName || "Region" @@ W06
MT76-pill-arrow-literal @@ src/tileMapRenderers.ts @@ ctx.text(cv > 0 ? "TileMap_Pill_Up" : "TileMap_Pill_Down", { change: amount }) @@ `${cv > 0 ? "▲ " : "▼ "}${amount}` @@ W06
MT77-ac-dup-under-headline @@ src/tileMapRenderers.ts @@ if (eye) eye.insertAdjacentElement("afterend", tag); @@ if (eye && !eye) eye.insertAdjacentElement("afterend", tag); @@ S17
MT78-ac-dup-compact-band @@ style/visual.less @@ .kw-tile-head > .kw-tile-dup { flex: 0 0 auto; margin-top: -1px; } @@ .kw-tile-head > .kw-tile-dup { flex: 0 0 auto; margin-top: 3px; } @@ S17
MT79-tab-order-delivered @@ src/tileMapRenderers.ts @@ for (const r of reading) { @@ for (const r of model.placed) { void reading; @@ W08
MT80-height-skips-compact @@ src/tileMapRenderers.ts @@ if (fit === "normal" && !fitsHeight()) { @@ if (fit === "normal" && !fitsHeight() && false) { @@ Z01
MT81-map-region-never-scrolls @@ src/tileMapRenderers.ts @@ body.classList.add("kw-map-vscroll"); @@ void body; @@ Z01
MT82-map-region-grows-root-scrolls @@ style/visual.less @@ flex: 1 1 0px; @@ flex: 1 0 auto; @@ Z01
MT83-state-box-never-scrolls @@ style/visual.less @@ overflow-y: auto; min-height: 0; @@ overflow-y: visible; @@ Z01
MT84-notices-never-give-way @@ style/visual.less @@ .kw-map-notices { flex: 0 1 auto; min-height: 0; overflow-y: auto; } @@ .kw-map-notices { flex: 0 0 auto; } @@ Z02
MT85-b-key-no-trend-clause @@ src/tileMapRenderers.ts @@ if (keyState.trend) parts.push( @@ if (keyState.trend && false) parts.push( @@ Z02
MT86-b-key-always-claims-zero @@ src/tileMapRenderers.ts @@ ctx.text(keyState.zero ? "TileMap_Key_B_Trend" : "TileMap_Key_B_TrendNoZero") @@ ctx.text(keyState.zero || true ? "TileMap_Key_B_Trend" : "TileMap_Key_B_TrendNoZero") @@ Z02
MT87-b-key-drops-change-source @@ src/tileMapRenderers.ts @@ if (keyState.computed) parts.push(ctx.text("TileMap_Key_B")); @@ if (keyState.computed && false) parts.push(ctx.text("TileMap_Key_B")); @@ Z02
MT88-map-row-never-kept @@ src/tileMapRenderers.ts @@ const short = (): boolean => body.clientHeight + 0.5 < need; @@ const short = (): boolean => false; @@ V01
MT89-notices-cap-cuts-a-line @@ src/tileMapRenderers.ts @@ for (const b of bottoms) if (b + frame <= budget) h = b; @@ for (const b of bottoms) if (b + frame <= budget) h = b; h -= 6; @@ V01
MT90-too-small-keeps-slivers @@ src/tileMapRenderers.ts @@ renderTooSmall(ctx, wrap); @@ void renderTooSmall; @@ V01
MT91-one-line-key-loses-its-text @@ src/tileMapRenderers.ts @@ line.title = full; @@ line.title = ""; @@ V01
MT92-empty-map-keeps-height @@ style/visual.less @@ .kw-map.kw-map-empty { @@ .kw-map.kw-map-empty-off { @@ V02
MT93-empty-map-never-flagged @@ src/tileMapRenderers.ts @@ map.classList.toggle("kw-map-empty", model.placed.length === 0); @@ map.classList.toggle("kw-map-empty", model.placed.length === -1); @@ V02
MT94-vcue-below-always @@ src/tileMapRenderers.ts @@ box.classList.toggle("kw-fade-b", rest > 1); @@ box.classList.toggle("kw-fade-b", true); @@ V03
MT95-vcue-not-updated-on-scroll @@ src/tileMapRenderers.ts @@ box.addEventListener("scroll", edges, { passive: true }); @@ void edges; @@ V03
MT96-map-region-has-no-vcue @@ src/tileMapRenderers.ts @@ enableVCue(body); @@ void body; @@ V03
MT97-hc-vcue-fades @@ style/visual.less @@ .kw-vcue-hc.kw-vcue.kw-fade-t, .kw-vcue-hc.kw-vcue.kw-fade-b { -webkit-mask-image: none; mask-image: none; } @@ .kw-vcue-hc-off { mask-image: none; } @@ V03
MT98-hc-edge-below-specificity @@ style/visual.less @@ .kw-vcue.kw-vcue-hc.kw-fade-b.kw-fade-b { border-bottom-color: var(--kw-edge); } @@ .kw-fade-b { border-bottom-color: var(--kw-edge); } @@ V03
MT99-rows-never-snap @@ style/visual.less @@ .kw-map-body.kw-map-vscroll { scroll-snap-type: y mandatory; scroll-padding-top: 8px; } @@ .kw-map-body.kw-map-vscroll { scroll-snap-type: none; } @@ V03
MT100-caption-not-a-rest-position @@ style/visual.less @@ .kw-map-vscroll .kw-map-overflow-caption { scroll-snap-align: start; } @@ .kw-map-vscroll .kw-map-overflow-caption { scroll-snap-align: none; } @@ V02
MT101-empty-map-row-from-track-height @@ src/tileMapRenderers.ts @@ const need = offset + (first ? Math.max(laid.rowH, first.getBoundingClientRect().height) : laid.rowH) + hcExtra; @@ const need = offset + laid.rowH + hcExtra; @@ V02
MT102-end-not-on-a-row @@ src/tileMapRenderers.ts @@ endOnRow(body); @@ void endOnRow; @@ U01
MT103-end-spacer-half @@ src/tileMapRenderers.ts @@ spacer.style.height = `${stops[0] - max}px`; @@ spacer.style.height = `${(stops[0] - max) / 2}px`; @@ U01
MT104-sideways-notice-no-refit @@ src/tileMapRenderers.ts @@ if (!body.classList.contains("kw-map-vscroll") && body.scrollHeight > body.clientHeight + 1) { @@ if (false) { @@ U01
MT105-one-line-key-ellipsises @@ src/tileMapRenderers.ts @@ if (!fits() && !tiers(line.dataset.short) && line.dataset.plain) { @@ if (false && !tiers(line.dataset.short)) { @@ U02
MT106-a-short-is-the-full-key @@ src/tileMapRenderers.ts @@ const plainShort = [ctx.text("TileMap_Key_A_Short"), ctx.text("TileMap_Key_A_Tiny")]; @@ const plainShort = [ctx.text("TileMap_Key_A"), ctx.text("TileMap_Key_A_Tiny")]; @@ U02
MT107-decision-follows-theme @@ src/tileMapRenderers.ts @@ const hcExtra = ctx.hc ? 0 : 2 * Math.max(0, ctx.border.hcWidth - ctx.border.width) + hcGrow; @@ const hcExtra = ctx.hc ? 0 : 0 * hcGrow; @@ U03
MT108-strip-outline-not-counted @@ src/tileMapRenderers.ts @@ if (lit < 10) el.dataset.hcGrow @@ if (lit < 0) el.dataset.hcGrow @@ U03
MT109-reserve-hc-only @@ style/visual.less @@ .kw-map-body.kw-map-vscroll, .kw-map-notices.kw-map-notices-capped { @@ .kw-map-body.kw-map-vscroll.kw-vcue-hc, .kw-map-notices-capped.kw-vcue-hc { @@ U03
MT110-cap-ignores-frame @@ src/tileMapRenderers.ts @@ const frame = box.offsetHeight - box.clientHeight; @@ const frame = 0; @@ U03
MT111-no-notices-summary @@ src/tileMapRenderers.ts @@ if (data.length && notices.scrollHeight > notices.clientHeight + 1) { @@ if (data.length && false) { @@ Y01
MT112-summary-not-first @@ src/tileMapRenderers.ts @@ notices.insertBefore(sum, notices.firstChild); @@ notices.appendChild(sum); @@ Y01
MT113-title-drops-a-notice @@ src/tileMapRenderers.ts @@ notices.title = data.map( @@ notices.title = data.slice(1).map( @@ Y01
MT114-a-zero-key-unnamed @@ src/tileMapRenderers.ts @@ keyShort.push(keyState.zero ? [ctx.text("TileMap_Key_A_Short_Zero")] : plainShort); @@ keyShort.push(plainShort); @@ Y02
MT115-zero-lines-kept @@ src/tileMapRenderers.ts @@ for (const z of Array.from(body.querySelectorAll(".kw-trend-zero"))) z.remove(); @@ void body; @@ Y02
MT116-b-zero-key-unnamed @@ src/tileMapRenderers.ts @@ keyShort.push(!zero ? plainShort : [ctx.text(both ? "TileMap_Key_B_Short_Zero" : "TileMap_Key_B_Trend_Short_Zero")]); @@ keyShort.push(plainShort); @@ Y02
MT117-range-past-last-row @@ src/tileMapRenderers.ts @@ if (block && cut > 0.5) { @@ if (block && cut > 1e9) { @@ Y03
MT118-cue-reads-the-range @@ src/tileMapRenderers.ts @@ rest = Math.min(box.scrollHeight, end) - box.clientHeight - box.scrollTop; @@ rest = box.scrollHeight - box.clientHeight - box.scrollTop + 0 * end; @@ Y03
MT119-grid-right-pad-is-left @@ src/visual.ts @@ host.style.padding = `${top}px ${right}px ${bottom}px ${left}px`; }; @@ host.style.padding = `${top}px ${left}px ${bottom}px ${left}px`; }; @@ CP02
MT120-tile-map-keeps-side-gutter @@ src/tileMapRenderers.ts @@ const side = scroll ? pad : 0; @@ const side = pad; @@ CP02
MT121-pad-wrapper-content-box @@ style/visual.less @@ .kw-pad { box-sizing: border-box; } @@ .kw-pad { box-sizing: content-box; } @@ CP03
MT122-strip-swallows-context-menu @@ src/visual.ts @@ host.className = fill ? "kw-pad kw-pad-fill" : "kw-pad"; @@ host.className = fill ? "kw-pad kw-pad-fill" : "kw-pad"; host.addEventListener("contextmenu", e => e.stopPropagation()); @@ CP04
MT123-inset-on-the-root @@ src/visual.ts @@ host.style.padding = `${i.top}px ${i.right}px ${i.bottom}px ${i.left}px`; @@ this.rootDiv.style.padding = `${i.top}px ${i.right}px ${i.bottom}px ${i.left}px`; @@ CP04
MT124-tiles-never-yield @@ src/visual.ts @@ if (full === TILE_STATE_FULL) return; @@ if (full !== "") return; @@ CP05
MT125-grid-never-yields-across @@ src/visual.ts @@ if (need <= root.clientWidth) { @@ if (need < 0) { @@ CP05
MT126-clamp-has-no-upper-bound @@ src/settings.ts @@ return Math.min(CONTENT_PADDING_MAX, Math.max(0, Math.round(n))); @@ return Math.max(0, Math.round(n)); @@ CP06
MT127-show-any-truthy @@ src/settings.ts @@ if (!card || card.show?.value !== true) return null; @@ if (!card || !card.show?.value) return null; @@ CP06
MT128-inset-while-off @@ src/settings.ts @@ if (!card || card.show?.value !== true) return null; @@ if (!card) return null; @@ CP01
MT129-pane-names-not-from-resources @@ src/visual.ts @@ card.top.displayName = name("ContentPadding_Top", "Top"); @@ card.top.displayName = "Top"; @@ CP07
MT130-text-mode-target-model-format @@ src/tileMapRenderers.ts @@ return type === "auto" ? ctx.formatModel(n, cols.targetFmt ?? cols.valueFmt) : ctx.formatExplicit(n, type); @@ return type === "auto" || type === "text" ? ctx.formatModel(n, cols.targetFmt ?? cols.valueFmt) : ctx.formatExplicit(n, type); @@ K03
MT131-exact-text-grouped @@ src/tileMapRenderers.ts @@ if (places <= 20 && Number(formatModelNumber(r, plain(places), "en-US")) === r) return ctx.formatModel(r, plain(places)); @@ if (places <= 20) return v.toLocaleString(ctx.locale, { maximumSignificantDigits: 15 }); @@ K04
MT132-text-mode-zero-line @@ src/tileMapRenderers.ts @@ const zeroIn = zeroLine && lo <= 0 && hi >= 0; @@ const zeroIn = lo <= 0 && hi >= 0; @@ K05
MT133-text-mode-computed-change-tip @@ src/tileMapRenderers.ts @@ } else if (ch.kind === "computed" && ch.latest && ch.previous && !textMode) { @@ } else if (ch.kind === "computed" && ch.latest && ch.previous) { @@ K06
MT134-caption-big-keeps-format @@ src/tileMapRenderers.ts @@ if (Math.abs(n) >= 1e15 && PLAIN_DIGIT_FORMAT.test(format ?? "")) return null; @@ /* MT134 removed */ @@ K07
MT135-too-small-never-compacts @@ src/tileMapRenderers.ts @@ if (!overflows(box)) return; @@ return; @@ K08
MT136-currency-big-keeps-format @@ src/tileMapRenderers.ts @@ if (Math.abs(n) >= 1e21 && format) return currencyExponentFormat(format) ?? format; @@ /* MT136 removed */ @@ K07
MT137-card-value-never-fitted @@ src/visual.ts @@ if (!el.isConnected || el.clientWidth <= 0 || fits(el)) continue; @@ continue; @@ K10
MT138-card-value-no-compact-stage @@ src/visual.ts @@ if (compact && compact !== el.textContent) { el.textContent = compact; step(VALUE_MIN_PX); } @@ /* MT138 removed */ @@ K10
MT139-grid-never-too-small @@ src/visual.ts @@ return r.right > right + 0.5 || head.bottom > bottom + 0.5; @@ return false; @@ K11
MT140-grid-too-small-padding-never-gives-way @@ src/visual.ts @@ if (overflows(box)) box.style.padding = "4px 6px"; @@ /* MT140 removed */ @@ K11
MT141-bookmark-restore-matched-by-getKey @@ src/visual.ts @@ return !!id && this.selectedIds.some(s => id.equals(s)); @@ return !!id && this.selectedIds.some(s => id.getKey() === s.getKey()); @@ BK1
MT142-grid-too-small-content-padding-never-yields @@ src/visual.ts @@ for (const k of [0.75, 0.5, 0.25, 0]) { @@ for (const k of [] as number[]) { @@ K11
MT143-tile-too-small-content-padding-never-yields @@ src/visual.ts @@ return !!box && (box.hasAttribute("title") || overflows(box)); @@ return !!box && false && (box.hasAttribute("title") || overflows(box)); @@ K08
EOF
)

run_cases() {  # $1 = comma list -> exit code of tile_cases.py
  python3 "$HERE/tile_cases.py" --only "$1" > "$KW_OUT/tile-mut-case.log" 2>&1
  return $?
}

# Pre-flight: the unmutated build and every target case must pass.
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { cat "$KW_OUT/build.log"; echo "TILE_MUTATIONS: base build failed"; echo "TILE_MUTATIONS_EXIT 2"; exit 2; }
if [ -n "${KW_MUT_ONLY:-}" ]; then
  MUTATIONS=$(echo "$MUTATIONS" | awk -F$'\x1f' -v only=",$KW_MUT_ONLY," '{ split($1, a, "-"); if (index(only, "," a[1] ",")) print }')
  [ -n "$MUTATIONS" ] || { echo "TILE_MUTATIONS: KW_MUT_ONLY matched nothing"; echo "TILE_MUTATIONS_EXIT 2"; exit 2; }
  echo "SUBSET: $KW_MUT_ONLY"
fi
targets=$(echo "$MUTATIONS" | awk -F$'\x1f' '{print $NF}' | sort -u | paste -sd, -)
run_cases "B11,$targets"; rc=$?
if [ $rc -ne 0 ]; then
  tail -20 "$KW_OUT/tile-mut-case.log"
  echo "TILE_MUTATIONS: target cases do not pass on the unmutated build (exit $rc)"; echo "TILE_MUTATIONS_EXIT 2"; exit 2
fi
echo "BASE: target cases $targets and B11 pass on the unmutated build"

mutate() {  # file anchor replacement
  local n; n=$(grep -cF -- "$2" "$1")
  if [ "$n" != "1" ]; then echo "  anchor matched $n times in $1 (need exactly 1): $2"; return 1; fi
  python3 - "$1" "$2" "$3" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
  echo "  anchor matched exactly once in $1"
}

while IFS=$'\x1f' read -r name file anchor replacement target; do
  [ -n "$name" ] || continue
  # A malformed row (wrong field count) must never pass as a mutation.
  if [ -z "$target" ] || [ -z "$replacement" ] || [[ "$target" == *" "* ]] || [ "$anchor" = "$replacement" ] \
     || [[ "$anchor" =~ (^[[:space:]|]|[[:space:]|]$) ]] || [[ "$replacement" =~ (^[[:space:]|]|[[:space:]|]$) ]]; then
    echo "MUTATION $name: MALFORMED ROW"; fail=1; continue
  fi
  total=$((total + 1))
  echo "MUTATION $name -> $target"
  if ! mutate "$file" "$anchor" "$replacement"; then echo "MUTATION $name: NOT INJECTED"; fail=1; continue; fi
  if ! node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1; then
    git checkout -- "$file"
    tail -5 "$KW_OUT/build.log"
    echo "MUTATION $name: BUILD FAILED (harness error, not caught)"; harness=1; continue
  fi
  run_cases "$target"; rc=$?
  git checkout -- "$file"
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: tree not clean after revert"; fail=1; }
  case $rc in
    1) caught=$((caught + 1)); echo "MUTATION $name: CAUGHT by $target"; grep -m 2 '^    ' "$KW_OUT/tile-mut-case.log" | sed 's/^/      /' ;;
    0) echo "MUTATION $name: NOT CAUGHT ($target still passes)"; fail=1 ;;
    *) echo "MUTATION $name: HARNESS ERROR in $target (exit $rc), not caught"; tail -5 "$KW_OUT/tile-mut-case.log"; harness=1 ;;
  esac
done <<< "$MUTATIONS"

# P6 negative control: with every selection id the same key, B11's "selecting one does not ring the other"
# must fail. Source untouched; restore the bundle first.
node "$HERE/build.cjs" > "$KW_OUT/build.log" 2>&1 || { echo "final rebuild failed"; harness=1; }
KW_CONSTANT_IDENTITY=1 python3 "$HERE/tile_cases.py" --only B11 > "$KW_OUT/tile-mut-case.log" 2>&1; rc=$?
case $rc in
  1) echo "CONTROL constant-identity: CAUGHT by B11"; grep -m 2 '^    ' "$KW_OUT/tile-mut-case.log" | sed 's/^/      /' ;;
  0) echo "CONTROL constant-identity: NOT CAUGHT (B11 passes with one identity for every tile)"; fail=1 ;;
  *) echo "CONTROL constant-identity: HARNESS ERROR (exit $rc)"; harness=1 ;;
esac

[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
echo "TILE_MUTATIONS: $caught/$total mutations caught by their named case"
code=$fail
[ $harness -ne 0 ] && code=2
echo "TILE_MUTATIONS_EXIT $code"
exit $code
