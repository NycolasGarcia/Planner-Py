import os
import unittest
from datetime import date, timedelta

from tests import support
from db.database import SessionLocal
from models.task import Task
from routes.notes import _unique_export_path

c = support.client


def new_list(name='L', **extra):
    r = c.post('/api/tasklists', json={'name': name, **extra})
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()


def new_task(tl_id, name='t'):
    r = c.post(f'/api/tasklists/{tl_id}/tasks', json={'name': name})
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return r.get_json()


def get_list(tl_id):
    return c.get(f'/api/tasklists/{tl_id}').get_json()


class ApiErrors(unittest.TestCase):
    """Erros de entrada viram 404/422 em JSON, nunca 500 (routes/common.py)."""

    def test_invalid_date_is_422(self):
        r = c.post('/api/events', json={'name': 'x', 'date_start': '2026-13-45'})
        self.assertEqual(r.status_code, 422)
        self.assertIn('error', r.get_json())

    def test_invalid_time_is_422(self):
        r = c.post('/api/events', json={'name': 'x', 'date_start': '2026-12-23', 'time_start': '25:99'})
        self.assertEqual(r.status_code, 422)

    def test_invalid_deadline_is_422(self):
        r = c.post('/api/tasklists', json={'name': 'l', 'deadline': {'date': 'bad'}})
        self.assertEqual(r.status_code, 422)

    def test_missing_ids_are_404(self):
        for method, url in [('GET', '/api/events/999999'), ('PUT', '/api/notes/999999'),
                            ('GET', '/api/tasklists/999999'), ('GET', '/api/projects/999999')]:
            r = c.open(url, method=method, json={})
            self.assertEqual(r.status_code, 404, url)
            self.assertEqual(r.get_json(), {'error': 'not found'})

    def test_unknown_reference_is_422(self):
        r = c.post('/api/notes', json={'title': 'n', 'folder_id': 999999})
        self.assertEqual(r.status_code, 422)


class TaskDone(unittest.TestCase):
    def test_toggle_plain_list(self):
        tl = new_list()
        t = new_task(tl['id'])
        c.post(f'/api/tasks/{t["id"]}/toggle')
        self.assertEqual(get_list(tl['id'])['done_count'], 1)
        c.post(f'/api/tasks/{t["id"]}/toggle')
        self.assertEqual(get_list(tl['id'])['done_count'], 0)

    def test_daily_recurring_list_resets(self):
        # prazo diário: marcada ontem = pendente hoje; marcada hoje = feita
        start = (date.today() - timedelta(days=10)).isoformat()
        tl = new_list('Diária', deadline={'date': start, 'recurrence_enabled': True,
                                          'recurrence_type': 'interval', 'recurrence_interval': 1})
        old, fresh = new_task(tl['id'], 'ontem'), new_task(tl['id'], 'hoje')
        with SessionLocal() as db:
            db.get(Task, old['id']).last_check = date.today() - timedelta(days=1)
            db.get(Task, fresh['id']).last_check = date.today()
            db.commit()
        data = get_list(tl['id'])
        self.assertEqual((data['done_count'], data['task_count']), (1, 2))

    def test_plain_list_done_stays_done(self):
        tl = new_list()
        t = new_task(tl['id'])
        with SessionLocal() as db:
            db.get(Task, t['id']).last_check = date.today() - timedelta(days=30)
            db.commit()
        self.assertEqual(get_list(tl['id'])['done_count'], 1)


class TrashedList(unittest.TestCase):
    def test_trashed_list_hidden_from_card_and_search(self):
        pid = c.post('/api/projects', json={'name': 'P lixeira'}).get_json()['id']
        col = c.get(f'/api/projects/{pid}').get_json()['columns'][0]['id']
        tl = new_list('Zebrafinal')
        new_task(tl['id'], 'Zebratarefa')
        c.post(f'/api/columns/{col}/cards', json={'name': 'Card próprio', 'tasklist_id': tl['id']})

        def card():
            cols = c.get(f'/api/projects/{pid}').get_json()['columns']
            return [cd for x in cols for cd in x['cards']][0]

        self.assertEqual(card()['tasklist_id'], tl['id'])
        self.assertEqual(card()['name'], 'Zebrafinal')
        self.assertEqual(c.delete(f'/api/tasklists/{tl["id"]}').status_code, 204)

        self.assertIsNone(card()['tasklist_id'])
        self.assertEqual(card()['name'], 'Card próprio')
        proj = [p for p in c.get('/api/projects').get_json() if p['id'] == pid][0]
        self.assertEqual(proj['tasklist_count'], 0)
        hits = c.get('/api/search?q=Zebra').get_json()['tasks']
        self.assertEqual(hits, {'task': [], 'tasklist': []})

        # restaurar devolve a lista ao card
        c.post(f'/api/tasklists/{tl["id"]}/restore')
        self.assertEqual(card()['tasklist_id'], tl['id'])


class BatchedSerialization(unittest.TestCase):
    """Listagens em lote (sem N+1) devolvem o mesmo que o GET individual."""

    def test_tasklists_list_matches_single(self):
        pid = c.post('/api/projects', json={'name': 'P lote'}).get_json()['id']
        col = c.get(f'/api/projects/{pid}').get_json()['columns'][0]['id']
        for i in range(3):
            tl = new_list(f'Lote {i}', deadline={'date': '2026-12-30'} if i else None)
            new_task(tl['id'])
            c.post(f'/api/columns/{col}/cards', json={'name': f'C{i}', 'tasklist_id': tl['id']})
        for tl in c.get('/api/tasklists').get_json():
            one = get_list(tl['id'])   # o GET individual traz também as tarefas
            self.assertEqual(tl, {k: one.get(k) for k in tl})


class ExportNames(unittest.TestCase):
    def test_never_overwrites(self):
        folder = os.path.join(support.TMP_DIR, 'export')
        os.makedirs(folder)
        names = []
        for title in ['Reunião', 'Reunião', 'Reunião', 'x/y?', '']:
            path = _unique_export_path(folder, title, 'md')
            open(path, 'w').close()
            names.append(os.path.basename(path))
        self.assertEqual(names, ['Reunião.md', 'Reunião (2).md', 'Reunião (3).md', 'xy.md', 'nota.md'])


if __name__ == '__main__':
    unittest.main()
