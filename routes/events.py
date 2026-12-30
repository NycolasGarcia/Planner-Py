from datetime import date, datetime, time, timedelta

from flask import Blueprint, render_template, request, jsonify
from sqlalchemy import select

from db.database import SessionLocal
from models.event import Event
from models.task_list import TaskList
from models.project import Project
from models.note import Note
from models.note_folder import NoteFolder
from db.soft_delete import live_id
from services import trash
from routes.common import get_or_404, json_body, parse_date, parse_time
from services.recurrence import apply_recurrence, enforce_anchor, expand_occurrences

# nome antigo, importado por dashboard/notes/tasks
_expand_occurrences = expand_occurrences

events_bp = Blueprint('events', __name__)


@events_bp.route('/events')
def events():
    return render_template('events.html', active_page='events')


_parse_date = parse_date


_parse_time = parse_time


def _find_task_link(db, event_id):
    # Event nunca sabe quem o referencia (ver models/event.py) — pra
    # mostrar "isso é o prazo de qual lista" a busca tem que ser inversa.
    # Só TaskList tem prazo próprio — Task nunca teve event_id (ver
    # models/task.py) — antes esta função também checava Task.event_id,
    # que não existe mais desde o redesign de schema Task/Event.
    tasklist = db.execute(select(TaskList).where(TaskList.event_id == event_id)).scalar_one_or_none()
    if tasklist:
        return {'type': 'tasklist', 'id': tasklist.id}
    return None


def _find_project_link(db, event_id):
    project = db.execute(select(Project).where(Project.event_id == event_id)).scalar_one_or_none()
    return {'id': project.id} if project else None


def _serialize(event, db=None):
    data = {
        'id':                   event.id,
        'name':                 event.name,
        'color':                event.color,
        'icon':                 event.icon,
        'date_start':           event.date_start.isoformat() if event.date_start else None,
        'time_start':           event.time_start.isoformat() if event.time_start else None,
        'time_end':             event.time_end.isoformat() if event.time_end else None,
        'duration_days':        event.duration_days,
        'description':          event.description,
        'recurrence_enabled':   event.recurrence_enabled,
        'recurrence_type':      event.recurrence_type,
        'recurrence_end':       event.recurrence_end.isoformat() if event.recurrence_end else None,
        'recurrence_interval':  event.recurrence_interval,
        'recurrence_weekdays':  [int(x) for x in event.recurrence_weekdays.split(',') if x != ''] if event.recurrence_weekdays else [],
        'recurrence_monthdays': [int(x) for x in event.recurrence_monthdays.split(',') if x != ''] if event.recurrence_monthdays else [],
        # alvo na lixeira = vínculo adormecido (db/soft_delete.py)
        'notes_id':             live_id(db, Note, event.notes_id) if db is not None else event.notes_id,
        'note_folder_id':       live_id(db, NoteFolder, event.note_folder_id) if db is not None else event.note_folder_id,
        'created_at':           event.created_at.isoformat() if event.created_at else None,
    }
    if db is not None:
        data['task_link'] = _find_task_link(db, event.id)
        data['project_link'] = _find_project_link(db, event.id)
    return data


@events_bp.route('/api/events', methods=['GET'])
def list_events():
    # FullCalendar chama isso como fonte de eventos, sempre com start/end
    # do intervalo visível — sem os dois, cai num intervalo largo (ano
    # corrente) só pra não devolver tudo sem limite nenhum.
    start = _parse_date(request.args.get('start', '')[:10]) or date.today().replace(month=1, day=1)
    end = _parse_date(request.args.get('end', '')[:10]) or date.today().replace(month=12, day=31)

    with SessionLocal() as db:
        rows = db.execute(select(Event)).scalars().all()
        result = []
        for event in rows:
            for occ_date in _expand_occurrences(event, start, end):
                item = {
                    'id':    str(event.id),
                    'title': event.name,
                    'allDay': not event.time_start,
                    'extendedProps': {
                        'event_id':  event.id,
                        'occurrence_date': occ_date.isoformat(),
                        'icon':      event.icon,
                        'color':     event.color,
                        'recurrence_enabled': event.recurrence_enabled,
                    },
                }
                if event.time_start:
                    item['start'] = f"{occ_date.isoformat()}T{event.time_start.isoformat()}"
                    if event.time_end:
                        item['end'] = f"{occ_date.isoformat()}T{event.time_end.isoformat()}"
                else:
                    item['start'] = occ_date.isoformat()
                result.append(item)
        return jsonify(result)


@events_bp.route('/api/events/by-date', methods=['GET'])
def events_by_date():
    # Usado pela Agenda: uma data só, já resolvida (não precisa expandir
    # o mês inteiro pra mostrar a lista de um dia).
    day = _parse_date(request.args.get('date', ''))
    if not day:
        return jsonify({'error': 'date is required'}), 422
    with SessionLocal() as db:
        rows = db.execute(select(Event)).scalars().all()
        result = []
        for event in rows:
            if day in _expand_occurrences(event, day, day):
                result.append(_serialize(event, db))
        result.sort(key=lambda e: (e['time_start'] or '', e['name']))
        return jsonify(result)


def _apply_fields(event, data):
    if 'name' in data:
        name = (data['name'] or '').strip()
        if not name:
            raise ValueError('name is required')
        event.name = name
    if 'color' in data:
        event.color = data['color'] or None
    if 'icon' in data:
        event.icon = data['icon'] or None
    if 'date_start' in data:
        event.date_start = _parse_date(data['date_start'])
        if not event.date_start:
            raise ValueError('date_start is required')
    if 'time_start' in data:
        event.time_start = _parse_time(data['time_start'])
    if 'time_end' in data:
        event.time_end = _parse_time(data['time_end'])
    if 'duration_days' in data:
        event.duration_days = int(data['duration_days']) if data['duration_days'] else None
    if 'description' in data:
        desc = (data['description'] or '').strip()
        event.description = desc[:Event.DESCRIPTION_MAX] or None
    apply_recurrence(event, data)
    if 'notes_id' in data:
        event.notes_id = data['notes_id']
        if data['notes_id']:
            event.note_folder_id = None   # slot é nota OU pasta
    enforce_anchor(event)


@events_bp.route('/api/events', methods=['POST'])
def create_event():
    data = json_body()
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name is required'}), 422
    date_start = _parse_date(data.get('date_start'))
    if not date_start:
        return jsonify({'error': 'date_start is required'}), 422

    with SessionLocal() as db:
        event = Event(name=name, date_start=date_start)
        try:
            _apply_fields(event, data)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.add(event)
        db.commit()
        db.refresh(event)
        return jsonify(_serialize(event, db)), 201


@events_bp.route('/api/events/<int:event_id>', methods=['GET'])
def get_event(event_id):
    with SessionLocal() as db:
        event = get_or_404(db, Event, event_id)
        return jsonify(_serialize(event, db))


@events_bp.route('/api/events/<int:event_id>', methods=['PUT'])
def update_event(event_id):
    data = json_body()
    with SessionLocal() as db:
        event = get_or_404(db, Event, event_id)
        try:
            _apply_fields(event, data)
        except ValueError as e:
            return jsonify({'error': str(e)}), 422
        db.commit()
        db.refresh(event)
        return jsonify(_serialize(event, db))


@events_bp.route('/api/events/<int:event_id>', methods=['DELETE'])
def delete_event(event_id):
    with SessionLocal() as db:
        # o evento inteiro (duração e recorrências) vai pra lixeira; dono do
        # prazo fica com o vínculo adormecido (services/trash.py)
        event = get_or_404(db, Event, event_id, include_deleted=True)
        trash.delete_with_defaults(db, 'event', event.id)
        db.commit()
        return '', 204
