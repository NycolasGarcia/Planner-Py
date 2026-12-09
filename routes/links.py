"""Vínculos universais entre objetos (ver templates/common/modals/link_modal.html).

No banco cada vínculo mora num lado só (uma coluna FK); aqui ele é lido e
editado dos DOIS lados. Kinds: note, folder, event, tasklist, project, card.

Regras (decididas no mock-up, ver Roadmap no Claude.md):
- Slot de nota aceita nota OU pasta: setar um zera o outro.
- Prazo: o dono sempre manda. Evento que vira prazo de lista/projeto/card
  pertence a ele (é apagado junto, e tirar o prazo apaga o evento, igual o
  "limpar prazo" de sempre). Associar um evento existente não o renomeia.
- Card ligado a lista não tem nota/prazo próprios: usa os da lista. Nota
  vinculada "no card" é escrita na lista; prazo do card fica bloqueado.
- Prioridade card<->lista é uma só (ver sync_card_tasklist_rank).
"""
from flask import Blueprint, jsonify, request
from sqlalchemy import select

from db.database import SessionLocal
from models.event import Event
from models.note import Note
from models.note_folder import NoteFolder
from models.project import Project
from models.project_card import Card
from models.project_column import Column
from models.task_list import TaskList

from routes.tasks import _task_is_done, _delete_owned_event

links_bp = Blueprint('links', __name__)

KINDS = ('note', 'folder', 'event', 'tasklist', 'project', 'card')
MODELS = {
    'note': Note, 'folder': NoteFolder, 'event': Event,
    'tasklist': TaskList, 'project': Project, 'card': Card,
}
NOTE_OWNERS = ('event', 'tasklist', 'project', 'card')   # têm slot nota/pasta
PRAZO_OWNERS = ('tasklist', 'project', 'card')            # têm event_id (prazo)


class LinkError(Exception):
    def __init__(self, msg, status=409):
        super().__init__(msg)
        self.status = status


# ---------- Prioridade card <-> lista ----------

def higher_rank(a, b):
    # 1 Fazer > 2 Agendar > 3 Delegar > 4 Deletar; None = sem prioridade
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)


def sync_card_tasklist_rank(card, tl, rank=None, use_higher=False):
    # Card e lista vinculados têm UMA prioridade só. use_higher=True no
    # momento de vincular (vale a mais alta das duas); senão grava `rank`
    # nos dois (edição de qualquer um dos lados).
    value = higher_rank(card.rank, tl.rank) if use_higher else rank
    card.rank = value
    tl.rank = value
    return value


# ---------- Serialização dos itens de cada seção ----------

def _note_item(n):
    return {'kind': 'note', 'id': n.id, 'title': n.title, 'color': n.color,
            'icon': n.icon, 'folder_id': n.folder_id}


def _folder_item(f, db):
    count = db.query(Note).filter(Note.folder_id == f.id).count()
    return {'kind': 'folder', 'id': f.id, 'title': f.name, 'color': f.color,
            'icon': f.icon, 'note_count': count}


def _event_item(e, owned=False, inherited_from=None):
    return {
        'id': e.id, 'name': e.name, 'color': e.color, 'icon': e.icon,
        'date': e.date_start.isoformat() if e.date_start else None,
        'time': e.time_start.strftime('%H:%M') if e.time_start else None,
        'recurrence_enabled': bool(e.recurrence_enabled),
        'owned': owned,                     # é prazo (apaga junto com o dono)
        'inherited_from': inherited_from,   # card com lista: prazo é o da lista
    }


def _tasklist_item(tl):
    tasks = list(tl.tasks)
    return {
        'id': tl.id, 'name': tl.name, 'color': tl.color, 'icon': tl.icon,
        'rank': tl.rank,
        'done': sum(1 for t in tasks if _task_is_done(t)), 'total': len(tasks),
        'open_tasks': [{'id': t.id, 'name': t.name} for t in tasks if not _task_is_done(t)],
    }


def _card_item(card, db):
    column = db.get(Column, card.column_id)
    project = db.get(Project, column.project_id) if column else None
    tl = db.get(TaskList, card.tasklist_id) if card.tasklist_id else None
    return {
        'project_id': project.id if project else None,
        'project_name': project.name if project else None,
        'card_id': card.id,
        'card_name': tl.name if tl else card.name,
        'column_id': card.column_id,
        'column_name': column.name if column else None,
        'rank': tl.rank if tl else card.rank,
        'tasklist_id': card.tasklist_id,
    }


def _project_item(p):
    return {'project_id': p.id, 'project_name': p.name, 'card_id': None,
            'card_name': None, 'column_id': None, 'column_name': None}


def _slot_note(obj, db):
    if getattr(obj, 'note_folder_id', None):
        f = db.get(NoteFolder, obj.note_folder_id)
        if f:
            return _folder_item(f, db)
    if getattr(obj, 'notes_id', None):
        n = db.get(Note, obj.notes_id)
        if n:
            return _note_item(n)
    return None


def _alive_tl(q):
    return q.where(TaskList.deleted_at.is_(None))


def _alive_project_ids(db):
    return {p.id for p in db.execute(select(Project).where(Project.deleted_at.is_(None))).scalars()}


def _cards_alive(db, where):
    alive = _alive_project_ids(db)
    out = []
    for card in db.execute(select(Card).where(where)).scalars():
        column = db.get(Column, card.column_id)
        if column and column.project_id in alive:
            out.append(card)
    return out


# ---------- Leitura: todas as seções de um objeto ----------

def links_of(db, kind, obj):
    data = {'kind': kind, 'id': obj.id}

    if kind in ('note', 'folder'):
        col_note = 'notes_id' if kind == 'note' else 'note_folder_id'
        events = db.execute(select(Event).where(getattr(Event, col_note) == obj.id)).scalars()
        data['evento'] = [_event_item(e) for e in events]
        tls = db.execute(_alive_tl(select(TaskList).where(getattr(TaskList, col_note) == obj.id))).scalars()
        data['tasklist'] = [_tasklist_item(t) for t in tls]
        projs = [_project_item(p) for p in db.execute(
            select(Project).where(getattr(Project, col_note) == obj.id, Project.deleted_at.is_(None))).scalars()]
        # card sem lista guarda a própria nota; card com lista usa a da
        # lista (essa aparece na seção Tasklists, não duplica aqui)
        cards = _cards_alive(db, (getattr(Card, col_note) == obj.id) & Card.tasklist_id.is_(None))
        data['projeto'] = projs + [_card_item(c, db) for c in cards]
        if kind == 'note':
            f = db.get(NoteFolder, obj.folder_id) if obj.folder_id else None
            data['pasta'] = _folder_item(f, db) if f and not f.is_system else None
        else:
            notes = db.execute(select(Note).where(Note.folder_id == obj.id).order_by(Note.order)).scalars()
            data['notas'] = [_note_item(n) for n in notes]
        return data

    if kind == 'event':
        data['nota'] = _slot_note(obj, db)
        tl = db.execute(_alive_tl(select(TaskList).where(TaskList.event_id == obj.id))).scalar_one_or_none()
        data['tasklist'] = [_tasklist_item(tl)] if tl else []
        proj = db.execute(select(Project).where(Project.event_id == obj.id, Project.deleted_at.is_(None))).scalar_one_or_none()
        cards = _cards_alive(db, Card.event_id == obj.id)
        data['projeto'] = ([_project_item(proj)] if proj else []) + [_card_item(c, db) for c in cards]
        return data

    if kind == 'tasklist':
        data['nota'] = _slot_note(obj, db)
        ev = db.get(Event, obj.event_id) if obj.event_id else None
        data['evento'] = [_event_item(ev, owned=True)] if ev else []
        card = db.execute(select(Card).where(Card.tasklist_id == obj.id)).scalar_one_or_none()
        data['projeto'] = [_card_item(card, db)] if card else []
        data['rank'] = obj.rank
        data['rank_partner'] = {'kind': 'card', 'name': card.name} if card else None
        return data

    if kind == 'project':
        data['nota'] = _slot_note(obj, db)
        ev = db.get(Event, obj.event_id) if obj.event_id else None
        data['evento'] = [_event_item(ev, owned=True)] if ev else []
        return data

    if kind == 'card':
        tl = db.get(TaskList, obj.tasklist_id) if obj.tasklist_id else None
        source = tl or obj
        data['nota'] = _slot_note(source, db)
        data['nota_via_tasklist'] = bool(tl)
        ev = db.get(Event, source.event_id) if source.event_id else None
        data['evento'] = [_event_item(ev, owned=True, inherited_from=(tl.name if tl else None))] if ev else []
        data['evento_blocked'] = tl.name if tl else None
        data['tasklist'] = [_tasklist_item(tl)] if tl else []
        data['rank'] = tl.rank if tl else obj.rank
        data['rank_partner'] = {'kind': 'tasklist', 'name': tl.name} if tl else None
        return data

    return data


# ---------- Escrita: vincular / desvincular ----------

def _get(db, ref):
    kind = (ref or {}).get('kind')
    if kind not in KINDS:
        raise LinkError(f'kind inválido: {kind}', 422)
    obj = db.get(MODELS[kind], (ref or {}).get('id'))
    if not obj:
        raise LinkError(f'{kind} não encontrado', 404)
    return kind, obj


def _note_target(kind, obj, db):
    # Card com lista: o slot de nota efetivo é o da lista
    if kind == 'card' and obj.tasklist_id:
        return db.get(TaskList, obj.tasklist_id)
    return obj


def _set_note_slot(target, note_kind, note_id):
    if note_kind == 'note':
        target.notes_id, target.note_folder_id = note_id, None
    elif note_kind == 'folder':
        target.notes_id, target.note_folder_id = None, note_id
    else:
        target.notes_id, target.note_folder_id = None, None


def _set_prazo(db, owner_kind, owner, event):
    if owner_kind == 'card' and owner.tasklist_id:
        raise LinkError('Card ligado a uma lista usa o prazo da lista')
    if event is None:
        _delete_owned_event(db, owner)     # tirar o prazo apaga o evento
        return
    if owner.event_id == event.id:
        return
    # Evento já é prazo de outro dono? O dono sempre manda: não roubar.
    for model in (TaskList, Project, Card):
        other = db.execute(select(model).where(model.event_id == event.id)).scalars().first()
        if other is not None and not (isinstance(other, type(owner)) and other.id == owner.id):
            raise LinkError('Esse evento já é prazo de outro objeto')
    if owner.event_id:
        _delete_owned_event(db, owner)     # prazo antigo pertencia ao dono
    owner.event_id = event.id


def _pair(a_kind, a, b_kind, b):
    # Normaliza a ordem do par pra um formato canônico
    order = {k: i for i, k in enumerate(KINDS)}
    if order[a_kind] > order[b_kind]:
        return b_kind, b, a_kind, a
    return a_kind, a, b_kind, b


def apply_link(db, ref_a, ref_b, link=True):
    a_kind, a = _get(db, ref_a)
    b_kind, b = _get(db, ref_b)
    a_kind, a, b_kind, b = _pair(a_kind, a, b_kind, b)

    # nota/pasta <-> dono de slot
    if a_kind in ('note', 'folder') and b_kind in NOTE_OWNERS:
        target = _note_target(b_kind, b, db)
        if link:
            _set_note_slot(target, a_kind, a.id)
        else:
            current = target.notes_id if a_kind == 'note' else target.note_folder_id
            if current == a.id:
                _set_note_slot(target, None, None)
        return

    # nota <-> pasta (pertencer à pasta)
    if a_kind == 'note' and b_kind == 'folder':
        if b.is_system:
            raise LinkError('A Lixeira não é destino de vínculo', 422)
        if link:
            a.folder_id = b.id
        elif a.folder_id == b.id:
            a.folder_id = None
        return

    # evento <-> dono de prazo
    if a_kind == 'event' and b_kind in PRAZO_OWNERS:
        if link:
            _set_prazo(db, b_kind, b, a)
        elif b.event_id == a.id:
            _set_prazo(db, b_kind, b, None)
        return

    # tasklist <-> card (1:1) + prioridade única
    if a_kind == 'tasklist' and b_kind == 'card':
        if link:
            if b.tasklist_id and b.tasklist_id != a.id:
                raise LinkError('Esse card já tem outra lista')
            other = db.execute(select(Card).where(Card.tasklist_id == a.id, Card.id != b.id)).scalar_one_or_none()
            if other:
                raise LinkError('Essa lista já está em outro card')
            b.tasklist_id = a.id
            sync_card_tasklist_rank(b, a, use_higher=True)
        elif b.tasklist_id == a.id:
            b.tasklist_id = None
        return

    raise LinkError(f'Vínculo {a_kind} ↔ {b_kind} não existe', 422)


# ---------- Rotas ----------

@links_bp.route('/api/links/<kind>/<int:obj_id>', methods=['GET'])
def get_links(kind, obj_id):
    if kind not in KINDS:
        return jsonify({'error': 'kind inválido'}), 422
    with SessionLocal() as db:
        obj = db.get(MODELS[kind], obj_id)
        if not obj:
            return jsonify({'error': 'not found'}), 404
        return jsonify(links_of(db, kind, obj))


def _write(link):
    data = request.get_json(silent=True) or {}
    with SessionLocal() as db:
        try:
            apply_link(db, data.get('a'), data.get('b'), link=link)
        except LinkError as e:
            db.rollback()
            return jsonify({'error': str(e)}), e.status
        db.commit()
        # `a` pode ter deixado de existir: tirar o prazo apaga o evento (o
        # dono manda) — a operação deu certo, só não há mais o que listar.
        a = data.get('a') or {}
        obj = db.get(MODELS[a['kind']], a.get('id'))
        if obj is None:
            return jsonify({'kind': a['kind'], 'id': a.get('id'), 'deleted': True})
        return jsonify(links_of(db, a['kind'], obj))


@links_bp.route('/api/links', methods=['POST'])
def create_link():
    return _write(True)


@links_bp.route('/api/links', methods=['DELETE'])
def delete_link():
    return _write(False)


@links_bp.route('/api/links/candidates/event', methods=['GET'])
def event_candidates():
    # /api/events é no formato do calendário (ocorrências por intervalo);
    # pro modal basta a lista simples, marcando quem já é prazo de alguém
    # (o dono manda: esse evento não pode virar prazo de outro).
    with SessionLocal() as db:
        owners = {}
        for model, kind in ((TaskList, 'tasklist'), (Project, 'project'), (Card, 'card')):
            for o in db.execute(select(model).where(model.event_id.isnot(None))).scalars():
                owners[o.event_id] = {'kind': kind, 'id': o.id, 'name': o.name}
        rows = db.execute(select(Event).order_by(Event.date_start.desc())).scalars().all()
        out = []
        for e in rows:
            item = _event_item(e)
            item['prazo_of'] = owners.get(e.id)
            out.append(item)
        return jsonify(out)
