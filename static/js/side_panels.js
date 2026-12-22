// Painéis laterais (Multitarefa): um painel por tipo de objeto (nota, evento,
// lista, projeto), até multitarefa.max_paineis abertos ao mesmo tempo, ao
// lado da tela normal. Markup/CSS em templates/common/side_panels.html.
//
// - Offcanvas do Bootstrap sem backdrop e com scroll: a tela de trás segue
//   usável; o painel só sai pelo "Fechar" (Esc, clique fora e o ☰ do mobile
//   não fecham).
// - Paisagem: lado a lado da direita pra esquerda, o mais novo na borda.
//   Retrato: a tela divide em cima (tela normal) e embaixo (painéis
//   empilhados). "Empurrar" encolhe a tela normal pra nada ficar escondido;
//   desligado, os painéis sobrepõem.
// - Abrir um a mais que o limite fecha o mais antigo; chamar um tipo já
//   aberto só destaca ele.
// - O que está aberto sobrevive à troca de aba (sessionStorage).
// - Atalhos: Ctrl+N/E/T/P só abrem o painel, sem criar nada (pode ser só
//   consulta; criar é o +). Com o Multitarefa desligado, criam na tela normal.
(function () {
    const root = document.getElementById('sidePanels');
    if (!root || !window.bootstrap) return;

    // ---------- settings ----------
    const S = () => window.__settings || {};
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const enabled = () => S()['multitarefa.ativo'] !== 'false';
    // Retrato (celular em pé, janela mais alta que larga): um painel por vez;
    // vários só na orientação de desktop.
    const maxPanels = () => (window.matchMedia('(orientation: portrait)').matches
        ? 1 : clamp(parseInt(S()['multitarefa.max_paineis'], 10) || 2, 1, 4));
    const push = () => S()['multitarefa.empurrar'] !== 'false';
    const fontPct = () => clamp(parseInt(S()['multitarefa.fonte'], 10) || 100, 70, 150);

    // ---------- utilidades ----------
    const COLORS = ['primary', 'secondary', 'success', 'danger', 'warning', 'info'];
    const colorOr = (c) => (COLORS.includes(c) ? c : 'accent');
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const RANKS = { 1: ['Fazer', 'danger'], 2: ['Agendar', 'primary'], 3: ['Delegar', 'warning'], 4: ['Deletar', 'secondary'] };
    const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
    const ddmm = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : '');
    const counter = (d, n) => {
        const mode = S()['tarefas.contador'] || 'absoluto';
        if (mode === 'nenhum' || !n) return '';
        return mode === 'percentual' ? `${Math.round(100 * d / n)}%` : `${d}/${n}`;
    };
    async function api(method, url, body) {
        const r = await fetch(url, {
            method, headers: { 'Content-Type': 'application/json' },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
        if (!r.ok) { const e = new Error(`HTTP ${r.status}`); e.status = r.status; throw e; }
        return r.status === 204 ? null : r.json();
    }
    // avisa a página de trás (quem quiser recarrega o que mostra)
    const changed = (kind, id) => window.dispatchEvent(new CustomEvent('sidepanel:changed', { detail: { kind, id } }));

    // ---------- chips de vínculo (clicar abre no painel do tipo) ----------
    const CHIP_ICON = { note: 'bi-journal-text', folder: 'bi-folder2', event: 'bi-calendar-event', tasklist: 'bi-check2-square', project: 'bi-kanban' };
    function linkChips(D) {
        const out = [];
        const add = (kind, id, label, extra) => out.push({ kind, id, label, ...extra });
        const slot = (it) => it && add(it.kind, it.id, it.title);
        slot(D.nota); slot(D.pasta);
        (D.notas || []).forEach(n => add('note', n.id, n.title));
        (D.evento || []).forEach(e => add('event', e.id, e.name));
        (D.tasklist || []).forEach(t => add('tasklist', t.id, t.name));
        (D.projeto || []).forEach(p => add('project', p.project_id,
            p.card_name ? `${p.project_name} › ${p.card_name}` : p.project_name, { col: p.column_id }));
        return out;
    }
    function renderChips(box, D) {
        const chips = linkChips(D);
        box.innerHTML = chips.map((c, i) =>
            `<span class="badge rounded-pill text-bg-secondary sp-chip" data-i="${i}" title="Abrir">
                <i class="bi ${CHIP_ICON[c.kind]}"></i> ${esc(c.label)}</span>`).join('');
        box.querySelectorAll('.sp-chip').forEach(el => el.addEventListener('click', () => {
            const c = chips[+el.dataset.i];
            if (c.kind === 'folder') { location.href = `/notes?folder=${c.id}`; return; }
            Panels.open(c.kind, { id: c.id, col: c.col });
        }));
    }

    // ---------- painel genérico ----------
    // cfg: label, linkKind, nameField, icon, list(), get(id), create(), tabUrl(id),
    //      fill(ctrl, data), flush?(), extra?(), restore?(state), hasPin
    function makePanel(kind, cfg) {
        const el = root.querySelector(`.side-panel[data-kind="${kind}"]`);
        const $ = (sel) => el.querySelector(sel);
        const ctrl = { kind, el, $, id: null, data: null, cfg };
        const off = bootstrap.Offcanvas.getOrCreateInstance(el);
        ctrl.off = off;

        // cor/ícone: os seletores compartilhados acham o input pelo seletor
        const colorInput = $('.sp-color-input'), iconInput = $('.sp-icon-input');
        colorInput.id = `sp-${kind}-color`; iconInput.id = `sp-${kind}-icon`;
        Object.assign($('.sp-color-btn').dataset, { bsToggle: 'modal', bsTarget: '#colorPickerModal', targetInput: `#${colorInput.id}` });
        Object.assign($('.sp-icon-btn').dataset, { bsToggle: 'modal', bsTarget: '#iconPickerModal', targetInput: `#${iconInput.id}` });

        ctrl.save = async (fields) => {
            if (!ctrl.id) return null;
            const data = await api('PUT', cfg.url(ctrl.id), fields);
            ctrl.data = { ...ctrl.data, ...data };
            fillHead();
            changed(kind, ctrl.id);
            return data;
        };
        function fillHead() {
            const d = ctrl.data;
            const name = d[cfg.nameField] || '';
            $('.sp-pick-label').textContent = name || cfg.label;
            if (document.activeElement !== $('.sp-name')) $('.sp-name').value = name;
            colorInput.value = d.color || '';
            $('.sp-color-dot').className = `rounded-circle d-inline-block bg-${colorOr(d.color)} sp-color-dot`;
            iconInput.value = d.icon || '';
            $('.sp-icon-preview').className = `bi ${d.icon || cfg.icon} sp-icon-preview`;
            const pin = $('.sp-pin');
            if (pin) {
                pin.classList.toggle('active', !!d.is_pinned);
                pin.querySelector('i').className = d.is_pinned ? 'bi bi-pin-fill' : 'bi bi-pin';
                pin.title = d.is_pinned ? 'Desafixar' : 'Fixar';
            }
        }
        function setEmpty(empty) {
            $('.sp-empty').classList.toggle('d-none', !empty);
            $('.sp-content').classList.toggle('d-none', empty);
            $('.sp-open-tab').classList.toggle('invisible', empty);
            if (empty) { $('.sp-pick-label').textContent = cfg.label; }
        }
        ctrl.refreshLinks = async () => {
            if (!ctrl.id) return;
            try { renderChips($('.sp-links'), await api('GET', `/api/links/${cfg.linkKind}/${ctrl.id}`)); }
            catch (e) { $('.sp-links').innerHTML = ''; }
        };
        ctrl.load = async (id, opts = {}) => {
            await ctrl.flush();
            let data = null;
            try { data = await cfg.get(id); } catch (e) { data = null; }
            if (!data || data.deleted_at) { ctrl.clear(); return false; }
            ctrl.id = data.id; ctrl.data = data;
            setEmpty(false);
            fillHead();
            await cfg.fill(ctrl, data, opts);
            ctrl.refreshLinks();
            Panels.persist();
            return true;
        };
        ctrl.reload = () => (ctrl.id ? ctrl.load(ctrl.id, { keep: true }) : null);
        ctrl.clear = () => {
            ctrl.id = null; ctrl.data = null;
            setEmpty(true);
            cfg.clear && cfg.clear(ctrl);
            Panels.persist();
        };
        ctrl.create = async () => {
            await ctrl.flush();
            const data = await cfg.create();
            changed(kind, data.id);
            await ctrl.load(data.id, { isNew: true });
            const name = $('.sp-name');
            name.focus(); name.select();
        };
        ctrl.flush = async () => { if (cfg.flush) await cfg.flush(ctrl); };
        ctrl.state = () => ({ kind, id: ctrl.id, ...(cfg.extra ? cfg.extra(ctrl) : {}) });

        // ---- cabeçalho: seletor ----
        const menu = $('.sp-pick-menu'), search = $('.sp-pick-search'), listEl = $('.sp-pick-list');
        let items = [];
        function renderPick() {
            const q = search.value.trim().toLowerCase();
            const shown = items.filter(it => !q || it.name.toLowerCase().includes(q)).slice(0, 80);
            listEl.innerHTML = shown.map(it => `
                <button type="button" class="dropdown-item d-flex align-items-center gap-2 ${it.id === ctrl.id ? 'active' : ''}" data-id="${it.id}">
                    <i class="bi ${esc(it.icon || cfg.icon)} text-${colorOr(it.color)}"></i>
                    <span class="text-truncate flex-grow-1">${esc(it.name)}</span>
                    ${it.sub ? `<small class="text-secondary flex-shrink-0">${esc(it.sub)}</small>` : ''}
                </button>`).join('') || '<div class="small text-secondary p-2">Nada encontrado</div>';
            listEl.querySelectorAll('[data-id]').forEach(b => b.addEventListener('click', () => {
                closeMenu();
                ctrl.load(+b.dataset.id);
            }));
        }
        function closeMenu() { menu.classList.add('d-none'); }
        ctrl.openMenu = async () => {
            menu.classList.remove('d-none');
            search.value = '';
            listEl.innerHTML = '<div class="small text-secondary p-2">Carregando…</div>';
            search.focus();
            try { items = await cfg.list(); } catch (e) { items = []; }
            renderPick();
        };
        $('.sp-pick-btn').addEventListener('click', () => (menu.classList.contains('d-none') ? ctrl.openMenu() : closeMenu()));
        search.addEventListener('input', renderPick);
        search.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') { const first = listEl.querySelector('[data-id]'); if (first) first.click(); }
        });
        document.addEventListener('pointerdown', (e) => {
            if (!menu.classList.contains('d-none') && !e.target.closest('.sp-pick-menu, .sp-pick-btn')) closeMenu();
        });

        $('.sp-new').addEventListener('click', () => ctrl.create());
        $('.sp-close').addEventListener('click', () => Panels.close(kind));

        // ---- linha do item ----
        $('.sp-name').addEventListener('change', async (e) => {
            const v = e.target.value.trim();
            if (!v) { e.target.value = ctrl.data ? ctrl.data[cfg.nameField] : ''; return; }
            await ctrl.save({ [cfg.nameField]: v });
            ctrl.refreshLinks();
        });
        $('.sp-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') e.target.blur(); });
        colorInput.addEventListener('change', () => ctrl.save({ color: colorInput.value || null }));
        iconInput.addEventListener('change', () => ctrl.save({ icon: iconInput.value || null }));
        $('.sp-link').addEventListener('click', () => {
            if (!ctrl.id) return;
            window.openLinkModal(cfg.linkKind, ctrl.id, {
                title: ctrl.data[cfg.nameField],
                onChange: () => { ctrl.reload(); changed(kind, ctrl.id); },
            });
        });
        $('.sp-pin')?.addEventListener('click', () => ctrl.save({ is_pinned: !ctrl.data.is_pinned }));
        $('.sp-delete').addEventListener('click', async () => {
            if (!ctrl.id) return;
            const id = ctrl.id;
            await ctrl.flush();
            await api('DELETE', cfg.url(id));
            changed(kind, id);
            ctrl.clear();
        });
        $('.sp-open-tab').addEventListener('click', async (e) => {
            e.preventDefault();
            if (!ctrl.id) return;
            const url = cfg.tabUrl(ctrl.id, ctrl);
            await Panels.close(kind);
            location.href = url;
        });

        setEmpty(true);
        return ctrl;
    }

    // ================= NOTA =================
    let mde = null, mdeLoading = null, noteTimer = null, noteDirty = false, noteFilling = false;
    function loadScript(src) {
        return new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
    }
    function loadCss(href) {
        if (document.querySelector(`link[href="${href}"]`)) return;
        const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href; document.head.appendChild(l);
    }
    async function ensureEditor(ctrl) {
        if (mde) return mde;
        if (!mdeLoading) {
            mdeLoading = (async () => {
                loadCss('/static/easymde/easymde.min.css');
                if (!window.marked) await loadScript('/static/js/marked.min.js');
                if (!window.EasyMDE) await loadScript('/static/easymde/easymde.min.js');
                if (!window.noteEditorToolbar) await loadScript('/static/js/note_toolbar.js');
                // painel estreito: sem "lado a lado"/"tela cheia"; sem separador duplicado
                const tb = noteEditorToolbar({ beforeToggle: () => flushNote(ctrl) })
                    .filter(b => !(b && b.name && ['side-by-side', 'fullscreen'].includes(b.name)))
                    .filter((b, i, a) => !(b === '|' && (i === 0 || a[i - 1] === '|' || i === a.length - 1)));
                mde = new EasyMDE({
                    element: ctrl.$('.sp-note-text'),
                    autoDownloadFontAwesome: false,
                    spellChecker: false,
                    status: false,
                    minHeight: '10em',
                    toolbar: tb,
                    shortcuts: noteEditorShortcutsOff(),
                    previewRender: (t) => (window.marked ? marked.parse(t || '') : esc(t)),
                });
                bindNoteEditorShortcuts(mde);
                mde.codemirror.on('change', () => {
                    if (noteFilling) return;
                    noteDirty = true;
                    clearTimeout(noteTimer);
                    noteTimer = setTimeout(() => flushNote(ctrl), 800);
                });
                mde.codemirror.on('blur', () => flushNote(ctrl));
                return mde;
            })();
        }
        return mdeLoading;
    }
    async function flushNote(ctrl, keepalive) {
        clearTimeout(noteTimer);
        if (!noteDirty || !mde || !ctrl.id) return;
        noteDirty = false;
        const body = JSON.stringify({ text: mde.value() });
        if (keepalive) {
            fetch(`/api/notes/${ctrl.id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body, keepalive: true });
            return;
        }
        await fetch(`/api/notes/${ctrl.id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body });
        changed('note', ctrl.id);
    }
    const notePanel = makePanel('note', {
        label: 'Nota', linkKind: 'note', nameField: 'title', icon: 'bi-journal-text', hasPin: true,
        url: (id) => `/api/notes/${id}`,
        list: async () => (await api('GET', '/api/notes')).filter(n => !n.deleted_at)
            .map(n => ({ id: n.id, name: n.title, icon: n.icon, color: n.color })),
        get: (id) => api('GET', `/api/notes/${id}`),
        create: () => api('POST', '/api/notes', { title: 'Nova nota' }),
        tabUrl: (id) => `/notes?open=${id}`,
        async fill(ctrl, data, opts) {
            const ed = await ensureEditor(ctrl);
            noteFilling = true;
            if (!opts.keep || ed.value() !== (data.text || '')) ed.value(data.text || '');
            noteFilling = false;
            noteDirty = false;
            // nota recém-criada sempre em edição; as outras seguem o setting
            const wantPreview = !opts.isNew && !opts.keep && S()['notas.default_open_mode'] === 'preview';
            if (!opts.keep && ed.isPreviewActive() !== wantPreview) EasyMDE.togglePreview(ed);
            setTimeout(() => ed.codemirror.refresh(), 0);
        },
        flush: (ctrl) => flushNote(ctrl),
        clear() { if (mde) { noteFilling = true; mde.value(''); noteFilling = false; noteDirty = false; } },
    });
    window.addEventListener('beforeunload', () => flushNote(notePanel, true));

    // ================= EVENTO =================
    function evFields(ctrl) {
        const f = (k) => ctrl.$(`[data-ev="${k}"]`);
        return { f, rec: f('recurrence_enabled'), type: f('recurrence_type'), dur: f('duration_on') };
    }
    function evSync(ctrl) {
        const { f, rec, type, dur } = evFields(ctrl);
        ctrl.$('.sp-ev-rec').classList.toggle('d-none', !rec.checked);
        f('recurrence_end').disabled = !rec.checked;
        ctrl.el.querySelectorAll('[data-rec]').forEach(x => x.classList.toggle('d-none', x.dataset.rec !== type.value));
        ctrl.$('[data-rec-hint]').classList.toggle('d-none', !['weekdays', 'monthday'].includes(type.value));
        ctrl.$('.sp-ev-dur').classList.toggle('d-none', !dur.checked);
        // dia âncora (o da data de início) sempre marcado e travado; com
        // duração, os demais ficam travados também (mesma regra de Eventos)
        const ds = f('date_start').value;
        if (!ds) return;
        const [y, m, d] = ds.split('-').map(Number);
        const wdAnchor = (new Date(y, m - 1, d).getDay() + 6) % 7;
        ctrl.el.querySelectorAll('[data-wd]').forEach(cb => {
            const a = +cb.dataset.wd === wdAnchor;
            if (a) cb.checked = true;
            cb.disabled = a || dur.checked;
        });
        ctrl.el.querySelectorAll('[data-md]').forEach(cb => {
            const a = +cb.dataset.md === d;
            if (a) cb.checked = true;
            cb.disabled = a || dur.checked;
        });
    }
    function evCollect(ctrl) {
        const { f, rec, type, dur } = evFields(ctrl);
        const wds = [...ctrl.el.querySelectorAll('[data-wd]')].filter(c => c.checked).map(c => +c.dataset.wd);
        const mds = [...ctrl.el.querySelectorAll('[data-md]')].filter(c => c.checked).map(c => +c.dataset.md);
        return {
            date_start: f('date_start').value,
            time_start: f('time_start').value || null,
            time_end: f('time_end').value || null,
            duration_days: dur.checked ? (parseInt(f('duration_days').value, 10) || null) : null,
            description: f('description').value.trim() || null,
            recurrence_enabled: rec.checked,
            recurrence_type: rec.checked ? type.value : null,
            recurrence_end: rec.checked ? (f('recurrence_end').value || null) : null,
            recurrence_interval: type.value === 'interval' ? (parseInt(f('recurrence_interval').value, 10) || null) : null,
            recurrence_weekdays: type.value === 'weekdays' ? wds : [],
            recurrence_monthdays: type.value === 'monthday' ? mds : [],
        };
    }
    const eventPanel = makePanel('event', {
        label: 'Evento', linkKind: 'event', nameField: 'name', icon: 'bi-calendar-event',
        url: (id) => `/api/events/${id}`,
        list: async () => (await api('GET', '/api/links/candidates/event'))
            .map(e => ({ id: e.id, name: e.name, icon: e.icon, color: e.color, sub: ddmm(e.date) })),
        get: (id) => api('GET', `/api/events/${id}`),
        create: () => api('POST', '/api/events', { name: 'Novo evento', date_start: todayIso() }),
        tabUrl: (id) => `/events?open=${id}`,
        fill(ctrl, e) {
            const { f, rec, type, dur } = evFields(ctrl);
            f('date_start').value = e.date_start || '';
            f('recurrence_end').value = e.recurrence_end || '';
            f('time_start').value = e.time_start ? e.time_start.slice(0, 5) : '';
            f('time_end').value = e.time_end ? e.time_end.slice(0, 5) : '';
            rec.checked = !!e.recurrence_enabled;
            type.value = e.recurrence_type || 'weekdays';
            f('recurrence_interval').value = e.recurrence_interval || '';
            ctrl.el.querySelectorAll('[data-wd]').forEach(c => { c.checked = (e.recurrence_weekdays || []).includes(+c.dataset.wd); });
            ctrl.el.querySelectorAll('[data-md]').forEach(c => { c.checked = (e.recurrence_monthdays || []).includes(+c.dataset.md); });
            dur.checked = !!(e.duration_days && e.duration_days > 1);
            f('duration_days').value = e.duration_days || 2;
            f('description').value = e.description || '';
            ctrl.$('.sp-ev-desc-count').textContent = `${f('description').value.length}/200`;
            evSync(ctrl);
        },
    });
    eventPanel.el.querySelector('[data-ev="description"]').addEventListener('input', (e) => {
        eventPanel.$('.sp-ev-desc-count').textContent = `${e.target.value.length}/200`;
    });
    // qualquer campo do form salva sozinho (igual à aba Eventos)
    eventPanel.el.querySelector('.sp-content').addEventListener('change', async (e) => {
        if (!e.target.closest('[data-ev], [data-wd], [data-md]')) return;
        evSync(eventPanel);
        const payload = evCollect(eventPanel);
        if (!payload.date_start) return;
        const saved = await eventPanel.save(payload);
        if (saved) eventPanel.cfg.fill(eventPanel, saved);
    });

    // ================= LISTA =================
    function taskRow(t) {
        return `<div class="sp-task ${t.is_done ? 'done' : ''}" data-id="${t.id}">
            <input type="checkbox" class="form-check-input mt-0 flex-shrink-0" ${t.is_done ? 'checked' : ''}>
            <span class="sp-task-name" title="Clique pra renomear">${esc(t.name)}</span>
            <button type="button" class="btn btn-sm btn-link text-danger p-0 sp-task-del" title="Excluir tarefa"><i class="bi bi-x-lg"></i></button>
        </div>`;
    }
    const listPanel = makePanel('tasklist', {
        label: 'Lista', linkKind: 'tasklist', nameField: 'name', icon: 'bi-list-check', hasPin: true,
        url: (id) => `/api/tasklists/${id}`,
        list: async () => (await api('GET', '/api/tasklists')).filter(t => !t.deleted_at)
            .map(t => ({ id: t.id, name: t.name, icon: t.icon, color: t.color, sub: counter(t.done_count, t.task_count) })),
        get: (id) => api('GET', `/api/tasklists/${id}`),
        create: () => api('POST', '/api/tasklists', { name: 'Nova lista' }),
        tabUrl: (id) => `/tasks?open_list=${id}`,
        fill(ctrl, tl) {
            const tasks = tl.tasks || [];
            const done = tasks.filter(t => t.is_done).length;
            const r = RANKS[tl.rank];
            ctrl.$('.sp-rank').innerHTML = r ? `<span class="badge text-bg-${r[1]}">${r[0]}</span>` : '';
            const dl = tl.deadline;
            const late = dl && dl.date < todayIso() && done < tasks.length && tasks.length;
            ctrl.$('.sp-deadline').innerHTML = dl
                ? `<span class="${late ? 'text-danger' : ''}"><i class="bi bi-calendar-event"></i> ${ddmm(dl.date)}${dl.recurrence_enabled ? ' <i class="bi bi-arrow-repeat"></i>' : ''}</span>` : '';
            ctrl.$('.sp-count').textContent = counter(done, tasks.length);
            ctrl.$('.sp-bar').style.width = tasks.length ? `${100 * done / tasks.length}%` : '0%';
            const showDone = S()['tarefas.exibir_concluidas'] !== 'false';
            ctrl.$('.sp-tasks').innerHTML = tasks.filter(t => !t.is_done).map(taskRow).join('')
                || (tasks.length ? '' : '<div class="small text-secondary">Nenhuma tarefa ainda.</div>');
            ctrl.$('.sp-tasks-done').innerHTML = tasks.filter(t => t.is_done).map(taskRow).join('');
            ctrl.$('.sp-done-wrap').classList.toggle('d-none', !showDone || !done);
        },
    });
    async function listMutate(fn) {
        await fn();
        await listPanel.reload();
        changed('tasklist', listPanel.id);
        if (Panels.isOpen('project')) projectPanel.reload();   // progresso do card
    }
    listPanel.el.querySelector('.sp-content').addEventListener('click', (e) => {
        const row = e.target.closest('.sp-task');
        if (!row) return;
        const id = +row.dataset.id;
        if (e.target.matches('input[type=checkbox]')) {
            listMutate(() => api('POST', `/api/tasks/${id}/toggle`));
        } else if (e.target.closest('.sp-task-del')) {
            listMutate(() => api('DELETE', `/api/tasks/${id}`));
        } else if (e.target.closest('.sp-task-name') && !row.querySelector('input[type=text]')) {
            const span = row.querySelector('.sp-task-name');
            const inp = document.createElement('input');
            inp.type = 'text'; inp.className = 'form-control form-control-sm'; inp.value = span.textContent;
            span.replaceWith(inp); inp.focus(); inp.select();
            let done = false;
            const finish = (save) => {
                if (done) return; done = true;
                const v = inp.value.trim();
                if (save && v && v !== span.textContent) listMutate(() => api('PUT', `/api/tasks/${id}`, { name: v }));
                else inp.replaceWith(span);
            };
            inp.addEventListener('keydown', (k) => { if (k.key === 'Enter') finish(true); if (k.key === 'Escape') finish(false); });
            inp.addEventListener('blur', () => finish(true));
        }
    });
    listPanel.el.querySelector('.sp-new-task').addEventListener('keydown', async (e) => {
        if (e.key !== 'Enter' || !listPanel.id) return;
        const v = e.target.value.trim();
        if (!v) return;
        e.target.value = '';
        await listMutate(() => api('POST', `/api/tasklists/${listPanel.id}/tasks`, { name: v }));
        e.target.focus();
    });
    listPanel.el.querySelector('.sp-complete-all').addEventListener('click', () => {
        if (listPanel.id) listMutate(() => api('POST', `/api/tasklists/${listPanel.id}/tasks/complete-all`));
    });

    // ================= PROJETO =================
    let colIdx = 0, wantCol = null;
    const openCards = new Set();
    function renderProject(ctrl) {
        const p = ctrl.data;
        const cols = p.columns || [];
        if (wantCol != null) {
            const i = cols.findIndex(c => c.id === wantCol);
            if (i >= 0) colIdx = i;
            wantCol = null;
        }
        colIdx = clamp(colIdx, 0, Math.max(0, cols.length - 1));
        const c = cols[colIdx];
        const name = ctrl.$('.sp-col-name');
        if (!c) {
            name.textContent = 'Sem colunas'; name.className = 'sp-col-name';
            ctrl.$('.sp-cards').innerHTML = ''; ctrl.$('.sp-col-dots').innerHTML = '';
            ctrl.$('.sp-new-card').classList.add('d-none');
            return;
        }
        ctrl.$('.sp-new-card').classList.remove('d-none');
        const col = colorOr(c.color);
        name.textContent = `${c.name} · ${colIdx + 1}/${cols.length}`;
        name.className = `sp-col-name bg-${col}-subtle text-${col}-emphasis`;
        ctrl.$('.sp-col-prev').disabled = colIdx === 0;
        ctrl.$('.sp-col-next').disabled = colIdx === cols.length - 1;
        ctrl.$('.sp-col-dots').innerHTML = cols.map((k, i) =>
            `<button type="button" class="bg-${colorOr(k.color)} ${i === colIdx ? 'active' : ''}" title="${esc(k.name)}" data-go="${i}"></button>`).join('');
        const cards = c.cards || [];
        ctrl.$('.sp-cards').innerHTML = cards.map(card => {
            const r = RANKS[card.rank];
            const prog = card.task_progress;
            return `<div class="sp-card ${openCards.has(card.id) ? 'open' : ''}" style="--sp-c: var(--bs-${col})" data-id="${card.id}">
                <div class="d-flex align-items-center gap-1">
                    <span class="fw-semibold text-truncate">${esc(card.name)}</span>
                    <span class="ms-auto"></span>
                    ${r ? `<span class="badge text-bg-${r[1]}">${r[0]}</span>` : ''}
                    ${card.deadline ? `<small class="text-secondary"><i class="bi bi-calendar-event"></i> ${ddmm(card.deadline.date)}</small>` : ''}
                    ${prog && prog.total ? `<small class="text-secondary">${counter(prog.done, prog.total)}</small>` : ''}
                </div>
                <div class="sp-card-more mt-1">
                    ${card.tasklist_id ? '' : `<input type="text" class="form-control form-control-sm mb-1 sp-card-name" value="${esc(card.name)}">`}
                    <div class="d-flex flex-wrap gap-1 mb-1 sp-card-links"></div>
                    <div class="d-flex gap-1">
                        <button type="button" class="btn btn-sm btn-outline-secondary btn-icon" data-move="-1" ${colIdx === 0 ? 'disabled' : ''} title="Mover pra coluna anterior"><i class="bi bi-arrow-left"></i></button>
                        <button type="button" class="btn btn-sm btn-outline-secondary btn-icon" data-move="1" ${colIdx === cols.length - 1 ? 'disabled' : ''} title="Mover pra próxima coluna"><i class="bi bi-arrow-right"></i></button>
                        <button type="button" class="btn btn-sm btn-outline-secondary btn-icon ms-auto" data-act="list" ${card.tasklist_id ? '' : 'disabled'} title="Abrir a lista do card no painel"><i class="bi bi-check2-square"></i></button>
                        <button type="button" class="btn btn-sm btn-outline-info btn-icon" data-act="link" title="Vínculos do card"><i class="bi bi-bezier2"></i></button>
                        <button type="button" class="btn btn-sm btn-outline-danger btn-icon" data-act="del" title="Excluir card"><i class="bi bi-trash"></i></button>
                    </div>
                </div>
            </div>`;
        }).join('') || '<div class="small text-secondary text-center py-2">Coluna vazia</div>';
        ctrl.$('.sp-cards').querySelectorAll('.sp-card.open').forEach(el => loadCardLinks(el));
    }
    async function loadCardLinks(cardEl) {
        try { renderChips(cardEl.querySelector('.sp-card-links'), await api('GET', `/api/links/card/${cardEl.dataset.id}`)); }
        catch (e) { /* card sumiu */ }
    }
    const projectPanel = makePanel('project', {
        label: 'Projeto', linkKind: 'project', nameField: 'name', icon: 'bi-kanban', hasPin: true,
        url: (id) => `/api/projects/${id}`,
        list: async () => (await api('GET', '/api/projects')).filter(p => !p.deleted_at)
            .map(p => ({ id: p.id, name: p.name, icon: p.icon, color: p.color })),
        get: (id) => api('GET', `/api/projects/${id}`),
        create: () => api('POST', '/api/projects', { name: 'Novo projeto' }),
        tabUrl: (id) => `/projects/${id}`,
        fill(ctrl, p, opts) {
            if (!opts.keep && !opts.col) { colIdx = 0; openCards.clear(); }
            renderProject(ctrl);
        },
        extra: (ctrl) => ({ col: ctrl.data && ctrl.data.columns && ctrl.data.columns[colIdx] ? ctrl.data.columns[colIdx].id : null }),
    });
    // PUT do projeto não devolve as colunas com os cards de forma diferente,
    // mas mantém a coluna atual ao salvar nome/cor
    const pc = projectPanel.el.querySelector('.sp-content');
    projectPanel.el.querySelector('.sp-col-prev').addEventListener('click', () => { colIdx--; renderProject(projectPanel); Panels.persist(); });
    projectPanel.el.querySelector('.sp-col-next').addEventListener('click', () => { colIdx++; renderProject(projectPanel); Panels.persist(); });
    projectPanel.el.querySelector('.sp-col-dots').addEventListener('click', (e) => {
        const b = e.target.closest('[data-go]');
        if (b) { colIdx = +b.dataset.go; renderProject(projectPanel); Panels.persist(); }
    });
    async function projMutate(fn) {
        await fn();
        await projectPanel.load(projectPanel.id, { keep: true });
        changed('project', projectPanel.id);
    }
    pc.addEventListener('click', async (e) => {
        const cardEl = e.target.closest('.sp-card');
        if (!cardEl) return;
        const id = +cardEl.dataset.id;
        const cols = projectPanel.data.columns;
        const mv = e.target.closest('[data-move]');
        const act = e.target.closest('[data-act]');
        if (mv) {
            // o card muda de coluna e o painel acompanha
            const dest = cols[colIdx + +mv.dataset.move];
            if (!dest) return;
            colIdx += +mv.dataset.move;
            await projMutate(async () => {
                await api('PUT', `/api/cards/${id}`, { column_id: dest.id });
                const order = [...(dest.cards || []).map(c => c.id).filter(x => x !== id), id];
                await api('POST', `/api/columns/${dest.id}/cards/reorder`, { order });
            });
        } else if (act && act.dataset.act === 'list') {
            const card = cols[colIdx].cards.find(c => c.id === id);
            if (card && card.tasklist_id) Panels.open('tasklist', { id: card.tasklist_id });
        } else if (act && act.dataset.act === 'link') {
            const card = cols[colIdx].cards.find(c => c.id === id);
            window.openLinkModal('card', id, { title: card ? card.name : '', onChange: () => projMutate(async () => {}) });
        } else if (act && act.dataset.act === 'del') {
            openCards.delete(id);
            await projMutate(() => api('DELETE', `/api/cards/${id}`));
        } else if (!e.target.closest('.sp-card-more')) {
            cardEl.classList.toggle('open');
            if (cardEl.classList.contains('open')) { openCards.add(id); loadCardLinks(cardEl); } else openCards.delete(id);
        }
    });
    pc.addEventListener('change', (e) => {
        if (!e.target.matches('.sp-card-name')) return;
        const v = e.target.value.trim();
        const id = +e.target.closest('.sp-card').dataset.id;
        if (v) projMutate(() => api('PUT', `/api/cards/${id}`, { name: v }));
    });
    pc.addEventListener('keydown', (e) => { if (e.target.matches('.sp-card-name') && e.key === 'Enter') e.target.blur(); });
    projectPanel.el.querySelector('.sp-new-card').addEventListener('keydown', async (e) => {
        if (e.key !== 'Enter' || !projectPanel.id) return;
        const v = e.target.value.trim();
        const col = projectPanel.data.columns[colIdx];
        if (!v || !col) return;
        e.target.value = '';
        await projMutate(() => api('POST', `/api/columns/${col.id}/cards`, { name: v }));
        e.target.focus();
    });
    // salvar nome/cor do projeto devolve o projeto sem perder a coluna atual
    const _projSave = projectPanel.save;
    projectPanel.save = async (fields) => { const d = await _projSave(fields); if (d) renderProject(projectPanel); return d; };

    const CTRL = { note: notePanel, event: eventPanel, tasklist: listPanel, project: projectPanel };

    // ================= gerência =================
    const open = [];   // tipos abertos, do mais antigo pro mais novo
    const STORE = 'sidePanels.v1';
    let closing = false, lastPanel = null;
    const portraitMq = window.matchMedia('(orientation: portrait)');

    function layout() {
        const n = open.length;
        const main = document.querySelector('main');
        document.documentElement.style.setProperty('--sp-font', `${fontPct() / 100}rem`);
        if (main) { main.style.removeProperty('padding-right'); main.style.removeProperty('padding-bottom'); }
        if (!n || !main) { window.NarrowMode?.set(null); return; }
        const vw = window.innerWidth, vh = window.innerHeight;
        const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
        const mr = main.getBoundingClientRect();
        const top = Math.max(0, mr.top);
        const portrait = portraitMq.matches;
        // do mais novo (borda / embaixo) pro mais antigo
        const order = open.slice().reverse();
        if (portrait) {
            const zoneTop = push() ? top + (vh - top) / 2 : top;
            const h = (vh - zoneTop) / n;
            order.forEach((k, slot) => {
                const s = CTRL[k].el.style;
                CTRL[k].el.classList.add('sp-portrait');
                s.setProperty('--sp-w', `${vw}px`);
                s.setProperty('--sp-right', '0px');
                s.setProperty('--sp-h', `${h}px`);
                s.setProperty('--sp-top', `${zoneTop + (n - 1 - slot) * h}px`);
            });
            if (push()) main.style.setProperty('padding-bottom', `${vh - zoneTop + rem}px`, 'important');
            window.NarrowMode?.set(null);
        } else {
            const left = Math.max(0, mr.left);
            // cada painel ~1/4 da janela: 2 painéis = metade da tela
            const base = Math.max(16 * rem, vw / 4);
            const avail = vw - left - (push() ? 20 * rem : 0);
            let w = Math.max(16 * rem, Math.min(base, avail / n));
            if (w * n > vw - left) w = (vw - left) / n;
            order.forEach((k, slot) => {
                const s = CTRL[k].el.style;
                CTRL[k].el.classList.remove('sp-portrait');
                s.setProperty('--sp-w', `${w}px`);
                s.setProperty('--sp-right', `${slot * w}px`);
                s.setProperty('--sp-h', `${vh - top}px`);
                s.setProperty('--sp-top', `${top}px`);
            });
            if (push()) main.style.setProperty('padding-right', `${n * w + rem}px`, 'important');
            // a tela de trás passa a responder pela largura que sobrou pra ela
            // (2 painéis = layout mobile), ver narrow_mode.js
            window.NarrowMode?.set(push() ? mr.width - n * w - rem : null);
        }
    }

    const Panels = {
        enabled,
        isOpen: (kind) => open.includes(kind),
        // o painel com que a pessoa mexeu por último (atalhos F1–F4 etc. agem nele)
        active: () => (lastPanel && open.includes(lastPanel.dataset.kind) ? lastPanel : null),
        async open(kind, opts = {}) {
            if (!enabled() || !CTRL[kind]) return false;
            const c = CTRL[kind];
            if (open.includes(kind)) {
                c.el.classList.remove('flash'); void c.el.offsetWidth; c.el.classList.add('flash');
            } else {
                while (open.length >= maxPanels()) await Panels.close(open[0]);
                open.push(kind);
                layout();
                if (opts.instant) c.el.classList.add('sp-instant');
                c.off.show();
                if (opts.instant) requestAnimationFrame(() => requestAnimationFrame(() => c.el.classList.remove('sp-instant')));
            }
            lastPanel = c.el;
            if (kind === 'project' && opts.col) wantCol = opts.col;
            if (opts.create) await c.create();
            else if (opts.id) { if (opts.id !== c.id || opts.col) await c.load(opts.id, { col: opts.col }); }
            else if (!c.id && !opts.instant) c.openMenu();
            Panels.persist();
            return true;
        },
        async close(kind) {
            const i = open.indexOf(kind);
            if (i < 0) return;
            const c = CTRL[kind];
            await c.flush();
            open.splice(i, 1);
            closing = true;
            c.off.hide();
            closing = false;
            if (lastPanel === c.el) lastPanel = null;
            layout();
            Panels.persist();
        },
        persist() {
            try { sessionStorage.setItem(STORE, JSON.stringify(open.map(k => CTRL[k].state()))); } catch (e) { /* cheio/bloqueado */ }
        },
        // Settings mudou (Configurações > Multitarefa chama isto)
        async refresh() {
            if (!enabled()) { for (const k of open.slice()) await Panels.close(k); return; }
            while (open.length > maxPanels()) await Panels.close(open[0]);
            layout();
        },
    };
    window.SidePanels = Panels;

    // Só o "Fechar" fecha: segura o hide vindo de fora (ex: o ☰ do mobile,
    // que pelo data-api do Bootstrap fecha qualquer outro offcanvas aberto)
    root.querySelectorAll('.side-panel').forEach(el => {
        el.addEventListener('hide.bs.offcanvas', (e) => { if (!closing) e.preventDefault(); });
    });
    // qual painel está "na mão" (pra F1–F4/Ctrl+Enter agirem nele)
    document.addEventListener('pointerdown', (e) => {
        if (e.target.closest('.modal')) return;
        lastPanel = e.target.closest('.side-panel');
    }, true);
    document.addEventListener('focusin', (e) => {
        if (e.target.closest('.modal')) return;
        const p = e.target.closest('.side-panel');
        if (p) lastPanel = p;
    });

    let rt = null;
    window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(layout, 60); });
    portraitMq.addEventListener('change', async () => {
        while (open.length > maxPanels()) await Panels.close(open[0]);
        layout();
    });

    // reabre o que estava aberto antes de trocar de aba
    window.addEventListener('load', async () => {
        if (!enabled()) return;
        let saved = [];
        try { saved = JSON.parse(sessionStorage.getItem(STORE) || '[]'); } catch (e) { saved = []; }
        for (const st of saved.slice(-maxPanels())) {
            if (!CTRL[st.kind]) continue;
            await Panels.open(st.kind, { id: st.id, col: st.col, instant: true });
        }
    });
})();
