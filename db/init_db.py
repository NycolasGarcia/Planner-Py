import os
import shutil
from datetime import datetime

from sqlalchemy import text

from db.database import engine
from db.base import Base

# importa todos os models
from models import *
from db.clock import utc_now


def _add_column_if_missing(conn, table, column, ddl):
    # Base.metadata.create_all() só cria tabelas novas, nunca altera tabelas
    # já existentes — colunas adicionadas depois ao model precisam de
    # ALTER TABLE manual (projeto não usa Alembic).
    cols = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    if not any(c[1] == column for c in cols):
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))


def _migrate_events_monthday_to_monthdays(conn):
    # recurrence_monthday (int, 1 valor) virou recurrence_monthdays (string
    # "4,6,12", múltiplos valores — mesmo padrão de recurrence_weekdays).
    # Diferente da migração de color abaixo: já existem eventos reais salvos
    # (não dá mais pra dropar+recriar a tabela), então migra de verdade —
    # SQLite 3.35+ suporta DROP COLUMN direto (confirmado: 3.46.1 aqui).
    cols = conn.execute(text("PRAGMA table_info(events)")).fetchall()
    names = {c[1] for c in cols}
    if "recurrence_monthday" not in names:
        return  # já migrado
    if "recurrence_monthdays" not in names:
        conn.execute(text("ALTER TABLE events ADD COLUMN recurrence_monthdays VARCHAR"))
    conn.execute(text(
        "UPDATE events SET recurrence_monthdays = CAST(recurrence_monthday AS TEXT) "
        "WHERE recurrence_monthday IS NOT NULL AND recurrence_monthdays IS NULL"
    ))
    conn.execute(text("ALTER TABLE events DROP COLUMN recurrence_monthday"))


def _relax_events_color_nullable(conn):
    # events.color virou nullable (igual notes.color: sem cor = accent do
    # sistema), mas SQLite não faz ALTER COLUMN pra relaxar NOT NULL — a
    # tabela já existia (create_all cria pra todo model importado, mesmo
    # sem CRUD ainda existir). Só dropa+recria se estiver vazia (nunca
    # existiu API pra criar evento antes disso, deve estar sempre vazia).
    cols = conn.execute(text("PRAGMA table_info(events)")).fetchall()
    color_col = next((c for c in cols if c[1] == "color"), None)
    if color_col and color_col[3] == 1:  # notnull=1
        count = conn.execute(text("SELECT COUNT(*) FROM events")).scalar()
        if count == 0:
            conn.execute(text("DROP TABLE events"))


def _migrate_events_drop_task_id(conn):
    # Event deixou de referenciar quem o usa como prazo (Task/TaskList/
    # Project.event_id é a direção certa agora — ver models/event.py).
    # SQLite recusa DROP COLUMN numa coluna que faz parte de uma FK ("error
    # in table events after drop column: unknown column ... in foreign key
    # definition") — só dá pra tirar recriando a tabela. Como já existem
    # eventos reais salvos, não dá pra só dropar (perderia os dados): renomeia
    # a tabela atual pro create_all() (chamado depois, no fim de
    # _run_migrations) recriar "events" do zero sem task_id, e
    # _finish_events_drop_task_id copia os dados de volta.
    cols = conn.execute(text("PRAGMA table_info(events)")).fetchall()
    if any(c[1] == "task_id" for c in cols):
        conn.execute(text("ALTER TABLE events RENAME TO events_old_task_id"))
        # Índices não trocam de nome junto com a tabela — sem isso o
        # create_all() bate de frente com o nome antigo (ix_events_date_start
        # "already exists") ao tentar recriar o índice na "events" nova.
        indexes = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='events_old_task_id' AND sql IS NOT NULL"
        )).fetchall()
        for (idx_name,) in indexes:
            conn.execute(text(f"DROP INDEX {idx_name}"))


def _finish_events_drop_task_id(conn):
    # Continuação de _migrate_events_drop_task_id — só faz sentido chamar
    # depois que Base.metadata.create_all() já recriou "events" do zero
    # (com o schema novo, sem task_id).
    tables = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='events_old_task_id'"
    )).fetchall()
    if not tables:
        return  # nada pra migrar
    cols = [c[1] for c in conn.execute(text("PRAGMA table_info(events)")).fetchall()]
    col_list = ", ".join(cols)
    conn.execute(text(f"INSERT INTO events ({col_list}) SELECT {col_list} FROM events_old_task_id"))
    conn.execute(text("DROP TABLE events_old_task_id"))


def _migrate_tasks_drop_links(conn):
    # Task deixou de poder linkar nota ou ter prazo (Event) próprio — só a
    # TaskList tem esses vínculos agora (ver routes/tasks.py). notes_id/
    # event_id são colunas de FK — SQLite recusa DROP COLUMN direto nelas
    # (mesma limitação do events.task_id acima), só dá pra tirar recriando
    # a tabela. Já existem tasks reais salvas, então renomeia pro
    # create_all() (fim de _run_migrations) recriar "tasks" do zero sem
    # essas 2 colunas, e _finish_tasks_drop_links copia os dados de volta.
    cols = conn.execute(text("PRAGMA table_info(tasks)")).fetchall()
    if any(c[1] in ("notes_id", "event_id") for c in cols):
        conn.execute(text("ALTER TABLE tasks RENAME TO tasks_old_links"))
        indexes = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='tasks_old_links' AND sql IS NOT NULL"
        )).fetchall()
        for (idx_name,) in indexes:
            conn.execute(text(f"DROP INDEX {idx_name}"))


def _finish_tasks_drop_links(conn):
    # Continuação de _migrate_tasks_drop_links — só faz sentido depois que
    # Base.metadata.create_all() já recriou "tasks" do zero (schema novo,
    # sem notes_id/event_id).
    tables = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='tasks_old_links'"
    )).fetchall()
    if not tables:
        return
    # "order" é reservado no SQLite — precisa vir entre aspas duplas, senão
    # o INSERT quebra com "syntax error" bem na coluna order.
    cols = [f'"{c[1]}"' for c in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()]
    col_list = ", ".join(cols)
    conn.execute(text(f"INSERT INTO tasks ({col_list}) SELECT {col_list} FROM tasks_old_links"))
    conn.execute(text("DROP TABLE tasks_old_links"))


def _migrate_tasks_drop_own_visuals(conn):
    # Task deixou de ter cor/ícone/descrição próprios — herda visual da
    # TaskList (ver routes/tasks.py). Nenhuma das 3 colunas participa de FK,
    # então DROP COLUMN direto funciona (diferente do task_id de Event).
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()}
    for col in ("color", "icon", "description"):
        if col in cols:
            conn.execute(text(f"ALTER TABLE tasks DROP COLUMN {col}"))


def _migrate_columns_drop_width(conn):
    # Largura de coluna virou smart-grid (flex igual entre colunas + botão
    # "Nova coluna", sem px fixo nem arrastar — ver templates/project_board.html)
    # — a coluna "width" (adicionada numa rodada anterior, depois desfeita)
    # não participa de FK, DROP COLUMN direto funciona.
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(project_columns)")).fetchall()}
    if "width" in cols:
        conn.execute(text("ALTER TABLE project_columns DROP COLUMN width"))


def _migrate_cards_drop_own_visuals(conn):
    # Card deixou de ter cor/ícone próprios — a faixa lateral do mini-card
    # vem do rank da lista vinculada (ver templates/project_board.html). Nenhuma das 2 colunas
    # participa de FK, então DROP COLUMN direto funciona.
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(project_cards)")).fetchall()}
    for col in ("color", "icon"):
        if col in cols:
            conn.execute(text(f"ALTER TABLE project_cards DROP COLUMN {col}"))


def _migrate_tasklists_add_order_and_updated_at(conn):
    # order: reordenar por arrastar na sidebar (mesmo padrão de Task.order,
    # que já existe). updated_at: sort "Modificação", igual Notas. Nenhuma
    # tasklist real tinha esses campos antes — backfill por created_at pra
    # a ordem inicial já nascer coerente (não é NULL/0 pra todo mundo).
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(task_lists)")).fetchall()}
    if "updated_at" not in cols:
        conn.execute(text("ALTER TABLE task_lists ADD COLUMN updated_at DATETIME"))
        conn.execute(text("UPDATE task_lists SET updated_at = created_at WHERE updated_at IS NULL"))
    if "order" not in cols:
        conn.execute(text('ALTER TABLE task_lists ADD COLUMN "order" INTEGER'))
        rows = conn.execute(text("SELECT id FROM task_lists ORDER BY created_at, id")).fetchall()
        for idx, (tl_id,) in enumerate(rows):
            conn.execute(text('UPDATE task_lists SET "order" = :o WHERE id = :id'), {"o": idx, "id": tl_id})


def _migrate_tasks_add_updated_at(conn):
    # Sort "Modificação" pras tasks, mesmo padrão de TaskList/Notas.
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()}
    if "updated_at" not in cols:
        conn.execute(text("ALTER TABLE tasks ADD COLUMN updated_at DATETIME"))
        conn.execute(text("UPDATE tasks SET updated_at = created_at WHERE updated_at IS NULL"))


def _reset_task_project_schema(conn):
    # tasks/task_lists/project_cards ainda não têm nenhuma rota de CRUD
    # (routes/tasks.py e routes/projects.py só renderizam a página vazia) —
    # sempre vazias na prática. Mais simples dropar e deixar o create_all()
    # final recriar do zero com o schema atual do model do que migrar
    # due_date/is_completed/card_id coluna por coluna (mesmo padrão já
    # usado em _relax_events_color_nullable). Guarda por uma coluna que só
    # existe no schema antigo, pra não dropar de novo em toda inicialização;
    # se por algum motivo a tabela não estiver vazia, só pula (não some com
    # dado real sem querer).
    old_schema_markers = {
        "tasks": "due_date",
        "task_lists": "card_id",
        "project_cards": "due_date",
    }
    for table, marker_col in old_schema_markers.items():
        cols = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
        if not any(c[1] == marker_col for c in cols):
            continue  # já migrado
        count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
        if count == 0:
            conn.execute(text(f"DROP TABLE {table}"))


def _backup_before_rank_deadline_move():
    # Mudança de modelo (prioridade e prazo passam a morar só na TaskList)
    # mexe em dado real: antes de migrar, copia o arquivo do banco pra
    # planner.db.bak-AAAAMMDD-HHMMSS ao lado. Só roda se ainda houver alguma
    # coluna antiga (tasks.rank, project_cards.rank/event_id); depois disso
    # nunca mais.
    db_path = engine.url.database
    if not db_path or db_path == ":memory:" or not os.path.exists(db_path):
        return
    with engine.connect() as conn:
        task_cols = {c[1] for c in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()}
        card_cols = {c[1] for c in conn.execute(text("PRAGMA table_info(project_cards)")).fetchall()}
    if "rank" not in task_cols and not ({"rank", "event_id"} & card_cols):
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(db_path, f"{db_path}.bak-{stamp}")


def _backup_before_trash_migration():
    # Lixeira universal: some a pasta de sistema "Lixeira" de Notas (coluna
    # note_folders.is_system) e as configs de lixeira por aba. Copia o banco
    # antes, só enquanto o formato antigo existir.
    db_path = engine.url.database
    if not db_path or db_path == ":memory:" or not os.path.exists(db_path):
        return
    with engine.connect() as conn:
        folder_cols = {c[1] for c in conn.execute(text("PRAGMA table_info(note_folders)")).fetchall()}
    if "is_system" not in folder_cols:
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(db_path, f"{db_path}.bak-{stamp}")


def _migrate_rank_deadline_to_tasklist(conn):
    # Prioridade (rank) e prazo (event_id) moram só na TaskList agora. Card
    # mostra o que vem da lista vinculada; Task não tem prioridade própria.
    # Antes de tirar as colunas, leva o dado pra lista quando dá:
    # - card.rank -> lista vinculada, se a lista ainda não tiver prioridade;
    # - card.event_id -> lista vinculada, se a lista ainda não tiver prazo.
    #   Caso contrário (ou card sem lista), o evento continua existindo como
    #   evento comum, só sem dono.
    task_cols = {c[1] for c in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()}
    if "rank" in task_cols:
        conn.execute(text("ALTER TABLE tasks DROP COLUMN rank"))
    card_cols = {c[1] for c in conn.execute(text("PRAGMA table_info(project_cards)")).fetchall()}
    if "rank" in card_cols:
        conn.execute(text(
            "UPDATE task_lists SET rank = (SELECT c.rank FROM project_cards c "
            "WHERE c.tasklist_id = task_lists.id) "
            "WHERE rank IS NULL AND EXISTS (SELECT 1 FROM project_cards c "
            "WHERE c.tasklist_id = task_lists.id AND c.rank IS NOT NULL)"
        ))
        conn.execute(text("ALTER TABLE project_cards DROP COLUMN rank"))
    if "event_id" in card_cols:
        conn.execute(text(
            "UPDATE task_lists SET event_id = (SELECT c.event_id FROM project_cards c "
            "WHERE c.tasklist_id = task_lists.id) "
            "WHERE event_id IS NULL AND EXISTS (SELECT 1 FROM project_cards c "
            "WHERE c.tasklist_id = task_lists.id AND c.event_id IS NOT NULL)"
        ))
        # event_id é FK: SQLite não deixa DROP COLUMN. Mesmo caminho de
        # _migrate_tasks_drop_links: renomeia, create_all recria sem a
        # coluna e _finish_cards_drop_event copia os dados de volta.
        conn.execute(text("ALTER TABLE project_cards RENAME TO project_cards_old_event"))
        indexes = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='project_cards_old_event' AND sql IS NOT NULL"
        )).fetchall()
        for (idx_name,) in indexes:
            conn.execute(text(f"DROP INDEX {idx_name}"))


def _finish_cards_drop_event(conn):
    tables = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='project_cards_old_event'"
    )).fetchall()
    if not tables:
        return
    cols = [f'"{c[1]}"' for c in conn.execute(text("PRAGMA table_info(project_cards)")).fetchall()]
    col_list = ", ".join(cols)
    conn.execute(text(
        f"INSERT INTO project_cards ({col_list}) SELECT {col_list} FROM project_cards_old_event"
    ))
    conn.execute(text("DROP TABLE project_cards_old_event"))


def _migrate_notes_settings_keys_to_pt(conn):
    # Namespace 'notes.*' era a única exceção ao padrão pt-BR do resto do
    # app (eventos./tarefas./projetos./customizacao.) — alinhado agora pra
    # 'notas.*', e os dois campos de lixeira renomeados pro mesmo sufixo
    # usado por Tasks/Projects (lixeira_visibilidade/lixeira_retencao_dias),
    # já que o sistema de lixeira das 3 abas virou o mesmo shape.
    rename = {
        'notes.folders_open_default': 'notas.folders_open_default',
        'notes.preview_font_size':    'notas.preview_font_size',
        'notes.preview_font_family':  'notas.preview_font_family',
        'notes.default_open_mode':    'notas.default_open_mode',
        'notes.default_sort':         'notas.default_sort',
        'notes.render_accent':        'notas.render_accent',
        'notes.toolbar_position':     'notas.toolbar_position',
        'notes.trash_visibility':     'notas.lixeira_visibilidade',
        'notes.trash_retention_days': 'notas.lixeira_retencao_dias',
    }
    for old_key, new_key in rename.items():
        # settings.key é UNIQUE: se a chave nova já existir (ex: foi salva
        # depois de algum boot parcial), o UPDATE estoura IntegrityError e
        # o app nem abre. Nesse caso a nova vence e a velha só é apagada.
        conn.execute(
            text("DELETE FROM settings WHERE key = :old_key "
                 "AND EXISTS (SELECT 1 FROM settings WHERE key = :new_key)"),
            {"new_key": new_key, "old_key": old_key},
        )
        conn.execute(
            text("UPDATE settings SET key = :new_key WHERE key = :old_key"),
            {"new_key": new_key, "old_key": old_key},
        )
    # Setting removido (janela agora é sempre redimensionável, ver app.py).
    conn.execute(text("DELETE FROM settings WHERE key = 'customizacao.redimensionavel'"))


def _migrate_sort_settings(conn):
    # Ordenação unificada (templates/common/sort_menu.html): o "Criação" de
    # Notas era na verdade a ordem manual (order-*), e "Cor" saiu das duas.
    remap = {
        'notas.default_sort': {'order-asc': 'manual-asc', 'order-desc': 'created-desc', 'color': 'manual-asc'},
        'tarefas.ordenacao_padrao': {'color-asc': 'manual-asc'},
        # a aba Rank (/ranks) virou a aba Prioridades dentro de Tasks
        'customizacao.tela_inicial': {'ranks': 'tasks'},
    }
    for key, values in remap.items():
        for old, new in values.items():
            conn.execute(text("UPDATE settings SET value = :new WHERE key = :key AND value = :old"),
                         {'new': new, 'key': key, 'old': old})


def _migrate_focus_durations_to_minutes(conn):
    # Durações do Foco eram <input type="time"> (HH:MM) e viraram minutos.
    # HH:MM válido vira minutos; vazio/lixo sai (o default de Settings vale).
    for key in ('foco.tempo_trabalho', 'foco.descanso_curto', 'foco.descanso_longo'):
        row = conn.execute(text("SELECT value FROM settings WHERE key = :k"), {'k': key}).fetchone()
        if not row:
            continue
        value = (row[0] or '').strip()
        if value.isdigit() and int(value) > 0:
            continue
        parts = value.split(':')
        if len(parts) == 2 and all(p.isdigit() for p in parts) and int(parts[0]) * 60 + int(parts[1]) > 0:
            conn.execute(text("UPDATE settings SET value = :v WHERE key = :k"),
                         {'v': str(int(parts[0]) * 60 + int(parts[1])), 'k': key})
        else:
            conn.execute(text("DELETE FROM settings WHERE key = :k"), {'k': key})
    # repetições (ciclo fixo em 2 trabalhos, routes/focus.py) e volume (o som
    # é o do sistema) saíram de Settings
    conn.execute(text("DELETE FROM settings WHERE key IN ('foco.repeticoes', 'foco.volume')"))
    # a seção Ranking de Settings saiu junto com a aba /ranks
    conn.execute(text("DELETE FROM settings WHERE key = 'rank.ocultar_descartadas'"))


def _run_migrations():
    with engine.begin() as conn:
        _add_column_if_missing(conn, "notes", "folder_id",
                                "folder_id INTEGER REFERENCES note_folders(id)")
        _add_column_if_missing(conn, "note_folders", "is_pinned",
                                "is_pinned BOOLEAN")
        _add_column_if_missing(conn, "notes", "updated_at",
                                "updated_at DATETIME")
        _add_column_if_missing(conn, "notes", "deleted_at",
                                "deleted_at DATETIME")
        _relax_events_color_nullable(conn)
        _migrate_events_monthday_to_monthdays(conn)
        _add_column_if_missing(conn, "events", "duration_days",
                                "duration_days INTEGER")
        _add_column_if_missing(conn, "events", "description",
                                "description VARCHAR")
        _migrate_events_drop_task_id(conn)
        _reset_task_project_schema(conn)
        _migrate_tasks_drop_own_visuals(conn)
        _migrate_tasks_add_updated_at(conn)
        _migrate_tasklists_add_order_and_updated_at(conn)
        _add_column_if_missing(conn, "task_lists", "deleted_at",
                                "deleted_at DATETIME")
        _add_column_if_missing(conn, "task_lists", "rank",
                                "rank INTEGER")
        _add_column_if_missing(conn, "projects", "event_id",
                                "event_id INTEGER REFERENCES events(id)")
        _add_column_if_missing(conn, "projects", "is_pinned",
                                "is_pinned BOOLEAN")
        _add_column_if_missing(conn, "projects", "deleted_at",
                                "deleted_at DATETIME")
        _migrate_columns_drop_width(conn)
        _migrate_cards_drop_own_visuals(conn)
        _migrate_tasks_drop_links(conn)
        _migrate_notes_settings_keys_to_pt(conn)
        _migrate_sort_settings(conn)
        _migrate_focus_durations_to_minutes(conn)
        # Slot de nota aceita pasta também (ver routes/links.py). ON DELETE
        # SET NULL declarado no próprio ADD COLUMN: apagar a pasta desvincula.
        for table in ("events", "task_lists", "projects", "project_cards"):
            _add_column_if_missing(conn, table, "note_folder_id",
                                   "note_folder_id INTEGER REFERENCES note_folders(id) ON DELETE SET NULL")
        _migrate_rank_deadline_to_tasklist(conn)
    # Recria as tabelas dropadas/renomeadas acima com o schema atual do
    # model (create_all só cria tabelas que não existem, não mexe nas outras).
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        _finish_events_drop_task_id(conn)
        _finish_tasks_drop_links(conn)
        _finish_cards_drop_event(conn)
        # Lixeira universal (db/soft_delete.py): depois do create_all, já com
        # todas as tabelas no lugar
        _migrate_trash_columns(conn)
        _migrate_notes_out_of_system_trash(conn)
        _migrate_legacy_trash_batches(conn)
        _migrate_trash_settings(conn)


# Tabelas com lixeira (models com o mixin SoftDelete, db/soft_delete.py)
TRASH_TABLES = ("notes", "note_folders", "events", "task_lists", "tasks",
                "projects", "project_columns", "project_cards")


def _migrate_trash_columns(conn):
    for table in TRASH_TABLES:
        _add_column_if_missing(conn, table, "deleted_at", "deleted_at DATETIME")
        _add_column_if_missing(conn, table, "trash_batch", "trash_batch VARCHAR")


def _migrate_legacy_trash_batches(conn):
    # Item que já estava na lixeira antes do trash_batch: cada um vira o
    # próprio lote (a lixeira antiga não levava nada junto). Sem isso, todos
    # os nulos contariam como "excluídos na mesma ação" ao restaurar.
    for table in TRASH_TABLES:
        conn.execute(text(f"UPDATE {table} SET trash_batch = 'legacy-{table}-' || id "
                          "WHERE deleted_at IS NOT NULL AND trash_batch IS NULL"))


def _migrate_notes_out_of_system_trash(conn):
    # A Lixeira de Notas era uma pasta de sistema (is_system): excluir MOVIA
    # a nota pra ela e a pasta de origem se perdia. Agora a nota fica onde
    # está e só ganha deleted_at. As que já estavam na pasta continuam na
    # lixeira, soltas (a origem não foi guardada), e a pasta some.
    cols = {c[1] for c in conn.execute(text("PRAGMA table_info(note_folders)")).fetchall()}
    if "is_system" not in cols:
        return
    ids = [r[0] for r in conn.execute(text("SELECT id FROM note_folders WHERE is_system = 1"))]
    for fid in ids:
        conn.execute(text("UPDATE notes SET deleted_at = COALESCE(deleted_at, :now), folder_id = NULL "
                          "WHERE folder_id = :fid"), {"now": utc_now().isoformat(sep=" "), "fid": fid})
        for table in ("events", "task_lists", "projects", "project_cards"):
            conn.execute(text(f"UPDATE {table} SET note_folder_id = NULL WHERE note_folder_id = :fid"), {"fid": fid})
        conn.execute(text("DELETE FROM note_folders WHERE id = :fid"), {"fid": fid})
    conn.execute(text("ALTER TABLE note_folders DROP COLUMN is_system"))


def _migrate_trash_settings(conn):
    # Lixeira universal: as 3 configs por aba (notas/tarefas/projetos) viram
    # uma só. Retenção fica com a MAIOR (ninguém perde item antes do que
    # esperava; "none" antigo = 0, exclui na hora) e a visibilidade com a
    # mais visível. O widget do Foco vira o "Permitir widgets" geral.
    rows = dict(conn.execute(text("SELECT key, value FROM settings")).fetchall())
    old_ret = [rows[k] for k in (f"{m}.lixeira_retencao_dias" for m in ("notas", "tarefas", "projetos")) if k in rows]
    old_vis = [rows[k] for k in (f"{m}.lixeira_visibilidade" for m in ("notas", "tarefas", "projetos")) if k in rows]

    def put(key, value):
        if key not in rows:
            conn.execute(text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": value})

    if old_ret:
        nums = [0 if v == "none" else int(v) for v in old_ret if v == "none" or str(v).isdigit()]
        never = any(v in ("", "never") for v in old_ret)
        put("lixeira.retencao_dias", "never" if never else str(max(nums) if nums else 7))
    if old_vis:
        rank = ["never", "if-has-items", "always"]
        put("lixeira.visibilidade", max(old_vis, key=lambda v: rank.index(v) if v in rank else 1))
    if "foco.widget_tempo" in rows:
        put("customizacao.widgets", rows["foco.widget_tempo"])
    conn.execute(text("DELETE FROM settings WHERE key IN (:a1,:a2,:a3,:b1,:b2,:b3,:w)"), {
        "a1": "notas.lixeira_retencao_dias", "a2": "tarefas.lixeira_retencao_dias",
        "a3": "projetos.lixeira_retencao_dias", "b1": "notas.lixeira_visibilidade",
        "b2": "tarefas.lixeira_visibilidade", "b3": "projetos.lixeira_visibilidade",
        "w": "foco.widget_tempo"})


def _seed_focus_timers():
    # Idempotente: as 3 linhas fixas do Pomodoro (models/focus_timer.py).
    # Sem nenhuma ativa (banco novo), 'trabalho' começa ativa e pronta.
    with engine.begin() as conn:
        have = {r[0] for r in conn.execute(text("SELECT tipo FROM focus_timers"))}
        for tipo in ('trabalho', 'curto', 'longo'):
            if tipo not in have:
                conn.execute(text("INSERT INTO focus_timers (tipo, ativo, ciclos) VALUES (:t, 0, 0)"), {'t': tipo})
        if not conn.execute(text("SELECT 1 FROM focus_timers WHERE ativo = 1")).fetchone():
            conn.execute(text("UPDATE focus_timers SET ativo = 1 WHERE tipo = 'trabalho'"))


def init_db():
    try:
        Base.metadata.create_all(bind=engine)
    except KeyboardInterrupt:
        # SQLite DDL é atômico por statement — tabelas já existem.
        # Re-executa para garantir que todos os índices foram criados.
        Base.metadata.create_all(bind=engine)
    _backup_before_rank_deadline_move()
    _backup_before_trash_migration()
    _run_migrations()
    _seed_focus_timers()