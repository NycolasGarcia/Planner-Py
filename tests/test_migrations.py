import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Roda num processo à parte: o engine é fixado na importação, então cada
# banco migrado precisa de um interpretador novo com o próprio PLANNER_DB.
SCRIPT = """
import sqlite3, sys
from db.database import DB_PATH
assert DB_PATH == sys.argv[1], DB_PATH
from db.init_db import init_db
init_db(); init_db()   # idempotente: rodar 2x não pode quebrar
con = sqlite3.connect(DB_PATH)
print(con.execute('PRAGMA integrity_check').fetchone()[0])
cols = {r[1] for r in con.execute('PRAGMA table_info(tasks)')}
print('rank' in cols)
"""


def migrate(db_path):
    env = dict(os.environ, PLANNER_DB=db_path, PYTHONIOENCODING='utf-8')
    out = subprocess.run([sys.executable, '-c', SCRIPT, db_path], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=120)
    if out.returncode:
        raise AssertionError(out.stderr)
    return out.stdout.split()


class Migrations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='planner-migr-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_fresh_database(self):
        self.assertEqual(migrate(os.path.join(self.tmp, 'fresh.db')), ['ok', 'False'])

    def test_old_backup_copy_migrates(self):
        # Usa uma CÓPIA de um backup antigo (planner.db.bak-*), se houver; o
        # original nunca é aberto pra escrita.
        backups = sorted(glob.glob(os.path.join(ROOT, 'planner.db.bak-*')))
        if not backups:
            self.skipTest('nenhum planner.db.bak-* pra testar migração de banco antigo')
        copy = os.path.join(self.tmp, 'old.db')
        shutil.copy2(backups[0], copy)
        self.assertEqual(migrate(copy), ['ok', 'False'])


if __name__ == '__main__':
    unittest.main()
