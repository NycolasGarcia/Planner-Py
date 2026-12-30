// Helpers compartilhados do front (window.Planner). Carregado no <head> do
// base.html, antes de qualquer script de página ou modal: as telas importam
// daqui em vez de reescrever a própria cópia (que acabavam divergindo).
//
//   const { escHtml, api, colorOrAccent, colorVar } = window.Planner;
window.Planner = (() => {
    const S = () => window.__settings || {};

    // ---------- HTML ----------
    const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    // Seguro em texto e dentro de atributo (escapa as aspas); nulo vira ''.
    const escHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

    // ---------- avisos ----------
    // Toast simples do Bootstrap, criado sob demanda (canto inferior direito).
    function toast(msg, color = 'danger') {
        let box = document.getElementById('plannerToasts');
        if (!box) {
            box = document.createElement('div');
            box.id = 'plannerToasts';
            box.className = 'toast-container position-fixed bottom-0 end-0 p-3';
            box.style.zIndex = 1090;
            document.body.appendChild(box);
        }
        const el = document.createElement('div');
        el.className = `toast align-items-center text-bg-${color} border-0`;
        el.setAttribute('role', color === 'danger' ? 'alert' : 'status');
        el.innerHTML = `<div class="d-flex"><div class="toast-body">${escHtml(msg)}</div>
            <button type="button" class="btn-close ${['warning', 'info', 'light'].includes(color) ? '' : 'btn-close-white'} me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button></div>`;
        box.appendChild(el);
        el.addEventListener('hidden.bs.toast', () => el.remove());
        if (window.bootstrap) bootstrap.Toast.getOrCreateInstance(el, { delay: 5000 }).show();
        else { el.classList.add('show'); setTimeout(() => el.remove(), 5000); }
    }

    // ---------- API ----------
    // Lança erro (com a mensagem do servidor) quando a resposta não é ok, e
    // avisa na tela; { silent: true } deixa o aviso por conta de quem chamou.
    // Sem catch, o erro já avisado não suja o console (ver unhandledrejection).
    async function api(method, url, body, opts = {}) {
        let r;
        try {
            r = await fetch(url, {
                method,
                headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
                body: body === undefined ? undefined : JSON.stringify(body),
                keepalive: !!opts.keepalive,
            });
        } catch (netErr) {
            const e = new Error('Sem conexão com o app. Tente de novo.');
            e.status = 0; e.notified = !opts.silent;
            if (!opts.silent) toast(e.message);
            throw e;
        }
        const data = r.status === 204 ? null : await r.json().catch(() => null);
        if (!r.ok) {
            // GET de algo que não existe mais (404) é estado normal: quem chamou trata
            const quiet = opts.silent || (method === 'GET' && r.status === 404);
            const e = new Error(data?.error || `Erro ${r.status}`);
            e.status = r.status; e.data = data; e.notified = !quiet;
            if (!quiet) toast(`${method === 'GET' ? 'Não deu pra carregar' : 'Não deu pra salvar'}: ${e.message}`);
            throw e;
        }
        return data;
    }
    // Erro de api() que ninguém tratou já foi avisado: não polui o console.
    window.addEventListener('unhandledrejection', (ev) => {
        if (ev.reason && ev.reason.notified) ev.preventDefault();
    });

    // ---------- cores ----------
    // Ordem do seletor de cor. Nota/lista/evento sem cor = 'accent' (Cor Principal).
    const COLORS = ['secondary', 'info', 'primary', 'success', 'warning', 'danger'];
    const colorOrAccent = (c) => (COLORS.includes(c) ? c : 'accent');
    const colorVar = (c) => {
        const cor = colorOrAccent(c);
        return cor === 'accent' ? 'var(--app-accent)' : `var(--bs-${cor})`;
    };

    // ---------- prioridades (Eisenhower) ----------
    // l = nome, c = cor, i = ícone, s = descrição
    const RANKS = {
        1: { l: 'Fazer',   c: 'danger',    i: 'bi-check-circle-fill',   s: 'Urgente e importante' },
        2: { l: 'Agendar', c: 'primary',   i: 'bi-calendar-check-fill', s: 'Importante, não urgente' },
        3: { l: 'Delegar', c: 'warning',   i: 'bi-person-plus-fill',    s: 'Urgente, não importante' },
        4: { l: 'Deletar', c: 'secondary', i: 'bi-trash-fill',          s: 'Nem urgente nem importante' },
    };
    const rankBadge = (r, extra = '') => (RANKS[r]
        ? `<span class="badge text-bg-${RANKS[r].c} flex-shrink-0 ${extra}" title="${RANKS[r].s}">${RANKS[r].l}</span>` : '');

    // ---------- contador de tarefas (tarefas.contador) ----------
    // Lista sem tarefas não mostra nada, em todo lugar.
    function taskCounter(done, total) {
        const mode = S()['tarefas.contador'] || 'absoluto';
        if (mode === 'nenhum' || !total) return '';
        return mode === 'percentual' ? `${Math.round(100 * done / total)}%` : `${done}/${total}`;
    }

    // ---------- datas ----------
    const pad = (n) => String(n).padStart(2, '0');
    // "Hoje" no fuso local (toISOString() é UTC e vira o dia às 21h no Brasil).
    const localIso = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    // 'YYYY-MM-DD' (ou ISO com hora) -> Date local à meia-noite
    const parseIso = (iso) => { const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
    // Data no formato de Configurações (eventos.formato_data / eventos.ano_completo).
    // withYear=false: só dia e mês, na ordem escolhida.
    function formatDate(value, withYear = true) {
        if (!value) return '';
        const d = value instanceof Date ? value : parseIso(value);
        const dd = pad(d.getDate()), mm = pad(d.getMonth() + 1);
        const yy = S()['eventos.ano_completo'] === 'false' ? String(d.getFullYear()).slice(-2) : String(d.getFullYear());
        const f = S()['eventos.formato_data'] || 'dmy';
        if (!withYear) return f === 'dmy' ? `${dd}/${mm}` : `${mm}/${dd}`;
        return f === 'mdy' ? `${mm}/${dd}/${yy}` : f === 'ymd' ? `${yy}/${mm}/${dd}` : `${dd}/${mm}/${yy}`;
    }
    // Datas do servidor vêm em UTC sem 'Z' (datetime.utcnow()).
    const parseUtc = (iso) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
    function timeAgo(iso) {
        if (!iso) return '';
        const mins = Math.round((Date.now() - parseUtc(iso)) / 60000);
        if (mins < 1) return 'agora';
        if (mins < 60) return `há ${mins} min`;
        const h = Math.round(mins / 60);
        if (h < 24) return `há ${h} h`;
        const d = Math.round(h / 24);
        return d === 1 ? 'ontem' : `há ${d} dias`;
    }

    // Confirmação discreta: o ícone do botão vira um check verde por um instante
    // (ações sem outro rastro visível, como salvar e baixar).
    function flashConfirm(iconEl) {
        if (!iconEl) return;
        const original = iconEl.className;
        iconEl.className = 'bi bi-check-lg text-success';
        setTimeout(() => { iconEl.className = original; }, 900);
    }

    // ---------- ordenação (as 7 opções de common/sort_menu.html) ----------
    // por: 'manual' | 'alpha' | 'created' | 'updated'; direcao: 'asc' | 'desc'.
    // campoNome: 'name' ou 'title'. semModificacao: 'updated' cai no alfabético
    // (pastas não têm data de modificação própria).
    function sortItems(lista, { por = 'manual', direcao = 'asc', campoNome = 'name', semModificacao = false } = {}) {
        const arr = [...lista];
        if (por === 'manual') return arr.sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
        const dir = direcao === 'desc' ? -1 : 1;
        const nome = (x) => String(x[campoNome] ?? '');
        const quando = (x) => new Date(x.updated_at || x.created_at || 0).getTime();
        if (por === 'alpha' || (por === 'updated' && semModificacao)) return arr.sort((a, b) => dir * nome(a).localeCompare(nome(b)));
        if (por === 'updated') return arr.sort((a, b) => dir * (quando(a) - quando(b)));
        return arr.sort((a, b) => dir * String(a.created_at || '').localeCompare(String(b.created_at || '')));
    }

    return {
        escHtml, toast, api, sortItems, flashConfirm,
        COLORS, colorOrAccent, colorVar,
        RANKS, rankBadge, taskCounter,
        pad, localIso, parseIso, parseUtc, formatDate, timeAgo,
    };
})();
