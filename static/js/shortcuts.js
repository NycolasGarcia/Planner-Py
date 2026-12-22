// Atalhos de teclado do app (catálogo e padrões em routes/settings.py,
// SHORTCUT_GROUPS; cada um é o setting "atalho.<id>", editável em
// Settings > Atalhos). Fica DESLIGADO enquanto se digita em qualquer campo
// ou no editor de notas: lá valem os atalhos do próprio campo/editor
// (exceto "Sair do campo de texto", que tira o foco do campo).
//
// Ações do "item aberto" (vínculo, nome, ícone, cor, excluir, criar) não
// conhecem as páginas: cada página marca os próprios controles com
// data-shortcut="vinculo|nome|icone|cor|excluir|novo", e o atalho aciona
// o que estiver visível (um modal aberto tem prioridade sobre a página).
(function () {
    const settings = () => window.__settings || {};

    // "Ctrl+Shift+L": modificadores sempre na mesma ordem, tecla no fim.
    // Letras e dígitos pela posição física (e.code): não mudam com Shift
    // nem com o layout; o resto pelo caractere (e.key).
    function keyName(e) {
        const c = e.code || '';
        if (/^Key[A-Z]$/.test(c)) return c.slice(3);
        if (/^(Digit|Numpad)\d$/.test(c)) return c.slice(-1);
        if (c === 'NumpadAdd') return '=';          // "+" do teclado numérico = zoom
        if (c === 'NumpadSubtract') return '-';
        if (c === 'NumpadEnter') return 'Enter';
        if (e.key === ' ') return 'Space';
        if (e.key === '+') return '=';
        if (e.key && e.key.length === 1) return e.key.toUpperCase();
        return e.key;
    }
    function comboFromEvent(e) {
        if (['Control', 'Alt', 'Shift', 'Meta', 'AltGraph'].includes(e.key)) return null;
        const parts = [];
        if (e.ctrlKey || e.metaKey) parts.push('Ctrl');
        if (e.altKey) parts.push('Alt');
        // Shift+= vira só "=" (o "+" de muito teclado já exige Shift)
        const k = keyName(e);
        if (e.shiftKey && k !== '=') parts.push('Shift');
        parts.push(k);
        return parts.join('+');
    }
    // "Ctrl+Shift+L" -> "Shift-Ctrl-L" (formato de tecla do CodeMirror/EasyMDE)
    // (a tecla "+" nunca é gravada: vira "="; então split('+') é seguro)
    const toCodeMirror = (combo) => combo ? combo.split('+').join('-') : null;
    const get = (id) => (settings()[`atalho.${id}`] || '').trim();

    function editing(el) {
        if (!el || el === document.body) return false;
        return !!el.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"], .CodeMirror, .EasyMDEContainer');
    }
    function visible(el) {
        return !!el && !el.disabled && el.getClientRects().length > 0;
    }
    // modal aberto > painel lateral em uso (static/js/side_panels.js) > página
    function target(name) {
        const sel = `[data-shortcut="${name}"]`;
        const inModal = [...document.querySelectorAll(`.modal.show ${sel}`)].find(visible);
        if (inModal) return inModal;
        if (document.querySelector('.modal.show')) return null;
        const panel = window.SidePanels && SidePanels.active();
        const inPanel = panel && [...panel.querySelectorAll(sel)].find(visible);
        if (inPanel) return inPanel;
        return [...document.querySelectorAll(sel)].filter(el => !el.closest('.side-panel')).find(visible) || null;
    }
    function trigger(name) {
        const el = target(name);
        if (!el) return false;
        if (el.matches('input, textarea')) { el.focus(); el.select && el.select(); }
        else el.click();
        return true;
    }

    // ---------- zoom (tamanho da fonte raiz: tudo em rem acompanha) ----------
    function setZoom(pct) {
        pct = Math.max(50, Math.min(200, Math.round(pct) || 100));   // inteiro livre; Ctrl +/- anda de 10 em 10
        document.documentElement.style.fontSize = `${pct}%`;
        settings()['customizacao.zoom'] = String(pct);
        document.dispatchEvent(new CustomEvent('zoom:changed', { detail: pct }));
        clearTimeout(setZoom.t);
        setZoom.t = setTimeout(() => fetch('/api/settings', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 'customizacao.zoom': String(pct) }),
        }), 300);
    }
    const zoomNow = () => parseInt(settings()['customizacao.zoom'] || '100', 10) || 100;

    // ---------- ações ----------
    const go = (url) => () => { location.href = url; return true; };
    // Criar algo de outra aba: navega pra lá com ?novo=1 e a página cria
    // ao carregar (ver o fim deste arquivo); na própria aba, cria direto.
    const novo = (path) => () => {
        if (location.pathname === path && trigger('novo')) return true;
        location.href = `${path}?novo=1`;
        return true;
    };
    const painel = (kind, path) => () => {
        // só abre (pode ser consulta): sem item aberto, já vem com a busca;
        // criar é o + do painel
        if (window.SidePanels && SidePanels.enabled()) { SidePanels.open(kind); return true; }
        return novo(path)();
    };
    const ACTIONS = {
        'aba.inicio': go('/'), 'aba.notas': go('/notes'), 'aba.eventos': go('/events'),
        'aba.tarefas': go('/tasks'), 'aba.projetos': go('/projects'), 'aba.foco': go('/focus'),
        'aba.grafos': go('/graph'), 'aba.config': go('/settings'), 'aba.perfil': go('/profile'),
        'rapido.busca': () => {
            const m = document.getElementById('searchModal');
            if (!m || !window.bootstrap) return false;
            bootstrap.Modal.getOrCreateInstance(m).show();
            return true;
        },
        // Ctrl+N/E/T/P: abre o painel lateral (Multitarefa); desligado, cria na tela.
        // Ctrl+Shift+N/E/T/P: sempre cria na tela.
        'rapido.nota': painel('note', '/notes'), 'rapido.evento': painel('event', '/events'),
        'rapido.lista': painel('tasklist', '/tasks'), 'rapido.projeto': painel('project', '/projects'),
        'rapido.nota_tela': novo('/notes'), 'rapido.evento_tela': novo('/events'),
        'rapido.lista_tela': novo('/tasks'), 'rapido.projeto_tela': novo('/projects'),
        'rapido.criar': () => trigger('novo'),
        'edicao.vinculo': () => trigger('vinculo'), 'edicao.nome': () => trigger('nome'),
        'edicao.icone': () => trigger('icone'), 'edicao.cor': () => trigger('cor'),
        'edicao.excluir': () => trigger('excluir'),
        'zoom.mais': () => { setZoom(zoomNow() + 10); return true; },
        'zoom.menos': () => { setZoom(zoomNow() - 10); return true; },
        'zoom.padrao': () => { setZoom(100); return true; },
    };

    function onKey(e) {
        if (e.defaultPrevented || e.isComposing || window.__shortcutRecording) return;
        if (editing(e.target)) return;
        const combo = comboFromEvent(e);
        if (!combo) return;
        for (const id of Object.keys(ACTIONS)) {
            if (get(id) && get(id) === combo) {
                // só "consome" a tecla se a ação de fato rodou
                if (ACTIONS[id]() !== false) e.preventDefault();
                return;
            }
        }
    }
    document.addEventListener('keydown', onKey);

    // "Sair do campo de texto": o único atalho que vale DENTRO de um campo.
    // Tira o foco e devolve os atalhos gerais. Em fase de captura pra rodar
    // antes do modal: num campo dentro de modal, o 1º Esc só sai do campo
    // (o modal fica) e o 2º fecha o modal como sempre.
    document.addEventListener('keydown', (e) => {
        if (e.isComposing || window.__shortcutRecording) return;
        const el = document.activeElement;
        if (!editing(el) || !get('edicao.sair') || comboFromEvent(e) !== get('edicao.sair')) return;
        if (el.closest('.modal.show')) e.stopPropagation();
        el.blur();
        // o CodeMirror devolve o foco ao terminar de tratar a tecla: repete depois
        setTimeout(() => { if (document.activeElement === el) el.blur(); }, 0);
    }, true);

    // ?novo=1 (vindo de um atalho de criação): cria assim que a página monta
    window.addEventListener('load', () => {
        const params = new URLSearchParams(location.search);
        if (params.get('novo') !== '1') return;
        params.delete('novo');
        const qs = params.toString();
        history.replaceState(null, '', location.pathname + (qs ? `?${qs}` : '') + location.hash);
        setTimeout(() => trigger('novo'), 50);
    });

    window.Shortcuts = { comboFromEvent, toCodeMirror, get, setZoom };
})();
