import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend import config_manager as cm
from backend.app import create, secret


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, cm, 'DATA', cm.DATA)
        cm.DATA = Path(tmp.name)/'data'
        self.client = TestClient(create(), headers={'x-workspace':secret})

    def test_planner(self):
        c = self.client
        obj = dict(title='组会',start='2026-12-15T15:00',end='2026-12-15T16:00')
        id = c.post('/api/schedule',json=obj).json()
        self.assertEqual(c.get('/api/schedule').json()[0]['title'],'组会')
        c.put(f'/api/schedule/{id}',json=dict(obj,done=True))
        self.assertTrue(c.get('/api/schedule').json()[0]['done'])
        c.delete(f'/api/schedule/{id}')
        self.assertEqual(c.get('/api/schedule').json(),[])
        for name in ['diary','notes']:
            path = f'/api/{name}/2026-12-15'
            item = c.get(path).json()
            item['body'] = '# 笔记'
            self.assertTrue(c.put(path,json=item).is_success)
            self.assertEqual(c.get(path).json()['body'],'# 笔记')
            if name=='diary':
                self.assertEqual(c.put(path,json=item).status_code,409)
        self.assertNotIn('<script>',c.post('/api/preview',json=dict(body='<script>x</script>')).json())

    def test_canvas_sync_errors(self):
        from unittest.mock import patch
        from backend.fetchers import canvas
        import httpx
        req = httpx.Request('GET','https://example.invalid/api/v1/courses')
        for status in (401,403):
            err = httpx.HTTPStatusError('hidden',request=req,response=httpx.Response(status,request=req))
            with patch.object(canvas,'sync',side_effect=err):
                res = self.client.post('/api/ddl/sync')
                self.assertEqual(res.status_code,502)
                self.assertIn(str(status),res.json()['detail'])
                self.assertNotIn('hidden',res.text)
                result = self.client.get('/api/settings').json()['sync'][0]
                self.assertFalse(result['ok'])
                self.assertEqual(result['info'],res.json()['detail'])
        with patch.object(canvas,'sync',side_effect=FileNotFoundError('hidden')):
            res = self.client.post('/api/ddl/sync')
            self.assertIn('本地运行文件',res.json()['detail'])
            self.assertNotIn('hidden',res.text)

    def test_canvas(self):
        from unittest.mock import patch
        from backend.fetchers import canvas
        cm.write('config.json',dict(canvas_token='x'))
        pages = [[dict(id=1,name='课程')],[dict(id=2,name='作业',due_at='2026-02-03T12:00:00Z')]]
        with patch.object(canvas,'pages',side_effect=pages*2):
            canvas.sync()
            a = self.client.get('/api/ddl').json()[0]
            self.client.post('/api/ddl',json=dict(id=a['id'],action='done'))
            canvas.sync()
            self.assertEqual(self.client.get('/api/ddl').json()[0]['local'],'done')

    def test_sports(self):
        from backend.fetchers.tennis import parse
        from backend.fetchers.f1 import parse as races
        from backend.database import db, TZ
        from datetime import datetime
        race = dict(season=2026,round=1,raceName='GP',date='2026-01-01',time='20:00:00Z')
        ts = next(races(dict(MRData=dict(RaceTable=dict(Races=[race])))))[-1]
        self.assertEqual(datetime.fromtimestamp(ts,TZ).day,2)
        people = [dict(roster=dict(displayName='A / Jannik Sinner'),winner=True,linescores=[dict(value=7,tiebreak=9)]),
                  dict(roster=dict(displayName='C / D'),linescores=[dict(value=6,tiebreak=7)])]
        match = dict(id=1,date='2026-12-14T15:00Z',competitors=people,status=dict(type=dict(state='post')),round=dict(displayName='Final'))
        e = dict(name='Wimbledon',major=True,groupings=[dict(competitions=[match])])
        with db() as c:
            c.executemany('INSERT INTO tennis_matches VALUES('+','.join(['?']*17)+')',parse(dict(events=[e]),'ATP',cm.aliases()))
        path = '/api/sports/tennis?q=辛纳&state=done&rank=5'
        result = self.client.get(path).json()['items'][0]
        self.assertEqual(result['set_scores'],[[7,6,9,7]])
        self.assertEqual(result['winner_side'],1)
        self.assertEqual(self.client.get(path+'&singles=true').json()['total'],0)
        settings = self.client.get('/api/settings').json()
        settings['aliases']['Jannik Sinner']='新别名'
        self.client.put('/api/settings',json=settings)
        self.assertEqual(self.client.get('/api/sports/tennis?q=新别名').json()['total'],1)

    def test_tools_and_diary_import(self):
        import json
        from unittest.mock import patch,Mock
        cm.write('config.json',dict(llm_key='fake-key'))
        def reply(name,arguments):
            f = dict(name=name,arguments=json.dumps(arguments))
            r = Mock()
            r.json.return_value = dict(choices=[dict(message=dict(tool_calls=[dict(function=f)]))])
            return r
        event = dict(title='开组会',start='2026-12-16T15:00',end='2026-12-16T16:00')
        query = dict(first_day='2026-12-14',last_day='2026-12-20',kinds=['schedule'])
        tasks = [dict(event,title='交材料')]
        calls = [reply('create_event',event),reply('query',query),reply('extract',dict(tasks=tasks))]
        c = self.client
        with patch('backend.agent.assistant.httpx.post',side_effect=calls):
            self.assertIn('已添加',c.post('/api/agent',json=dict(text='添加组会')).json()['message'])
            self.assertIn('开组会',c.post('/api/agent',json=dict(text='查日程')).json()['message'])
            file = cm.DATA/'diary/2026-12-15.md'
            file.write_text('交材料',encoding='utf8')
            items = c.post('/api/agent/extract/2026-12-15').json()
            self.assertEqual(len(c.get('/api/schedule').json()),1)
            for n in (1,0):
                self.assertEqual(c.post('/api/agent/import',json=dict(tasks=items)).json(),n)

    def test_aggregation_conflict_and_notices(self):
        from unittest.mock import patch
        from backend import scheduler
        from backend.database import db,now,stamp
        from backend.agent.assistant import Query,query
        t = stamp(now())+90
        with db() as c:
            c.execute("INSERT INTO f1 VALUES ('1',2026,'大奖赛','正赛',?)",(t,))
            c.execute("INSERT INTO ddl VALUES('2','课程','实验',?,'',0,'',?)",(t+60,cm.config().canvas_url))
            c.execute("INSERT INTO schedule VALUES(1,'组会',?,?,'学校',15,0)",(t,t+120))
        data = self.client.get('/api/dashboard').json()
        self.assertEqual([e['kind'] for e in data['items']],['schedule','ddl'])
        from datetime import timedelta
        q = Query(first_day=now().date(),last_day=now().date()+timedelta(days=1),kinds=['ddl','f1'],conflict=True)
        self.assertIn('大奖赛',query(q)['message'])
        with patch.object(scheduler,'notify') as notify:
            scheduler.reminders()
            scheduler.reminders()
            self.assertEqual(notify.call_count,3)

    def test_partial_sync(self):
        from unittest.mock import patch
        from backend import scheduler
        with patch.object(scheduler,'sources',{'A':lambda:'ok','B':lambda:1/0}):
            data = self.client.post('/api/sync').json()
            self.assertEqual({x['source']:x['ok'] for x in data['sync']},{'A':1,'B':0})

    def test_settings(self):
        c = self.client
        self.assertIn(secret, c.get('/').text)
        self.assertEqual(c.get('/api/settings',headers={'x-workspace':''}).status_code,403)
        data = c.get('/api/settings').json()
        data['config'].update(interval=70, canvas_token='test-token')
        result = c.put('/api/settings',json=data)
        self.assertEqual(result.status_code,200)
        self.assertNotIn('test-token',result.text)
        self.assertEqual(cm.config().interval,70)
        self.assertEqual(cm.config().canvas_token,'test-token')
        self.assertTrue((cm.DATA/'workspace.db').exists())
