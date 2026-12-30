"""Lixeira no banco: o mixin SoftDelete e o filtro que esconde o que está nela.

Todo model com lixeira herda SoftDelete (deleted_at + trash_batch). Um filtro
global na SessionLocal acrescenta `deleted_at IS NULL` a TODO select do ORM
desses models: consultas, db.get(), relacionamentos, selectinload, contagens.
Então item na lixeira some do app inteiro sem filtro espalhado pelas rotas, e
um vínculo com algo na lixeira "adormece" sozinho (db.get devolve None).

Quem precisa enxergar a lixeira (services/trash.py) passa
`execution_options(include_deleted=True)`. UPDATE/DELETE não são filtrados.
Ver docs/trash-plan.md.
"""
from sqlalchemy import Column, DateTime, String, event, select
from sqlalchemy.orm import with_loader_criteria

from db.database import SessionLocal


class SoftDelete:
    # Quando foi pra lixeira (None = ativo) e o id da ação que mandou: tudo
    # que uma exclusão levou junto divide o mesmo trash_batch, que é o que o
    # "Desfazer" e a restauração "exatamente como estava" usam.
    deleted_at = Column(DateTime, nullable=True)
    trash_batch = Column(String, nullable=True)


INCLUDE_DELETED = {'include_deleted': True}


@event.listens_for(SessionLocal, 'do_orm_execute')
def _hide_trashed(state):
    # is_column_load = refresh de atributo expirado de um objeto já carregado
    # (ex: depois do commit que o mandou pra lixeira): não pode sumir com ele.
    if (state.is_select and not state.is_column_load
            and not state.execution_options.get('include_deleted')):
        state.statement = state.statement.options(with_loader_criteria(
            SoftDelete, lambda cls: cls.deleted_at.is_(None), include_aliases=True))


@event.listens_for(SessionLocal, 'after_flush')
def _forget_trashed_cache(session, flush_context):
    session.info.pop('trashed_ids', None)


def trashed_ids(db, model):
    """ids de `model` que estão na lixeira (1 query por model e sessão)."""
    cache = db.info.setdefault('trashed_ids', {})
    if model not in cache:
        cache[model] = set(db.execute(
            select(model.id).where(model.deleted_at.isnot(None)).execution_options(**INCLUDE_DELETED)
        ).scalars())
    return cache[model]


def live_id(db, model, value):
    """O id se o alvo estiver ativo; None se estiver na lixeira (vínculo
    adormecido). Pros serializers que devolvem ids crus de FK."""
    if not value:
        return None
    return None if value in trashed_ids(db, model) else value


def get_any(db, model, pk):
    """db.get que enxerga a lixeira também."""
    return db.get(model, pk, execution_options=INCLUDE_DELETED)
