"""Synthetic v2.1 scenarios. Run eval_agent.py for the per-case report."""
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from fastapi import HTTPException
from backend import database,config_manager as cm
from backend.database import db,rows
from backend.agent import runner
from backend.routers import chat
try:
    from . import test_tasks as fixture
except ImportError:
    import test_tasks as fixture


class Feedback(unittest.TestCase):
    setUp=fixture.Tasks.setUp
    start=fixture.Tasks.start
    wait=fixture.Tasks.wait
    control=fixture.Tasks.control
    turn=fixture.Tasks.turn
    confirm=fixture.Tasks.confirm

    def test_tools_timeout(self):
        self.details.side_effect=[TimeoutError(),self.details.return_value]
        self.start(mode='read')
        self.assertEqual(self.wait()['state'],'succeeded')
        self.assertEqual(self.j['steps'][0]['last_error'],'timeout')
        self.assertEqual(self.details.call_count,2)

    def test_tools_rate_limit(self):
        self.details.side_effect=[HTTPException(429,headers={'Retry-After':'1'}),self.details.return_value]
        self.start(mode='read')
        self.assertEqual(self.wait()['steps'][0]['wait'],1)
        self.assertEqual(self.details.call_count,2)

    def test_state_cancel(self):
        self.details.side_effect=HTTPException(429,headers={'Retry-After':'3'})
        self.start(mode='read')
        for _ in range(100):
            if self.wait('running')['steps'][0].get('wait'):
                break
            time.sleep(.01)
        self.assertEqual(self.control('cancel').json()['state'],'cancelled')
        self.assertEqual(self.details.call_count,1)

    def test_recovery_partial(self):
        self.details.side_effect=TimeoutError()
        self.start(template=True,attachments=True)
        self.assertEqual(self.wait()['cursor'],3)
        self.assertEqual(self.details.call_count,2)
        self.assertEqual(self.j['state'],'partial')
        database.init()
        self.details.side_effect=None
        self.assertEqual(self.control('retry',scope=self.j['required']).status_code,200)
        self.assertEqual(self.wait()['state'],'awaiting_confirmation')
        self.assertEqual(self.details.call_count,3)
        self.assertEqual([s['attempts'] for s in self.j['steps']],[1,1,3,1])
        self.assertFalse(rows('SELECT * FROM study_blocks'))

    def test_parameters_repair(self):
        bad=fixture.calls(('study',dict(minutes=1)))
        self.model.side_effect=[bad,fixture.calls(('study',dict(minutes=30)))]
        self.start(scope=['study'])
        self.assertEqual(self.wait()['steps'][-1]['minutes'],30)
        self.assertEqual(self.model.call_count,2)

    def test_parameters_exhausted(self):
        self.model.return_value=fixture.calls(('study',dict(minutes=-1)))
        self.start(scope=['study'])
        self.assertEqual(self.wait()['error'],'invalid_output')
        self.assertEqual(self.model.call_count,2)

    def test_permissions_denied(self):
        self.model.return_value=fixture.calls(('read',{}))
        self.start()
        self.assertEqual(self.wait()['error'],'denied')
        self.assertEqual(self.model.call_count,1)
        self.details.assert_not_called()

    def test_permissions_reference(self):
        with patch.object(runner,'execute',return_value=dict(text='x',refs=[dict(kind='ddl',key='fake',title='x')])) as tool:
            self.start(mode='search')
            self.assertEqual(self.wait()['error'],'bad_reference')
            self.assertEqual(tool.call_count,1)
            self.assertFalse(rows('SELECT * FROM turns'))

    def test_goal_empty(self):
        self.start(mode='search',options=dict(keyword='absent'))
        self.assertEqual(self.wait()['steps'][0]['code'],'empty')

    def test_goal_stale(self):
        with db() as c:
            c.execute('UPDATE mail_accounts SET synced=synced-90000')
        self.start(mode='mail_search')
        self.assertEqual(self.wait()['steps'][0]['code'],'stale_cache')
        self.assertEqual(self.j['state'],'partial')

    def test_effects_redraft(self):
        self.start(mode='study')
        old=self.wait()['turn']
        event=self.turn()['plan'][1]
        with db() as c:
            c.execute("INSERT INTO schedule(title,start,end) VALUES('busy',?,?)",(event['start'],event['end']))
        response=self.c.post(self.path+'/'+str(old)+'/confirm',json=dict(indexes=[0,1]))
        self.assertEqual(response.status_code,409)
        self.assertEqual(self.confirm(),409)
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        self.assertEqual(len(rows('SELECT * FROM schedule')),2)
        database.init()
        self.assertNotEqual(self.wait()['turn'],old)
        self.assertEqual(self.j['state'],'awaiting_confirmation')
        self.assertEqual(self.confirm(),200)
        database.init()
        self.assertEqual(self.confirm(),409)
        self.assertEqual(self.control('cancel').status_code,409)
        self.assertEqual(self.turn()['receipt']['code'],'confirmed')
        self.assertEqual(len(rows('SELECT * FROM study_blocks')),1)

    def test_effects_ddl(self):
        self.start(mode='study')
        old=self.wait()['turn']
        with db() as c:
            c.execute('UPDATE ddl SET due=due+3600')
        self.assertEqual(self.confirm(),409)
        self.assertEqual(self.confirm(),409)
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        self.assertNotEqual(self.wait()['turn'],old)
        self.assertEqual(self.confirm(),200)

    def test_effects_rollback(self):
        self.start(mode='study')
        self.wait()
        with db() as c:
            c.execute("""CREATE TRIGGER fault AFTER INSERT ON study_blocks
                         BEGIN DELETE FROM study_blocks WHERE event_id=new.event_id; END""")
        with self.assertRaisesRegex(RuntimeError,'verification'):
            self.confirm()
        self.assertEqual(len(rows('SELECT * FROM schedule')),1)
        self.assertEqual(self.wait()['state'],'awaiting_confirmation')

    def snapshot(self):
        day=cm.DATA/'diary'/'2030-01-02.md'
        day.write_text('offline')
        self.model.return_value=fixture.calls(('mail_search',{}),('search',dict(kinds=['ddl','diary'])),
                                               ('read',{}),('study',{}))
        started=threading.Event()
        done=threading.Event()
        def block(*args):
            started.set()
            done.wait(5)
            return self.details.return_value
        self.details.side_effect=block
        self.start(share=True,scope=['diary','mail','ddl','canvas','study'])
        self.assertTrue(started.wait(4))
        self.wait('running')
        copy=cm.DATA/'restart'
        copy.mkdir()
        with db() as c:
            dst=sqlite3.connect(copy/'workspace.db')
            c.backup(dst)
            dst.close()
        self.control('cancel')
        done.set()
        self.details.side_effect=None
        cm.DATA=copy
        database.init()
        target=copy/'diary'/day.name
        import shutil
        shutil.copy2(day,target)
        self.assertEqual(self.wait()['state'],'interrupted')
        self.assertEqual(self.j['cursor'],4)
        return target

    def test_recovery_three_of_five(self):
        self.snapshot()
        self.assertEqual(self.control('continue').status_code,403)
        self.assertEqual(self.control('continue',scope=self.j['required']).status_code,200)
        self.assertEqual(self.wait()['state'],'awaiting_confirmation')
        self.assertEqual([s.get('attempts') for s in self.j['steps']],[None,1,1,2,1])
        self.assertEqual(self.model.call_count,1)
        self.assertEqual(self.details.call_count,2)

    def test_recovery_drift(self):
        self.snapshot().write_text('changed')
        self.assertEqual(self.control('continue',scope=self.j['required']).status_code,409)
        self.assertEqual(self.c.delete(self.path).status_code,200)
        database.init()
        self.assertEqual(self.control('continue',scope=self.j['required']).status_code,404)
        self.assertEqual(self.details.call_count,1)

    def test_recovery_cleanup(self):
        self.snapshot()
        self.assertEqual(self.c.post(self.path+'/clear-checkpoints').json(),1)
        self.assertFalse(self.wait()['recoverable'])

    def test_state_migrate(self):
        with db() as c:
            c.execute('ALTER TABLE tasks DROP COLUMN checkpoint')
            c.execute('PRAGMA user_version=1')
            c.execute('CREATE TABLE broken(k REFERENCES tasks(id))')
            c.execute("INSERT INTO broken VALUES('x')")
        with self.assertRaises(RuntimeError):
            database.init()
        self.assertFalse(rows("SELECT * FROM pragma_table_info('tasks') WHERE name='checkpoint'"))
        with db() as c:
            c.execute('DROP TABLE broken')
        database.init()
        database.init()
        self.assertEqual(rows('PRAGMA user_version')[0]['user_version'],2)

    def test_effects_concurrent(self):
        from concurrent.futures import ThreadPoolExecutor
        self.start(mode='study')
        self.wait()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(lambda _:self.confirm(),range(2))),[200,409])
        self.assertEqual(len(rows('SELECT * FROM study_blocks')),1)
        self.assertEqual(len(rows('SELECT * FROM schedule')),2)

    def test_state_submitted(self):
        self.start(mode='study')
        self.wait()
        with db() as c:
            c.execute('UPDATE ddl SET submitted=1')
        self.assertEqual(self.confirm(),409)
        self.assertEqual(self.confirm(),409)
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        self.assertEqual(self.wait()['state'],'partial')

    def test_tools_stop_on_long_hint(self):
        self.details.side_effect=HTTPException(429,headers={'Retry-After':'100'})
        self.start(mode='read')
        self.assertEqual(self.wait()['error'],'rate_limit')
        self.assertEqual(self.details.call_count,1)

    def test_tools_no_blind_retry(self):
        self.details.side_effect=HTTPException(403)
        self.start(mode='read')
        self.assertEqual(self.wait()['error'],'denied')
        self.assertEqual(self.details.call_count,1)
        self.assertFalse(self.j['recoverable'])

    def test_goal_event(self):
        self.model.return_value=fixture.calls(('event',dict(title='x',start='2030-01-02T12:00',end='2030-01-02T13:00')))
        self.start(scope=['event'])
        self.assertEqual(self.wait()['state'],'awaiting_confirmation')
        self.assertEqual(self.j['steps'][-1]['minutes'],60)
        self.assertEqual(self.confirm(),200)
        self.assertEqual(self.turn()['receipt']['minutes'],60)
