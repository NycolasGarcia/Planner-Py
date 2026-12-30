// Lixeira universal no front (window.Trash). Toda exclusão/restauração do
// app passa por aqui: pede o plano ao servidor (/api/trash/plan), abre o
// modal de herança quando o item tem vínculos (conforme Configurações >
// Lixeira), executa e avisa com o toast "Desfazer".
//
//   await Trash.remove('note', id)        // pra lixeira (ou de vez, se já estava / retenção 0)
//   await Trash.restore('tasklist', id)
//   await Trash.purge('project', id)      // excluir pra sempre
//   await Trash.removeMany([{kind, id}])  // em lote, sem modal (usa os padrões)
//
// Todas devolvem null quando a pessoa cancela. Depois de agir disparam
// `trash:changed` no document ({ action, kind, id }): as telas recarregam.
// opts.returnTo: modal aberto agora (o Bootstrap não empilha modal sobre
// modal): fecha antes e reabre se a pessoa cancelar.
window.Trash = (() => {
    const { api, escHtml: esc, toast, parseUtc, formatDate, pad } = window.Planner;
    const S = () => window.__settings || {};

    const KINDS = {
        note:     { ico: 'bi-journal-text',          label: 'Nota',    art: 'a' },
        folder:   { ico: 'bi-folder2',               label: 'Pasta',   art: 'a' },
        event:    { ico: 'bi-calendar-event',        label: 'Evento',  art: 'o' },
        tasklist: { ico: 'bi-check2-square',         label: 'Lista',   art: 'a' },
        task:     { ico: 'bi-check2',                label: 'Tarefa',  art: 'a' },
        project:  { ico: 'bi-kanban',                label: 'Projeto', art: 'o' },
        column:   { ico: 'bi-layout-three-columns',  label: 'Coluna',  art: 'a' },
        card:     { ico: 'bi-card-text',             label: 'Card',    art: 'o' },
    };
    const kindOf = (k) => KINDS[k] || { ico: 'bi-question', label: k, art: 'o' };

    const VERBS = {
        delete:  { verb: 'Excluir',   doing: 'excluir',            btn: 'danger',  ico: 'bi-trash3' },
        purge:   { verb: 'Excluir',   doing: 'excluir pra sempre', btn: 'danger',  ico: 'bi-x-lg' },
        restore: { verb: 'Restaurar', doing: 'restaurar',          btn: 'success', ico: 'bi-arrow-counterclockwise' },
    };
    const SUBTEXT = {
        delete:  'Os marcados vão pra lixeira junto. "Manter" só desvincula: o objeto continua onde está, e o vínculo volta se você restaurar.',
        purge:   'Os marcados são apagados de vez. "Manter" deixa o objeto como está (na lixeira ou ativo).',
        restore: 'Os marcados voltam pro lugar exato de onde saíram. "Manter" deixa o objeto na lixeira.',
    };

    // "29/12/2026 14:22" no formato de data das Configurações
    function when(iso) {
        if (!iso) return '';
        const d = parseUtc(iso);
        return `${formatDate(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }
    const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

    // ---------- modal Bootstrap ----------
    const inst = (el) => bootstrap.Modal.getOrCreateInstance(el);
    const whenHidden = (m) => new Promise(res => {
        if (!m || !m.classList.contains('show')) return res();
        let done = false;
        m.addEventListener('hidden.bs.modal', () => { done = true; res(); }, { once: true });
        const tryHide = (n) => { if (done) return; inst(m).hide(); if (n < 20) setTimeout(() => tryHide(n + 1), 150); };
        tryHide(0);
    });

    function badge(kind) {
        const k = kindOf(kind);
        return `<span class="badge trash-badge rounded-pill">${k.label}</span>`;
    }
    function subRowsHtml(parentKey, subs, follow) {
        return (subs || []).map(s => `
            <div class="list-group-item inh-row is-sub d-flex flex-wrap align-items-center t-${s.kind}" data-parent="${parentKey}">
                <i class="bi ${kindOf(s.kind).ico} trash-ico"></i>
                <span class="inh-name text-break">${esc(s.name)}</span>${badge(s.kind)}
                <span class="ms-auto small text-body-secondary"><i class="bi bi-lock-fill"></i>
                    <span data-follow="${parentKey}">${esc(follow)}</span></span>
            </div>`).join('');
    }

    // Abre o modal e devolve a lista `include` escolhida, ou null (cancelou).
    function ask(mode, plan, opts = {}) {
        const el = document.getElementById('trashModal');
        const w = VERBS[mode], item = plan.item, rows = plan.rows;
        const key = (r) => `${r.kind}-${r.id}`;
        const goes = mode === 'restore' ? 'volta junto' : 'vai junto';

        document.getElementById('trashModalTitle').innerHTML =
            `<i class="bi ${w.ico} text-${w.btn}"></i> ${w.verb}${mode === 'purge' ? ' pra sempre' : ''} ${kindOf(item.kind).label.toLowerCase()} “${esc(item.name)}”`;
        document.getElementById('trashModalLead').textContent =
            `Você está tentando ${w.doing} um objeto ligado a outro(s), decida o que fazer.`;
        document.getElementById('trashModalSub').textContent = SUBTEXT[mode];
        document.getElementById('trashModalAllAct').textContent = `${w.verb} todos`;

        let html = '';
        if (item.subs && item.subs.length) {
            html += `<div class="list-group-item inh-row d-flex flex-wrap align-items-center t-${item.kind} bg-body-tertiary">
                <i class="bi ${kindOf(item.kind).ico} trash-ico"></i>
                <span class="fw-semibold text-break">${esc(item.name)}</span>${badge(item.kind)}
                <span class="ms-auto small text-body-secondary">item escolhido</span></div>`;
            html += subRowsHtml('self', item.subs, goes);
        }
        rows.forEach(r => {
            const k = key(r), def = r.required ? 'act' : r.default;
            const dis = r.required ? 'disabled' : '';
            html += `<div class="list-group-item inh-row d-flex flex-wrap align-items-center t-${r.kind}" data-key="${k}">
                <i class="bi ${kindOf(r.kind).ico} trash-ico"></i>
                <div class="flex-grow-1" style="min-width: min(11rem, 100%);">
                    <div class="d-flex flex-wrap align-items-center gap-2">
                        <span class="fw-semibold inh-name text-break">${esc(r.name)}</span>${badge(r.kind)}
                        ${r.required ? '<span class="badge text-bg-secondary">obrigatório</span>' : ''}
                    </div>
                    <div class="inh-why text-body-secondary">${esc(r.why || '')}${r.deleted_at ? ` · excluído em ${when(r.deleted_at)}` : ''}</div>
                </div>
                <div class="btn-group btn-group-sm inh-choice ms-auto" role="group">
                    <input type="radio" class="btn-check" name="tc_${k}" id="tc_${k}_a" value="act" ${def === 'act' ? 'checked' : ''} ${dis}>
                    <label class="btn btn-outline-${w.btn}" for="tc_${k}_a"><i class="bi ${w.ico}"></i> ${w.verb}</label>
                    <input type="radio" class="btn-check" name="tc_${k}" id="tc_${k}_k" value="keep" ${def === 'keep' ? 'checked' : ''} ${dis}>
                    <label class="btn btn-outline-secondary" for="tc_${k}_k">Manter</label>
                </div>
            </div>`;
            html += subRowsHtml(k, r.subs, '');
        });
        const list = document.getElementById('trashModalList');
        list.innerHTML = html;

        const choice = (r) => el.querySelector(`input[name="tc_${key(r)}"]:checked`)?.value;
        const bMarked = document.getElementById('trashModalMarked');
        const bAll = document.getElementById('trashModalAll');
        function sync() {
            let marked = 0;
            rows.forEach(r => {
                const v = choice(r);
                if (v === 'act') marked++;
                el.querySelector(`[data-key="${key(r)}"]`).classList.toggle('is-kept', v === 'keep');
                // subitens travados seguem o rádio do pai: tudo ou nada
                el.querySelectorAll(`[data-follow="${key(r)}"]`).forEach(s => {
                    s.textContent = v === 'act' ? goes : 'fica como está';
                    s.closest('.inh-row').classList.toggle('is-kept', v === 'keep');
                });
            });
            bMarked.className = `btn btn-outline-${w.btn}`;
            bMarked.textContent = `${w.verb} item + ${plural(marked, 'marcado', 'marcados')}`;
            bAll.className = `btn btn-${w.btn}`;
            bAll.innerHTML = `<i class="bi ${w.ico}"></i> ${w.verb} todos (${rows.length + 1})`;
        }
        const setAll = (v) => {
            rows.forEach(r => { if (!r.required) document.getElementById(`tc_${key(r)}_${v === 'act' ? 'a' : 'k'}`).checked = true; });
            sync();
        };
        const onChange = (e) => { if (e.target.matches('.btn-check')) sync(); };
        document.getElementById('trashModalAllAct').onclick = () => setAll('act');
        document.getElementById('trashModalAllKeep').onclick = () => setAll('keep');
        el.addEventListener('change', onChange);
        sync();

        return new Promise(async (resolve) => {
            let result = null;
            if (opts.returnTo) await whenHidden(opts.returnTo);
            const pick = (all) => () => {
                result = rows.filter(r => all || choice(r) === 'act').map(r => ({ kind: r.kind, id: r.id }));
                inst(el).hide();
            };
            bMarked.onclick = pick(false);
            bAll.onclick = pick(true);
            el.addEventListener('hidden.bs.modal', () => {
                el.removeEventListener('change', onChange);
                bMarked.onclick = bAll.onclick = null;
                if (result === null && opts.returnTo) inst(opts.returnTo).show();
                resolve(result);
            }, { once: true });
            inst(el).show();
        });
    }

    // ---------- toast "Desfazer" ----------
    // Guardado na sessionStorage: excluir e mudar de página (ex: projeto
    // excluído pelo board volta pra lista) ainda mostra o "Desfazer" lá.
    const UNDO_KEY = 'trash.pendingUndo', UNDO_MS = 7000;
    let undoBatches = [];
    const undoToast = () => bootstrap.Toast.getOrCreateInstance(document.getElementById('trashUndoToast'));
    function showUndo(text, batches, at = Date.now()) {
        if (S()['lixeira.notificacoes'] === 'false') return;
        undoBatches = batches;
        sessionStorage.setItem(UNDO_KEY, JSON.stringify({ text, batches, at }));
        document.getElementById('trashUndoText').textContent = text;
        const el = document.getElementById('trashUndoToast');
        el.dataset.bsDelay = String(Math.max(1500, UNDO_MS - (Date.now() - at)));
        bootstrap.Toast.getInstance(el)?.dispose();
        undoToast().show();
    }
    document.addEventListener('DOMContentLoaded', () => {
        const btn = document.getElementById('trashUndoBtn');
        if (!btn) return;
        const el = document.getElementById('trashUndoToast');
        el.addEventListener('hidden.bs.toast', () => sessionStorage.removeItem(UNDO_KEY));
        try {
            const pending = JSON.parse(sessionStorage.getItem(UNDO_KEY) || 'null');
            if (pending && Date.now() - pending.at < UNDO_MS - 1000) showUndo(pending.text, pending.batches, pending.at);
            else sessionStorage.removeItem(UNDO_KEY);
        } catch (e) { sessionStorage.removeItem(UNDO_KEY); }
        btn.addEventListener('click', async () => {
            const batches = undoBatches;
            undoBatches = [];
            undoToast().hide();
            for (const batch of batches) await api('POST', '/api/trash/undo', { batch });
            if (batches.length) {
                toast('Desfeito: voltou pro lugar de origem.', 'success');
                changed('undo');
            }
        });
        refreshCount();
    });

    function changed(action, kind, id) {
        document.dispatchEvent(new CustomEvent('trash:changed', { detail: { action, kind, id } }));
        refreshCount();
    }

    // ---------- contador da barra lateral ----------
    async function refreshCount() {
        const li = document.getElementById('asideTrash');
        if (!li) return;
        const vis = S()['lixeira.visibilidade'] || 'if-has-items';
        if (vis === 'never') { li.classList.add('d-none'); return; }
        let n = 0;
        try { n = (await api('GET', '/api/trash/count', undefined, { silent: true })).count; } catch (e) { return; }
        li.classList.toggle('d-none', vis === 'if-has-items' && !n && !li.querySelector('.active'));
        const badgeEl = document.getElementById('asideTrashCount');
        if (badgeEl) {
            badgeEl.textContent = n > 99 ? '99+' : String(n);
            badgeEl.classList.toggle('d-none', !n || S()['customizacao.widgets'] === 'false');
        }
    }

    // ---------- ações ----------
    const getPlan = (action, kind, id) =>
        api('GET', `/api/trash/plan?action=${action}&kind=${encodeURIComponent(kind)}&id=${id}`);

    // Decide o include: modal, "todos" ou "só o item", conforme a config.
    async function choose(mode, plan, setting, opts) {
        const rows = plan.rows;
        if (!rows.length) return [];
        const pref = S()[setting] || 'ask';
        if (pref === 'all') return rows.map(r => ({ kind: r.kind, id: r.id }));
        if (pref === 'item') return rows.filter(r => r.required).map(r => ({ kind: r.kind, id: r.id }));
        return ask(mode, plan, opts);
    }

    const confirmForever = (plan, opts) => window.confirmDialog(
        `Excluir ${kindOf(plan.item.kind).label.toLowerCase()} “${plan.item.name}” pra sempre? Isso não pode ser desfeito.`,
        { confirmText: 'Excluir pra sempre', returnTo: opts.returnTo });

    async function remove(kind, id, opts = {}) {
        const plan = await getPlan('delete', kind, id);
        const forever = plan.item.trashed || plan.retention === 0;
        let include;
        if (forever) {
            // sem lixeira no meio: o modal (com vínculos) ou a confirmação simples é a última chance
            if (plan.rows.length && (S()['lixeira.ao_excluir'] || 'ask') === 'ask') include = await ask('purge', plan, opts);
            else include = (await confirmForever(plan, opts)) ? await choose('purge', plan, 'lixeira.ao_excluir', opts) : null;
        } else {
            include = await choose('delete', plan, 'lixeira.ao_excluir', opts);
        }
        if (include === null) return null;
        const res = await api('POST', plan.item.trashed ? '/api/trash/purge' : '/api/trash/delete', { kind, id, include });
        if (forever || res.purged) toast(`${kindOf(kind).label} excluíd${kindOf(kind).art} pra sempre.`, 'secondary');
        else {
            const extra = include.length;
            showUndo(`${kindOf(kind).label} “${plan.item.name}”${extra > 0 ? ` e ${plural(extra, 'item ligado', 'itens ligados')} foram` : ' foi'} pra lixeira.`, [res.batch]);
        }
        changed(forever || res.purged ? 'purge' : 'delete', kind, id);
        return res;
    }

    async function removeMany(items, opts = {}) {
        if (!items.length) return null;
        const plans = await Promise.all(items.map(it => getPlan('delete', it.kind, it.id)));
        const forever = plans.some(p => p.item.trashed || p.retention === 0);
        if (forever && !await window.confirmDialog(
            `Excluir ${plural(items.length, 'item', 'itens')} pra sempre? Isso não pode ser desfeito.`,
            { confirmText: 'Excluir pra sempre', returnTo: opts.returnTo })) return null;
        const pref = S()['lixeira.ao_excluir'] || 'ask';
        const batches = [];
        let purged = false;
        for (const [i, it] of items.entries()) {
            const p = plans[i];
            const include = pref === 'item' ? [] : p.rows.filter(r => pref === 'all' || r.default === 'act').map(r => ({ kind: r.kind, id: r.id }));
            const res = await api('POST', p.item.trashed ? '/api/trash/purge' : '/api/trash/delete', { kind: it.kind, id: it.id, include });
            if (res.batch && !res.purged) batches.push(res.batch); else purged = true;
        }
        if (batches.length) showUndo(`${plural(batches.length, 'item foi', 'itens foram')} pra lixeira.`, batches);
        else if (purged) toast(`${plural(items.length, 'item excluído', 'itens excluídos')} pra sempre.`, 'secondary');
        changed('delete');
        return batches;
    }

    async function restore(kind, id, opts = {}) {
        const plan = await getPlan('restore', kind, id);
        const include = await choose('restore', plan, 'lixeira.ao_restaurar', opts);
        if (include === null) return null;
        const res = await api('POST', '/api/trash/restore', { kind, id, include });
        toast(`${kindOf(kind).label} restaurad${kindOf(kind).art} no lugar de origem.`, 'success');
        changed('restore', kind, id);
        return res;
    }

    async function purge(kind, id, opts = {}) {
        const plan = await getPlan('purge', kind, id);
        const include = plan.rows.length ? await ask('purge', plan, opts) : ((await confirmForever(plan, opts)) ? [] : null);
        if (include === null) return null;
        const res = await api('POST', '/api/trash/purge', { kind, id, include });
        toast(`${kindOf(kind).label} excluíd${kindOf(kind).art} pra sempre.`, 'secondary');
        changed('purge', kind, id);
        return res;
    }

    async function empty(opts = {}) {
        if (!await window.confirmDialog('Esvaziar a lixeira? Tudo nela é apagado pra sempre.',
            { confirmText: 'Esvaziar', returnTo: opts.returnTo })) return null;
        const res = await api('POST', '/api/trash/empty');
        toast('Lixeira esvaziada.', 'secondary');
        changed('empty');
        return res;
    }

    // ---------- seção "Lixeira" dentro das abas ----------
    // <div data-trash-section="nota|evento|lista|projeto"></div>: lista
    // compacta do que dessa aba está na lixeira, com Restaurar / Excluir pra
    // sempre e o atalho pra aba Lixeira. Some conforme lixeira.visibilidade.
    const listTrash = (tab) => api('GET', '/api/trash' + (tab ? `?tab=${encodeURIComponent(tab)}` : ''));
    async function renderSection(el) {
        const vis = S()['lixeira.visibilidade'] || 'if-has-items';
        if (vis === 'never') { el.classList.add('d-none'); return; }
        let items = [];
        try { items = await listTrash(el.dataset.trashSection); } catch (e) { return; }
        el.classList.toggle('d-none', vis === 'if-has-items' && !items.length);
        const rows = items.map((it, i) => {
            const k = kindOf(it.kind);
            const left = it.days_left == null ? '' : ` · apaga em ${it.days_left} ${it.days_left === 1 ? 'dia' : 'dias'}`;
            const subs = it.subs.length ? ` · ${it.subs.length} ${it.kind === 'folder' ? 'notas' : it.kind === 'tasklist' ? 'tarefas' : 'itens'}` : '';
            return `<div class="list-group-item d-flex align-items-center gap-2 t-${it.kind}" data-i="${i}">
                <i class="bi ${k.ico} trash-ico"></i>
                <span class="flex-grow-1 text-truncate text-body-secondary" style="min-width: 0;">
                    <span class="text-decoration-line-through">${esc(it.name)}</span>
                    <small class="d-block text-truncate">${k.label}${it.where ? ' · ' + esc(it.where) : ''}${subs}${left}</small>
                </span>
                <button type="button" class="btn btn-sm btn-outline-success flex-shrink-0" data-trash-act="restore" title="Restaurar"><i class="bi bi-arrow-counterclockwise"></i></button>
                <button type="button" class="btn btn-sm btn-outline-danger flex-shrink-0" data-trash-act="purge" title="Excluir pra sempre"><i class="bi bi-x-lg"></i></button>
            </div>`;
        }).join('');
        el.innerHTML = `<div class="d-flex align-items-center gap-2 mb-2">
                <h2 class="text-body-secondary mb-0 me-auto" style="font-size: .95rem;"><i class="bi bi-trash3"></i> Lixeira</h2>
                <a class="small" href="/trash?tab=${encodeURIComponent(el.dataset.trashSection)}">Abrir Lixeira <i class="bi bi-arrow-right"></i></a>
            </div>
            <div class="list-group">${rows || '<p class="text-body-secondary small mb-0 p-2">Lixeira vazia</p>'}</div>`;
        el.querySelectorAll('[data-trash-act]').forEach(b => b.addEventListener('click', () => {
            const it = items[+b.closest('[data-i]').dataset.i];
            (b.dataset.trashAct === 'restore' ? restore : purge)(it.kind, it.id);
        }));
    }
    const renderSections = () => document.querySelectorAll('[data-trash-section]').forEach(renderSection);
    document.addEventListener('DOMContentLoaded', renderSections);
    document.addEventListener('trash:changed', renderSections);

    return { KINDS, kindOf, when, remove, renderSections, removeMany, restore, purge, empty, refreshCount, list: listTrash };
})();
