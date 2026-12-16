// Toolbar do EasyMDE compartilhada entre Notas e o painel "Notas
// Relacionadas" do board de Projetos: mesma ordem, ícones e atalhos nos
// dois lugares. Fonte única: mudou aqui, muda nos dois.
(function () {
    // beforeToggle: salva o texto antes de trocar edição ↔ preview/lado a lado.
    window.noteEditorToolbar = function (opts) {
        const beforeToggle = (opts && opts.beforeToggle) || (async () => {});
        return [
            { name: 'heading', action: EasyMDE.toggleHeadingSmaller, text: 'H', title: 'Título (Ctrl+H, clique repetido aumenta o nível)' },
            '|',
            { name: 'bold', action: EasyMDE.toggleBold, className: 'bi bi-type-bold', title: 'Negrito (Ctrl+B)' },
            { name: 'italic', action: EasyMDE.toggleItalic, className: 'bi bi-type-italic', title: 'Itálico (Ctrl+I)' },
            { name: 'strikethrough', action: EasyMDE.toggleStrikethrough, className: 'bi bi-type-strikethrough', title: 'Tachado' },
            '|',
            { name: 'code', action: EasyMDE.toggleCodeBlock, className: 'bi bi-code-slash', title: 'Código (Ctrl+Alt+C)' },
            { name: 'quote', action: EasyMDE.toggleBlockquote, className: 'bi bi-blockquote-left', title: "Citação (Ctrl+')" },
            { name: 'unordered-list', action: EasyMDE.toggleUnorderedList, className: 'bi bi-list-ul', title: 'Lista (Ctrl+L)' },
            { name: 'ordered-list', action: EasyMDE.toggleOrderedList, className: 'bi bi-list-ol', title: 'Lista numerada (Ctrl+Alt+L)' },
            { name: 'check-list', action: EasyMDE.toggleCheckList, className: 'bi bi-check2-square', title: 'Checklist (Shift+Ctrl+L)' },
            '|',
            { name: 'link', action: EasyMDE.drawLink, className: 'bi bi-link-45deg', title: 'Link (Ctrl+K)', noMobile: true },
            { name: 'image', action: EasyMDE.drawImage, className: 'bi bi-image', title: 'Imagem (Ctrl+Alt+I)', noMobile: true },
            { name: 'table', action: EasyMDE.drawTable, className: 'bi bi-table', title: 'Tabela', noMobile: true },
            { name: 'horizontal-rule', action: EasyMDE.drawHorizontalRule, className: 'bi bi-dash-lg', title: 'Linha horizontal' },
            '|',
            { name: 'preview', action: async (editor) => { await beforeToggle(); EasyMDE.togglePreview(editor); }, className: 'bi bi-eye', title: 'Preview (Ctrl+P)', noDisable: true },
            { name: 'side-by-side', action: async (editor) => { await beforeToggle(); EasyMDE.toggleSideBySide(editor); }, className: 'bi bi-layout-split', title: 'Lado a lado (F9)', noDisable: true, noMobile: true },
            { name: 'fullscreen', action: EasyMDE.toggleFullScreen, className: 'bi bi-arrows-fullscreen', title: 'Tela cheia (F11)', noDisable: true },
        ];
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
