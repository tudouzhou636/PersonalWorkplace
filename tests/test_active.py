import sqlite3
import tempfile
import unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from backend import config_manager as cm,database
from backend.database import db,rows,stamp,TZ
from backend.agent import active,memory,indexing
from backend.app import create,secret


class Active(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.time=datetime(2030,1,6,18,50,tzinfo=TZ)
        self.t=stamp(self.time)
        for module in (active,active.study,active.retrieval,memory):
            self.enterContext(patch.object(module,'now',lambda:self.time))
        self.toast=self.enterContext(patch.object(active,'toast'))
        self.client=TestClient(create(),headers={'x-workspace':secret})
        self.addCleanup(self.client.close)
        self.cfg=cm.config()
        self.base=self.cfg.canvas_url
        self.key=self.base+'/7/9'
        with db() as c:
            c.execute("INSERT INTO ddl VALUES(?,?,?,?,?,0,'',?)",(self.key,'课程','实验',self.t+86400,'',self.base))
            for i in (1,2):
                c.execute("INSERT INTO mail_accounts(id,address,credential) VALUES(?,?,?)",(i,str(i),b''))
        self.enable(mail=True,memory=True,materials=True,notify=True)

    def post(self,path,body=None,code=200):
        res=self.client.post('/api/active/'+path,json=body)
        self.assertEqual(res.status_code,code)
        return res.json()

    def state(self):
        return self.client.get('/api/active').json()

    def enable(self,**kw):
        p=self.post('preview',kw)
        self.post('rule/enable?token='+p['token'])

    def sync(self):
        active.synced('Canvas',self.cfg)

    def mail(self,i,uid):
        with db() as c:
            c.execute("""INSERT INTO mail_messages(account,validity,uid,received,subject,unread,local_unread,todo)
                       VALUES(?,4,?,?,'课程实验截止提前',1,0,0)""",(i,uid,self.t))
        active.synced('mail',i)

    def test_flow(self):
        self.sync()
        self.mail(1,1)
        self.assertFalse(self.state()['items'])
        self.mail(1,2)
        self.assertIn('Canvas',self.state()['items'][0]['reason'])
        with db() as c:
            c.execute('UPDATE ddl SET due=?',(self.t+7200,))
            c.execute('UPDATE memory_policy SET enabled=1')
            memory.save(c,'block',30)
            c.execute("""INSERT INTO kb_sources(id,name,course,origin,rev,parser,allowed,state)
                         VALUES('s','资料','课程','',1,?,1,'就绪')""",(indexing.PARSER,))
            c.execute("INSERT INTO kb_chunks(source,seq,locator,terms) VALUES('s',1,'p1','实验')")
        self.sync()
        self.sync()
        database.init()
        self.sync()
        self.assertEqual([e['kind'] for e in self.state()['items']].count('截止提前'),1)
        d=self.post('draft')
        self.assertGreater(d['total'],0)
        self.assertTrue(d['risks'][0]['refs'])
        self.assertEqual(d['prefs']['block'],30)
        self.assertGreater(len(d['plan']),1)
        self.assertFalse(rows('SELECT id FROM schedule'))
        b=dict(token=d['token'],selected=[1])
        self.assertEqual(self.state()['report']['total'],0)
        self.post('confirm',b)
        self.post('confirm',b,409)
        self.time=datetime.fromtimestamp(d['plan'][1]['start'],TZ)
        self.assertEqual(self.state()['report']['total'],1)
        self.assertEqual(rows('SELECT start FROM schedule'),[dict(start=d['plan'][1]['start'])])

    def test_accounts(self):
        for i in (1,2):
            self.mail(i,1)
            self.mail(i,2)
            self.mail(i,0)
        items=self.state()['items']
        self.assertEqual(len(items),2)
        path='item/'+items[0]['key']
        self.post(path+'/accept')
        self.assertEqual(rows('SELECT sum(todo) n FROM mail_messages')[0]['n'],1)
        self.post(path+'/undo')
        self.assertFalse(rows('SELECT id FROM mail_messages WHERE todo OR local_unread OR unread<>1'))
        with db() as c:
            c.execute('DELETE FROM mail_accounts WHERE id=1')
        active.tick()
        self.assertFalse(self.state()['enabled'])
        self.toast.assert_not_called()

    def test_fragmented_replan_and_locked_events(self):
        self.time=datetime(2027,3,1,8,tzinfo=TZ)
        start=stamp(self.time)-8*3600
        other=self.base+'/7/10'
        with db() as c:
            c.execute("UPDATE ddl SET title='A',due=?",(start+12*3600,))
            c.execute("INSERT INTO ddl VALUES(?, '课程','B',?,'',0,'',?)",(other,start+45000,self.base))
            c.execute('UPDATE memory_policy SET enabled=1')
            memory.save(c,'stop_at','11:10')
            memory.save(c,'daily',90)
            for i,(a,b) in enumerate([(595,630),(420,435),(780,810),(840,885)],1):
                c.execute("INSERT INTO schedule(id,title,start,end) VALUES(?,'固定',?,?)",(i,start+a*60,start+b*60))
            c.executemany('INSERT INTO study_blocks VALUES(?,?)',[(2,self.key),(3,self.key),(4,other)])
            c.execute("INSERT INTO weekly_events VALUES(3,'series','2027-03-01','2027-03-08')")
        self.sync()
        self.post('hours',dict(obj=self.key,estimate=30))
        self.post('hours',dict(obj=other,estimate=45))
        before=rows('SELECT * FROM schedule ORDER BY id')
        draft=self.post('draft')
        # The recurring block stays in place and still counts against the daily limit.
        self.assertEqual(draft['total'],30)
        with db() as c:
            memory.save(c,'daily',120)
        draft=self.post('draft')
        self.assertEqual(draft['total'],0)
        self.assertEqual([(e['assignment'],e.get('move'),e['start']-start,e['end']-start) for e in draft['plan']],
                         [(other,4,540*60,585*60),(self.key,None,640*60,670*60)])
        self.assertEqual(rows('SELECT * FROM schedule ORDER BY id'),before)
        approval=dict(token=draft['token'],selected=[0,1])
        with db() as c:
            c.execute("INSERT INTO schedule(title,start,end) VALUES('临时会议',?,?)",(start+645*60,start+660*60))
        self.post('confirm',approval,409)
        self.assertEqual(rows('SELECT * FROM schedule WHERE id<=4 ORDER BY id'),before)
        with db() as c:
            c.execute('DELETE FROM schedule WHERE id=5')
            # Simulate a second-slot conflict after the first move within the transaction.
            c.execute(f"""CREATE TRIGGER late_conflict AFTER UPDATE OF start ON schedule
                         WHEN NEW.id=4 AND NEW.start>0 BEGIN
                         INSERT INTO schedule(title,start,end) VALUES('冲突',{start+645*60},{start+660*60});
                         END""")
        approval['token']=self.post('draft')['token']
        self.post('confirm',approval,409)
        self.assertEqual(rows('SELECT * FROM schedule ORDER BY id'),before)
        with db() as c:
            c.execute('DROP TRIGGER late_conflict')
        self.post('confirm',approval)
        self.post('confirm',approval,409)
        self.assertEqual(rows('SELECT * FROM schedule WHERE id<=3 ORDER BY id'),before[:3])
        self.assertEqual(len(rows('SELECT * FROM study_blocks')),4)

    def test_move_locks_when_original_starts(self):
        self.sync()
        with db() as c:
            for title in ('原学习块','会议'):
                c.execute('INSERT INTO schedule(title,start,end) VALUES(?,?,?)',(title,self.t+60,self.t+1800))
            c.execute('INSERT INTO study_blocks VALUES(1,?)',(self.key,))
        draft=self.post('draft')
        self.assertEqual(draft['plan'][0]['move'],1)
        self.time+=timedelta(minutes=2)
        self.post('confirm',dict(token=draft['token'],selected=[0]),409)
        self.assertEqual(rows('SELECT start FROM schedule WHERE id=1'),[dict(start=self.t+60)])

    def test_existing_future_work_outside_proposal_window(self):
        self.sync()
        with db() as c:
            c.execute('UPDATE ddl SET due=?',(self.t+20*86400,))
            start=self.t+16*86400
            c.execute("INSERT INTO schedule(title,start,end) VALUES('已排',?,?)",(start,start+7200))
            c.execute('INSERT INTO study_blocks VALUES(1,?)',(self.key,))
        draft=self.post('draft')
        self.assertEqual(draft['risks'][0]['arranged'],120)
        self.assertFalse(draft['plan'])

    def test_recheck_move(self):
        self.sync()
        with db() as c:
            c.execute("INSERT INTO schedule(title,start,end,category,reminder) VALUES('旧',?,?,'学习',5)",(self.t+90000,self.t+92000))
            c.execute("INSERT INTO study_blocks VALUES(1,?)",(self.key,))
        d=self.post('draft')
        self.assertEqual(d['plan'][0]['move'],1)
        with db() as c:
            c.execute('UPDATE ddl SET due=due+60')
        self.post('confirm',dict(token=d['token'],selected=[0]),409)
        self.sync()
        d=self.post('draft')
        self.post('confirm',dict(token=d['token'],selected=[0]))
        self.assertEqual(rows('SELECT id,reminder FROM schedule'),[dict(id=1,reminder=5)])
        d=self.post('draft')
        with db() as c:
            c.execute('UPDATE ddl SET submitted=1')
        self.post('confirm',dict(token=d['token'],selected=[0]),409)
        self.sync()
        self.assertFalse(self.post('draft')['plan'])
        self.assertIn('已提交',[e['kind'] for e in self.state()['items']])

    def test_week_restart_quiet(self):
        self.time=self.time.replace(hour=23,minute=59)
        active.tick()
        self.time+=timedelta(minutes=1)
        active.tick()
        self.toast.assert_not_called()
        database.init()
        self.time=self.time.replace(hour=8)
        self.toast.side_effect=RuntimeError()
        active.tick()
        database.init()
        active.tick()
        self.toast.assert_called_once()
        self.assertEqual(len(self.state()['items']),1)
        self.post('rule/pause')
        self.time+=timedelta(days=7)
        active.tick()
        self.toast.assert_called_once()
        self.assertFalse(self.state()['items'])

    def test_parse(self):
        self.post('preview',dict(text='https://example.invalid'),422)
        self.post('preview',dict(share=True),422)
        p=self.post('preview',dict(text='每周日晚上七点检查下周作业，生成计划让我确认'))
        self.assertEqual(p['rule']['hour'],19)
        self.post('rule/delete')
        self.post('rule/enable?token='+p['token'],code=409)
        self.assertFalse(self.state()['enabled'])

    def test_conflicts_and_capacity(self):
        self.sync()
        with db() as c:
            c.execute('UPDATE ddl SET due=?',(self.t+7200,))
            c.execute("INSERT INTO ddl VALUES('other','另课','实验',?,'',0,'',?)",(self.t+7200,self.base))
            for i in (1,2):
                c.execute("INSERT INTO schedule(title,start,end) VALUES('冲突',?,?)",(self.t+10000,self.t+12000))
        active.tick()
        self.assertIn('日程冲突',[e['kind'] for e in self.state()['items']])
        d=self.post('draft')
        self.assertLessEqual(sum(a['free'] for a in d['risks']),90)
        self.assertGreaterEqual(d['total'],150)
        self.post('hours',dict(obj=self.key,estimate=80,actual=25))
        self.assertEqual(next(a['remaining'] for a in self.post('draft')['risks'] if a['id']==self.key),55)

    def test_migration(self):
        with db() as c:
            for table in ('active_rule','active_events','active_hours','active_plan'):
                c.execute('DROP TABLE '+table)
            c.execute('CREATE TABLE active_queue(id)')
        with self.assertRaises(sqlite3.OperationalError):
            database.init()
        self.assertFalse(rows("SELECT name FROM sqlite_master WHERE name='active_rule'"))
        with db() as c:
            c.execute('DROP TABLE active_queue')
        database.init()
        database.init()
        self.assertFalse(self.state()['enabled'])

    def test_real_canvas_hook_and_revocation(self):
        from backend.fetchers import canvas
        cm.write('config.json',dict(canvas_token='fixture'))
        self.enable(memory=True)
        def page(client,url,params):
            if url.endswith('courses'):
                return [dict(id=7,name='课程')]
            return [dict(id=9,name='实验',due_at=self.due.isoformat())]
        self.due=self.time+timedelta(days=1)
        with patch.object(canvas,'pages',side_effect=page),patch.object(canvas.httpx,'Client'):
            canvas.sync()
            self.due-=timedelta(hours=3)
            canvas.sync()
            canvas.sync()
        self.assertEqual([e['kind'] for e in self.state()['items']],['截止提前'])
        with db() as c:
            c.execute('UPDATE memory_policy SET enabled=1')
            memory.save(c,'block',25)
        d=self.post('draft')
        with db() as c:
            c.execute('UPDATE memory_policy SET enabled=0')
        self.post('confirm',dict(token=d['token'],selected=[0]),409)
        cm.write('config.json',{})
        active.tick()
        self.assertFalse(self.state()['enabled'])
        self.assertFalse(rows('SELECT id FROM schedule'))

    def test_preexisting_todo_and_ambiguity(self):
        self.sync()
        self.mail(1,1)
        with db() as c:
            c.execute("INSERT INTO ddl VALUES('other','课程','实验',?,'',0,'',?)",(self.t+3600,self.base))
            c.execute("""INSERT INTO mail_messages(account,validity,uid,received,subject,unread,todo)
                         VALUES(1,4,2,?,'课程实验截止',1,1)""",(self.t,))
        active.synced('mail',1)
        e=next(e for e in self.state()['items'] if e['source']=='邮件')
        self.assertIn('同名',e['reason'])
        self.post('item/'+e['key']+'/accept')
        self.post('item/'+e['key']+'/undo',code=409)
        self.assertEqual(rows('SELECT todo FROM mail_messages WHERE uid=2')[0]['todo'],1)

    def test_followup_snooze_mute(self):
        self.enable(mail=True,notify=True,limit=1)
        self.mail(1,1)
        self.mail(1,2)
        e=self.state()['items'][0]
        self.post('item/'+e['key']+'/later')
        active.tick()
        self.toast.assert_not_called()
        self.time+=timedelta(hours=1)
        active.tick()
        self.toast.assert_called_once()
        self.post('item/'+e['key']+'/mute')
        self.mail(1,3)
        with db() as c:
            c.execute("INSERT INTO tasks(id,chat,request,state,revision,steps,updated) VALUES('a','b','c','needs_input',1,'[]',?)",(self.t,))
        self.time+=timedelta(hours=1)
        active.tick()
        self.toast.assert_called_once()
        self.assertIn('任务跟进',[e['kind'] for e in self.state()['items']])
        self.assertNotIn('邮件待办',[e['kind'] for e in self.state()['items']])

    def test_model_off_and_actual(self):
        from backend.routers import chat
        self.sync()
        with db() as c:
            for i in range(3):
                c.execute("INSERT INTO ddl VALUES(?,'课程','实验',?,'',1,'',?)",(str(i),self.t,self.base))
        for i in range(3):
            self.post('hours',dict(obj=str(i),actual=60+i))
        with patch.object(chat,'complete') as model,patch.object(indexing,'embed') as embed:
            active.tick()
            d=self.post('draft')
            self.assertEqual(d['risks'][0]['estimate'],61)
            model.assert_not_called()
            embed.assert_not_called()

    def test_exit_during_delivery(self):
        import subprocess,sys
        # Stay clear of the independent Sunday 19:00 weekly notification.
        self.time=self.time.replace(hour=16)
        self.sync()
        with db() as c:
            c.execute("UPDATE ddl SET due=due-3600")
        self.sync()
        code="""import os,sys
from pathlib import Path
from datetime import datetime
from backend import config_manager as cm
cm.DATA=Path(sys.argv[1])
from backend.agent import active
active.now=lambda: datetime.fromisoformat(sys.argv[2])
active.toast=lambda: os._exit(47)
active.tick()
"""
        args=[sys.executable,'-B','-c',code,str(cm.DATA),self.time.isoformat()]
        self.assertEqual(subprocess.run(args,timeout=45).returncode,47)
        database.init()
        self.time+=timedelta(hours=1,minutes=1)
        active.tick()
        self.toast.assert_not_called()
        self.assertTrue(self.state()['items'])

    def test_restarted_process(self):
        import subprocess
        import sys
        self.sync()
        with db() as c:
            c.execute('UPDATE ddl SET due=due-3600')
        self.sync()
        code="""from pathlib import Path
import sys
from backend import config_manager as cm
cm.DATA=Path(sys.argv[1])
from backend.app import create,secret
from backend.agent import active
from fastapi.testclient import TestClient
from datetime import datetime
active.now=lambda:datetime.fromisoformat(sys.argv[2])
client=TestClient(create(),headers={'x-workspace':secret})
active.synced('Canvas',cm.config())
assert len(client.get('/api/active').json()['items'])==1
"""
        subprocess.run([sys.executable,'-B','-c',code,str(cm.DATA),self.time.isoformat()],check=True,timeout=30)
        self.assertEqual(len(self.state()['items']),1)

    def test_briefing_independence(self):
        from backend.routers import briefing,chat
        path='/api/chat/'+self.client.post('/api/chat').json()['id']
        for i,(share,ai) in enumerate(((False,False),(False,True),(True,False),(True,True))):
            self.time=datetime(2030,1,7+i,7,59,59,tzinfo=TZ)
            cm.write('config.json',dict(ai_briefing=ai,llm_url='https://example.invalid',model='fixture',llm_key='fixture'))
            with patch.object(briefing,'now',lambda:self.time),patch.object(chat,'complete',return_value={'content':'{}'}) as model:
                self.assertEqual(self.client.post(path,json=dict(text='实验',mode='search',share=share)).status_code,200)
                model.reset_mock()
                self.assertFalse(self.client.post('/api/briefing').json()['available'])
                self.time+=timedelta(seconds=1)
                active.tick()
                self.post('draft')
                model.assert_not_called()
                first=self.client.post('/api/briefing').json()
                self.assertTrue(first['available'])
                self.assertEqual(model.call_count,int(ai))
                self.assertFalse(self.client.post('/api/briefing').json()['available'])
                self.assertEqual(first['chat'],self.client.post('/api/briefing?reopen=true').json()['chat'])
                self.assertEqual(first['chat'],self.client.post('/api/briefing?refresh=true').json()['chat'])
                self.assertEqual(len(rows('SELECT id FROM turns WHERE chat=?',(first['chat'],))),1)

    def test_week_projection_and_stale(self):
        self.sync()
        self.time+=timedelta(minutes=12)
        active.tick()
        with db() as c:
            self.assertIn('digest',active.read(c)['weekly'])
        self.assertFalse(rows('SELECT id FROM schedule'))
        self.assertIn('建议',self.state()['items'][0]['reason'])
        self.time+=timedelta(days=2)
        d=self.post('draft')
        self.assertTrue(d['stale'])
        self.post('confirm',dict(token=d['token'],selected=[0]),409)

    def test_mail_refresh_hook(self):
        from contextlib import contextmanager
        from backend.fetchers import mail
        class Fake:
            search=b'1'
            def uid(self,*args):
                assert args==('SEARCH',None,'ALL')
                return 'OK',[self.search]
        client=Fake()
        @contextmanager
        def inbox(*args):
            yield client,4
        def fetch(conn,ids,body):
            for uid in ids:
                yield dict(uid=uid,received=self.t,sender='',subject='课程实验提前',body='',snippet='',
                           truncated=0,unread=1,important=0,todo=0)
        account=rows('SELECT * FROM mail_accounts WHERE id=1')[0]
        with patch.object(mail,'inbox',inbox),patch.object(mail,'fetch',fetch),patch.object(mail,'protect',return_value=b''):
            mail.refresh(account)
            self.assertFalse(self.state()['items'])
            client.search=b'1 2'
            mail.refresh(account)
            mail.refresh(account)
        self.assertEqual([e['kind'] for e in self.state()['items']],['邮件待办'])
        self.assertEqual(rows('SELECT sum(unread) n FROM mail_messages')[0]['n'],2)
