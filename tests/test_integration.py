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

    def demo(self):
        from demo import create_demo
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError))
        self.enterContext(patch('httpx.HTTPTransport.handle_request',side_effect=AssertionError))
        self.enterContext(patch('backend.agent.active.toast',side_effect=AssertionError))
        return self.enterContext(TestClient(create_demo(),headers={'x-workspace':secret}))

    def test_dashboard_respects_subscriptions(self):
        from backend.agent import active
        cfg=cm.config()
        t=sql.stamp(sql.now())
        with sql.db() as c:
            c.execute("INSERT INTO ddl VALUES(?,'课程','实验报告',?,'',0,'',?)",
                      (cfg.canvas_url+'/1/9',t+86400,cfg.canvas_url))
            c.execute("INSERT INTO mail_accounts(address,credential,synced) VALUES('a@example.invalid',X'',?)",(t,))
            c.executemany("""INSERT INTO mail_messages(account,validity,uid,received,subject,todo,done)
                             VALUES(1,1,?,?,?,?,?)""",[
                (1,t-120,'课程实验报告',0,0),(2,t-60,'值日',1,0),(3,t,'通讯',0,0),
                (4,t-8*86400,'过期实验报告',1,0),(5,t,'已完成实验报告',1,1)])
        def home():
            return self.client.get('/api/dashboard').json()
        self.assertFalse(home()['mail'])
        for allowed in (False,True):
            token=active.preview(active.Rule(mail=allowed))['token']
            active.control('enable',token)
            active.synced('Canvas',cfg)
            if not allowed:
                self.assertFalse(home()['mail'])
        with sql.db() as c:
            c.execute("INSERT INTO mail_accounts(address,credential) VALUES('b@example.invalid',X'')")
            c.execute("""INSERT INTO mail_messages(account,validity,uid,received,subject,todo)
                         VALUES(2,1,1,?,'未订阅实验报告',1)""",(t,))
        self.assertEqual([m['subject'] for m in home()['mail']],['课程实验报告','值日'])
        self.assertFalse(sql.rows('SELECT * FROM active_plan'))
        with sql.db() as c:
            rule=active.read(c)
            rule['mute']=['已有待办']
            active.save(c,rule)
        self.assertEqual([m['subject'] for m in home()['mail']],['课程实验报告'])
        with sql.db() as c:
            rule['mute']=[]
            rule['fresh']=t-86401
            active.save(c,rule)
        self.assertEqual([m['subject'] for m in home()['mail']],['值日'])
        self.assertIsNone(home()['review']['total'])
        cm.write('config.json',dict(canvas_url='https://different.invalid'))
        self.assertFalse(home()['review']['enabled'])
        self.assertFalse(home()['mail'])
        cm.write('config.json',cfg.model_dump())
        self.assertTrue(home()['review']['enabled'])
        active.control('pause')
        self.assertFalse(home()['mail'])

    def test_demo_wednesday_rollover(self):
        from datetime import datetime
        from backend.agent import active
        from backend.routers import dashboard
        current=datetime(2030,1,2,16,59,tzinfo=sql.TZ)
        for module in (sql,active,active.study,dashboard):
            self.enterContext(patch.object(module,'now',lambda:current))
        client=self.demo()
        for hour,day in [(16,3),(17,10),(23,10)]:
            current=current.replace(hour=hour)
            client.post('/api/demo/reset').raise_for_status()
            home=client.get('/api/dashboard').json()
            self.assertEqual(home['ddl']['due'],sql.stamp(datetime(2030,1,day,18,tzinfo=sql.TZ)))
            self.assertEqual(len(home['review']['moves']),2)
            self.assertEqual(home['review']['total'],0)

    def test_demo_isolation_and_reset(self):
        with sql.db() as c:
            c.execute("INSERT INTO schedule(title,start,end) VALUES('local-only',1,2)")
        before=sql.rows('SELECT * FROM schedule')
        listing=self.client.get('/api/schedule').json()
        original=cm.DATA
        client=self.demo()
        self.assertEqual(cm.DATA,original)
        self.assertNotIn('data-demo',self.client.get('/').text)
        self.assertIn('data-demo',client.get('/').text)
        self.assertEqual(self.client.post('/api/demo/reset').status_code,404)
        self.assertEqual(client.post('/api/demo/reset',headers={'x-workspace':''}).status_code,403)
        self.assertEqual(client.get('/api/dashboard',headers={'host':'external.invalid'}).status_code,403)
        for path in ('sync','ddl/sync','ddl/submit','mail/sync','chat','briefing','indexes','active/preview'):
            self.assertIn(client.post('/api/'+path).status_code,(403,404,405))
        self.assertEqual(client.get('/api/settings').status_code,404)
        self.assertEqual(client.post('/api/indexes/query',json=dict(q='x',embedding=True)).status_code,403)
        start=client.get('/api/schedule').json()
        self.assertNotIn('local-only',str(start))
        d=client.post('/api/active/draft').json()
        client.post('/api/demo/meeting',json=dict(token=d['token'])).raise_for_status()
        self.assertEqual(len(client.get('/api/schedule').json()),len(start)+1)
        client.post('/api/demo/reset').raise_for_status()
        self.assertEqual(len(client.get('/api/schedule').json()),len(start))
        self.assertEqual(client.post('/api/active/confirm',json=dict(token=d['token'],selected=[0])).status_code,409)
        self.assertFalse(client.get('/api/dashboard').json()['review']['receipt'])
        self.assertEqual(sql.rows('SELECT * FROM schedule'),before)
        self.assertEqual(self.client.get('/api/schedule').json(),listing)
        self.assertFalse(sql.rows('SELECT * FROM kb_sources'))
        self.assertFalse(sql.rows('SELECT * FROM active_rule'))

    def test_demo_offline_journey(self):
        client=self.demo()
        home=client.get('/api/dashboard').json()
        review=home['review']
        self.assertTrue(review['enabled'] and review['fresh'])
        self.assertEqual(review['changes'][0]['kind'],'截止提前')
        self.assertTrue(any('组会' in e['reason'] for e in review['moves']))
        self.assertEqual(home['mail'][0]['subject'],'数据库 · 两阶段锁协议实验截止提前')
        self.assertTrue(all('body' not in m and 'snippet' not in m for m in home['mail']))
        self.assertEqual(len({d['course'] for d in client.get('/api/indexes').json()}),2)
        question=dict(course='数据库',q='总结课件中两阶段锁协议的复习重点')
        refs=client.post('/api/indexes/query',json=question).json()['refs']
        self.assertEqual({h['course'] for h in refs},{'数据库'})
        self.assertEqual(len(refs),2)
        for h in refs:
            page=client.get(f"/api/indexes/{h['key']}/{h['rev']}/{h['seq']}").json()
            self.assertIn('页',page['locator'])
            self.assertIn('两阶段锁协议',page['excerpt'])
        before=client.get('/api/schedule').json()
        first=client.post('/api/active/draft').json()
        client.get('/api/dashboard').raise_for_status()  # A refresh must preserve the pending approval.
        self.assertEqual(first['total'],0)
        self.assertTrue(first['risks'][0]['refs'])
        self.assertEqual(client.get('/api/schedule').json(),before)
        self.assertEqual(client.post('/api/demo/meeting',json=dict(token='invalid')).status_code,409)
        client.post('/api/demo/meeting',json=dict(token=first['token'])).raise_for_status()
        occupied=client.get('/api/schedule').json()
        self.assertEqual(len(occupied),len(before)+1)
        self.assertEqual(client.post('/api/active/confirm',json=dict(token=first['token'],selected=[0])).status_code,409)
        self.assertEqual(client.get('/api/schedule').json(),occupied)
        new=client.post('/api/active/draft').json()
        self.assertNotEqual(new['plan'][0]['start'],first['plan'][0]['start'])
        self.assertGreaterEqual(len(new['plan']),2)
        chosen=new['plan'][0]
        self.assertIn('old',chosen)
        approval=dict(token=new['token'],selected=[0])
        ids=client.post('/api/active/confirm',json=approval).json()['ids']
        self.assertEqual(ids,[chosen['move']])
        self.assertEqual(client.post('/api/active/confirm',json=approval).status_code,409)
        after=client.get('/api/schedule').json()
        self.assertEqual(len(after),len(occupied))
        expected={e['id']:e for e in occupied}
        expected[ids[0]].update(start=chosen['start'],end=chosen['end'])
        self.assertEqual({e['id']:e for e in after},expected)
        self.assertEqual(client.get('/api/dashboard').json()['review']['receipt']['ids'],ids)
        client.post('/api/active/hours',json=dict(obj=chosen['assignment'],actual=35,estimate=90)).raise_for_status()
        self.assertEqual(client.post('/api/active/draft').json()['risks'][0]['remaining'],55)
        client.post('/api/demo/reset').raise_for_status()
        self.assertIsNone(client.post('/api/active/draft').json()['risks'][0]['actual'])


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
            post.return_value.json.return_value = dict(choices=[dict(message=dict(content='{"summary":"ok"}'))])
            cases = [(False,False),(False,True),(True,False),(True,True)]
            for index,(share,brief) in enumerate(cases):
                with self.subTest(share=share,brief=brief):
                    self.client.put('/api/settings/workspace',json=dict(
                        llm_key='synthetic-key',canvas_token='synthetic-token',ai_briefing=brief)).raise_for_status()
                    excluded=('隐藏正文','test@example.org','synthetic-token','synthetic-key','明天才开始')
                    post.reset_mock()
                    path = '/api/chat/'+self.client.post('/api/chat').json()['id']
                    self.client.post(path,json=dict(text='chat-only',mode='search',share=share,
                                                    options=dict(kinds=['ddl'],keyword='实验报告'))).raise_for_status()
                    self.assertEqual(post.call_count,int(share))
                    if share:
                        payload = str(post.call_args.kwargs['json'])
                        self.assertTrue('chat-only' in payload and '算法实验报告' in payload)
                        self.assertFalse(any(x in payload for x in excluded+('第二轮实验','请确认答辩时间','研究组周会')))
                    post.reset_mock()
                    response=self.client.post('/api/briefing?refresh=true' if index else '/api/briefing')
                    response.raise_for_status()
                    result=response.json()['brief']
                    self.assertEqual(post.call_count,int(brief))
                    self.assertEqual(result['generation'],'ai' if brief else 'disabled')
                    self.assertEqual(len(result['groups'][1]['items']),3)
                    if brief:
                        body=post.call_args.kwargs['json']
                        self.assertEqual(set(body),{'model','messages'})
                        self.assertEqual([m['role'] for m in body['messages']],['system','user'])
                        payload=str(body)
                        self.assertTrue(all(x in payload for x in ('第二轮实验','请确认答辩时间','算法实验报告','研究组周会')))
                        self.assertFalse(any(x in payload for x in excluded+('chat-only','代码示例')))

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
