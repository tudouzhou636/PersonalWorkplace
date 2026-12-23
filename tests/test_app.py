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

    def test_existing_schedule_upgrade(self):
        from backend.database import db,init,rows
        cm.DATA = cm.DATA.parent/'old'
        cm.DATA.mkdir()
        with db() as c:
            c.executescript("""
                CREATE TABLE schedule(id INTEGER PRIMARY KEY, title TEXT, start INTEGER, end INTEGER,
                    category TEXT, reminder INTEGER, done INTEGER DEFAULT 0);
                INSERT INTO schedule VALUES(7,'开会',100,200,'学校',15,1);
                CREATE TABLE notes(day TEXT PRIMARY KEY, body TEXT);
                INSERT INTO notes VALUES('2026-12-18','历史内容');
            """)
        init()
        init()
        self.assertEqual(rows('SELECT id,location,reminder,done FROM schedule'),
                         [dict(id=7,location='',reminder=15,done=1)])
        self.assertEqual(rows('SELECT body FROM notes'),[dict(body='历史内容')])

    def test_optional_fields_and_notification(self):
        from backend import scheduler
        from backend.database import now
        from backend.agent.library import search,Search
        from datetime import timedelta
        from unittest.mock import patch
        t=now()
        obj=dict(title='开会',start=t.isoformat(),end=(t+timedelta(hours=1)).isoformat(),location=' 东中院 ')
        c=self.client
        key=c.post('/api/schedule',json=obj).json()
        event=c.get('/api/schedule').json()[0]
        self.assertEqual((event['reminder'],event['location']),(-1,'东中院'))
        self.assertIn('东中院',c.get('/api/dashboard').json()['items'][0]['detail'])
        self.assertEqual(search(Search(keyword='东中院',kinds=['schedule']))['refs'][0]['key'],key)
        with patch.object(scheduler,'notify') as notify:
            scheduler.reminders()
            notify.assert_not_called()
            c.put(f'/api/schedule/{key}',json=dict(obj,location=None,reminder=0))
            self.assertEqual(c.get('/api/schedule').json()[0]['location'],'')
            scheduler.reminders()
            notify.assert_called_once()

    def test_weekly_classes(self):
        from backend.database import init
        c=self.client
        path='/api/schedule'
        obj=dict(title='课程',location='东中院',reminder=15,category='学习',
                 start='2026-12-23T15:00',end='2026-12-23T17:00',weekly_until='2027-01-13')
        first=c.post(path,json=obj).json()
        init()
        items=c.get(path).json()
        self.assertEqual(len(items),4)
        self.assertEqual(items[0]['id'],first)
        self.assertEqual([r['slot'] for r in items],['2026-12-23','2026-12-30','2027-01-06','2027-01-13'])
        for i,r in enumerate(items):
            self.assertEqual((r['location'],r['reminder'],r['end']-r['start']),('东中院',15,7200))
            self.assertEqual(r['start'],items[0]['start']+i*604800)
        second=path+'/'+str(items[1]['id'])
        self.assertTrue(c.put(second,json=dict(items[1],done=True,location='临时教室')).is_success)
        items=c.get(path).json()
        self.assertEqual([r['done'] for r in items],[0,1,0,0])
        self.assertEqual([r['location'] for r in items],['东中院','临时教室','东中院','东中院'])
        c.delete(path+'/'+str(items[2]['id']))
        bulk=second+'?scope=following'
        self.assertTrue(c.put(bulk,json=dict(items[1],weekly_until='2027-01-22',location='新教室')).is_success)
        items=c.get(path).json()
        self.assertEqual([r['slot'] for r in items],['2026-12-23','2026-12-30','2027-01-13','2027-01-20'])
        self.assertEqual([r['location'] for r in items],['东中院']+['新教室']*3)
        self.assertEqual([r['done'] for r in items],[0,1,0,0])
        self.assertTrue(c.put(bulk,json=dict(items[1],weekly_until='2027-01-14')).is_success)
        self.assertEqual(len(c.get(path).json()),3)
        c.delete(bulk)
        self.assertEqual([r['id'] for r in c.get(path).json()],[first])

    def test_weekly_validation_and_conversion(self):
        c=self.client
        path='/api/schedule'
        obj=dict(title='跨日',start='2026-12-23T23:00',end='2026-12-24T01:00')
        for end in ['2026-12-22','2099-01-01']:
            self.assertEqual(c.post(path,json=dict(obj,weekly_until=end)).status_code,422)
        self.assertEqual(c.get(path).json(),[])
        key=c.post(path,json=obj).json()
        self.assertEqual(len(c.get(path).json()),1)
        self.assertTrue(c.put(f'{path}/{key}',json=dict(obj,weekly_until='2026-12-30')).is_success)
        items=c.get(path).json()
        self.assertEqual(len(items),2)
        self.assertEqual(items[-1]['end']-items[-1]['start'],7200)
        self.assertEqual(c.put(f'{path}/{key}?scope=following',json=obj).status_code,422)
        self.assertEqual(items,c.get(path).json())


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
            draft=c.post('/api/agent',json=dict(text='添加组会')).json()
            self.assertTrue(draft['requires_confirmation'])
            self.assertEqual(c.get('/api/schedule').json(),[])
            self.assertEqual(draft['tasks'][0]['title'],'开组会')
            for n in (1,0):
                self.assertEqual(c.post('/api/agent/import',json=dict(tasks=draft['tasks'])).json(),n)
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
            c.execute("INSERT INTO schedule(id,title,start,end,category,reminder,done) VALUES(1,'组会',?,?,'学校',15,0)",(t,t+120))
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

    def test_sports_preferences_are_independent(self):
        from unittest.mock import patch,Mock
        from backend import scheduler
        c=self.client
        cm.write('config.json',dict(llm_key='fake-key',canvas_token='fake-token',interval=89))
        prev=c.get('/api/settings').json()['config']
        canvas=Mock()
        with patch.object(scheduler,'sources',{'F1':lambda:'ok','网球':lambda:'ok','Canvas':canvas}):
            result=c.post('/api/sports/sync').json()
        self.assertEqual({r['source'] for r in result['sync']},{'网球','F1'})
        canvas.assert_not_called()
        payload=dict(sport_minutes=45,follows=[' 小郑 ','小郑'],aliases={'Qinwen Zheng':'小郑'})
        response=c.put('/api/sports/settings',json=payload)
        self.assertEqual(response.status_code,200)
        self.assertNotIn('canvas_token',response.text)
        self.assertNotIn('llm_key',response.text)
        self.assertEqual(cm.config().interval,89)
        prev['interval']=120
        self.assertEqual(c.put('/api/settings/workspace',json=prev).status_code,200)
        data=c.get('/api/sports/settings').json()
        self.assertEqual((data['sport_minutes'],data['follows'],data['aliases']),(45,['小郑'],payload['aliases']))
        self.assertEqual((cm.config().llm_key,cm.config().canvas_token,cm.config().interval),('fake-key','fake-token',120))
        self.assertEqual(c.put('/api/sports/settings',json=dict(payload,sport_minutes=-1)).status_code,422)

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
