// Editor de nota compartilhado (Notas, painel de notas do board e painel
// lateral da Multitarefa). A toolbar fica em note_toolbar.js; aqui:
//
//   NoteEditor.render(el, texto, { accent })  markdown -> HTML limpo no el
//   NoteEditor.createAutosave({ save, ... })  salva com espera, avisa erro,
//                                             tenta de novo e salva ao sair
//
// Depende de marked (static/js/marked.min.js) e DOMPurify
// (static/dompurify/purify.min.js); Mermaid e highlight.js são carregados
// sob demanda, só quando a nota tem diagrama ou bloco de código.
(function () {
    const loaded = {};
    function loadScript(src) {
        if (!loaded[src]) {
            loaded[src] = new Promise((ok, fail) => {
                const s = document.createElement('script');
                s.src = src; s.onload = ok; s.onerror = fail;
                document.head.appendChild(s);
            });
        }
        return loaded[src];
    }
    function loadCss(href) {
        if (document.querySelector(`link[href="${href}"]`)) return;
        const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href;
        document.head.appendChild(l);
    }
    async function ensureMarkdown() {
        if (!window.marked) await loadScript('/static/js/marked.min.js');
        if (!window.DOMPurify) await loadScript('/static/dompurify/purify.min.js');
        if (!ensureMarkdown.done) { marked.use({ breaks: true, gfm: true }); ensureMarkdown.done = true; }
    }
    async function ensureMermaid() {
        if (!window.mermaid) await loadScript('/static/mermaid/mermaid.min.js');
        if (!ensureMermaid.done) {
            mermaid.initialize({ startOnLoad: false, theme: document.documentElement.dataset.bsTheme === 'light' ? 'default' : 'dark' });
            ensureMermaid.done = true;
        }
    }
    async function ensureHighlight() {
        loadCss('/static/highlight/styles/github-dark.min.css');
        if (!window.hljs) await loadScript('/static/highlight/highlight.min.js');
    }

    // HTML de nota nunca roda script: <script>, on*=, javascript: etc. saem.
    // Checkbox de tarefa (- [ ]) fica, mas desabilitado como o marked gera.
    function toSafeHtml(text) {
        const raw = marked.parse(text || '');
        return DOMPurify.sanitize(raw, { ADD_ATTR: ['target'] });
    }

    // accent: 'secondary' (neutro), 'accent' (Cor Principal) ou uma cor do
    // Bootstrap: tinge títulos, citações, tabelas, linhas e checkboxes.
    function decorate(el, accent) {
        const { colorVar } = window.Planner;
        const tinted = accent && accent !== 'secondary';
        el.querySelectorAll('pre code:not(.language-mermaid)').forEach(code => {
            if (window.hljs && !code.dataset.highlighted) hljs.highlightElement(code);
            const pre = code.parentElement;
            pre.style.position = 'relative';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-sm btn-outline-secondary position-absolute top-0 end-0 m-1';
            btn.title = 'Copiar';
            btn.innerHTML = '<i class="bi bi-clipboard"></i>';
            btn.addEventListener('click', () => {
                navigator.clipboard.writeText(code.textContent).then(() => {
                    btn.innerHTML = '<i class="bi bi-check"></i>';
                    setTimeout(() => { btn.innerHTML = '<i class="bi bi-clipboard"></i>'; }, 1500);
                });
            });
            pre.appendChild(btn);
        });
        el.querySelectorAll('table').forEach(t => {
            t.classList.add('table', 'table-bordered', 'table-sm', 'my-2');
            if (tinted) {
                // border-color não é herdável: cada célula recebe a sua
                t.style.setProperty('--bs-table-border-color', colorVar(accent));
                t.querySelectorAll('td, th').forEach(cell => { cell.style.borderColor = colorVar(accent); });
            }
        });
        el.querySelectorAll('blockquote').forEach(bq =>
            bq.classList.add('border-start', `border-${accent || 'secondary'}`, 'border-3', 'ps-3', 'text-secondary', 'my-2'));
        if (!tinted) return;
        el.querySelectorAll('hr').forEach(hr => hr.classList.add(`border-${accent}`, 'border-2', 'opacity-75'));
        el.querySelectorAll('h1, h2, h3, h4, h5, h6, del, s').forEach(h => h.classList.add(`text-${accent}`));
        el.querySelectorAll('input[type="checkbox"]').forEach(cb => {
            // checkbox nativo desmarcado ignora accent-color/border-color:
            // desenha a caixa na mão, com o mesmo tique SVG do Bootstrap
            Object.assign(cb.style, {
                appearance: 'none', webkitAppearance: 'none', width: '1em', height: '1em',
                verticalAlign: 'middle', border: `2px solid ${colorVar(accent)}`, borderRadius: '0.25em',
                backgroundRepeat: 'no-repeat', backgroundPosition: 'center', backgroundSize: '0.75em',
            });
            if (cb.checked) {
                cb.style.backgroundColor = colorVar(accent);
                cb.style.backgroundImage = "url(\"data:image/svg+xml,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20'%3e%3cpath fill='none' stroke='%23fff' stroke-linecap='round' stroke-linejoin='round' stroke-width='3' d='m6 10 3 3 6-6'/%3e%3c/svg%3e\")";
            }
        });
    }

    async function render(el, text, opts = {}) {
        await ensureMarkdown();
        el.innerHTML = toSafeHtml(text);
        const hasCode = el.querySelector('pre code:not(.language-mermaid)');
        const hasMermaid = el.querySelector('code.language-mermaid');
        if (hasCode) { try { await ensureHighlight(); } catch (e) { /* sem realce */ } }
        decorate(el, opts.accent || 'secondary');
        if (hasMermaid) {
            el.querySelectorAll('code.language-mermaid').forEach(code => {
                const d = document.createElement('div');
                d.className = 'mermaid';
                d.textContent = code.textContent;
                code.parentElement.replaceWith(d);
            });
            try {
                await ensureMermaid();
                // mermaid mede o texto: espera o container estar visível
                for (let i = 0; i < 60; i++) {
                    const r = el.getBoundingClientRect();
                    if (r.width > 0 && r.height > 0) break;
                    await new Promise(requestAnimationFrame);
                }
                await mermaid.run({ nodes: el.querySelectorAll('.mermaid') });
            } catch (e) { /* diagrama inválido: fica o texto */ }
        }
    }

    // previewRender pro EasyMDE: renderiza por conta própria e devolve null
    // (o sinal da lib pra não reescrever o container por cima).
    const previewRender = (getOpts) => (plainText, previewEl) => {
        render(previewEl, plainText, getOpts ? getOpts() : {});
        return null;
    };

    // ---------- autosave ----------
    // save(): async, lança erro se não gravou. keepaliveSave(): envio sem
    // esperar resposta, usado ao fechar/sair da página.
    // touch() marca alteração e agenda; flush() salva já (espera o que estiver
    // em andamento); reset() descarta o pendente (ex: trocou de nota).
    // Se o texto mudar durante o envio, continua pendente. Erro: avisa
    // (onError) e tenta de novo com espera crescente, até 30 s.
    function createAutosave({ save, keepaliveSave, delay = 800, onSaved, onError }) {
        let dirty = false, gen = 0, timer = null, inflight = null, failures = 0;
        const schedule = (ms) => { clearTimeout(timer); timer = setTimeout(() => self.flush(), ms); };
        const self = {
            get dirty() { return dirty; },
            touch() { dirty = true; gen++; schedule(delay); },
            reset() { dirty = false; gen++; clearTimeout(timer); },
            async flush() {
                clearTimeout(timer);
                if (inflight) await inflight.catch(() => {});
                if (!dirty) return true;
                const mine = gen;
                inflight = Promise.resolve().then(save);
                try {
                    await inflight;
                    if (gen === mine) dirty = false;
                    failures = 0;
                    if (onSaved) onSaved();
                    return true;
                } catch (e) {
                    failures++;
                    if (onError) onError(e);
                    schedule(Math.min(30000, 2000 * 2 ** (failures - 1)));
                    return false;
                } finally {
                    inflight = null;
                }
            },
        };
        const leave = () => { if (dirty && keepaliveSave) { keepaliveSave(); dirty = false; } };
        window.addEventListener('pagehide', leave);
        document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') self.flush(); });
        return self;
    }

    window.NoteEditor = { render, previewRender, createAutosave, ensureMarkdown, loadScript, loadCss };
})();
