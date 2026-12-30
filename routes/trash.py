"""Rotas da Lixeira universal. Toda a regra mora em services/trash.py."""
from flask import Blueprint, jsonify, render_template, request

from db.database import SessionLocal
from routes.common import json_body
from services import trash

trash_bp = Blueprint('trash', __name__)


def _target(data):
    kind, pk = data.get('kind'), data.get('id')
    if kind not in trash.MODELS or not isinstance(pk, int):
        raise trash.TrashError('kind/id inválidos')
    return kind, pk


@trash_bp.errorhandler(trash.TrashError)
def _trash_error(e):
    status = 404 if str(e) == 'not found' else 422
    return jsonify({'error': str(e)}), status


@trash_bp.before_app_request
def _purge_expired():
    # Retenção: no máximo 1x por hora, em qualquer requisição (barato fora disso)
    if request.path.startswith('/static/'):
        return
    with SessionLocal() as db:
        trash.purge_expired(db)


@trash_bp.route('/trash')
def trash_page():
    return render_template('trash.html', active_page='trash')


@trash_bp.route('/api/trash', methods=['GET'])
def list_trash():
    tab = request.args.get('tab') or None
    with SessionLocal() as db:
        trash.purge_expired(db, force=True)
        return jsonify(trash.trash_list(db, tab))


@trash_bp.route('/api/trash/count', methods=['GET'])
def count_trash():
    with SessionLocal() as db:
        return jsonify({'count': trash.trash_count(db)})


@trash_bp.route('/api/trash/plan', methods=['GET'])
def plan():
    action = request.args.get('action')
    kind = request.args.get('kind')
    try:
        pk = int(request.args.get('id', ''))
    except ValueError:
        raise trash.TrashError('id inválido')
    if kind not in trash.MODELS:
        raise trash.TrashError('kind inválido')
    with SessionLocal() as db:
        obj = trash._get(db, kind, pk)
        if obj is None:
            raise trash.TrashError('not found')
        return jsonify({
            'item': {'kind': kind, 'id': pk, 'name': trash.name_of(db, kind, obj), 'type': trash.LABELS[kind],
                     'trashed': obj.deleted_at is not None,
                     'subs': trash.subtree_rows(db, kind, pk)},
            'rows': trash.plan(db, action, kind, pk),
            'retention': trash.trash_retention_days(db),
        })


@trash_bp.route('/api/trash/delete', methods=['POST'])
def delete():
    data = json_body()
    kind, pk = _target(data)
    with SessionLocal() as db:
        result = trash.delete(db, kind, pk, data.get('include'))
        db.commit()
        return jsonify(result)


@trash_bp.route('/api/trash/restore', methods=['POST'])
def restore():
    data = json_body()
    kind, pk = _target(data)
    with SessionLocal() as db:
        n = trash.restore(db, kind, pk, data.get('include'))
        db.commit()
        return jsonify({'count': n})


@trash_bp.route('/api/trash/purge', methods=['POST'])
def purge():
    data = json_body()
    kind, pk = _target(data)
    with SessionLocal() as db:
        n = trash.purge(db, kind, pk, data.get('include'))
        db.commit()
        return jsonify({'count': n})


@trash_bp.route('/api/trash/undo', methods=['POST'])
def undo():
    data = json_body()
    with SessionLocal() as db:
        n = trash.undo(db, data.get('batch'))
        db.commit()
        return jsonify({'count': n})


@trash_bp.route('/api/trash/empty', methods=['POST'])
def empty():
    with SessionLocal() as db:
        n = trash.empty(db)
        db.commit()
        return jsonify({'count': n})
