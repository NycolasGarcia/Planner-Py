// Toolbar do EasyMDE compartilhada entre Notas e o painel "Notas
// Relacionadas" do board de Projetos: mesma ordem, ícones e atalhos nos
// dois lugares. Fonte única: mudou aqui, muda nos dois.
(function () {
    // Cada botão tem um id de atalho (atalho.editor.<id> em Settings >
    // Atalhos > Editor de texto). O título mostra o atalho configurado UMA
    // vez: os atalhos nativos do EasyMDE ficam desligados
    // (noteEditorShortcutsOff) e os nossos entram por bindNoteEditorShortcuts.
    const combo = (id) => ((window.__settings || {})[`atalho.editor.${id}`] || '').trim();
    const tip = (label, id) => combo(id) ? `${label} (${combo(id)})` : label;

    // Entrar no preview só cobre o textarea: o CodeMirror seguia com foco e
    // seleção (o grifo ficava, as teclas iam pro texto escondido e os atalhos
    // globais continuavam desligados). Ao entrar, recolhe a seleção e tira o
    // foco; o 2º blur adiado é porque o CodeMirror devolve o foco depois do
    // handler de tecla (mesmo caso do Esc em shortcuts.js). Ao sair, volta o foco.
    const togglePreview = async (editor, beforeToggle) => {
        await beforeToggle();
        // o EasyMDE liga a classe do preview num setTimeout: lido depois do
        // toggle, isPreviewActive() ainda diz o estado antigo. Decide antes.
        const entering = !editor.isPreviewActive();
        EasyMDE.togglePreview(editor);
        const cm = editor.codemirror;
        if (entering) {
            cm.setCursor(cm.getCursor('head'));
            const off = () => cm.getInputField().blur();
            off(); setTimeout(off, 0);
        } else {
            cm.focus();
        }
    };

    // beforeToggle: salva o texto antes de trocar edição ↔ preview/lado a lado.
    window.noteEditorToolbar = function (opts) {
        const beforeToggle = (opts && opts.beforeToggle) || (async () => {});
        const b = (shortcutId, label, extra) => ({ ...extra, shortcutId, title: tip(label, shortcutId) });
        return [
            b('titulo', 'Título', { name: 'heading', action: EasyMDE.toggleHeadingSmaller, text: 'H' }),
            '|',
            b('negrito', 'Negrito', { name: 'bold', action: EasyMDE.toggleBold, className: 'bi bi-type-bold' }),
            b('italico', 'Itálico', { name: 'italic', action: EasyMDE.toggleItalic, className: 'bi bi-type-italic' }),
            b('tachado', 'Tachado', { name: 'strikethrough', action: EasyMDE.toggleStrikethrough, className: 'bi bi-type-strikethrough' }),
            '|',
            b('codigo', 'Código', { name: 'code', action: EasyMDE.toggleCodeBlock, className: 'bi bi-code-slash' }),
            b('citacao', 'Citação', { name: 'quote', action: EasyMDE.toggleBlockquote, className: 'bi bi-blockquote-left' }),
            b('lista', 'Lista', { name: 'unordered-list', action: EasyMDE.toggleUnorderedList, className: 'bi bi-list-ul' }),
            b('lista_num', 'Lista numerada', { name: 'ordered-list', action: EasyMDE.toggleOrderedList, className: 'bi bi-list-ol' }),
            b('checklist', 'Checklist', { name: 'check-list', action: EasyMDE.toggleCheckList, className: 'bi bi-check2-square' }),
            '|',
            b('link', 'Link', { name: 'link', action: EasyMDE.drawLink, className: 'bi bi-link-45deg', noMobile: true }),
            b('imagem', 'Imagem', { name: 'image', action: EasyMDE.drawImage, className: 'bi bi-image', noMobile: true }),
            b('tabela', 'Tabela', { name: 'table', action: EasyMDE.drawTable, className: 'bi bi-table', noMobile: true }),
            b('linha', 'Linha horizontal', { name: 'horizontal-rule', action: EasyMDE.drawHorizontalRule, className: 'bi bi-dash-lg' }),
            '|',
            b('preview', 'Preview', { name: 'preview', action: (editor) => togglePreview(editor, beforeToggle), className: 'bi bi-eye', noDisable: true }),
            b('lado_a_lado', 'Lado a lado', { name: 'side-by-side', action: async (editor) => { await beforeToggle(); EasyMDE.toggleSideBySide(editor); }, className: 'bi bi-layout-split', noDisable: true, noMobile: true }),
            b('tela_cheia', 'Tela cheia', { name: 'fullscreen', action: EasyMDE.toggleFullScreen, className: 'bi bi-arrows-fullscreen', noDisable: true }),
        ];
    };

    // Passar como `shortcuts` no new EasyMDE: desliga todos os atalhos
    // nativos (e o "(Ctrl-B)" que ele somava ao título de cada botão).
    window.noteEditorShortcutsOff = function () {
        const off = {};
        ['toggleBold', 'toggleItalic', 'drawLink', 'toggleHeadingSmaller', 'toggleHeadingBigger',
         'toggleHeading1', 'toggleHeading2', 'toggleHeading3', 'toggleHeading4', 'toggleHeading5', 'toggleHeading6',
         'cleanBlock', 'drawImage', 'toggleBlockquote', 'toggleOrderedList', 'toggleUnorderedList',
         'toggleCheckList', 'toggleCodeBlock', 'togglePreview', 'toggleSideBySide', 'toggleFullScreen',
         'toggleStrikethrough', 'drawTable', 'drawHorizontalRule'].forEach(k => { off[k] = null; });
        return off;
    };

    // Depois do new EasyMDE: liga os atalhos configurados, rodando a mesma
    // ação do botão (preview/lado a lado salvam antes, igual ao clique).
    window.bindNoteEditorShortcuts = function (mde) {
        const keys = {};
        (mde.options.toolbar || []).forEach(item => {
            if (!item || !item.shortcutId || !combo(item.shortcutId)) return;
            const cm = window.Shortcuts ? Shortcuts.toCodeMirror(combo(item.shortcutId)) : null;
            if (cm) keys[cm] = () => { item.action(mde); };
        });
        mde.codemirror.addKeyMap(keys);
    };

    // Settings > Notas > Posição da toolbar (cima / baixo / auto = baixo
    // no mobile) + toque num botão da toolbar não rouba o foco do editor
    // (senão o teclado do celular fecha antes da formatação rodar).
    window.applyNoteToolbarPosition = function (wrapEl) {
        const pos = (window.__settings || {})['notas.toolbar_position'] || 'auto';
        const mobileMq = window.matchMedia('(max-width: 991.98px)');
        if (pos === 'bottom') {
            wrapEl.classList.add('toolbar-bottom');
        } else if (pos === 'auto') {
            const sync = () => wrapEl.classList.toggle('toolbar-bottom', mobileMq.matches);
            sync();
            mobileMq.addEventListener('change', sync);
        }
        wrapEl.addEventListener('mousedown', (e) => {
            if (e.target.closest('.editor-toolbar')) e.preventDefault();
        });
    };
})();
