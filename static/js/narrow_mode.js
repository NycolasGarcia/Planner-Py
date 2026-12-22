// Modo estreito da tela principal (Multitarefa).
//
// Com painéis laterais empurrando, o <main> fica com só um pedaço da janela,
// mas o CSS responsivo (@media) e o matchMedia olham a janela inteira: a
// página seguia no layout de desktop, espremida. Aqui o conteúdo do <main>
// passa a se comportar como se a janela tivesse a largura que sobrou pra ele
// (2 painéis = metade da tela = layout mobile), e o resto (barra lateral,
// topo, painéis, modais) continua usando a janela real.
//
// CSS: cada @media só de largura (min-/max-width) é reavaliado pras duas
// larguras. Se vale na janela mas não no <main>, a regra original é
// desligada e volta numa cópia só pra fora do <main> (modais contam como
// fora: abrem por cima de tudo). Se não
// vale na janela mas vale no <main>, ganha uma cópia só pra dentro dele
// (:is(main *)). @media com outras condições (orientação, tema…) não mudam.
//
// JS: window.matchMedia de largura responde pela largura do <main> enquanto o
// modo está ligado (e dispara "change"), pros scripts das páginas que
// decidem mobile × desktop por ele.
//
// API: NarrowMode.set(px) liga com essa largura; NarrowMode.set(null) desliga.
(function () {
    let effW = null;          // largura emulada do <main> (null = desligado)
    let lastKey = null;
    const disabled = [];      // [{ rule, media }] @media desligados
    let styleEl = null;

    // ---- leitura das condições de largura ----
    function parseWidth(text) {
        if (!text || text.includes(',')) return null;
        const conds = [];
        for (const part of text.split(/\s+and\s+/i)) {
            const m = part.trim().match(/^\(\s*(min|max)-width\s*:\s*([\d.]+)(px|em|rem)\s*\)$/i);
            if (!m) return null;
            const px = m[3].toLowerCase() === 'px' ? +m[2] : +m[2] * 16;   // em/rem em @media = 16px
            conds.push({ min: m[1].toLowerCase() === 'min', px });
        }
        return conds.length ? conds : null;
    }
    const fits = (conds, w) => conds.every(c => (c.min ? w >= c.px : w <= c.px));

    // ---- seletores: sufixo no último seletor simples (antes do pseudo-elemento) ----
    function splitTop(sel) {
        const out = []; let depth = 0, cur = '';
        for (const ch of sel) {
            if (ch === '(' || ch === '[') depth++;
            else if (ch === ')' || ch === ']') depth--;
            if (ch === ',' && depth === 0) { out.push(cur); cur = ''; } else cur += ch;
        }
        out.push(cur);
        return out.map(s => s.trim()).filter(Boolean);
    }
    const PSEUDO_EL = /::?(before|after|first-line|first-letter|placeholder|selection|marker|backdrop|file-selector-button)\b|::[\w-]+/i;
    function scope(selText, suffix) {
        return splitTop(selText).map(s => {
            const m = s.match(PSEUDO_EL);
            return m ? s.slice(0, m.index) + suffix + s.slice(m.index) : s + suffix;
        }).join(', ');
    }
    // Modal declarado dentro da página abre por cima de tudo: segue a janela.
    const OUTSIDE = ':where(:not(main *), .modal, .modal *)';
    const INSIDE = ':is(main *):not(.modal, .modal *)';
    function scopedRules(group, suffix) {
        let css = '';
        for (const r of group.cssRules) {
            if (r.selectorText !== undefined && r.style) css += `${scope(r.selectorText, suffix)}{${r.style.cssText}}\n`;
            else css += r.cssText + '\n';   // keyframes etc.: sem escopo
        }
        return css;
    }

    function mediaRules() {
        const out = [];
        for (const sheet of document.styleSheets) {
            if (sheet.ownerNode === styleEl) continue;
            let rules; try { rules = sheet.cssRules; } catch (e) { continue; }
            for (const r of rules) if (r.media && r.cssRules && r.type === CSSRule.MEDIA_RULE) out.push(r);
        }
        return out;
    }

    function restore() {
        for (const d of disabled) d.rule.media.mediaText = d.media;
        disabled.length = 0;
        if (styleEl) styleEl.textContent = '';
    }

    function rebuild() {
        const vw = window.innerWidth;
        const rules = mediaRules().concat(disabled.map(d => d.rule)).filter((r, i, a) => a.indexOf(r) === i);
        // só refaz quando muda de que lado de algum breakpoint cada largura cai
        const parsed = rules.map(r => {
            const d = disabled.find(x => x.rule === r);
            const media = d ? d.media : r.media.mediaText;
            return { r, media, conds: parseWidth(media) };
        }).filter(x => x.conds);
        const key = effW == null ? 'off' : parsed.map(x => `${+fits(x.conds, vw)}${+fits(x.conds, effW)}`).join('');
        if (key === lastKey) return;
        lastKey = key;
        restore();
        if (effW == null) return;
        if (!styleEl) {
            styleEl = document.createElement('style');
            styleEl.id = 'narrowModeCss';
            document.head.appendChild(styleEl);
        }
        let css = '';
        for (const { r, media, conds } of parsed) {
            const inWin = fits(conds, vw), inMain = fits(conds, effW);
            if (inWin && !inMain) {
                disabled.push({ rule: r, media });
                r.media.mediaText = 'not all';
                css += `@media ${media}{\n${scopedRules(r, OUTSIDE)}}\n`;
            } else if (!inWin && inMain) {
                css += scopedRules(r, INSIDE);
            }
        }
        styleEl.textContent = css;
    }

    // ---- matchMedia ----
    const nativeMM = window.matchMedia.bind(window);
    const fakes = new Map();
    window.matchMedia = function (query) {
        const conds = parseWidth(String(query).trim());
        if (!conds) return nativeMM(query);
        if (fakes.has(query)) return fakes.get(query);
        const real = nativeMM(query);
        const listeners = new Set();
        const mql = {
            media: query,
            onchange: null,
            get matches() { return effW == null ? real.matches : fits(conds, effW); },
            addEventListener(t, fn) { if (t === 'change' && fn) listeners.add(fn); },
            removeEventListener(t, fn) { listeners.delete(fn); },
            addListener(fn) { if (fn) listeners.add(fn); },
            removeListener(fn) { listeners.delete(fn); },
            dispatchEvent() { return true; },
        };
        let last = mql.matches;
        mql._sync = () => {
            const m = mql.matches;
            if (m === last) return;
            last = m;
            const ev = { matches: m, media: query };
            listeners.forEach(fn => fn.call(mql, ev));
            if (typeof mql.onchange === 'function') mql.onchange.call(mql, ev);
        };
        real.addEventListener('change', () => mql._sync());
        fakes.set(query, mql);
        return mql;
    };

    window.NarrowMode = {
        set(px) {
            const w = px == null ? null : Math.max(0, Math.round(px));
            const changed = (w == null) !== (effW == null) || (w != null && Math.abs(w - effW) >= 1);
            effW = w;
            document.documentElement.classList.toggle('sp-narrow', w != null);
            if (!changed) return;
            rebuild();
            fakes.forEach(m => m._sync());
        },
        width: () => effW,
    };
})();
