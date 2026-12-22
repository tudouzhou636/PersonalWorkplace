import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from backend import config_manager as cm, database as sql
from backend.app import create, secret


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, cm, 'DATA', cm.DATA)
        cm.DATA = Path(tmp.name)
        self.client = TestClient(create(), headers={'x-workspace': secret})
        self.addCleanup(self.client.close)

    def test_query_cannot_write(self):
        cm.write('config.json', dict(llm_key='synthetic'))
        response = Mock()
        event = dict(title='probe', start='2030-01-01T10:00', end='2030-01-01T11:00')
        fn = dict(name='create_event', arguments=json.dumps(event))
        response.json.return_value = dict(choices=[dict(message=dict(tool_calls=[dict(function=fn)]))])
        with patch('backend.agent.assistant.httpx.post', return_value=response):
            result = self.client.post('/api/agent', json=dict(text='查询日程'))
        self.assertEqual(len(sql.rows('SELECT id FROM schedule')), 0)
        self.assertEqual(result.status_code, 422)

    def test_atomic_legacy_columns(self):
        with sql.db() as c:
            c.execute('ALTER TABLE schedule DROP COLUMN location')
            c.execute('ALTER TABLE mail_messages DROP COLUMN local_unread')
        with patch.object(sql, 'migrate_tasks', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            sql.init()
        for table, field in [('schedule','location'), ('mail_messages','local_unread')]:
            self.assertNotIn(field, [r['name'] for r in sql.rows(f'pragma table_info({table})')])
        sql.init()
        sql.init()

    def test_host_authority(self):
        for host in ('localhost:abc', '127.0.0.1:80:99', 'localhost:80@invalid'):
            self.assertEqual(self.client.get('/', headers={'host':host}).status_code, 403)


class Journey(unittest.TestCase):
    def test_local_journey(self):
        import test_tasks as fx
        import test_retrieval as kb
        fx.Tasks.setUp(self)
        self.addCleanup(self.c.close)
        self.addCleanup(kb.Retrieval.wait, self)
        self.wait = lambda: kb.Retrieval.wait(self)
        self.assertTrue(self.c.put('/api/memories/policy', json=dict(
            enabled=True, extract=False, sharing=False)).is_success)
        self.assertTrue(self.c.post('/api/memories', json=dict(key='block', value='30')).is_success)
        self.cid = self.c.post('/api/chat').json()['id']
        self.path = '/api/chat/' + self.cid
        fx.Tasks.start(self, template=True, options=dict(keyword='实验', minutes=90))
        old = fx.Tasks.wait(self)
        self.assertEqual([s['name'] for s in old['steps']], ['mail_search','search','study'])
        turn = fx.Tasks.turn(self)
        self.assertEqual(len(turn['refs']), 2)
        self.assertEqual(turn['settings']['block'], 30)
        keys = {kb.Retrieval.add(self, 'SVM 实验 '+str(i), f'{i}.txt') for i in range(2)}
        hits = kb.Retrieval.query(self, 'SVM')['refs']
        self.assertEqual({h['key'] for h in hits}, keys)
        for hit in hits:
            self.assertEqual(kb.Retrieval.locate(self, hit).json()['excerpt'], hit['excerpt'])
        slot = turn['plan'][0]
        with sql.db() as c:
            c.execute("INSERT INTO schedule(title,start,end) VALUES('busy',?,?)", (slot['start'],slot['end']))
        self.assertEqual(fx.Tasks.confirm(self), 409)
        self.assertFalse(sql.rows('SELECT * FROM study_blocks'))
        self.assertNotEqual(fx.Tasks.wait(self)['turn'], old['turn'])
        self.assertGreater(len(fx.Tasks.turn(self)['plan']), 1)
        self.assertEqual(fx.Tasks.confirm(self), 200)
        self.assertEqual(len(sql.rows('SELECT * FROM study_blocks')), 1)
        self.model.assert_not_called()

    def test_payload_matrix(self):
        import test_briefing as fx
        fx.BriefingTests.setUp(self)
        self.addCleanup(self.client.close)
        fx.seed_morning()
        with patch.object(fx.chat.httpx, 'post') as post:
            post.return_value.json.return_value = dict(choices=[dict(message=dict(content='{}'))])
            for share in (False, True):
                for brief in (True, False):
                    cm.write('config.json',dict(llm_key='synthetic',ai_briefing=brief))
                    post.reset_mock()
                    path = '/api/chat/'+self.client.post('/api/chat').json()['id']
                    self.client.post(path,json=dict(text='查找',mode='search',share=share,
                                                    options=dict(keyword='实验报告'))).raise_for_status()
                    self.assertEqual(post.call_count,int(share))
                    if share:
                        self.assertTrue('算法实验报告' in str(post.call_args.kwargs['json']))
                    post.reset_mock()
                    self.client.post('/api/briefing' if not share and brief else '/api/briefing?refresh=true').raise_for_status()
                    self.assertEqual(post.call_count,int(brief))
                    if brief:
                        payload = str(post.call_args.kwargs['json'])
                        self.assertTrue('第二轮实验' in payload and '隐藏正文' not in payload)

    def test_embedding_scope(self):
        import test_retrieval as kb
        import httpx
        self.wait = lambda: kb.Retrieval.wait(self)
        kb.Retrieval.setUp(self)
        self.addCleanup(self.c.close)
        seen = []
        client = httpx.Client

        def capture(req):
            texts = json.loads(req.content)['input']
            seen.append((req.url.host, texts))
            return httpx.Response(200,json=dict(data=[dict(index=i,embedding=[3,4]) for i in range(len(texts))]))

        with patch.object(httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(capture),**kw)):
            kb.Retrieval.add(self,'PRIVATE')
            self.assertFalse(seen)
            key = kb.Retrieval.add(self,'ALLOWED','b.txt',model='fixture',version='1',embedding=True)
            kb.Retrieval.query(self,'probe',embedding=True)
            self.assertEqual(seen,[('127.0.0.1',['ALLOWED']),('127.0.0.1',['probe'])])
            self.c.delete('/api/indexes/'+key).raise_for_status()
            self.assertFalse(kb.Retrieval.query(self,'ALLOWED',embedding=True)['refs'])
            self.assertEqual(len(seen),2)

    def test_log_redaction(self):
        import logging
        from main import StatusFormatter
        record = logging.LogRecord('probe',40,'module.py',8,'private %s',('marker',),None)
        self.assertNotIn('private',StatusFormatter().format(record))
        self.assertNotIn('marker',StatusFormatter().format(record))
