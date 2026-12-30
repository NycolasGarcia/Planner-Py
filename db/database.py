import os
import sys

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker


def _resolve_db_path():
    # Android roda dentro do runtime do python-for-android — não existe
    # "diretório de trabalho atual" no sentido desktop, e o app só tem
    # escrita garantida (sem pedir permissão) na própria storage sandboxed.
    # sys.getandroidapilevel só existe rodando de fato dentro do p4a —
    # é a mesma checagem que o próprio pywebview usa (webview/guilib.py)
    # pra escolher o backend Android sozinho.
    if hasattr(sys, 'getandroidapilevel'):
        from android.storage import app_storage_path
        return os.path.join(app_storage_path(), 'planner.db')
    # PLANNER_DB aponta pra outro arquivo (testes usam um banco descartável;
    # depois, os Cofres).
    if os.environ.get('PLANNER_DB'):
        return os.path.abspath(os.environ['PLANNER_DB'])
    # Desktop: sempre a raiz do projeto, venha de onde vier o `python app.py`.
    # Antes era relativo à pasta atual, e abrir de outro lugar criava um banco
    # vazio (parecia que os dados tinham sumido).
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'planner.db')


DB_PATH = _resolve_db_path()
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    # PLANNER_SQL_ECHO=1 mostra cada query no terminal (debug)
    echo=os.environ.get('PLANNER_SQL_ECHO') == '1',
    future=True
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)


# SQLite ignora FK por padrão em CADA conexão (não é uma config global do
# arquivo) — sem isso, todo "ondelete=SET NULL" declarado nos models (Event,
# Task, TaskList, Project...) é só decoração no schema, nunca roda de
# verdade. Sem isso, apagar uma nota referenciada em outro lugar (ex: via
# Note.__table__.delete() na Lixeira) deixava notes_id órfão apontando pra
# uma linha que não existe mais, em vez de virar NULL sozinho.
@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()