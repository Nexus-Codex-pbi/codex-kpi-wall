// Synthetic Power BI host for the KPI Wall test harness. Runs in the page, next to the compiled bundle
// (window.ReviewVisual.Visual). Adapted from the pbiVarianceWaterfall harness (branch
// feat/small-multiples); nothing is imported from it.
// This file never reaches the .pbiviz package (tests/package_check.sh greps for the sentinel).
const KW_HARNESS_SENTINEL = "KW_HARNESS_SENTINEL_4e7a";

(function () {
    const TAGS = {
        '@@undef': undefined, '@@Inf': Infinity, '@@-Inf': -Infinity, '@@NaN': NaN,
        '@@MAX': Number.MAX_VALUE, '@@-MAX': -Number.MAX_VALUE, '@@MIN': Number.MIN_VALUE,
        '@@false': false, '@@true': true,
    };
    // JSON cannot carry undefined / Infinity / NaN / Date: decode tagged strings.
    //   "@@date:<iso>" -> new Date(<iso>)   ("@@date:bad" gives an Invalid Date on purpose)
    const decode = value => {
        if (typeof value !== 'string') return value;
        if (Object.prototype.hasOwnProperty.call(TAGS, value)) return TAGS[value];
        if (value.startsWith('@@date:')) return new Date(value.slice(7));
        return value;
    };
    const has = (r, key) => Object.prototype.hasOwnProperty.call(r, key);

    // Grouping columns. `cardLabel2` is a SECOND field in the Card label well (legacy multiplicity case);
    // `timeAxis` carries the new Time axis role. Emitted in config.categoryOrder (default below), so a
    // fixture can put Time axis FIRST and prove the visual resolves columns by source.roles, not position.
    const GROUPINGS = {
        cardLabel: { role: 'cardLabel', queryName: 't.region', displayName: 'Region' },
        cardLabel2: { role: 'cardLabel', queryName: 't.region2', displayName: 'Region 2' },
        timeAxis: { role: 'timeAxis', queryName: 't.period', displayName: 'Period' },
    };
    // Measure columns in the order capabilities.json binds them. `value2` is a SECOND measure in the
    // Value well (legacy multiplicity case); tooltip1/tooltip2 ride the unrestricted Tooltips well.
    const MEASURES = [
        ['value', 'value', 'Value'], ['value', 'value2', 'Value 2'],
        ['target', 'target', 'Target'],
        ['sortOrder', 'sortOrder', 'Sort Order'],
        ['changeValue', 'changeValue', 'Change'],
        ['changeLabel', 'changeLabel', 'Change Label'],
        ['tooltips', 'tooltip1', 'Margin'], ['tooltips', 'tooltip2', 'Headcount'],
    ];

    // A typed value key: number 1, text "1", null and a Date stay distinct.
    const typedKey = v => v === null || v === undefined ? 'null'
        : v instanceof Date ? `d:${v.getTime()}`
        : typeof v === 'number' ? `n:${v}` : typeof v === 'string' ? `s:${v}` : `${typeof v}:${String(v)}`;

    // rows: [{cardLabel?, cardLabel2?, timeAxis?, value?, ..., <key>HL?, cardLabelKey?}] -> categorical
    // dataView. A column exists only when some row carries its key.
    // options: {segment, formats: {value: '#,0', ...}, types: {timeAxis: 'dateTime'|'numeric'|'text'},
    //           categoryOrder, highlight (every measure carries a highlights array from <key>HL),
    //           noIdentity: ['cardLabel'] (column delivered without identity), mismatch (timeAxis one short)}
    function buildDataView(rows, objects, options = {}) {
        const columns = [];
        const categories = [];
        const order = options.categoryOrder || ['cardLabel', 'cardLabel2', 'timeAxis'];
        const types = options.types || {};
        for (const key of order) {
            const g = GROUPINGS[key];
            if (!g || !rows.some(r => has(r, key))) continue;
            let values = rows.map(r => decode(has(r, key) ? r[key] : null));
            const declared = types[key];
            const numeric = values.some(v => typeof v === 'number');
            const dated = values.some(v => v instanceof Date);
            const type = declared === 'dateTime' || (!declared && dated) ? { dateTime: true }
                : declared === 'numeric' || (!declared && numeric) ? { numeric: true, integer: true } : { text: true };
            const source = { displayName: g.displayName, queryName: g.queryName, roles: { [g.role]: true }, type };
            // A category column's model format only when a case passes one (formats.cardLabel), so recorded inputs stay byte-identical.
            if ((options.formats || {})[key] !== undefined) source.format = options.formats[key];
            columns.push(source);
            let identity = rows.map((r, i) => ({ index: i, key: has(r, key + 'Key') ? r[key + 'Key'] : `${g.queryName}=${typedKey(values[i])}` }));
            if (options.mismatch && key === 'timeAxis') { values = values.slice(0, -1); identity = identity.slice(0, -1); }
            const column = { source, values };
            if (!(options.noIdentity || []).includes(key)) column.identity = identity;
            categories.push(column);
        }
        const values = [];
        const formats = options.formats || {};
        for (const [role, key, displayName] of MEASURES) {
            if (!rows.some(r => has(r, key))) continue;
            const source = {
                displayName, queryName: `t.${key}`, roles: { [role]: true },
                type: role === 'changeLabel' ? { text: true } : { numeric: true },
                format: formats[key] !== undefined ? formats[key] : undefined, isMeasure: true,
            };
            columns.push(source);
            const column = { source, values: rows.map(r => decode(has(r, key) ? r[key] : null)) };
            if (options.highlight) column.highlights = rows.map(r => decode(has(r, key + 'HL') ? r[key + 'HL'] : null));
            values.push(column);
        }
        values.grouped = () => [{ values }];
        const categorical = { values };
        if (categories.length) categorical.categories = categories;
        if (options.noValues) delete categorical.values;
        return { metadata: Object.assign({ columns, objects: objects || {} }, options.segment ? { segment: {} } : {}), categorical };
    }

    function makeHost(config, receipts) {
        const constant = !!config.constantIdentity;
        // The identity encodes the identity key of every column handed to withCategory (sorted), so a
        // region identity (Card label only) differs from a joint one (Card label AND Time axis), and two
        // rows of one region share their region identity, as Power BI's category identities do.
        // constantIdentity makes every identity the same key (negative control).
        const makeIdentity = (parts) => {
            const key = constant ? 'row0' : parts.map(p => p.key).sort().join('&');
            // `canon` is the identity; getKey() is only its serialised text. equals() compares identities, so a
            // restored id (receipts.hostRestore, below) whose getKey() text differs still equals the card's own id,
            // as in Desktop (Variance Waterfall 25aa359 / Annotated Trend 8fb45c8).
            return {
                parts, canon: key, getKey: () => key,
                equals: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
                includes: o => !!o && (o.canon !== undefined ? o.canon : o.getKey()) === key,
                hasIdentity: () => true,
                getSelector: () => ({ data: parts.map(p => ({ key: p.key })) }),
                getSelectorsByColumn: () => ({}),
            };
        };
        const makeBuilder = () => {
            const parts = [];
            const builder = {
                withTable: () => builder, withSeries: () => builder, withMeasure: () => builder,
                withCategory: (column, i) => {
                    receipts.withCategoryCalls.push({ queryName: column && column.source ? column.source.queryName : null, index: i });
                    const id = column && column.identity ? column.identity[i] : null;
                    parts.push({ key: id ? id.key : `missing:${i}`, index: i });
                    return builder;
                },
                createSelectionId: () => makeIdentity(parts.slice()),
            };
            return builder;
        };
        const keysOf = id => Array.isArray(id) ? id.map(x => x && x.getKey ? x.getKey() : null) : [id && id.getKey ? id.getKey() : null];
        // The host's selection store: starts at config.hostSelection (identity keys), select() replaces or
        // toggles it the way Power BI's selection manager does, and answers with the held identities.
        let held = (config.hostSelection || []).map(key => makeIdentity([{ key, index: -1 }]));
        let onSelect = null;
        // A bookmark restore in Desktop: ids REBUILT from the saved selectors, equal to the cards' ids with a different
        // getKey() text. They go to the registered callback and stay for getSelectionIds() on the next update.
        receipts.hostRestore = keys => {
            held = keys.map(key => Object.assign(makeIdentity([{ key, index: -1 }]), { getKey: () => `restored|${key}` }));
            if (onSelect) onSelect(held.slice());
        };
        const selection = {
            select: (id, multi) => {
                receipts.selectCalls.push({ keys: keysOf(id), isArray: Array.isArray(id), multi: !!multi });
                const ids = Array.isArray(id) ? id : [id];
                if (multi) {
                    for (const x of ids) {
                        const at = held.findIndex(h => h.getKey() === x.getKey());
                        if (at >= 0) held.splice(at, 1); else held.push(x);
                    }
                } else {
                    held = held.length === 1 && ids.length === 1 && held[0].getKey() === ids[0].getKey() ? [] : ids.slice();
                }
                return Promise.resolve(held.slice());
            },
            clear: () => { receipts.clearCalls++; held = []; return Promise.resolve([]); },
            getSelectionIds: () => held.slice(),
            showContextMenu: (id, pos) => { receipts.contextMenus.push({ keys: id && id.getKey ? [id.getKey()] : [], empty: !(id && id.getKey), pos: { x: Math.round(pos.x * 100) / 100, y: Math.round(pos.y * 100) / 100 } }); return Promise.resolve(); },
            registerOnSelectCallback: cb => { onSelect = cb; }, hasSelection: () => held.length > 0,
        };
        const hc = !!config.highContrast;
        const page = config.pageBackground || '#ffffff';
        const round = v => Math.round(v * 100) / 100;
        const host = {
            colorPalette: {
                isHighContrast: hc,
                // paletteForeground (fxbg cases): a dark page's palette ink; absent = '#14141f' as recorded.
                foreground: { value: hc ? (config.hcForeground || '#ffffff') : (config.paletteForeground || '#14141f') },
                background: { value: hc ? (config.hcBackground || '#000000') : page },
                hyperlink: { value: '#ffff00' }, foregroundSelected: { value: '#ffff00' },
                getColor: () => ({ value: '#0078d4' }),
            },
            locale: 'en-US', allowInteractions: config.allowInteractions === false ? false : true,
            createSelectionIdBuilder: makeBuilder,
            createSelectionManager: () => selection,
            // The mock localisation returns config.strings[key] (render.py loads the real resjson), else the
            // key itself, so a missing key is visible in the DOM. Every call is logged.
            createLocalizationManager: () => {
                receipts.localizationManagers++;
                return { getDisplayName: key => { receipts.stringReads.push(key); return (config.strings && config.strings[key] !== undefined) ? config.strings[key] : key; } };
            },
            tooltipService: {
                show: args => receipts.tooltipShows.push({
                    items: (args.dataItems || []).map(d => [d.displayName, d.value]),
                    keys: (args.identities || []).map(i => i.getKey()),
                    coordinates: (args.coordinates || []).map(round),
                }),
                hide: args => { receipts.tooltipHides.push({ immediately: !!(args && args.immediately) }); },
                move: () => {}, enabled: () => true,
            },
            eventService: {
                renderingStarted: () => { receipts.started++; },
                renderingFinished: () => { receipts.finished++; },
                renderingFailed: (...args) => { receipts.failed.push(args.slice(1).map(v => String(v))); },
            },
            persistProperties: () => { receipts.persistCalls++; }, applyJsonFilter: () => {}, launchUrl: () => {},
        };
        let resolveLicence;
        receipts.licence = new Promise(resolve => { resolveLicence = resolve; });
        const plans = config.licencePlans || { isLicenseInfoAvailable: true, isLicenseUnsupportedEnv: false, plans: [{ state: 1, spIdentifier: 'review-plan' }] };  // 1 = Active, 2 = Warning (bundle constants)
        if (config.noLicenseManager) { setTimeout(resolveLicence, 0); return host; }
        const delay = config.licenceDelayMs || 0;
        const later = value => delay ? new Promise(resolve => setTimeout(() => resolve(value), delay)) : Promise.resolve(value);
        host.licenseManager = {
            getAvailableServicePlans: () => {
                receipts.licenceCalls++;
                if (config.licenceThrow) { setTimeout(resolveLicence, 0); throw new Error('licence service threw'); }
                if (config.licenceReject) return later(null).then(() => Promise.reject(new Error('licence service error'))).finally(() => setTimeout(resolveLicence, 0));
                return later(plans).then(p => { setTimeout(resolveLicence, 0); return p; });
            },
            notifyLicenseRequired: () => { receipts.licenceNotices++; return Promise.resolve(true); },
            notifyFeatureBlocked: () => { receipts.licenceNotices++; return Promise.resolve(true); },
            clearLicenseNotification: () => { receipts.licenceClears++; return Promise.resolve(); },
        };
        return host;
    }

    const instances = {};

    function optionsFor(config) {
        const options = {
            type: 2, viewport: { width: config.width || 480, height: config.height || 260 },
            dataViews: config.noDataView ? [] : [buildDataView(config.rows || [], config.objects, config)],
        };
        if (config.editMode) { options.editMode = true; options.viewMode = 1; }
        return options;
    }

    const freshReceipts = () => ({
        failed: [], started: 0, finished: 0, selectCalls: [], clearCalls: 0, tooltipShows: [], tooltipHides: [],
        contextMenus: [], persistCalls: 0, licenceCalls: 0, licenceNotices: 0, licenceClears: 0,
        localizationManagers: 0, stringReads: [], withCategoryCalls: [], updateMs: [],
    });

    // config: {width, height, pageBackground, highContrast, objects, rows, constantIdentity, segment, strings, ...}
    function mountVisual(config, hostId = 'host') {
        let root = document.getElementById(hostId);
        if (!root) {
            root = document.createElement('div');
            root.id = hostId;
            document.body.appendChild(root);
        }
        root.style.width = `${config.width || 480}px`;
        root.style.height = `${config.height || 260}px`;
        document.body.style.background = config.pageBackground || '#ffffff';
        const receipts = freshReceipts();
        const host = makeHost(config, receipts);
        const visual = new window.ReviewVisual.Visual({ element: root, host });
        const inst = { root, receipts, visual, config, host };
        instances[hostId] = inst;
        inst.options = optionsFor(config);
        const t0 = performance.now();
        visual.update(inst.options);
        receipts.updateMs.push(performance.now() - t0);
        return true;
    }

    // Re-run update() with changed data / objects / size on a mounted instance.
    function updateVisual(hostId, change = {}) {
        const inst = instances[hostId];
        const config = Object.assign(inst.config, change);
        inst.root.style.width = `${config.width}px`;
        inst.root.style.height = `${config.height}px`;
        inst.options = optionsFor(config);
        const t0 = performance.now();
        inst.visual.update(inst.options);
        inst.receipts.updateMs.push(performance.now() - t0);
    }

    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
    // Settle rule: licence resolved, no running animations, two frames, 150 ms.
    async function settle(hostId = 'host') {
        const inst = instances[hostId];
        await inst.receipts.licence;
        await new Promise(r => setTimeout(r, 20));
        const deadline = Date.now() + 4000;
        while (document.getAnimations().length > 0 && Date.now() < deadline) await new Promise(r => setTimeout(r, 25));
        await frame(); await frame();
        await new Promise(r => setTimeout(r, 150));
        return true;
    }

    // The fixed interaction probe the control runs AFTER the DOM and PNG are captured: hover, focus,
    // Escape, Enter, context menu, blur and a background click on the first focus target. Returns the
    // host call log (everything deterministic; no timings).
    async function probe(hostId = 'host') {
        const inst = instances[hostId];
        const r = inst.receipts;
        const all = Array.from(inst.root.querySelectorAll('.kw-card'));
        const first = all[0];
        const log = { escapeDefaultPrevented: null };
        // Hover EVERY focus target, so every card's tooltip payload (population, formats, identity) is in
        // the log; hovering only the first card hid a mutation to the per-card highlight population rule.
        for (const el of all) {
            const b = el.getBoundingClientRect();
            el.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: b.left + 5, clientY: b.top + 5 }));
            el.dispatchEvent(new MouseEvent('mouseleave', { bubbles: false }));
        }
        if (first) {
            const box = first.getBoundingClientRect();
            first.focus();
            const esc = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
            first.dispatchEvent(esc);
            log.escapeDefaultPrevented = esc.defaultPrevented;
            first.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
            await new Promise(res => setTimeout(res, 0));
            first.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: box.left + 3, clientY: box.top + 3 }));
            first.blur();
        }
        const rootDiv = inst.root.querySelector('.codex-visual-root');
        if (rootDiv) rootDiv.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        await new Promise(res => setTimeout(res, 0));
        return Object.assign(log, {
            started: r.started, finished: r.finished, failed: r.failed,
            licenceCalls: r.licenceCalls, licenceNotices: r.licenceNotices, licenceClears: r.licenceClears,
            localizationManagers: r.localizationManagers, stringReads: r.stringReads,
            tooltipShows: r.tooltipShows, tooltipHides: r.tooltipHides,
            selectCalls: r.selectCalls, clearCalls: r.clearCalls, contextMenus: r.contextMenus,
            persistCalls: r.persistCalls, withCategoryCalls: r.withCategoryCalls,
        });
    }

    window.KW = { buildDataView, mountVisual, updateVisual, settle, probe, instances, decode, typedKey, sentinel: KW_HARNESS_SENTINEL };
})();
