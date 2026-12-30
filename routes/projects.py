from flask import Blueprint, render_template, request, jsonify
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload

from db.database import SessionLocal
from models.project import Project
from models.project_column import Column
from models.project_card import Card
from models.task_list import TaskList
from models.event import Event
from models.note import Note
from models.settings import Setting

from models.note_folder import NoteFolder
from routes.tasks import (
    _apply_deadline, _serialize_deadline, _drop_deadline, _task_is_done, _prefetch,
)
from routes.common import get_or_404, json_body
from routes.settings import get_int
from db.soft_delete import live_id
from services import trash

projects_bp = Blueprint('projects', __name__)


@projects_bp.route('/projects')
def projects():
    return render_template('projects.html', active_page='projects')


@projects_bp.route('/projects/<int:project_id>')
def project_board(project_id):
    return render_template('project_board.html', active_page='projects', project_id=project_id)


# ---------- Serialização ----------

def _active_tasklist(db, card):
    # Lista na lixeira não conta: o card mostra o próprio nome e fica sem
    # prazo/progresso até a lista ser restaurada (o vínculo continua no banco).
    if not card.tasklist_id:
        return None
    tl = db.get(TaskList, card.tasklist_id)
    return tl if tl and not tl.deleted_at else None


def _card_effective_source(db, card):
    # Card linkado a uma TaskList usa nome/nota/prazo/progresso/prioridade
    # dela, sempre lidos na hora (nunca copiados). Prioridade e prazo só
    # existem na TaskList: card sem lista não tem nenhum dos dois.
    # Desvincular volta a usar nome/nota próprios do card, que continuam
    # intactos no banco o tempo todo.
    tl = _active_tasklist(db, card)
    if tl:
        event = db.get(Event, tl.event_id) if tl.event_id else None
        progress = {'done': sum(1 for t in tl.tasks if _task_is_done(t)), 'total': len(tl.tasks)}
        return tl.name, tl.notes_id, event, progress, tl.rank, tl.note_folder_id
    return card.name, card.notes_id, None, None, None, card.note_folder_id


def _serialize_card(card, db):
    name, notes_id, event, task_progress, rank, note_folder_id = _card_effective_source(db, card)
    return {
        'id':            card.id,
        'column_id':     card.column_id,
        'name':          name,
        'description':   card.description,
        'rank':          rank,
        # alvo na lixeira = vínculo adormecido (db/soft_delete.py)
        'notes_id':      live_id(db, Note, notes_id),
        'note_folder_id': live_id(db, NoteFolder, note_folder_id),
        'deadline':      _serialize_deadline(event),
        'tasklist_id':   card.tasklist_id if _active_tasklist(db, card) else None,
        'task_progress': task_progress,
        'order':         card.order,
        'created_at':    card.created_at.isoformat() if card.created_at else None,
    }


def _serialize_column(column, db, include_cards=False):
    data = {
        'id':          column.id,
        'project_id':  column.project_id,
        'name':        column.name,
        'description': column.description,
        'color':       column.color,
        'icon':        column.icon,
        'notes_id':    live_id(db, Note, column.notes_id),
        'order':       column.order,
        'card_count':  len(column.cards),
    }
    if include_cards:
        data['cards'] = [_serialize_card(c, db) for c in column.cards]
    return data


def _project_aggregate_ids(project, db):
    # note_ids/event_ids distintos: do próprio projeto + o efetivo de cada
    # card (já resolvido acima — própria ou da tasklist vinculada, nunca
    # as duas ao mesmo tempo). Slot de nota pode ser uma PASTA: aí entram
    # as notas que estão nela agora (related_notes guarda de qual pasta
    # veio, pro board mostrar o ícone-link da Visão de pasta).
    # Cada nota também guarda DE ONDE vem (projeto e/ou colunas dos cards),
    # pro filtro/cor por coluna do painel "Notas" do board.
    note_ids = set()
    event_ids = set()
    related = {}   # note_id -> {via_folder_id, from_project, column_ids}

    def add_slot(notes_id, folder_id, column_id=None):
        found = []
        if live_id(db, Note, notes_id):
            found.append((notes_id, None))
        if folder_id:
            folder = db.get(NoteFolder, folder_id)
            if folder:
                for n in db.execute(select(Note).where(Note.folder_id == folder_id).order_by(Note.order)).scalars():
                    found.append((n.id, folder_id))
        for nid, via in found:
            note_ids.add(nid)
            # via_folder_id: o primeiro vínculo vence (direto antes de pasta)
            info = related.setdefault(nid, {'via_folder_id': via, 'from_project': False, 'column_ids': []})
            if column_id is None:
                info['from_project'] = True
            elif column_id not in info['column_ids']:
                info['column_ids'].append(column_id)

    add_slot(project.notes_id, project.note_folder_id)
    if project.event_id:
        event_ids.add(project.event_id)
    for column in project.columns:
        for card in column.cards:
            _, notes_id, event, _, _, folder_id = _card_effective_source(db, card)
            add_slot(notes_id, folder_id, column.id)
            if event:
                event_ids.add(event.id)
    return note_ids, event_ids, related


def _load_projects(db, query):
    # Projetos já com colunas/cards e tudo que os serializadores pedem via
    # db.get() (listas + tarefas, prazos, notas, pastas) carregado em lote,
    # em vez de algumas queries por card. Devolve (projetos, refs): refs só
    # existe pra segurar os objetos vivos no identity map (que é fraco).
    rows = list(db.execute(query.options(
        selectinload(Project.columns).selectinload(Column.cards))).scalars())
    cards = [card for p in rows for col in p.columns for card in col.cards]
    tl_ids = {c.tasklist_id for c in cards if c.tasklist_id}
    tls = list(db.execute(select(TaskList).options(selectinload(TaskList.tasks))
                          .where(TaskList.id.in_(tl_ids))).scalars()) if tl_ids else []
    refs = (
        tls,
        _prefetch(db, Event, [p.event_id for p in rows] + [tl.event_id for tl in tls]),
        _prefetch(db, Note, [p.notes_id for p in rows]),
        _prefetch(db, NoteFolder, [p.note_folder_id for p in rows]
                  + [c.note_folder_id for c in cards] + [tl.note_folder_id for tl in tls]),
    )
    return rows, refs


def _serialize_project(project, db, include_columns=False):
    event = db.get(Event, project.event_id) if project.event_id else None
    note = db.get(Note, project.notes_id) if project.notes_id else None
    columns = list(project.columns)  # já vem ordenado (order_by="Column.order")
    card_count = sum(len(c.cards) for c in columns)
    tasklist_count = sum(1 for c in columns for card in c.cards if _active_tasklist(db, card))
    note_ids, event_ids, related = _project_aggregate_ids(project, db)
    data = {
        'id':             project.id,
        'name':           project.name,
        'description':    project.description,
        'color':          project.color,
        'icon':           project.icon,
        'is_pinned':      project.is_pinned,
        'notes_id':       live_id(db, Note, project.notes_id),
        'note_folder_id': live_id(db, NoteFolder, project.note_folder_id),
        'note_title':     note.title if note else None,
        'deadline':       _serialize_deadline(event),
        'deleted_at':     project.deleted_at.isoformat() if project.deleted_at else None,
        'created_at':     project.created_at.isoformat() if project.created_at else None,
        'column_count':   len(columns),
        'card_count':     card_count,
        'tasklist_count': tasklist_count,
        'note_ids':       sorted(note_ids),
        'related_notes':  [{'note_id': nid, **info} for nid, info in related.items()],
        'event_ids':      sorted(event_ids),
        # 1 segmento por coluna, na ordem do board — ver templates/projects.html
        'progress_bar':   [
            {'column_id': c.id, 'color': c.color, 'card_count': len(c.cards)}
            for c in columns
        ],
    }
    if include_columns:
        data['columns'] = [_serialize_column(c, db, include_cards=True) for c in columns]
    return data


# ---------- Aplicação de campos ----------

def _apply_project_fields(db, project, data):
    if 'name' in data:
        name = (data['name'] or '').strip()
        if not name:
            raise ValueError('name is required')
        project.name = name
        if project.event_id:
            event = db.get(Event, project.event_id)
            if event:
                event.name = name
    if 'description' in data:
        project.description = data['description'] or None
    if 'color' in data or 'icon' in data:
        if 'color' in data:
            project.color = data['color'] or None
        if 'icon' in data:
            project.icon = data['icon'] or None
        if project.event_id:
            event = db.get(Event, project.event_id)
            if event:
                event.icon = project.icon
                event.color = project.color
    if 'is_pinned' in data:
        project.is_pinned = bool(data['is_pinned'])
    if 'notes_id' in data:
        project.notes_id = data['notes_id']
        if data['notes_id']:
            project.note_folder_id = None
    if 'deadline' in data:
        _apply_deadline(db, project, data['deadline'])


def _apply_column_fields(db, column, data):
    if 'name' in data:
        name = (data['name'] or '').strip()
        if not name:
            raise ValueError('name is required')
        column.name = name
    if 'description' in data:
        column.description = data['description'] or None
    if 'color' in data:
        column.color = data['color'] or None
    if 'icon' in data:
        column.icon = data['icon'] or None
    if 'notes_id' in data:
        column.notes_id = data['notes_id']


CARD_DESCRIPTION_MAX_LEN = 200


def _apply_card_fields(db, card, data):
    # description é SEMPRE do card (o link com tasklist nunca mexe nela),
    # limitada a 200 chars (o mini-card só mostra um resumo curto).
    # name/notes_id só têm efeito quando o card não está E não vai ficar
    # linkado: se tasklist_id (o valor final, considerando essa própria
    # requisição) é verdadeiro, a fonte de verdade é a TaskList. Prioridade
    # e prazo nem passam por aqui: moram só na TaskList (routes/tasks.py).
    if 'description' in data:
        desc = (data['description'] or None)
        card.description = desc[:CARD_DESCRIPTION_MAX_LEN] if desc else None

    effective_tasklist_id = data['tasklist_id'] if 'tasklist_id' in data else card.tasklist_id
    if not effective_tasklist_id:
        if 'name' in data:
            name = (data['name'] or '').strip()
            if not name:
                raise ValueError('name is required')
            card.name = name
        if 'notes_id' in data:
            card.notes_id = data['notes_id']
            if data['notes_id']:
                card.note_folder_id = None

    if 'tasklist_id' in data:
        if data['tasklist_id']:
            trash.release_tasklist(db, data['tasklist_id'], card.id)
        card.tasklist_id = data['tasklist_id']
    if 'column_id' in data:
        card.column_id = data['column_id']


# ---------- Configurações de projeto ----------

def _project_max_colunas(db):
    return get_int(db, 'projetos.max_colunas')


def _project_colunas_iniciais(db):
    # Template simples: N colunas já nascem num projeto novo (ponto de
    # partida, não mínimo obrigatório).
    return get_int(db, 'projetos.colunas_iniciais', minimum=0)


# ---------- Projects ----------

@projects_bp.route('/api/projects', methods=['GET'])
def list_projects():
    with SessionLocal() as db:
        rows, _refs = _load_projects(db, select(Project))
        rows.sort(key=lambda p: (not p.is_pinned, p.name.lower()))
        return jsonify([_serialize_project(p, db) for p in rows])


@projects_bp.route('/api/projects', methods=['POST'])
def create_project():
    data = json_body()
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name is required'}), 422
    with SessionLocal() as db:
        project = Project(name=name, is_pinned=False)
        try:
            _apply_project_fields(db, project, {k: v for k, v in data.items() if k != 'name'})
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.add(project)
        db.flush()  # autoflush=False na SessionLocal — precisa do id já, pras colunas abaixo
        for i in range(_project_colunas_iniciais(db)):
            db.add(Column(name=f'Coluna {i + 1}', project_id=project.id, order=i))
        db.commit()
        db.refresh(project)
        return jsonify(_serialize_project(project, db, include_columns=True)), 201


@projects_bp.route('/api/projects/<int:project_id>', methods=['GET'])
def get_project(project_id):
    with SessionLocal() as db:
        rows, _refs = _load_projects(db, select(Project).where(Project.id == project_id))
        if not rows:
            return jsonify({'error': 'not found'}), 404
        return jsonify(_serialize_project(rows[0], db, include_columns=True))


@projects_bp.route('/api/projects/<int:project_id>', methods=['PUT'])
def update_project(project_id):
    data = json_body()
    with SessionLocal() as db:
        project = get_or_404(db, Project, project_id)
        try:
            _apply_project_fields(db, project, data)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.commit()
        db.refresh(project)
        return jsonify(_serialize_project(project, db, include_columns=True))


@projects_bp.route('/api/projects/<int:project_id>', methods=['DELETE'])
def delete_project(project_id):
    with SessionLocal() as db:
        # lixeira com colunas/cards (travados) e, por padrão, prazo e listas
        # dos cards; já na lixeira = pra sempre (services/trash.py)
        project = get_or_404(db, Project, project_id, include_deleted=True)
        trash.delete_with_defaults(db, 'project', project.id)
        db.commit()
        return '', 204


@projects_bp.route('/api/projects/<int:project_id>/restore', methods=['POST'])
def restore_project(project_id):
    with SessionLocal() as db:
        project = get_or_404(db, Project, project_id, include_deleted=True)
        trash.restore_with_defaults(db, 'project', project.id)
        db.commit()
        db.refresh(project)
        return jsonify(_serialize_project(project, db))


# ---------- Columns ----------

@projects_bp.route('/api/projects/<int:project_id>/columns', methods=['POST'])
def create_column(project_id):
    data = json_body()
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name is required'}), 422
    with SessionLocal() as db:
        get_or_404(db, Project, project_id)
        current_count = db.execute(
            select(func.count()).select_from(Column).where(Column.project_id == project_id)
        ).scalar()
        if current_count >= _project_max_colunas(db):
            return jsonify({'error': 'max columns reached'}), 422
        max_order = db.execute(
            select(func.coalesce(func.max(Column.order), -1)).where(Column.project_id == project_id)
        ).scalar()
        column = Column(name=name, project_id=project_id, order=max_order + 1)
        try:
            _apply_column_fields(db, column, {k: v for k, v in data.items() if k != 'name'})
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.add(column)
        db.commit()
        db.refresh(column)
        return jsonify(_serialize_column(column, db)), 201


@projects_bp.route('/api/columns/<int:column_id>', methods=['PUT'])
def update_column(column_id):
    data = json_body()
    with SessionLocal() as db:
        column = get_or_404(db, Column, column_id)
        try:
            _apply_column_fields(db, column, data)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.commit()
        db.refresh(column)
        return jsonify(_serialize_column(column, db))


@projects_bp.route('/api/columns/<int:column_id>', methods=['DELETE'])
def delete_column(column_id):
    with SessionLocal() as db:
        # lixeira com os cards (travados) e, por padrão, as listas deles
        column = get_or_404(db, Column, column_id, include_deleted=True)
        trash.delete_with_defaults(db, 'column', column.id)
        db.commit()
        return '', 204


@projects_bp.route('/api/projects/<int:project_id>/columns/reorder', methods=['POST'])
def reorder_columns(project_id):
    data = json_body()
    order = data.get('order') or []
    with SessionLocal() as db:
        by_id = {c.id: c for c in db.execute(select(Column).where(Column.project_id == project_id)).scalars()}
        for idx, column_id in enumerate(order):
            if column_id in by_id:
                by_id[column_id].order = idx
        db.commit()
        return '', 204


# ---------- Cards ----------

@projects_bp.route('/api/columns/<int:column_id>/cards', methods=['POST'])
def create_card(column_id):
    data = json_body()
    with SessionLocal() as db:
        get_or_404(db, Column, column_id)

        tasklist_id = data.get('tasklist_id')
        tl = None
        if tasklist_id:
            tl = db.get(TaskList, tasklist_id)
            if not tl:
                return jsonify({'error': 'tasklist not found'}), 404
            if tl.card is not None:
                return jsonify({'error': 'tasklist already linked to another card'}), 422

        # Nome nasce copiado da tasklist quando já cria linkado — fica
        # irrelevante assim que o link existe (ver _card_effective_source),
        # só existe pra satisfazer NOT NULL e sobrar algo coerente se um
        # dia for desvinculado.
        name = (data.get('name') or (tl.name if tl else '')).strip()
        if not name:
            return jsonify({'error': 'name is required'}), 422

        max_order = db.execute(
            select(func.coalesce(func.max(Card.order), -1)).where(Card.column_id == column_id)
        ).scalar()
        if tasklist_id:
            trash.release_tasklist(db, tasklist_id)   # card na lixeira que ainda a segurava
        card = Card(name=name, column_id=column_id, order=max_order + 1, tasklist_id=tasklist_id)
        try:
            rest = {k: v for k, v in data.items() if k not in ('name', 'tasklist_id')}
            _apply_card_fields(db, card, rest)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.add(card)
        db.commit()
        db.refresh(card)
        return jsonify(_serialize_card(card, db)), 201


@projects_bp.route('/api/cards/<int:card_id>', methods=['PUT'])
def update_card(card_id):
    data = json_body()
    with SessionLocal() as db:
        card = get_or_404(db, Card, card_id)
        if 'tasklist_id' in data and data['tasklist_id']:
            tl = db.get(TaskList, data['tasklist_id'])
            if not tl:
                return jsonify({'error': 'tasklist not found'}), 404
            if tl.card is not None and tl.card.id != card.id:
                return jsonify({'error': 'tasklist already linked to another card'}), 422
        try:
            _apply_card_fields(db, card, data)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.commit()
        db.refresh(card)
        return jsonify(_serialize_card(card, db))


@projects_bp.route('/api/cards/<int:card_id>', methods=['DELETE'])
def delete_card(card_id):
    with SessionLocal() as db:
        # lixeira com a lista dele por padrão, sem cortar o vínculo
        card = get_or_404(db, Card, card_id, include_deleted=True)
        trash.delete_with_defaults(db, 'card', card.id)
        db.commit()
        return '', 204


@projects_bp.route('/api/columns/<int:column_id>/cards/reorder', methods=['POST'])
def reorder_cards(column_id):
    data = json_body()
    order = data.get('order') or []
    with SessionLocal() as db:
        by_id = {c.id: c for c in db.execute(select(Card).where(Card.column_id == column_id)).scalars()}
        for idx, card_id in enumerate(order):
            if card_id in by_id:
                by_id[card_id].order = idx
        db.commit()
        return '', 204
