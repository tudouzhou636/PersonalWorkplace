import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from fastapi import HTTPException
from backend import config_manager as cm
from backend.app import create, secret
from backend.database import TZ, db, midnight, rows
from backend.routers import briefing, chat

MORNING=datetime(2026,12,18,8,tzinfo=TZ)


def seed_morning(current=MORNING):
    start=midnight(current.date())
    base=cm.config().canvas_url
    with db() as c:
        for title,hour,done,location in [
            ('整理实验数据',-12,1,''),('小组讨论',-10,1,''),('提交选题',-7,0,''),
            ('阅读文献',7,1,''),('研究组周会',10,0,'电信楼 301'),('整理组会纪要',16,0,''),
            ('明天才开始',24,0,'')]:
            t=start+hour*3600
            c.execute("INSERT INTO schedule(title,start,end,done,location,category,reminder) VALUES(?,?,?,?,?,'学业',-1)",
                      (title,t,t+3600,done,location))
        for title,hour,submitted,local in [('算法实验报告',13,0,''),('已交作业',9,1,''),('已完成',14,0,'done'),('不显示',16,0,'ignore')]:
            c.execute("INSERT INTO ddl VALUES(?,?,?,?,?,?,?,?)",(title,'数据结构',title,start+hour*3600,base,submitted,local,base))
        c.execute("INSERT INTO mail_accounts(address,credential,synced) VALUES('test@example.org',X'00',?)",(start+60,))
        c.execute("""INSERT INTO mail_messages(account,received,subject,snippet,body,important,todo,unread)
                     VALUES(1,?,'请确认答辩时间','请回复可参加答辩的时间段。','隐藏正文',1,1,1)""",(start-7200,))
    yesterday=current.date()-timedelta(days=1)
    (cm.DATA/'diary'/f'{yesterday}.md').write_text(
        '# 实验记录\n完成了第二轮实验，定位了数据偏差的原因。\n- [ ] 核对第三组样本\n```\n代码示例\n```',encoding='utf8')


class BriefingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.client=TestClient(create(),headers={'x-workspace':secret})
        self.clock=self.enterContext(patch.object(briefing,'now',return_value=MORNING))

    def test_boundary_restart_delete_and_next_day(self):
        self.clock.return_value=MORNING-timedelta(seconds=1)
        self.assertFalse(self.client.post('/api/briefing?refresh=true').json()['available'])
        self.assertEqual(rows('select * from chats'),[])
        self.clock.return_value=MORNING
        result=self.client.post('/api/briefing').json()
        self.assertTrue(result['available'])
        self.assertEqual(result['brief']['groups'][1]['items'],[])
        create()
        self.clock.return_value=MORNING.replace(hour=23)
        self.assertFalse(self.client.post('/api/briefing').json()['available'])
        self.client.delete('/api/chat/'+result['chat']).raise_for_status()
        self.assertFalse(self.client.post('/api/briefing').json()['available'])
        self.assertEqual(self.client.post('/api/briefing?refresh=true').status_code,404)
        self.clock.return_value=MORNING+timedelta(days=1,hours=5)
        self.assertTrue(self.client.post('/api/briefing').json()['available'])

    def test_local_summary_and_refresh(self):
        seed_morning()
        with patch.object(chat,'complete') as llm:
            result=self.client.post('/api/briefing').json()
            llm.assert_not_called()
        recap,agenda,follow=result['brief']['groups']
        self.assertIn('完成 2 / 3 项',str(recap))
        self.assertIn('第二轮实验',str(recap))
        self.assertNotIn('代码示例',str(recap))
        self.assertEqual([x['title'] for x in agenda['items']],['研究组周会','算法实验报告','整理组会纪要'])
        self.assertIn('电信楼',str(agenda))
        self.assertEqual([x['title'] for x in follow['items']],['提交选题','核对第三组样本','请确认答辩时间'])
        path='/api/chat/'+result['chat']
        turns=self.client.get(path).json()['turns']
        self.assertEqual(turns[0]['question'],'')
        self.assertEqual(chat.history(turns,False),[])
        self.assertIn('第二轮实验',str(chat.history(turns,True)))
        self.assertNotIn('隐藏正文',str(turns))
        self.assertEqual(rows('SELECT unread FROM mail_messages')[0]['unread'],1)
        with db() as c:
            c.execute('UPDATE schedule SET done=1')
        self.assertEqual(self.client.post('/api/briefing?refresh=true').json()['chat'],result['chat'])
        updated=self.client.get(path).json()['turns']
        self.assertEqual(len(updated),1)
        self.assertNotIn('研究组周会',updated[0]['answer'])

    def test_concurrent_open(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(lambda _:briefing.deliver(),range(5)))
        self.assertEqual(sum(r['available'] for r in results),1)
        self.assertEqual(len(rows('SELECT * FROM turns')),1)

    def test_first_open_in_evening_and_reopen(self):
        self.clock.return_value=MORNING.replace(hour=21,minute=12)
        first=self.client.post('/api/briefing').json()
        self.assertTrue(first['available'])
        self.assertIn('晚上好',first['brief']['lead'])
        self.assertFalse(self.client.post('/api/briefing').json()['available'])
        self.assertEqual(self.client.post('/api/briefing?reopen=true').json(),first)
        self.assertEqual(len(rows('SELECT * FROM turns')),1)
        self.clock.return_value+=timedelta(days=1)
        self.assertEqual(self.client.post('/api/briefing?refresh=true&day='+first['day']).status_code,409)

    def test_fresh_key_only_stays_local_until_opt_in(self):
        seed_morning()
        initial=self.client.get('/api/settings').json()['config']
        initial['llm_key']='fixture-only'
        saved=self.client.put('/api/settings/workspace',json=initial)
        saved.raise_for_status()
        with patch.object(chat,'complete',return_value=dict(content='{"summary":"ok"}')) as model:
            first=self.client.post('/api/briefing').json()
            refreshed=self.client.post('/api/briefing?refresh=true').json()
            self.assertEqual(model.call_count,0)
            self.assertIs(initial['ai_briefing'],False)
            self.assertIs(cm.config().ai_briefing,False)
            for result in (first,refreshed):
                self.assertEqual(result['brief']['generation'],'disabled')
                self.assertEqual(len(result['brief']['groups'][1]['items']),3)
            config=saved.json()['config']
            config['ai_briefing']=True
            self.client.put('/api/settings/workspace',json=config).raise_for_status()
            self.client.post('/api/briefing?reopen=true').raise_for_status()
            self.assertEqual(model.call_count,0)
            updated=self.client.post('/api/briefing?refresh=true').json()
            self.assertEqual(updated['brief']['generation'],'ai')
            self.assertEqual(model.call_count,1)
            self.assertEqual(updated['chat'],first['chat'])

    def test_legacy_missing_flag_skips_upgrade_and_refresh(self):
        first=self.client.post('/api/briefing').json()
        with db() as c:
            c.execute("UPDATE turns SET payload=json_remove(payload,'$.brief.generation')")
        cm.write('config.json',dict(llm_key='old-fixture'))
        create()
        with patch.object(chat,'complete',return_value=dict(content='{}')) as model:
            self.client.post('/api/briefing').raise_for_status()
            reopened=self.client.post('/api/briefing?reopen=true').json()
            updated=self.client.post('/api/briefing?refresh=true').json()
            self.assertEqual(model.call_count,0)
        self.assertEqual(reopened['chat'],first['chat'])
        self.assertNotIn('generation',reopened['brief'])
        self.assertEqual(updated['brief']['generation'],'disabled')
        self.assertIs(self.client.get('/api/settings').json()['config']['ai_briefing'],False)
        self.assertNotIn('ai_briefing',cm.read('config.json',{}))

    def test_existing_choices_survive_older_settings_clients(self):
        for choice in (True,False):
            with self.subTest(choice=choice):
                cm.write('config.json',dict(ai_briefing=choice,llm_key='old-fixture'))
                create()
                for path in ('/api/settings','/api/settings/workspace'):
                    settings=self.client.get('/api/settings').json()
                    cfg=settings['config']
                    self.assertIs(cfg.pop('ai_briefing'),choice)
                    self.client.put(path,json=cfg if path.endswith('workspace') else settings).raise_for_status()
                    self.assertIs(cm.config().ai_briefing,choice)
                self.client.put('/api/sports/settings',json=self.client.get('/api/sports/settings').json()).raise_for_status()
                self.assertIs(cm.config().ai_briefing,choice)

    def test_only_boolean_true_grants_permission(self):
        for invalid in ('yes','true',1,None):
            r=self.client.put('/api/settings/workspace',json=dict(ai_briefing=invalid))
            self.assertEqual(r.status_code,422)
            cm.write('config.json',dict(ai_briefing=invalid,llm_key='fixture'))
            self.assertIs(cm.config().ai_briefing,False)

    def test_revoke_during_composition(self):
        self.configure()
        seed_morning()
        def revoke():
            cm.write('config.json',cm.config().model_dump() | dict(ai_briefing=False))
            return ''
        with patch.object(chat,'response_style',side_effect=revoke),patch.object(chat,'complete',return_value=dict(content='{}')) as model:
            result=self.client.post('/api/briefing').json()
            self.assertEqual(model.call_count,0)
        self.assertEqual(result['brief']['generation'],'disabled')
        self.assertEqual(len(result['brief']['groups'][1]['items']),3)

    def test_changed_model_during_composition(self):
        self.configure()
        def switch():
            cm.write('config.json',cm.config().model_dump() | dict(llm_url='https://changed.invalid'))
            return ''
        with patch.object(chat,'response_style',side_effect=switch),patch.object(chat,'complete') as model:
            result=self.client.post('/api/briefing').json()
            self.assertEqual(model.call_count,0)
        self.assertEqual(result['brief']['generation'],'unavailable')

    def test_context_limits_and_sensitive_mail(self):
        self.configure()
        seed_morning()
        start=midnight(MORNING.date())
        day=MORNING.date()-timedelta(days=1)
        (cm.DATA/'diary'/f'{day}.md').write_text('甲'*3000+'日记中段标记'+'乙'*2000,encoding='utf8')
        with db() as c:
            c.executemany("INSERT INTO schedule(title,start,end) VALUES('日程',?,?)",
                          [(start+i*600,start+i*600+300) for i in range(-45,55)])
            c.executemany("""INSERT INTO mail_messages(account,received,subject,snippet,body,important,todo)
                             VALUES(1,?,'通知','摘要','正文标记',0,0)""",[(start-i,) for i in range(1,20)])
            c.execute("""INSERT INTO mail_messages(account,received,subject,snippet,important,todo)
                         VALUES(1,?,'验证码','敏感邮件标记',1,1)""",(start-1,))
            base=cm.config().canvas_url
            c.executemany("INSERT INTO ddl VALUES(?,'课程','作业',?,'',1,'',?)",
                          [(str(i),start-i,base) for i in range(1,30)])
        with patch.object(chat,'complete',return_value=dict(content='{"summary":"ok"}')) as model:
            result=self.client.post('/api/briefing').json()
            self.assertEqual(model.call_count,1)
        raw=model.call_args.args[1][1]['content']
        context=json.loads(raw)
        self.assertLessEqual(len(context['昨日日记']),4000)
        self.assertEqual(len(context['昨日日程']),40)
        self.assertEqual(len(context['昨日邮件']),16)
        self.assertEqual(len(context['昨日统计与作业']),24)
        self.assertEqual(len(context['tasks']),50)
        self.assertFalse(any(marker in raw for marker in ('日记中段标记','敏感邮件标记','正文标记')))
        self.assertGreater(len(result['brief']['groups'][1]['items']),50)

    def configure(self):
        cm.write('config.json',dict(llm_url='https://example.org/v1',model='test-model',
                                    llm_key='secret-api-test',canvas_token='secret-canvas-test',ai_briefing=True))

    def test_model_contract_and_local_records(self):
        self.configure()
        seed_morning()
        reply={'summary':'昨天完成了实验数据整理，答辩时间还需确认。','priorities':[
            dict(id=1,level='中',reason='准时参会'),
            dict(id=2,level='高',reason='提交前留出核对时间',title='恶意替换',key='fake'),
            dict(id=2,level='低',reason='重复'),
            dict(id=100,level='高',reason='虚构'),
            dict(id=6,level='高',reason='尽快回复')]}
        with patch.object(chat.httpx,'post') as post:
            post.return_value.json.return_value={'choices':[{'message':{'content':
                '`' * 3+'json\n'+json.dumps(reply,ensure_ascii=False)+'\n'+'`' * 3}}]}
            first=self.client.post('/api/briefing').json()
            self.assertFalse(self.client.post('/api/briefing').json()['available'])
            self.assertEqual(self.client.post('/api/briefing?reopen=true').json(),first)
            post.assert_called_once()
        self.assertEqual(post.call_args.args[0],'https://example.org/v1/chat/completions')
        data=post.call_args.kwargs['json']
        self.assertEqual(data['model'],'test-model')
        self.assertNotIn('tools',data)
        context=json.loads(data['messages'][1]['content'])
        self.assertIn('第二轮实验',context['昨日日记'])
        self.assertEqual(context['昨日邮件'][0]['subject'],'请确认答辩时间')
        self.assertEqual(len(context['昨日日程']),3)
        self.assertEqual([t['id'] for t in context['tasks']],[1,2,3,4,5,6])
        for private in ['secret-api-test','secret-canvas-test','隐藏正文','明天才开始','test@example.org']:
            self.assertNotIn(private,str(data))
        brief=first['brief']
        self.assertEqual(brief['summary'],reply['summary'])
        agenda=brief['groups'][1]['items']
        self.assertEqual([x['title'] for x in agenda],['算法实验报告','研究组周会','整理组会纪要'])
        self.assertEqual(agenda[0]['key'],'算法实验报告')
        self.assertEqual(agenda[0]['priority'],'高')
        self.assertNotIn('priority',agenda[-1])
        self.assertEqual(brief['groups'][2]['items'][0]['title'],'请确认答辩时间')
        turns=self.client.get('/api/chat/'+first['chat']).json()['turns']
        self.assertIn('提交前留出核对时间',turns[0]['answer'])
        self.assertNotIn('恶意替换',str(turns))
        self.assertEqual(chat.history(turns,False),[])
        self.assertEqual(rows('SELECT unread FROM mail_messages')[0]['unread'],1)

    def test_model_fallback_and_disable(self):
        self.configure()
        seed_morning()
        with patch.object(chat,'complete',side_effect=HTTPException(502,'private error')) as model:
            first=self.client.post('/api/briefing').json()
            self.assertEqual(model.call_count,1)
        self.assertEqual(first['brief']['generation'],'unavailable')
        self.assertNotIn('private error',str(first))
        self.assertEqual(len(first['brief']['groups'][1]['items']),3)
        with patch.object(chat,'complete',return_value=dict(content='bad json')):
            r=self.client.post('/api/briefing?refresh=true').json()
            self.assertEqual(r['brief']['generation'],'invalid')
            self.assertEqual(len(r['brief']['groups'][1]['items']),3)
        settings=self.client.get('/api/settings').json()['config']
        settings['ai_briefing']=False
        self.client.put('/api/settings/workspace',json=settings).raise_for_status()
        with patch.object(chat,'complete') as model:
            r=self.client.post('/api/briefing?refresh=true').json()
            self.assertEqual(r['brief']['generation'],'disabled')
            model.assert_not_called()
        self.assertEqual(len(rows('SELECT * FROM turns')),1)

    def test_upgrade_existing_brief_once(self):
        first=self.client.post('/api/briefing').json()
        with db() as c:
            c.execute("UPDATE turns SET payload=json_remove(payload,'$.brief.generation')")
        self.configure()
        with patch.object(chat,'complete',return_value=dict(content='{"summary":"暂无昨日记录","priorities":[]}')) as model:
            with ThreadPoolExecutor(max_workers=4) as pool:
                responses=list(pool.map(lambda _:briefing.deliver(),range(4)))
            model.assert_called_once()
        upgraded=[r for r in responses if r.get('upgraded')]
        self.assertEqual([r['chat'] for r in upgraded],[first['chat']])
        self.assertEqual(len(rows('SELECT * FROM turns')),1)
