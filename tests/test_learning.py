"""Assignment evidence, recoverable timers and migration on isolated snapshots."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import config_manager as cm, database as sql
from backend.agent import active, indexing
from backend.app import create, secret
from backend.routers import indexes, materials


class Learning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA = Path(tmp.name)
        self.now = datetime(2030,1,3,8,tzinfo=sql.TZ)
        self.enterContext(patch.object(active,'now',lambda:self.now))
        self.enterContext(patch('httpx.HTTPTransport.handle_request',side_effect=AssertionError))
        self.enterContext(patch('backend.routers.chat.complete',side_effect=AssertionError))
        self.enterContext(patch.object(indexing,'embed',side_effect=AssertionError))
        self.client = TestClient(create(),headers={'x-workspace':secret})
        self.addCleanup(self.client.close)
        self.cfg = cm.config()
        self.owner = materials._identity(self.cfg).hex()
        self.obj = self.cfg.canvas_url+'/7/1'
        t = sql.stamp(self.now)
        with sql.db() as c:
            c.execute("INSERT INTO ddl VALUES(?,'数据库','两阶段锁协议实验',?,'',0,'',?)",
                      (self.obj,t+86400,self.cfg.canvas_url))
            for i in (1,2):
                c.execute("INSERT INTO schedule(title,start,end) VALUES('学习',?,?)",(t+3600*i,t+3600*i+1800))
                c.execute("INSERT INTO study_blocks VALUES(?,?)",(i,self.obj))

    def view(self,materials=True):
        r = self.client.get('/api/learning',params=dict(id=self.obj,materials=materials))
        r.raise_for_status()
        return r.json()

    def send(self,path,code=200,**values):
        r = self.client.post('/api/learning/'+path,json=dict(obj=self.obj,scope=self.scope,**values))
        self.assertEqual(r.status_code,code)
        return r.json()

    def seed_docs(self):
        with sql.db() as c:
            for key,course,owner,origin in [
                ('deck','数据库',b'',''),('noise','网络',b'',''),
                ('wrong','数据库',b'other',self.obj),('canvas','数据库',bytes.fromhex(self.owner),self.obj)]:
                c.execute("""INSERT INTO kb_sources(id,name,course,owner,origin,rev,parser,updated,allowed,state)
                             VALUES(?,?,?,?,?,2,?,1,1,'就绪')""",(key,key,course,owner,origin,indexing.PARSER))
                for i in range(102 if key=='deck' else 1):
                    text = '实验安排' if key=='deck' and i<101 else '两阶段锁协议：增长和收缩'
                    c.execute("INSERT INTO kb_chunks VALUES(?,?,?,?,?,NULL)",
                              (key,i,f'第 {i+1} 页',text,' '.join(sorted(indexing.terms(text)))))

    def test_details_attach_and_recheck(self):
        self.seed_docs()
        self.assertFalse(self.view(False)['refs'])
        data = self.view()
        self.scope = data['scope']
        self.assertEqual((data['estimate'],data['arranged'],data['remaining'],data['gap']),(120,60,120,60))
        self.assertEqual({h['id'] for h in data['refs']},{'deck','canvas'})
        ref = dict(id='deck',rev=2,seq=101)
        self.assertEqual(self.send('page',ref=ref)['locator'],'第 102 页')
        self.send('link',event=1,refs=[ref])
        self.assertEqual(self.view(False)['blocks'][0]['refs'][0]['locator'],'第 102 页')
        for key in ('noise','wrong'):
            bad = dict(ref,id=key,seq=0)
            self.send('page',410,ref=bad)
            self.send('link',410,event=1,refs=[ref,bad])
        self.send('link',409,event=999,refs=[ref])
        self.assertEqual(len(sql.rows('SELECT * FROM study_refs')),1)
        self.assertFalse(sql.rows('SELECT * FROM turns'))
        self.assertFalse(sql.rows('SELECT * FROM memories'))
        self.assertFalse(sql.rows('SELECT * FROM active_rule'))
        indexes.change('deck','pause')
        self.send('page',410,ref=ref)
        self.assertFalse(self.view()['blocks'][0]['refs'])
        other = dict(id='canvas',rev=2,seq=0)
        self.send('link',event=2,refs=[other])
        with sql.db() as c:
            c.execute("UPDATE kb_sources SET rev=3 WHERE id='canvas'")
        self.send('page',410,ref=other)
        self.assertFalse(self.view()['blocks'][1]['refs'])
        indexes.revoke('canvas')
        self.send('page',410,ref=dict(other,rev=3,seq=0))

    def test_identity_and_material_opt_in(self):
        self.seed_docs()
        for allow in (False,True):
            active.control('enable',active.preview(active.Rule(materials=allow))['token'])
            active.synced('Canvas',self.cfg)
            refs = active.draft()['risks'][0]['refs']
            self.assertEqual(bool(refs),allow)
        self.assertIn(101,[h['seq'] for h in refs])
        self.scope = self.view()['scope']
        cm.write('config.json',dict(canvas_token='changed'))
        self.assertEqual(self.client.get('/api/learning',params={'id':self.obj}).status_code,409)
        self.send('page',409,ref=dict(id='deck',rev=2,seq=101))
        self.assertFalse(self.client.get('/api/learning/blocks').json()['events'])
        with sql.db() as c:
            sql.bind_study(c,cm.config())
        self.assertFalse(self.view()['blocks'])
        self.send('clock',409,event=1,action='start')
        self.assertNotIn('canvas',{h['id'] for h in self.view()['refs']})

    def clock(self,action,code=200,**kwargs):
        return self.send('clock',code,event=1,action=action,session=self.session,**kwargs)

    def start(self):
        data = self.view()
        self.scope, self.session = data['scope'], data['session']
        self.session = self.clock('start')['session']

    def test_pause_resume_replay_and_absolute_correction(self):
        self.start()
        self.now += timedelta(seconds=70)
        self.clock('pause')
        self.now += timedelta(hours=1)
        self.assertEqual(self.view()['timer']['seconds'],70)
        self.clock('resume')
        self.now += timedelta(seconds=55)
        self.assertEqual(self.client.delete('/api/schedule/1').status_code,409)
        self.send('correct',409,actual=10,expected=None)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _:self.clock('finish'),range(2)))
        self.assertEqual(self.view()['actual'],2)
        self.clock('finish')
        self.send('correct',409,actual=7,expected=None)
        self.send('correct',actual=7,expected=2)
        self.assertEqual(self.view()['actual'],7)
        self.start()
        self.now += timedelta(minutes=3)
        self.clock('finish')
        self.assertEqual(self.view()['actual'],10)
        self.send('correct',actual=None,expected=10)
        self.assertIsNone(self.view()['actual'])

    def test_restart_review_and_remaining_seconds(self):
        self.start()
        self.now += timedelta(seconds=40)
        self.clock('finish')
        self.start()
        self.now += timedelta(seconds=20)
        self.clock('finish')
        self.assertEqual(self.view()['actual'],1)
        self.start()
        self.now += timedelta(minutes=5)
        sql.init()
        sql.init()
        state = self.client.get('/api/learning/blocks').json()['open']
        self.assertEqual(state['phase'],'review')
        self.assertEqual(self.view()['actual'],1)
        self.clock('finish',409)
        self.clock('finish',minutes=3)
        self.assertEqual(self.view()['actual'],4)
        self.start()
        self.clock('pause')
        sql.init()
        self.assertEqual(self.view()['timer']['phase'],'paused')
        self.clock('discard')
        self.assertEqual(self.view()['actual'],4)

    def test_process_exit_preserves_unposted_session(self):
        data=self.view()
        self.scope=data['scope']
        script="""
import os,sys
from datetime import datetime
from pathlib import Path
from backend import config_manager as cm
cm.DATA=Path(sys.argv[1])
from backend.routers import learning
learning.active.now=lambda:datetime.fromisoformat(sys.argv[2])
obj=cm.config().canvas_url+'/7/1'
learning.clock(learning.Clock(obj=obj,scope=learning.scope(learning.identity(),obj),event=1,action='start'))
os._exit(42)
"""
        result=subprocess.run([sys.executable,'-B','-c',script,str(cm.DATA),self.now.isoformat()],
                              timeout=25,capture_output=True)
        self.assertEqual(result.returncode,42)
        self.now+=timedelta(hours=3)
        sql.init()
        after=self.view()
        self.assertIsNone(after['actual'])
        self.assertEqual(after['timer']['phase'],'review')
        self.session=after['session']
        self.clock('finish',minutes=15)
        self.clock('finish',minutes=15)
        self.assertEqual(self.view()['actual'],15)

    def test_missing_assignment_does_not_trap_timer(self):
        self.start()
        self.send('clock',409,event=2,action='start',session=self.session)
        with sql.db() as c:
            c.execute('DELETE FROM ddl WHERE id=?',(self.obj,))
        sql.init()
        detached = self.view()
        self.assertTrue(detached['detached'])
        self.assertEqual(detached['timer']['phase'],'review')
        self.assertFalse(detached['refs'] or detached['blocks'])
        self.send('page',409,ref=dict(id='deck',rev=2,seq=101))
        self.clock('finish',minutes=8)
        self.clock('finish',minutes=8)
        self.assertEqual(sql.rows('SELECT actual FROM active_hours'),[{'actual':8}])
        self.assertIsNone(self.client.get('/api/learning/blocks').json()['open'])

    def test_old_session_and_identical_course_names(self):
        self.seed_docs()
        with sql.db() as c:
            for i in range(3):
                key=self.cfg.canvas_url+'/8/'+str(i)
                c.execute("INSERT INTO ddl VALUES(?,'数据库','其他班',1,'',1,'',?)",(key,self.cfg.canvas_url))
                c.execute('INSERT INTO active_hours VALUES(?,?,NULL,60)',(self.owner,key))
            c.execute("UPDATE kb_sources SET origin=? WHERE id='canvas'",(key,))
        self.assertEqual(self.view()['estimate'],120)
        self.assertEqual([r['id'] for r in self.view()['refs']],['deck'])
        self.start()
        old=self.session
        self.clock('finish',minutes=7)
        self.start()
        self.send('clock',409,event=1,action='finish',session=old,minutes=7)
        self.clock('discard')
        self.assertEqual(self.view()['actual'],7)

    def test_unknown_and_median(self):
        with sql.db() as c:
            c.execute('UPDATE schedule SET done=1')
            for i,n in enumerate([15,45,0,90]):
                c.execute("INSERT INTO ddl VALUES(?,'数据库','已完成',1,'',1,'',?)",(str(i),self.cfg.canvas_url))
                c.execute("INSERT INTO active_hours VALUES(?,?,NULL,?)",(self.owner,str(i),n))
        data = self.view()
        self.assertEqual((data['estimate'],data['actual'],data['arranged']),(45,None,0))
        with sql.db() as c:
            c.execute("UPDATE active_hours SET actual=NULL WHERE obj='3'")
        self.assertEqual(self.view()['estimate'],120)
        active.control('enable',active.preview(active.Rule())['token'])
        active.synced('Canvas',self.cfg)
        self.start()
        with self.assertRaises(active.HTTPException):
            active.hours(active.Hours(obj=self.obj,actual=3))
        self.now += timedelta(minutes=6)
        self.clock('finish')
        active.hours(active.Hours(obj=self.obj,actual=5,estimate=60))
        self.assertEqual(active.draft()['risks'][0]['remaining'],55)

    def test_upgrade_wal_reentry_rollback_and_restore(self):
        path = cm.DATA/'before.db'
        with sql.db() as c:
            c.execute('PRAGMA wal_autocheckpoint=0')
            c.execute('DROP TRIGGER study_bind')
            c.execute('DROP TRIGGER study_unlink')
            for table in ('study_owners','study_accounts','study_refs','study_timers'):
                c.execute('DROP TABLE '+table)
            c.execute("INSERT INTO active_hours VALUES(?,?,90,17)",(self.owner,self.obj))
            c.commit()
            self.assertGreater((cm.DATA/'workspace.db-wal').stat().st_size,0)
            with closing(sqlite3.connect(path)) as old:
                c.backup(old)
        original = sql.migrate_learning
        def fail(c):
            original(c)
            raise RuntimeError('rollback')
        with patch.object(sql,'migrate_learning',fail), self.assertRaises(RuntimeError):
            sql.init()
        self.assertFalse(sql.rows("SELECT name FROM sqlite_master WHERE name='study_timers'"))
        sql.init()
        sql.init()
        data = self.view()
        self.assertEqual((len(data['blocks']),data['actual']),(2,17))
        self.assertEqual(sql.rows('PRAGMA integrity_check')[0]['integrity_check'],'ok')
        self.assertFalse(sql.rows('PRAGMA foreign_key_check'))
        with closing(sqlite3.connect(path)) as old, closing(sqlite3.connect(cm.DATA/'restore.db')) as restored:
            old.backup(restored)
            self.assertEqual(restored.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(restored.execute('SELECT actual FROM active_hours').fetchone()[0],17)
            self.assertEqual(restored.execute('SELECT count(*) FROM study_blocks').fetchone()[0],2)
            restored.execute('UPDATE schedule SET done=1 WHERE id=1')
            self.assertEqual(restored.execute('SELECT done FROM schedule WHERE id=1').fetchone()[0],1)
        self.assertFalse(self.view()['blocks'][0]['done'])
