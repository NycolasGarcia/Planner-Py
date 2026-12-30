"""Peças repetidas das rotas: corpo JSON, datas, "não achei" e erros de
entrada viram respostas JSON em vez de erro 500.

common_bp não tem rotas: só registra os tratadores de erro no app inteiro
(app_errorhandler) quando o blueprint é registrado.
"""
from datetime import date, time

from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError

common_bp = Blueprint('common', __name__)


class NotFound(Exception):
    """Objeto pedido não existe: vira 404 {'error': 'not found'}."""


def get_or_404(db, model, obj_id, include_deleted=False):
    # include_deleted: enxerga também o que está na lixeira (db/soft_delete.py)
    obj = db.get(model, obj_id, execution_options={'include_deleted': True} if include_deleted else {})
    if obj is None:
        raise NotFound()
    return obj


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def parse_date(s):
    # 'AAAA-MM-DD' ou vazio; inválido lança ValueError (vira 422)
    return date.fromisoformat(s) if s else None


def parse_time(s):
    return time.fromisoformat(s) if s else None


@common_bp.app_errorhandler(NotFound)
def _not_found(_e):
    return jsonify({'error': 'not found'}), 404


# Data/número inválido vindo do cliente (date.fromisoformat, int(...)) e
# chave estrangeira apontando pra algo que não existe (pasta, lista...).
# Só pras rotas /api: páginas continuam com o erro normal do Flask.
@common_bp.app_errorhandler(ValueError)
def _bad_value(e):
    if not request.path.startswith('/api/'):
        raise e
    return jsonify({'error': f'valor inválido: {e}'}), 422


@common_bp.app_errorhandler(IntegrityError)
def _bad_reference(e):
    if not request.path.startswith('/api/'):
        raise e
    return jsonify({'error': 'referência inválida (o item ligado não existe)'}), 422
