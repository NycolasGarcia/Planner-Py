"""Banco descartável + cliente Flask compartilhado pelos testes.

Importar este módulo antes de qualquer coisa do app: o engine do SQLAlchemy
é criado na importação de db.database, com o caminho de PLANNER_DB.
"""
import atexit
import os
import shutil
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix='planner-tests-')
os.environ['PLANNER_DB'] = os.path.join(_TMP, 'test.db')
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

from db.database import DB_PATH  # noqa: E402

# trava de segurança: jamais rodar contra o banco de verdade
assert os.path.normcase(DB_PATH) != os.path.normcase(os.path.join(ROOT, 'planner.db')), DB_PATH
assert DB_PATH.startswith(_TMP), DB_PATH

from db.init_db import init_db  # noqa: E402

init_db()

import app as _app_module  # noqa: E402

app = _app_module.app
client = app.test_client()
TMP_DIR = _TMP
