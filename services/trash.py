"""Lixeira universal: fonte única de excluir, restaurar, excluir pra sempre e
desfazer. Ver docs/trash-plan.md.

Regras:
- Nada é apagado de verdade fora de purge(). Excluir só marca deleted_at e
  trash_batch (db/soft_delete.py); o filtro global esconde o item do app.
- Vínculos nunca são cortados ao excluir: ficam gravados e "adormecem"
  enquanto um lado está na lixeira. Só purge() corta (REFERENCES), ou a
  restauração quando o lugar foi ocupado nesse meio-tempo.
- Subitens TRAVADOS vão e voltam juntos (pasta → notas, projeto → colunas →
  cards, coluna → cards, lista → tarefas). Itens PRÓPRIOS (card → lista,
  lista → prazo, projeto → prazo) e VINCULADOS (notas, pastas, card que
  segura a lista, dono do prazo) aparecem como linhas opcionais do modal.
"""
import uuid
from datetime import timedelta

from sqlalchemy import select, update, delete as sa_delete

from db.clock import utc_now
from db.soft_delete import INCLUDE_DELETED, get_any
from models.event import Event
from models.note import Note
from models.note_folder import NoteFolder
from models.project import Project
from models.project_card import Card
from models.project_column import Column as ProjectColumn
from models.task import Task
from models.task_list import TaskList
from routes.settings import trash_retention_days

MODELS = {
    'note': Note, 'folder': NoteFolder, 'event': Event, 'tasklist': TaskList,
    'task': Task, 'project': Project, 'column': ProjectColumn, 'card': Card,
}
LABELS = {
    'note': 'Nota', 'folder': 'Pasta', 'event': 'Evento', 'tasklist': 'Lista',
    'task': 'Tarefa', 'project': 'Projeto', 'column': 'Coluna', 'card': 'Card',
}
KIND_OF = {model: kind for kind, model in MODELS.items()}
# Abas da Lixeira → tipos que cada uma mostra
TABS = {
    'nota': ('note', 'folder'), 'evento': ('event',),
    'lista': ('tasklist', 'task'), 'projeto': ('project', 'column', 'card'),
}
# Quem aponta pra quem (tabela, coluna) — cortado só no purge, já que FK de
# coluna criada por ALTER TABLE não tem ON DELETE.
REFERENCES = {
    'note': [('events', 'notes_id'), ('task_lists', 'notes_id'), ('projects', 'notes_id'),
             ('project_cards', 'notes_id'), ('project_columns', 'notes_id')],
    'folder': [('notes', 'folder_id'), ('events', 'note_folder_id'), ('task_lists', 'note_folder_id'),
               ('projects', 'note_folder_id'), ('project_cards', 'note_folder_id')],
    'event': [('task_lists', 'event_id'), ('projects', 'event_id')],
    'tasklist': [('project_cards', 'tasklist_id')],
}
# Ordem de apagar no purge: filhos antes dos pais (FKs NOT NULL)
PURGE_ORDER = ('task', 'card', 'column', 'tasklist', 'note', 'event', 'project', 'folder')


class TrashError(ValueError):
    pass


# ---------- leitura (enxerga a lixeira) ----------

def _all(db, model, *where):
    return list(db.execute(select(model).where(*where).execution_options(**INCLUDE_DELETED)).scalars())


def _get(db, kind, pk):
    return get_any(db, MODELS[kind], pk) if pk else None


def _key(kind, obj):
    return (kind, obj.id)


def name_of(db, kind, obj):
    if kind == 'note':
        return obj.title
    if kind == 'card' and obj.tasklist_id:
        tl = _get(db, 'tasklist', obj.tasklist_id)
        if tl:
            return tl.name
    return obj.name


def parent_of(db, kind, obj):
    """(kind, obj) do pai estrutural: coluna→projeto, card→coluna,
    tarefa→lista, nota→pasta (opcional). None se não tiver."""
    if kind == 'column':
        return 'project', _get(db, 'project', obj.project_id)
    if kind == 'card':
        return 'column', _get(db, 'column', obj.column_id)
    if kind == 'task':
        return 'tasklist', _get(db, 'tasklist', obj.task_list_id)
    if kind == 'note' and obj.folder_id:
        return 'folder', _get(db, 'folder', obj.folder_id)
    return None


def where_label(db, kind, obj):
    """Onde o item morava, pra mostrar na Lixeira: "Projeto › Coluna"."""
    if kind == 'column':
        p = _get(db, 'project', obj.project_id)
        return p.name if p else None
    if kind == 'card':
        col = _get(db, 'column', obj.column_id)
        p = _get(db, 'project', col.project_id) if col else None
        return ' › '.join(x.name for x in (p, col) if x) or None
    if kind == 'task':
        tl = _get(db, 'tasklist', obj.task_list_id)
        return tl.name if tl else None
    if kind == 'note' and obj.folder_id:
        f = _get(db, 'folder', obj.folder_id)
        return f.name if f else None
    if kind == 'tasklist':
        card = db.execute(select(Card).where(Card.tasklist_id == obj.id)
                          .execution_options(**INCLUDE_DELETED)).scalars().first()
        return f'lista do card {card.name}' if card else None
    if kind == 'event':
        for model, label in ((TaskList, 'prazo da lista'), (Project, 'prazo do projeto')):
            owner = db.execute(select(model).where(model.event_id == obj.id)
                               .execution_options(**INCLUDE_DELETED)).scalars().first()
            if owner:
                return f'{label} {owner.name}'
    return None


def locked_children(db, kind, obj):
    """Subitens que vão e voltam com o item (um nível)."""
    if kind == 'folder':
        return [('note', n) for n in _all(db, Note, Note.folder_id == obj.id)]
    if kind == 'project':
        return [('column', c) for c in _all(db, ProjectColumn, ProjectColumn.project_id == obj.id)]
    if kind == 'column':
        return [('card', c) for c in _all(db, Card, Card.column_id == obj.id)]
    if kind == 'tasklist':
        return [('task', t) for t in _all(db, Task, Task.task_list_id == obj.id)]
    return []


def _subtree(db, kind, obj, keep):
    """Item + subitens travados (recursivo) que passam no filtro keep(obj)."""
    out = [(kind, obj)]
    for ck, child in locked_children(db, kind, obj):
        if keep(child):
            out += _subtree(db, ck, child, keep)
    return out


def _owned(db, kind, obj, subtree):
    """Itens próprios (padrão: vão junto): prazo e lista dos cards da árvore."""
    out = []
    for k, o in subtree:
        if k in ('project', 'tasklist') and o.event_id:
            ev = _get(db, 'event', o.event_id)
            if ev:
                why = 'prazo do projeto' if k == 'project' else f'prazo da lista {o.name}'
                out.append(('event', ev, why))
        if k == 'card' and o.tasklist_id:
            tl = _get(db, 'tasklist', o.tasklist_id)
            if tl:
                out.append(('tasklist', tl, f'lista do card {o.name}'))
                if tl.event_id:
                    ev = _get(db, 'event', tl.event_id)
                    if ev:
                        out.append(('event', ev, f'prazo da lista {tl.name}'))
    return out


def _linked(db, kind, obj):
    """Itens só vinculados (padrão: Manter)."""
    out = []
    if kind in ('event', 'tasklist', 'project', 'card', 'column'):
        if getattr(obj, 'notes_id', None):
            n = _get(db, 'note', obj.notes_id)
            if n:
                out.append(('note', n, 'nota vinculada'))
        if getattr(obj, 'note_folder_id', None):
            f = _get(db, 'folder', obj.note_folder_id)
            if f:
                out.append(('folder', f, 'pasta vinculada'))
    if kind == 'tasklist':
        for card in _all(db, Card, Card.tasklist_id == obj.id):
            out.append(('card', card, 'card que segura a lista'))
    if kind == 'event':
        for model, why in ((TaskList, 'lista dona do prazo'), (Project, 'projeto dono do prazo')):
            for owner in _all(db, model, model.event_id == obj.id):
                out.append((KIND_OF[model], owner, why))
    if kind in ('note', 'folder'):
        col = 'notes_id' if kind == 'note' else 'note_folder_id'
        for model in (Event, TaskList, Project, Card):
            for o in _all(db, model, getattr(model, col) == obj.id):
                out.append((KIND_OF[model], o, f'{LABELS[KIND_OF[model]].lower()} vinculado(a)'))
    if kind == 'note' and obj.folder_id:
        f = _get(db, 'folder', obj.folder_id)
        if f:
            out.append(('folder', f, 'pasta da nota'))
    return out


def _required_parents(db, kind, obj):
    """Pais na lixeira sem os quais o item não pode voltar (coluna, card,
    tarefa). A pasta da nota não é obrigatória: a nota volta solta."""
    out, cur = [], (kind, obj)
    while cur and cur[0] in ('column', 'card', 'task'):
        p = parent_of(db, *cur)
        if not p or not p[1]:
            break
        if p[1].deleted_at is not None:
            out.append(p)
        cur = p
    # pai que saiu no mesmo lote do avô volta com ele: basta pedir o avô
    return [p for i, p in enumerate(out)
            if not (i + 1 < len(out) and out[i + 1][1].trash_batch == p[1].trash_batch)]


def _sub_rows(db, kind, obj, keep):
    return [{'kind': k, 'id': o.id, 'name': name_of(db, k, o), 'type': LABELS[k]}
            for k, o in _subtree(db, kind, obj, keep)[1:]]


# ---------- plano (linhas do modal) ----------

def plan(db, action, kind, pk):
    """Linhas do modal de herança. action: 'delete' | 'restore' | 'purge'.
    Cada linha: kind, id, name, type, why, deleted_at, default ('act'|'keep'),
    required, subs (subitens travados). Lista vazia = não precisa de modal."""
    obj = _get(db, kind, pk)
    if obj is None:
        raise TrashError('not found')
    trashed = lambda o: o.deleted_at is not None
    if action == 'delete':
        if trashed(obj):
            return plan(db, 'purge', kind, pk)
        state_ok, keep_sub = (lambda o: not trashed(o)), (lambda o: not trashed(o))
    elif action == 'restore':
        if not trashed(obj):
            raise TrashError('item não está na lixeira')
        same = obj.trash_batch
        state_ok, keep_sub = trashed, (lambda o: trashed(o) and o.trash_batch == same)
    elif action == 'purge':
        state_ok, keep_sub = (lambda o: True), (lambda o: True)
    else:
        raise TrashError('ação inválida')

    tree = _subtree(db, kind, obj, keep_sub)
    taken = {_key(k, o) for k, o in tree}
    rows = []

    def add(k, o, why, default, required=False):
        if _key(k, o) in taken or not state_ok(o):
            return
        taken.add(_key(k, o))
        sub_keep = keep_sub if action != 'restore' else (lambda x, b=o.trash_batch: trashed(x) and x.trash_batch == b)
        sub = _sub_rows(db, k, o, sub_keep)
        taken.update((s['kind'], s['id']) for s in sub)
        rows.append({
            'kind': k, 'id': o.id, 'name': name_of(db, k, o), 'type': LABELS[k], 'why': why,
            'deleted_at': o.deleted_at.isoformat() if o.deleted_at else None,
            'default': default, 'required': required, 'subs': sub,
        })

    if action == 'restore':
        for pk_, po in _required_parents(db, kind, obj):
            add(pk_, po, f'{LABELS[pk_].lower()} onde o item morava (precisa voltar junto)', 'act', True)
    for k, o, why in _owned(db, kind, obj, tree):
        if action == 'restore':
            default = 'act' if o.trash_batch and o.trash_batch == obj.trash_batch else 'keep'
        elif action == 'purge':
            default = 'act' if trashed(o) else 'keep'
        else:
            default = 'act'
        add(k, o, why, default)
    for k, o, why in _linked(db, kind, obj):
        if action == 'restore':
            default = 'act' if o.trash_batch and o.trash_batch == obj.trash_batch else 'keep'
        elif action == 'purge':
            if not trashed(o):
                continue   # excluir pra sempre nunca oferece apagar algo ativo só vinculado
            default = 'keep'
        else:
            default = 'keep'
        add(k, o, why, default)
    return rows


def subtree_rows(db, kind, pk):
    """Subitens travados de um item, como o modal/Lixeira mostram."""
    obj = _get(db, kind, pk)
    if obj is None:
        return []
    if obj.deleted_at is None:
        return _sub_rows(db, kind, obj, lambda o: o.deleted_at is None)
    return _sub_rows(db, kind, obj, lambda o: o.deleted_at is not None and o.trash_batch == obj.trash_batch)


# ---------- ações ----------

def _included(db, include):
    out = []
    for it in include or []:
        k, pk = it.get('kind'), it.get('id')
        if k in MODELS:
            o = _get(db, k, pk)
            if o is not None:
                out.append((k, o))
    return out


def delete(db, kind, pk, include=None):
    """Manda o item (+ subitens travados + incluídos) pra lixeira, tudo no
    mesmo batch. Já na lixeira = exclui pra sempre. Retenção 0 = apaga na
    hora. Devolve {'batch', 'purged', 'count'}."""
    obj = _get(db, kind, pk)
    if obj is None:
        raise TrashError('not found')
    if obj.deleted_at is not None or trash_retention_days(db) == 0:
        n = purge(db, kind, pk, include)
        return {'batch': None, 'purged': True, 'count': n}
    alive = lambda o: o.deleted_at is None
    items = _subtree(db, kind, obj, alive)
    for k, o in _included(db, include):
        if alive(o):
            items += _subtree(db, k, o, alive)
    batch, now = uuid.uuid4().hex, utc_now()
    seen = set()
    for k, o in items:
        if _key(k, o) in seen:
            continue
        seen.add(_key(k, o))
        o.deleted_at, o.trash_batch = now, batch
    db.flush()
    return {'batch': batch, 'purged': False, 'count': len(seen)}


def delete_with_defaults(db, kind, pk):
    """Exclusão sem modal (rotas DELETE antigas): leva junto o que o plano
    marca por padrão (heranças de sempre: card → lista → prazo...)."""
    rows = plan(db, 'delete', kind, pk)
    return delete(db, kind, pk, [r for r in rows if r['default'] == 'act'])


def _restore_items(db, items):
    seen = set()
    for k, o in items:
        if _key(k, o) in seen:
            continue
        seen.add(_key(k, o))
        o.deleted_at, o.trash_batch = None, None
    db.flush()
    _resolve_conflicts(db, [(k, o) for k, o in items])
    return len(seen)


def restore(db, kind, pk, include=None):
    """Tira da lixeira o item + subitens do mesmo batch + pais obrigatórios +
    incluídos. Tudo volta pro lugar exato (nada foi movido ao excluir)."""
    obj = _get(db, kind, pk)
    if obj is None:
        raise TrashError('not found')
    if obj.deleted_at is None:
        return 0
    same = lambda b: (lambda o: o.deleted_at is not None and o.trash_batch == b)
    items = _subtree(db, kind, obj, same(obj.trash_batch))
    for pk_, po in _required_parents(db, kind, obj):
        items += _subtree(db, pk_, po, same(po.trash_batch))
    for k, o in _included(db, include):
        if o.deleted_at is not None:
            items += _subtree(db, k, o, same(o.trash_batch))
    return _restore_items(db, items)


def restore_with_defaults(db, kind, pk):
    rows = plan(db, 'restore', kind, pk)
    return restore(db, kind, pk, [r for r in rows if r['default'] == 'act'])


def undo(db, batch):
    """Desfaz uma exclusão: restaura tudo que ela levou."""
    if not batch:
        return 0
    items = []
    for kind, model in MODELS.items():
        items += [(kind, o) for o in _all(db, model, model.trash_batch == batch, model.deleted_at.isnot(None))]
    return _restore_items(db, items)


def _resolve_conflicts(db, items):
    """Regra 3: se o lugar do item foi ocupado enquanto ele estava na
    lixeira, ele volta solto (o vínculo antigo é cortado)."""
    for k, o in items:
        if k in ('tasklist', 'project') and o.event_id:
            # o prazo virou de outro dono ativo nesse meio-tempo (o filtro
            # global já ignora donos na lixeira)
            for model in (TaskList, Project):
                q = select(model.id).where(model.event_id == o.event_id)
                if model is type(o):
                    q = q.where(model.id != o.id)
                if db.execute(q).first() is not None:
                    o.event_id = None
                    break
    db.flush()


def release_tasklist(db, tasklist_id, keep_card_id=None):
    """Antes de ligar uma lista a um card: solta o vínculo adormecido de um
    card na lixeira que ainda a segura (tasklist_id é único)."""
    q = update(Card).where(Card.tasklist_id == tasklist_id, Card.deleted_at.isnot(None))
    if keep_card_id:
        q = q.where(Card.id != keep_card_id)
    db.execute(q.values(tasklist_id=None))


def purge(db, kind, pk, include=None):
    """Exclui pra sempre: item + TODOS os subitens (qualquer estado) +
    incluídos. Corta as referências de quem sobrevive. Devolve quantos."""
    obj = _get(db, kind, pk)
    if obj is None:
        raise TrashError('not found')
    every = lambda o: True
    items = _subtree(db, kind, obj, every)
    for k, o in _included(db, include):
        items += _subtree(db, k, o, every)
    ids = {}
    for k, o in items:
        ids.setdefault(k, set()).add(o.id)
    for k, pks in ids.items():
        for table, col in REFERENCES.get(k, []):
            db.execute(update(_table(table)).where(_table(table).c[col].in_(pks)).values({col: None}))
    for k in PURGE_ORDER:
        if k in ids:
            db.execute(sa_delete(MODELS[k].__table__).where(MODELS[k].__table__.c.id.in_(ids[k])))
    db.expunge_all()
    return sum(len(v) for v in ids.values())


def _table(name):
    for model in MODELS.values():
        if model.__table__.name == name:
            return model.__table__
    raise KeyError(name)


# ---------- listagem da Lixeira ----------

def _is_root(db, kind, obj):
    """Raiz = não foi junto com um pai do mesmo batch (aí é subitem dele)."""
    p = parent_of(db, kind, obj)
    if not p or not p[1]:
        return True
    return not (p[1].deleted_at is not None and p[1].trash_batch == obj.trash_batch)


def trash_list(db, tab=None):
    kinds = TABS.get(tab) if tab else tuple(MODELS)
    retention = trash_retention_days(db)
    now = utc_now()
    out = []
    for kind in kinds or ():
        model = MODELS[kind]
        for o in _all(db, model, model.deleted_at.isnot(None)):
            if not _is_root(db, kind, o):
                continue
            left = None
            if retention:
                left = max(0, ((o.deleted_at + timedelta(days=retention)) - now).days + 1)
            out.append({
                'kind': kind, 'id': o.id, 'name': name_of(db, kind, o), 'type': LABELS[kind],
                'where': where_label(db, kind, o),
                'color': getattr(o, 'color', None), 'icon': getattr(o, 'icon', None),
                'deleted_at': o.deleted_at.isoformat(), 'days_left': left, 'batch': o.trash_batch,
                'subs': subtree_rows(db, kind, o.id),
            })
    out.sort(key=lambda e: e['deleted_at'], reverse=True)
    return out


def trash_count(db):
    return len(trash_list(db))


# ---------- retenção ----------

_last_purge = {'at': None}


def purge_expired(db, force=False):
    """Apaga de vez o que passou da retenção. Roda no máximo 1x por hora
    (a não ser com force). Retenção None = nunca."""
    now = utc_now()
    if not force and _last_purge['at'] and now - _last_purge['at'] < timedelta(hours=1):
        return 0
    _last_purge['at'] = now
    retention = trash_retention_days(db)
    if retention is None:
        return 0
    cutoff = now - timedelta(days=retention)
    n = 0
    for kind in PURGE_ORDER[::-1]:
        model = MODELS[kind]
        for o in _all(db, model, model.deleted_at.isnot(None), model.deleted_at <= cutoff):
            if _get(db, kind, o.id) is not None and _is_root(db, kind, o):
                n += purge(db, kind, o.id)
    db.commit()
    return n


def empty(db):
    n = 0
    for e in trash_list(db):
        if _get(db, e['kind'], e['id']) is not None:
            n += purge(db, e['kind'], e['id'])
    return n
