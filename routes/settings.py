from flask import Blueprint, render_template, request, jsonify

from db.database import SessionLocal
from models.settings import Setting
from routes.common import json_body

settings_bp = Blueprint('settings', __name__)

# Defaults sempre replicam o comportamento atual do app — nada muda
# visualmente até o usuário mexer em Settings.
DEFAULT_SETTINGS = {
    'theme.mode':                 'dark',
    'theme.primary_color':        'primary',
    'customizacao.tela_inicial':    'index',
    'customizacao.resolucao':       '1280x720',
    'customizacao.orientacao':      'horizontal',
    'customizacao.fonte':           'default',
    'customizacao.widgets':         'true',    # timer do Foco e contador da Lixeira na barra lateral
    # Lixeira universal (services/trash.py)
    'lixeira.retencao_dias':        '7',       # dias; '0' = exclui na hora; 'never' = nunca apaga
    'lixeira.visibilidade':         'if-has-items',   # 'never' | 'if-has-items' | 'always'
    'lixeira.ao_restaurar':         'ask',     # 'ask' (modal) | 'all' | 'item'
    'lixeira.ao_excluir':           'ask',
    'lixeira.notificacoes':         'true',    # toast "Desfazer" ao excluir
    'dashboard.tema':               'bland',   # 'bland' | 'colorful' | 'accent'
    'notas.folders_open_default': 'false',
    'notas.preview_font_size':    '16',
    'notas.preview_font_family':  'default',
    'notas.default_open_mode':    'edit',
    'notas.default_sort':         'manual-asc',  # mesmas opções de templates/common/sort_menu.html
    'notas.render_accent':        'secondary',
    'notas.toolbar_position':     'auto',
    'eventos.formato_data':          'dmy',
    'eventos.formato_hora':          '24h',  # '24h' | 'ampm'
    'eventos.ano_completo':          'true',
    'eventos.primeiro_dia_semana':   'sun',  # default real do FullCalendar sem override (locale pt-br não seta week.dow)
    'eventos.nav_position':       'auto',
    'eventos.painel_inicial':     'calendar',
    'eventos.ressaltar_seg':      'false',
    'eventos.ressaltar_ter':      'false',
    'eventos.ressaltar_qua':      'false',
    'eventos.ressaltar_qui':      'false',
    'eventos.ressaltar_sex':      'false',
    'eventos.ressaltar_sab':      'false',
    'eventos.ressaltar_dom':      'false',
    'tarefas.contador':           'absoluto',  # 'absoluto' (x/y) | 'percentual' (x%) | 'nenhum'
    'tarefas.exibir_concluidas':  'true',
    'tarefas.ordenacao_padrao':   'manual-asc',
    'projetos.exibir_progresso':      'true',
    'projetos.max_colunas':           '6',
    'projetos.colunas_iniciais':      '3',
    'foco.tempo_trabalho':        '25',   # minutos
    'foco.descanso_curto':        '5',
    'foco.descanso_longo':        '15',
    'foco.alarmes':               'true',   # som junto da notificação
    'foco.notificacoes':          'true',
    # Painéis laterais (static/js/side_panels.js)
    'multitarefa.ativo':          'true',
    'multitarefa.max_paineis':    '2',      # 1 a 4
    'multitarefa.empurrar':       'true',   # empurra a tela (senão, sobrepõe)
    'multitarefa.fonte':          '100',    # % do tamanho normal, 70 a 150
}


# ---------- Atalhos de teclado ----------
# Catálogo único: id, rótulo, categoria e combinação padrão. Cada um vira a
# chave "atalho.<id>" em settings (vazio = sem atalho). "geral" vale no app
# todo (static/js/shortcuts.js, desligado enquanto se digita num campo);
# "editor" vale dentro do editor de notas (static/js/note_toolbar.js).
SHORTCUT_GROUPS = [
    ('geral', 'Geral', [
        ('aba', 'Atalhos de aba', [
            ('aba.inicio',    'Início',        'Ctrl+1'),
            ('aba.notas',     'Notas',         'Ctrl+2'),
            ('aba.eventos',   'Eventos',       'Ctrl+3'),
            ('aba.tarefas',   'Atividades',    'Ctrl+4'),
            ('aba.projetos',  'Projetos',      'Ctrl+5'),
            ('aba.foco',      'Foco',          'Ctrl+6'),
            ('aba.grafos',    'Grafos',        'Ctrl+7'),
            ('aba.config',    'Configurações', 'Ctrl+8'),
            ('aba.perfil',    'Perfil',        'Ctrl+9'),
            ('aba.lixeira',   'Lixeira',       'Ctrl+0'),
        ]),
        ('rapido', 'Conteúdo rápido', [
            ('rapido.busca',   'Pesquisar',                     'Ctrl+K'),
            # Os de painel só abrem o painel (criar é o + dele); sem Multitarefa,
            # viram iguais aos "_tela" (criam na aba)
            ('rapido.nota',         'Painel de notas',                  'Ctrl+N'),
            ('rapido.evento',       'Painel de eventos',                'Ctrl+E'),
            ('rapido.lista',        'Painel de listas',                 'Ctrl+T'),
            ('rapido.projeto',      'Painel de projetos',               'Ctrl+P'),
            ('rapido.nota_tela',    'Nova nota (na aba Notas)',         'Ctrl+Shift+N'),
            ('rapido.evento_tela',  'Novo evento (na aba Eventos)',     'Ctrl+Shift+E'),
            ('rapido.lista_tela',   'Nova lista (na aba Atividades)',   'Ctrl+Shift+T'),
            ('rapido.projeto_tela', 'Novo projeto (na aba Projetos)',   'Ctrl+Shift+P'),
            ('rapido.criar',        'Criar novo item na aba aberta',    'Ctrl+Enter'),
        ]),
        ('edicao', 'Edição rápida', [
            ('edicao.vinculo', 'Vínculos do item aberto',   'F1'),
            ('edicao.nome',    'Editar nome do item aberto', 'F2'),
            ('edicao.icone',   'Editar ícone do item aberto', 'F3'),
            ('edicao.cor',     'Editar cor do item aberto',  'F4'),
            ('edicao.excluir', 'Excluir o item aberto',      'Ctrl+Backspace'),
            ('edicao.sair',    'Sair do campo de texto',     'Escape'),
        ]),
        ('zoom', 'Zoom', [
            ('zoom.mais',   'Aumentar',        'Ctrl+='),
            ('zoom.menos',  'Diminuir',        'Ctrl+-'),
            ('zoom.padrao', 'Voltar para 100%', ''),
        ]),
    ]),
    ('editor', 'Editor de texto', [
        ('editor', 'Formatação (dentro do editor de notas)', [
            ('editor.titulo',      'Título',              'Ctrl+H'),
            ('editor.negrito',     'Negrito',             'Ctrl+B'),
            ('editor.italico',     'Itálico',             'Ctrl+I'),
            ('editor.tachado',     'Tachado',             ''),
            ('editor.codigo',      'Código',              'Ctrl+Alt+C'),
            ('editor.citacao',     'Citação',             "Ctrl+'"),
            ('editor.lista',       'Lista',               'Ctrl+L'),
            ('editor.lista_num',   'Lista numerada',      'Ctrl+Alt+L'),
            ('editor.checklist',   'Checklist',           'Ctrl+Shift+L'),
            ('editor.link',        'Link',                'Ctrl+K'),
            ('editor.imagem',      'Imagem',              'Ctrl+Alt+I'),
            ('editor.tabela',      'Tabela',              ''),
            ('editor.linha',       'Linha horizontal',    ''),
            ('editor.preview',     'Preview',             'Ctrl+P'),
            ('editor.lado_a_lado', 'Lado a lado',         'F9'),
            ('editor.tela_cheia',  'Tela cheia',          'F11'),
        ]),
    ]),
]
# Do sistema: só exibidos (não editáveis) no bloco do editor
SYSTEM_SHORTCUTS = [
    ('Ctrl+C', 'Copiar'), ('Ctrl+X', 'Recortar'), ('Ctrl+V', 'Colar'), ('Ctrl+A', 'Selecionar tudo'),
    ('Ctrl+Z', 'Desfazer'), ('Ctrl+Y', 'Refazer'),
]
for _scope, _label, _cats in SHORTCUT_GROUPS:
    for _cat, _cat_label, _items in _cats:
        for _id, _lbl, _default in _items:
            DEFAULT_SETTINGS[f'atalho.{_id}'] = _default
DEFAULT_SETTINGS['customizacao.zoom'] = '100'   # % do tamanho do texto/interface


def get_setting(db, key):
    # Valor gravado, ou o padrão de DEFAULT_SETTINGS (vazio também cai no padrão)
    row = db.query(Setting).filter(Setting.key == key).one_or_none()
    return row.value if row and row.value else DEFAULT_SETTINGS.get(key)


def get_int(db, key, minimum=None):
    try:
        value = int(get_setting(db, key))
    except (TypeError, ValueError):
        value = int(DEFAULT_SETTINGS[key])
    return max(minimum, value) if minimum is not None else value


def trash_retention_days(db):
    # Lixeira universal: dias que um item fica na lixeira. 0 = não passa por
    # ela (exclui na hora); None = nunca apaga sozinho.
    value = get_setting(db, 'lixeira.retencao_dias')
    if value == 'never':
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return int(DEFAULT_SETTINGS['lixeira.retencao_dias'])


def get_settings_dict():
    with SessionLocal() as db:
        rows = db.query(Setting).all()
        values = {row.key: row.value for row in rows}
    return {**DEFAULT_SETTINGS, **values}


@settings_bp.route('/settings')
def settings():
    return render_template('settings.html', active_page='settings',
                           shortcut_groups=SHORTCUT_GROUPS, system_shortcuts=SYSTEM_SHORTCUTS)


@settings_bp.route('/api/settings', methods=['GET'])
def list_settings():
    return jsonify(get_settings_dict())


@settings_bp.route('/api/settings', methods=['POST'])
def update_settings():
    data = json_body()
    if not data:
        return jsonify({'error': 'no fields to update'}), 422
    with SessionLocal() as db:
        for key, value in data.items():
            row = db.query(Setting).filter(Setting.key == key).one_or_none()
            if row:
                row.value = None if value is None else str(value)
            else:
                db.add(Setting(key=key, value=None if value is None else str(value)))
        db.commit()
    return jsonify(get_settings_dict())


@settings_bp.route('/api/settings/reset', methods=['POST'])
def reset_settings():
    with SessionLocal() as db:
        db.query(Setting).delete()
        db.commit()
    return jsonify(get_settings_dict())
