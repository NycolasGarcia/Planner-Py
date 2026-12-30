"""Dashboard (tela inicial): um resumo de tudo, numa chamada só.

Só leitura: as ações do dashboard (concluir tarefa, criar coisas) usam as
APIs de cada módulo. Aqui só agrega:
  - hoje:     eventos do dia (recorrentes expandidos) + prazos vencidos de
              listas ainda não concluídas ("atrasado há N dias"), em ordem de
              data/hora. Cada evento aparece uma vez; o que é prazo de algo
              traz o dono (lista/projeto) pra um link.
  - foco:     listas com tarefa pendente E (prioridade Fazer, prazo hoje ou
              prazo vencido). Bater 100% tira a lista daqui.
  - prazos:   prazos de listas e projetos de amanhã até +7 dias
  - projetos: ativos, fixados primeiro
  - notas:    mexidas por último
  - tarefas:  listas mexidas por último, com a prioridade pra filtrar
  - ritmo:    tarefas concluídas por dia nos últimos 7 dias

Prioridade e prazo moram só na TaskList (o projeto mantém o prazo final
dele). Lista sem nenhuma tarefa não conta como pendente: não entra no Foco
nem vira atraso.
"""
from datetime import date, timedelta

from flask import Blueprint, jsonify
from sqlalchemy.orm import selectinload
from sqlalchemy import select

from db.database import SessionLocal
from models.event import Event
from models.note import Note
from models.note_folder import NoteFolder
from models.project import Project
from models.task import Task
from models.task_list import TaskList
from routes.events import _expand_occurrences
from routes.projects import _serialize_project, _load_projects
from routes.tasks import _task_is_done

dashboard_bp = Blueprint('dashboard', __name__)

WINDOW_DAYS = 7      # "Próximos 7 dias"
RECENT_LISTS = 30    # quantas listas o bloco Tarefas recebe (o filtro é no cliente)


def _time(t):
    return t.isoformat(timespec='minutes') if t else None


@dashboard_bp.route('/api/dashboard', methods=['GET'])
def dashboard():
    today = date.today()
    with SessionLocal() as db:
        lixeira = db.execute(select(NoteFolder).where(NoteFolder.is_system.is_(True))).scalars().first()
        # colunas/cards/listas/tarefas em lote (sem N+1, ver _load_projects)
        projects, _refs = _load_projects(db, select(Project).where(Project.deleted_at.is_(None)))
        lists = db.execute(select(TaskList).options(selectinload(TaskList.tasks))
                           .where(TaskList.deleted_at.is_(None))).scalars().all()

        # card de cada lista: lista anexada a card mostra o projeto como contexto
        card_of_list = {}
        for p in projects:
            for col in p.columns:
                for card in col.cards:
                    if card.tasklist_id:
                        card_of_list[card.tasklist_id] = (p, col)

        def ctx(tl):
            pc = card_of_list.get(tl.id)
            return {'project': pc[0].name, 'project_id': pc[0].id, 'column': pc[1].name,
                    'column_color': pc[1].color} if pc else None

        def progress(tl):
            return {'done': sum(1 for t in tl.tasks if _task_is_done(t)), 'total': len(tl.tasks)}

        def pending(tl):
            p = progress(tl)
            return p['total'] - p['done']

        events = {e.id: e for e in db.execute(select(Event)).scalars()}

        def deadline_status(ev):
            # 'today' | ('overdue', dias) | None. Recorrente só conta "hoje"
            # (prazo que se repete não fica "vencido" pra sempre).
            if ev is None:
                return None
            if today in _expand_occurrences(ev, today, today):
                return 'today'
            if not ev.recurrence_enabled and ev.date_start and ev.date_start < today:
                return ('overdue', (today - ev.date_start).days)
            return None

        # Dono de cada evento-prazo (um evento é prazo de no máximo um dono)
        owner_of_event = {}
        for tl in lists:
            if tl.event_id:
                c = ctx(tl)
                owner_of_event[tl.event_id] = {'kind': 'tasklist', 'id': tl.id, 'name': tl.name,
                                               'project_id': c['project_id'] if c else None,
                                               'project': c['project'] if c else None}
        for p in projects:
            if p.event_id:
                owner_of_event[p.event_id] = {'kind': 'project', 'id': p.id, 'name': p.name,
                                              'project_id': p.id, 'project': p.name}

        def agenda_item(ev, overdue_days=None):
            return {
                'event_id': ev.id, 'name': ev.name, 'color': ev.color, 'icon': ev.icon,
                'date': (today - timedelta(days=overdue_days)).isoformat() if overdue_days else today.isoformat(),
                'time_start': _time(ev.time_start), 'time_end': _time(ev.time_end),
                'recurring': bool(ev.recurrence_enabled),
                'overdue_days': overdue_days,
                'owner': owner_of_event.get(ev.id),
            }

        # ── Hoje: eventos do dia + prazos vencidos de listas pendentes ──
        agenda = []
        for ev in events.values():
            if today in _expand_occurrences(ev, today, today):
                agenda.append(agenda_item(ev))
        for tl in lists:
            st = deadline_status(events.get(tl.event_id))
            if isinstance(st, tuple) and pending(tl) > 0:
                agenda.append(agenda_item(events[tl.event_id], overdue_days=st[1]))
        # data, depois dia todo antes dos com horário, depois horário
        agenda.sort(key=lambda e: (e['date'], e['time_start'] is not None, e['time_start'] or '', e['name'].lower()))

        # ── Foco: listas pendentes em Fazer, com prazo hoje ou atrasadas ─
        focus = []
        for tl in lists:
            if pending(tl) == 0:
                continue
            st = deadline_status(events.get(tl.event_id))
            overdue = st[1] if isinstance(st, tuple) else None
            if not (tl.rank == 1 or st == 'today' or overdue):
                continue
            focus.append({
                'id': tl.id, 'name': tl.name, 'color': tl.color, 'icon': tl.icon, 'rank': tl.rank,
                'due_today': st == 'today', 'overdue_days': overdue,
                'progress': progress(tl), 'context': ctx(tl),
                'tasks': [{'id': t.id, 'name': t.name}
                          for t in sorted(tl.tasks, key=lambda t: t.order) if not _task_is_done(t)],
            })
        # atrasadas (mais antigas primeiro), depois prazo hoje, depois só Fazer
        focus.sort(key=lambda f: (-(f['overdue_days'] or 0), not f['due_today'], f['name'].lower()))

        # ── Próximos 7 dias: prazos de listas e projetos ────────────────
        upcoming = []

        def add_upcoming(ev, kind, owner_id, name, color, extra):
            if ev is None:
                return
            occ = _expand_occurrences(ev, today + timedelta(days=1), today + timedelta(days=WINDOW_DAYS))
            if not occ:
                return
            upcoming.append({'kind': kind, 'id': owner_id, 'name': name, 'color': color,
                             'event_id': ev.id, 'date': occ[0].isoformat(),
                             'days': (occ[0] - today).days, **extra})

        for tl in lists:
            if tl.event_id:
                add_upcoming(events.get(tl.event_id), 'tasklist', tl.id, tl.name, tl.color,
                             {'progress': progress(tl), 'context': ctx(tl)})
        for p in projects:
            if p.event_id:
                add_upcoming(events.get(p.event_id), 'project', p.id, p.name, p.color, {})
        upcoming.sort(key=lambda d: (d['date'], d['name'].lower()))

        # ── Projetos ativos ─────────────────────────────────────────────
        proj_sorted = sorted(projects, key=lambda p: (not p.is_pinned, -(p.created_at.timestamp() if p.created_at else 0)))
        proj_data = [_serialize_project(p, db) for p in proj_sorted[:6]]

        # ── Notas e Tarefas recentes ────────────────────────────────────
        note_q = select(Note).where(Note.deleted_at.is_(None))
        if lixeira:
            note_q = note_q.where((Note.folder_id.is_(None)) | (Note.folder_id != lixeira.id))
        notes = db.execute(note_q.order_by(Note.updated_at.desc().nullslast()).limit(5)).scalars().all()
        recent_lists = sorted(lists, key=lambda tl: tl.updated_at or tl.created_at, reverse=True)[:RECENT_LISTS]

        # ── Ritmo: concluídas por dia (últimos 7 dias) ──────────────────
        start = today - timedelta(days=6)
        done_rows = db.execute(select(Task.last_check).where(Task.last_check >= start, Task.last_check <= today)).scalars().all()
        per_day = {start + timedelta(days=i): 0 for i in range(7)}
        for d in done_rows:
            if d in per_day:
                per_day[d] += 1

        return jsonify({
            'today': today.isoformat(),
            'agenda': agenda,
            'focus': focus,
            'upcoming': upcoming,
            'projects': proj_data,
            'notes': [{'id': n.id, 'title': n.title, 'color': n.color, 'icon': n.icon, 'is_pinned': bool(n.is_pinned),
                       'updated_at': n.updated_at.isoformat() if n.updated_at else None} for n in notes],
            'lists': [{'id': tl.id, 'name': tl.name, 'color': tl.color, 'icon': tl.icon, 'rank': tl.rank,
                       'progress': progress(tl), 'context': ctx(tl),
                       'updated_at': (tl.updated_at or tl.created_at).isoformat()} for tl in recent_lists],
            'rhythm': [{'date': d.isoformat(), 'count': c} for d, c in per_day.items()],
        })
