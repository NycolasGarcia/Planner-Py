// Relógio do Pomodoro compartilhado pelo app todo (common/focus_widget.html).
// O servidor manda restante_s; daqui pra frente o cliente só subtrai o tempo
// que passou desde que recebeu (não depende do relógio do aparelho bater
// com o do servidor). A página /focus usa o mesmo relógio via FocusClock.
(function () {
    const COR = { trabalho: 'var(--app-accent)', curto: 'var(--bs-success)', longo: 'var(--bs-info)' };
    let state = window.__focus || null;
    let recebidoEm = performance.now();
    const ouvintes = [];

    function restante() {
        if (!state) return 0;
        if (state.status !== 'rodando') return state.restante_s;
        return Math.max(0, Math.ceil(state.restante_s - (performance.now() - recebidoEm) / 1000));
    }
    function statusAtual() {
        if (state && state.status === 'rodando' && restante() <= 0) return 'terminado';
        return state ? state.status : 'pronto';
    }
    const mmss = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
    const horaFim = () => state && state.termina_em
        ? new Date(state.termina_em).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';

    function snapshot() {
        if (!state) return null;
        const r = restante(), st = statusAtual();
        return { ...state, status: st, restante: r, mmss: mmss(r), cor: COR[state.fase] || COR.trabalho,
                 progresso: state.duracao_s ? 1 - r / state.duracao_s : 0, horaFim: horaFim() };
    }

    // ---------- anéis (barra lateral + header mobile) ----------
    const CIRC = 2 * Math.PI * 15;
    function pintarAneis(s) {
        document.querySelectorAll('[data-focus-anchor]').forEach(a => {
            const on = !!s && s.widget && s.status !== 'pronto';
            a.classList.toggle('is-on', on);
            a.classList.toggle('is-paused', on && s.status === 'pausado');
            a.classList.toggle('is-done', on && s.status === 'terminado');
            if (!s) return;
            a.style.setProperty('--focus-c', s.cor);
            const fg = a.querySelector('.fr-fg');
            if (fg) { fg.style.strokeDasharray = CIRC; fg.style.strokeDashoffset = CIRC * (1 - s.progresso); }
            const min = a.querySelector('.focus-min');
            if (min) min.textContent = s.status === 'terminado' ? 'fim' : `${Math.ceil(s.restante / 60)}'`;
            a.setAttribute('aria-label', `Foco: ${s.rotulo}, ${s.status === 'terminado' ? 'terminou' : s.mmss + ' restantes'}`);
        });
    }

    // ---------- quadrado deslizante ----------
    const peek = document.getElementById('focusPeek');
    let peekAnchor = null, hideTimer = null;
    function pintarPeek(s) {
        if (!peek || !s) return;
        peek.style.setProperty('--focus-c', s.cor);
        document.getElementById('fpIcon').className = `bi ${s.icone}`;
        document.getElementById('fpPhase').textContent = s.rotulo;
        document.getElementById('fpTime').textContent = s.mmss;
        document.getElementById('fpStatus').textContent =
            s.status === 'pausado' ? 'Pausado' : s.status === 'terminado' ? `Terminou às ${s.horaFim}`
            : s.status === 'pronto' ? 'Pronto pra começar' : `Termina às ${s.horaFim}`;
        document.getElementById('fpNext').textContent = s.proxima_rotulo;
    }
    function mostrarPeek(anchor) {
        if (!peek || !state) return;
        clearTimeout(hideTimer);
        peekAnchor = anchor;
        pintarPeek(snapshot());
        const r = anchor.getBoundingClientRect();
        // na barra lateral: ao lado do ícone; no header: logo abaixo
        const doTopo = r.top < window.innerHeight * 0.12 && anchor.classList.contains('focus-mini');
        peek.classList.toggle('from-top', doTopo);
        peek.style.left = doTopo ? `${Math.max(8, r.left)}px` : `${r.right + 8}px`;
        peek.style.top = doTopo ? `${r.bottom + 8}px` : `${Math.max(8, r.top + r.height / 2 - peek.offsetHeight / 2)}px`;
        peek.classList.add('show');
    }
    function esconderPeek(delay = 120) {
        clearTimeout(hideTimer);
        hideTimer = setTimeout(() => { peek && peek.classList.remove('show'); peekAnchor = null; }, delay);
    }
    function ligarAnchor(a) {
        // mouse: passar por cima mostra
        a.addEventListener('mouseenter', () => { if (a.classList.contains('is-on')) mostrarPeek(a); });
        a.addEventListener('mouseleave', () => esconderPeek());
        // toque ou mouse: clicar e segurar mostra (e não navega)
        let holdTimer = null, segurou = false;
        a.addEventListener('pointerdown', () => {
            segurou = false;
            if (!a.classList.contains('is-on')) return;
            holdTimer = setTimeout(() => { segurou = true; mostrarPeek(a); }, 400);
        });
        const cancel = () => clearTimeout(holdTimer);
        a.addEventListener('pointerup', cancel);
        a.addEventListener('pointercancel', cancel);
        a.addEventListener('pointerleave', cancel);
        a.addEventListener('contextmenu', (e) => { if (segurou) e.preventDefault(); });
        a.addEventListener('click', (e) => { if (segurou) { e.preventDefault(); segurou = false; } });
    }
    document.querySelectorAll('[data-focus-anchor]').forEach(ligarAnchor);
    if (peek) {
        peek.addEventListener('mouseenter', () => clearTimeout(hideTimer));
        peek.addEventListener('mouseleave', () => esconderPeek());
    }
    document.addEventListener('pointerdown', (e) => {
        if (peek && peek.classList.contains('show') && !peek.contains(e.target) && !e.target.closest('[data-focus-anchor]')) esconderPeek(0);
    });

    // ---------- tick ----------
    function tick() {
        const s = snapshot();
        pintarAneis(s);
        if (peekAnchor) pintarPeek(s);
        ouvintes.forEach(fn => fn(s));
    }
    function receber(novo) {
        state = novo; recebidoEm = performance.now(); tick();
    }
    setInterval(tick, 1000);
    tick();

    // voltou pra janela (ou outra aba mudou o timer): busca o estado de novo
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') fetch('/api/focus').then(r => r.json()).then(receber).catch(() => {});
    });

    window.FocusClock = {
        get: snapshot,
        on(fn) { ouvintes.push(fn); fn(snapshot()); },
        async acao(nome, corpo) {
            const r = await fetch(`/api/focus/${nome}`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo || {}),
            });
            if (r.ok) receber(await r.json());
            return snapshot();
        },
        mmss,
        // re-lê o servidor (ex: Settings mudou duração ou o widget)
        refresh: () => fetch('/api/focus').then(r => r.json()).then(receber).catch(() => {}),
    };
})();
