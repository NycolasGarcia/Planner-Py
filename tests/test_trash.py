"""Lixeira universal (services/trash.py, db/soft_delete.py, routes/trash.py).

Nada se perde: tudo vai pra lixeira, some do app, e volta exatamente como
estava (lugar, ordem e vínculos). Só purge apaga, sem deixar referência
pendurada.
"""
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta

from tests import support
from sqlalchemy import text
from db.clock import utc_now
from db.database import SessionLocal
from services import trash

c = support.client
_seq = itertools.count(1)


def uniq(prefix):
    return f'{prefix}-{next(_seq)}-zq'


def ok(r, *codes):
    assert r.status_code in (codes or (200, 201, 204)), (r.status_code, r.get_data(as_text=True))
    return r.get_json() if r.data else None


def setting(key, value):
    ok(c.post('/api/settings', json={key: value}))


def mk_note(title=None, **kw):
    return ok(c.post('/api/notes', json={'title': title or uniq('nota'), 'text': 'x', **kw}))


def mk_folder(name=None):
    return ok(c.post('/api/note-folders', json={'name': name or uniq('pasta')}))


def mk_list(name=None, **kw):
    return ok(c.post('/api/tasklists', json={'name': name or uniq('lista'), **kw}))


def mk_task(tl_id, name=None):
    return ok(c.post(f'/api/tasklists/{tl_id}/tasks', json={'name': name or uniq('tarefa')}))


def mk_project(name=None, **kw):
    p = ok(c.post('/api/projects', json={'name': name or uniq('proj'), **kw}))
    return ok(c.get(f'/api/projects/{p["id"]}'))


def mk_card(col_id, name=None, **kw):
    return ok(c.post(f'/api/columns/{col_id}/cards', json={'name': name or uniq('card'), **kw}))


def link(a, b):
    ok(c.post('/api/links', json={'a': a, 'b': b}))


def api_delete(kind, pk, include=None):
    return ok(c.post('/api/trash/delete', json={'kind': kind, 'id': pk, 'include': include or []}))


def api_restore(kind, pk, include=None):
    return ok(c.post('/api/trash/restore', json={'kind': kind, 'id': pk, 'include': include or []}))


def plan(action, kind, pk):
    return ok(c.get(f'/api/trash/plan?action={action}&kind={kind}&id={pk}'))


def acts(p):
    return [{'kind': r['kind'], 'id': r['id']} for r in p['rows'] if r['default'] == 'act']


def card_of(pid, card_id):
    for col in ok(c.get(f'/api/projects/{pid}'))['columns']:
        for cd in col['cards']:
            if cd['id'] == card_id:
                return cd
    return None


def everywhere():
    """Texto de todas as leituras do app: o que estiver na lixeira não pode
    aparecer em nenhuma."""
    urls = ['/api/notes', '/api/note-folders', '/api/events', '/api/tasklists', '/api/projects',
            '/api/dashboard', '/api/links/candidates/event']
    out = [c.get(u).get_data(as_text=True) for u in urls]
    for p in ok(c.get('/api/projects')):
        out.append(c.get(f'/api/projects/{p["id"]}').get_data(as_text=True))
    return '\n'.join(out)


def search(q):
    return c.get(f'/api/search?q={q}').get_data(as_text=True)


class Base(unittest.TestCase):
    def setUp(self):
        setting('lixeira.retencao_dias', '7')


class EachKind(Base):
    def test_note_keeps_folder_order_and_pin(self):
        f = mk_folder()
        n = mk_note(folder_id=f['id'], is_pinned=True)
        before = ok(c.get('/api/notes'))
        api_delete('note', n['id'])
        self.assertNotIn(n['title'], everywhere())
        self.assertNotIn(n['title'], search(n['title']))
        api_restore('note', n['id'])
        back = [x for x in ok(c.get('/api/notes')) if x['id'] == n['id']][0]
        self.assertEqual(back, [x for x in before if x['id'] == n['id']][0])

    def test_folder_takes_its_notes_and_brings_them_back(self):
        f = mk_folder()
        notes = [mk_note(folder_id=f['id']) for _ in range(3)]
        ok(c.delete(f'/api/note-folders/{f["id"]}'))
        txt = everywhere()
        self.assertNotIn(f['name'], txt)
        for n in notes:
            self.assertNotIn(n['title'], txt)
        entry = [e for e in ok(c.get('/api/trash?tab=nota')) if e['kind'] == 'folder' and e['id'] == f['id']][0]
        self.assertEqual(len(entry['subs']), 3)          # notas aparecem como subitens, não soltas
        self.assertFalse(any(e['kind'] == 'note' and e['id'] == notes[0]['id'] for e in ok(c.get('/api/trash'))))
        api_restore('folder', f['id'])
        got = {x['id']: x for x in ok(c.get('/api/notes'))}
        for n in notes:
            self.assertEqual(got[n['id']]['folder_id'], f['id'])

    def test_event_whole_series(self):
        ev = ok(c.post('/api/events', json={'name': uniq('ev'), 'date_start': '2026-12-01',
                                            'recurrence_enabled': True, 'recurrence_type': 'interval',
                                            'recurrence_interval': 1}))
        ok(c.delete(f'/api/events/{ev["id"]}'))
        self.assertNotIn(ev['name'], everywhere())
        api_restore('event', ev['id'])
        back = ok(c.get(f'/api/events/{ev["id"]}'))
        self.assertTrue(back['recurrence_enabled'])

    def test_task_alone(self):
        tl = mk_list()
        t1, t2 = mk_task(tl['id']), mk_task(tl['id'])
        ok(c.delete(f'/api/tasks/{t1["id"]}'))
        self.assertEqual(ok(c.get(f'/api/tasklists/{tl["id"]}'))['task_count'], 1)
        entry = [e for e in ok(c.get('/api/trash?tab=lista')) if e['kind'] == 'task' and e['id'] == t1['id']][0]
        self.assertEqual(entry['where'], tl['name'])
        api_restore('task', t1['id'])
        self.assertEqual([t['id'] for t in ok(c.get(f'/api/tasklists/{tl["id"]}'))['tasks']], [t1['id'], t2['id']])

    def test_column_alone_comes_back_with_cards(self):
        p = mk_project()
        col = p['columns'][0]
        cards = [mk_card(col['id']) for _ in range(2)]
        ok(c.delete(f'/api/columns/{col["id"]}'))
        self.assertNotIn(col['id'], [x['id'] for x in ok(c.get(f'/api/projects/{p["id"]}'))['columns']])
        api_restore('column', col['id'])
        back = [x for x in ok(c.get(f'/api/projects/{p["id"]}'))['columns'] if x['id'] == col['id']][0]
        self.assertEqual([cd['id'] for cd in back['cards']], [cd['id'] for cd in cards])


class DormantLinks(Base):
    def test_project_goes_whole_and_comes_back_identical(self):
        note = mk_note()
        p = mk_project(deadline={'date': '2027-01-10'})
        col = p['columns'][0]
        tl = mk_list(deadline={'date': '2027-01-05'})
        mk_task(tl['id'])
        card = mk_card(col['id'], tasklist_id=tl['id'])
        link({'kind': 'project', 'id': p['id']}, {'kind': 'note', 'id': note['id']})
        before = ok(c.get(f'/api/projects/{p["id"]}'))

        pl = plan('delete', 'project', p['id'])
        by_kind = {r['kind']: r for r in pl['rows']}
        self.assertEqual(by_kind['tasklist']['default'], 'act')     # lista do card: própria
        self.assertEqual(by_kind['event']['default'], 'act')        # prazo: próprio
        self.assertEqual(by_kind['note']['default'], 'keep')        # nota: só vinculada
        self.assertEqual(len(pl['item']['subs']), len(p['columns']) + 1)  # colunas + card, travados

        api_delete('project', p['id'], acts(pl))
        txt = everywhere()
        self.assertNotIn(p['name'], txt)
        self.assertNotIn(tl['name'], txt)
        self.assertIn(note['title'], txt)                           # Manter: nota segue ativa

        rp = plan('restore', 'project', p['id'])
        api_restore('project', p['id'], acts(rp))
        after = ok(c.get(f'/api/projects/{p["id"]}'))
        self.assertEqual(after, before)
        self.assertEqual(card_of(p['id'], card['id'])['tasklist_id'], tl['id'])
        self.assertEqual(ok(c.get(f'/api/tasklists/{tl["id"]}'))['deadline']['date'], '2027-01-05')

    def test_list_restored_alone_comes_back_loose_then_rejoins(self):
        p = mk_project()
        tl = mk_list()
        card = mk_card(p['columns'][0]['id'], tasklist_id=tl['id'])
        api_delete('project', p['id'], acts(plan('delete', 'project', p['id'])))
        rows = plan('restore', 'tasklist', tl['id'])['rows']
        self.assertTrue(any(r['kind'] == 'card' for r in rows))     # o card (no projeto) aparece no modal
        api_restore('tasklist', tl['id'])                           # só a lista
        self.assertIsNone(ok(c.get(f'/api/tasklists/{tl["id"]}'))['card_id'])
        api_restore('project', p['id'])
        self.assertEqual(card_of(p['id'], card['id'])['tasklist_id'], tl['id'])   # vínculo acordou

    def test_card_shows_own_name_while_list_is_trashed(self):
        p = mk_project()
        tl = mk_list()
        card = mk_card(p['columns'][0]['id'], name='Nome do card', tasklist_id=tl['id'])
        ok(c.delete(f'/api/tasklists/{tl["id"]}'))
        cd = card_of(p['id'], card['id'])
        self.assertIsNone(cd['tasklist_id'])
        self.assertEqual(cd['name'], 'Nome do card')
        ok(c.post(f'/api/tasklists/{tl["id"]}/restore'))
        self.assertEqual(card_of(p['id'], card['id'])['tasklist_id'], tl['id'])

    def test_note_link_sleeps_and_wakes(self):
        note = mk_note()
        tl = mk_list()
        link({'kind': 'tasklist', 'id': tl['id']}, {'kind': 'note', 'id': note['id']})
        api_delete('note', note['id'])
        self.assertIsNone(ok(c.get(f'/api/tasklists/{tl["id"]}'))['notes_id'])
        api_restore('note', note['id'])
        self.assertEqual(ok(c.get(f'/api/tasklists/{tl["id"]}'))['notes_id'], note['id'])

    def test_note_of_trashed_folder_restored_alone_is_loose(self):
        f = mk_folder()
        n = mk_note(folder_id=f['id'])
        ok(c.delete(f'/api/note-folders/{f["id"]}'))
        rows = plan('restore', 'note', n['id'])['rows']
        self.assertEqual([r['kind'] for r in rows], ['folder'])      # pergunta da pasta
        self.assertFalse(rows[0]['required'])
        api_restore('note', n['id'])
        self.assertIsNone([x for x in ok(c.get('/api/notes')) if x['id'] == n['id']][0]['folder_id'])
        api_restore('folder', f['id'])
        self.assertEqual([x for x in ok(c.get('/api/notes')) if x['id'] == n['id']][0]['folder_id'], f['id'])

    def test_card_of_trashed_project_requires_parent(self):
        p = mk_project()
        card = mk_card(p['columns'][0]['id'])
        ok(c.delete(f'/api/cards/{card["id"]}'))
        ok(c.delete(f'/api/projects/{p["id"]}'))
        rows = plan('restore', 'card', card['id'])['rows']
        req = [r for r in rows if r['required']]
        self.assertEqual({r['kind'] for r in req}, {'project'})
        api_restore('card', card['id'])
        self.assertIsNotNone(card_of(p['id'], card['id']))

    def test_place_taken_list_can_join_another_card(self):
        p = mk_project()
        tl = mk_list()
        card_a = mk_card(p['columns'][0]['id'], tasklist_id=tl['id'])
        ok(c.delete(f'/api/cards/{card_a["id"]}'))                  # lista vai junto (padrão)
        api_restore('tasklist', tl['id'])                           # só a lista volta
        card_b = mk_card(p['columns'][0]['id'], tasklist_id=tl['id'])  # sem erro de unicidade
        self.assertEqual(card_of(p['id'], card_b['id'])['tasklist_id'], tl['id'])
        api_restore('card', card_a['id'])                           # A volta sem a lista
        self.assertIsNone(card_of(p['id'], card_a['id'])['tasklist_id'])

    def test_deadline_taken_by_other_owner(self):
        tl = mk_list(deadline={'date': '2027-02-01'})
        ev_id = ok(c.get(f'/api/tasklists/{tl["id"]}'))['deadline']['event_id']
        api_delete('tasklist', tl['id'])                            # só a lista; prazo fica ativo
        p = mk_project()
        link({'kind': 'project', 'id': p['id']}, {'kind': 'event', 'id': ev_id})
        api_restore('tasklist', tl['id'])
        self.assertIsNone(ok(c.get(f'/api/tasklists/{tl["id"]}'))['deadline'])


class PurgeAndRetention(Base):
    def assertNoDangling(self):
        with SessionLocal() as db:
            for kind, refs in trash.REFERENCES.items():
                target = trash.MODELS[kind].__table__.name
                for table, col in refs:
                    n = db.execute(text(f'SELECT COUNT(*) FROM {table} WHERE {col} IS NOT NULL '
                                        f'AND {col} NOT IN (SELECT id FROM {target})')).scalar()
                    self.assertEqual(n, 0, f'{table}.{col} pendurado')
            for child, col, parent in (('tasks', 'task_list_id', 'task_lists'),
                                       ('project_cards', 'column_id', 'project_columns'),
                                       ('project_columns', 'project_id', 'projects')):
                n = db.execute(text(f'SELECT COUNT(*) FROM {child} WHERE {col} NOT IN (SELECT id FROM {parent})')).scalar()
                self.assertEqual(n, 0, f'{child} órfão')

    def test_purge_project_leaves_nothing_hanging(self):
        note = mk_note()
        p = mk_project(deadline={'date': '2027-03-01'})
        tl = mk_list(deadline={'date': '2027-03-02'})
        mk_task(tl['id'])
        mk_card(p['columns'][0]['id'], tasklist_id=tl['id'])
        link({'kind': 'project', 'id': p['id']}, {'kind': 'note', 'id': note['id']})
        api_delete('project', p['id'], acts(plan('delete', 'project', p['id'])))
        ok(c.post('/api/trash/purge', json={'kind': 'project', 'id': p['id'],
                                            'include': acts(plan('purge', 'project', p['id']))}))
        self.assertEqual(c.get(f'/api/projects/{p["id"]}').status_code, 404)
        self.assertEqual(c.get(f'/api/tasklists/{tl["id"]}').status_code, 404)
        self.assertIn(note['title'], everywhere())                  # vinculada ativa nunca é apagada
        self.assertNoDangling()

    def test_purge_note_cuts_references(self):
        note = mk_note()
        tl = mk_list()
        link({'kind': 'tasklist', 'id': tl['id']}, {'kind': 'note', 'id': note['id']})
        api_delete('note', note['id'])
        ok(c.delete(f'/api/notes/{note["id"]}'))                    # 2º delete = pra sempre
        self.assertIsNone(ok(c.get(f'/api/tasklists/{tl["id"]}'))['notes_id'])
        self.assertNoDangling()

    def test_retention_zero_deletes_at_once(self):
        setting('lixeira.retencao_dias', '0')
        n = mk_note()
        r = api_delete('note', n['id'])
        self.assertTrue(r['purged'])
        self.assertFalse(any(e['id'] == n['id'] and e['kind'] == 'note' for e in ok(c.get('/api/trash'))))

    def test_retention_expires_and_never(self):
        n_old, n_new = mk_note(), mk_note()
        api_delete('note', n_old['id'])
        api_delete('note', n_new['id'])
        with SessionLocal() as db:
            db.execute(text('UPDATE notes SET deleted_at = :d WHERE id = :i'),
                       {'d': (utc_now() - timedelta(days=8)).isoformat(sep=' '), 'i': n_old['id']})
            db.commit()
        setting('lixeira.retencao_dias', 'never')
        with SessionLocal() as db:
            trash.purge_expired(db, force=True)
        ids = {(e['kind'], e['id']) for e in ok(c.get('/api/trash'))}
        self.assertIn(('note', n_old['id']), ids)                   # nunca: fica
        setting('lixeira.retencao_dias', '7')
        ids = {(e['kind'], e['id']) for e in ok(c.get('/api/trash'))}   # /api/trash força a retenção
        self.assertNotIn(('note', n_old['id']), ids)
        self.assertIn(('note', n_new['id']), ids)
        entry = [e for e in ok(c.get('/api/trash')) if e['kind'] == 'note' and e['id'] == n_new['id']][0]
        self.assertEqual(entry['days_left'], 7)

    def test_undo_restores_the_whole_action(self):
        p = mk_project()
        tl = mk_list()
        card = mk_card(p['columns'][0]['id'], tasklist_id=tl['id'])
        r = api_delete('project', p['id'], acts(plan('delete', 'project', p['id'])))
        ok(c.post('/api/trash/undo', json={'batch': r['batch']}))
        self.assertEqual(card_of(p['id'], card['id'])['tasklist_id'], tl['id'])

    def test_empty(self):
        api_delete('note', mk_note()['id'])
        ok(c.post('/api/trash/empty'))
        self.assertEqual(ok(c.get('/api/trash')), [])
        self.assertEqual(ok(c.get('/api/trash/count'))['count'], 0)
        self.assertNoDangling()


class Errors(Base):
    def test_bad_input(self):
        self.assertEqual(c.post('/api/trash/delete', json={'kind': 'x', 'id': 1}).status_code, 422)
        self.assertEqual(c.post('/api/trash/delete', json={'kind': 'note', 'id': 999999}).status_code, 404)
        self.assertEqual(c.get('/api/trash/plan?action=restore&kind=note&id=999999').status_code, 404)
        n = mk_note()
        self.assertEqual(c.get(f'/api/trash/plan?action=restore&kind=note&id={n["id"]}').status_code, 422)


# Migração num banco no formato antigo: processo à parte (engine é fixado na importação)
MIGRATION_SCRIPT = r"""
import sqlite3, sys, json
from db.init_db import init_db
init_db()
con = sqlite3.connect(sys.argv[1])
con.execute("ALTER TABLE note_folders ADD COLUMN is_system BOOLEAN")
con.execute("INSERT INTO note_folders (name, \"order\", is_system, created_at) VALUES ('Lixeira', 99, 1, '2026-01-01')")
fid = con.execute("SELECT id FROM note_folders WHERE is_system = 1").fetchone()[0]
con.execute("INSERT INTO notes (title, \"order\", folder_id, created_at, deleted_at) VALUES ('velha', 0, ?, '2026-01-01', '2026-12-29 10:00:00')", (fid,))
con.execute("DELETE FROM settings WHERE key LIKE 'lixeira.%' OR key = 'customizacao.widgets'")
for k, v in [('notas.lixeira_retencao_dias', '7'), ('tarefas.lixeira_retencao_dias', 'none'),
             ('projetos.lixeira_retencao_dias', '7'), ('notas.lixeira_visibilidade', 'never'),
             ('tarefas.lixeira_visibilidade', 'always'), ('foco.widget_tempo', 'false')]:
    con.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (k, v))
con.commit(); con.close()
init_db()   # roda a migração de novo, agora sobre o formato antigo
con = sqlite3.connect(sys.argv[1])
out = {
  'folders_system': con.execute("SELECT COUNT(*) FROM pragma_table_info('note_folders') WHERE name='is_system'").fetchone()[0],
  'note': con.execute("SELECT folder_id, deleted_at IS NOT NULL FROM notes WHERE title='velha'").fetchone(),
  'settings': dict(con.execute("SELECT key, value FROM settings WHERE key LIKE 'lixeira.%' OR key LIKE '%lixeira_%' OR key IN ('customizacao.widgets','foco.widget_tempo')").fetchall()),
}
print(json.dumps(out))
"""


class Migration(unittest.TestCase):
    def test_old_format(self):
        tmp = tempfile.mkdtemp(prefix='planner-trash-migr-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        db = os.path.join(tmp, 'old.db')
        env = dict(os.environ, PLANNER_DB=db, PYTHONIOENCODING='utf-8')
        out = subprocess.run([sys.executable, '-c', MIGRATION_SCRIPT, db], cwd=support.ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(res['folders_system'], 0)                  # pasta de sistema sumiu
        self.assertEqual(res['note'], [None, 1])                    # nota segue na lixeira, solta
        self.assertEqual(res['settings'], {'lixeira.retencao_dias': '7', 'lixeira.visibilidade': 'always',
                                           'customizacao.widgets': 'false'})


if __name__ == '__main__':
    unittest.main()
