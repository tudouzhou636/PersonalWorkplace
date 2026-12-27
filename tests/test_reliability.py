import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from backend import config_manager as cm, database
from backend.agent import runner
from backend.database import db, rows
import test_tasks as fixture
from agent_crash import interrupt


class Reliability(unittest.TestCase):
    setUp = fixture.Tasks.setUp
    start = fixture.Tasks.start
    wait = fixture.Tasks.wait
    control = fixture.Tasks.control
    confirm = fixture.Tasks.confirm
    turn = fixture.Tasks.turn

    def test_timeout_crash_resume(self):
        j = interrupt(self, dict(text='PRIVATE_REQUEST', template=True, attachments=True))
        self.assertEqual((j['state'], j['cursor']), ('interrupted', 3))
        self.assertEqual(self.control('continue').status_code, 403)
        self.assertEqual(self.wait(), j)
        with patch.object(runner, 'execute', wraps=runner.execute) as tool:
            self.assertEqual(self.control('continue', scope=j['required']).status_code, 200)
            end = self.wait()
            self.assertEqual([c.args[0] for c in tool.call_args_list], ['read','study'])
        self.assertEqual(end['state'], 'awaiting_confirmation')
        self.assertEqual([s['attempts'] for s in end['steps']], [1,1,3,1])
        self.assertEqual([s.get('skip_reason') for s in end['steps'][:2]], ['verified']*2)
        read = end['steps'][2]
        self.assertEqual(read['resumes'], 1)
        self.assertEqual(read['last_error'], 'timeout')
        self.assertGreaterEqual(read['phases']['retry_ms'], 450)
        self.assertIn('verify_ms', read['phases'])
        self.assertIn('invoke_ms', read['phases'])
        self.assertEqual([t['state'] for t in end['timeline']],
                         ['queued','running','interrupted','queued','running','awaiting_confirmation'])
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        self.model.assert_not_called()
        self.check_privacy(end)

    def check_privacy(self, task):
        for value in (json.dumps(task), json.dumps(rows('SELECT steps,timeline,error FROM tasks'))):
            for marker in ('PRIVATE_', 'MARK', 'SECRET_', 'REASONING_'):
                self.assertNotIn(marker, value)

    def test_failed_dependency(self):
        reply = fixture.calls(('read', {}), ('study', {}))
        reply.update(content='PRIVATE_MODEL', reasoning_content='REASONING_TRACE')
        self.model.return_value = reply
        self.details.side_effect = RuntimeError('SECRET_KEY')
        self.start(text='PRIVATE_GOAL',scope=['canvas','study'])
        task = self.wait()
        self.assertEqual(task['state'],'failed')
        self.assertEqual(task['steps'][-1]['skip_reason'], 'dependency')
        self.assertIn('invoke_ms',task['steps'][0]['phases'])
        self.check_privacy(task)

    def test_unrecognized_stop_is_private(self):
        with patch.object(runner,'execute',side_effect=runner.Stop('SECRET_TOKEN')):
            self.start(mode='read')
            task = self.wait()
        self.assertEqual(task['error'],'internal')
        self.check_privacy(task)

    def test_bounded_state_history(self):
        self.start(mode='study')
        task = self.wait()
        with db() as c:
            c.executemany('UPDATE tasks SET state=? WHERE id=?',
                          [(state,task['id']) for state in ['paused','running']*34])
        database.init()
        database.init()
        trace = self.wait()['timeline']
        self.assertEqual(len(trace),64)
        self.assertEqual([t['state'] for t in trace[-3:]],['paused','running','interrupted'])
        self.assertTrue(all(set(t)=={'state','at'} and isinstance(t['at'],int) for t in trace))
        self.assertEqual(self.c.post(self.path+'/clear-checkpoints').json(),1)
        self.assertEqual(self.c.post(self.path+'/clear-checkpoints').json(),0)

    def test_concurrent_lost_receipt(self):
        self.start(mode='study')
        task = self.wait()
        self.assertNotIn('receipt',task)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(lambda _:self.confirm(),range(2))),[200,409])
        database.init()
        self.assertEqual(len(rows('SELECT id FROM schedule')),2)
        receipt = self.turn()['receipt']
        self.assertEqual(receipt['ids'], [r['event_id'] for r in rows('SELECT event_id FROM study_blocks')])
        self.assertEqual(self.c.get(self.url+'?cid=other').status_code,404)
        for result in (self.wait(), self.c.get(self.path+'/tasks').json(),
                       self.c.get(self.path+'/history/tasks').json()[0], self.start(mode='study')):
            self.assertEqual(result['receipt'],receipt)
            self.assertEqual([t['state'] for t in result['timeline']][2:], ['awaiting_confirmation',result['state']])
            self.check_privacy(result)
        self.assertEqual(self.c.post(self.path+'/clear-checkpoints').json(),1)
        self.assertEqual(self.wait()['timeline'],[])
        self.assertEqual(self.wait()['receipt'],receipt)

    def test_no_false_confirmation(self):
        self.start(mode='study')
        self.wait()
        self.assertEqual(self.control('replan').status_code,200)
        task = self.wait()
        self.assertNotIn('receipt',task)
        self.assertEqual([t['state'] for t in task['timeline']],['queued','running','awaiting_confirmation'])
        self.assertEqual(self.control('cancel').json()['timeline'][-1]['state'],'cancelled')

    def test_timeline_migration(self):
        self.start(mode='study')
        old = self.wait()
        with db() as c, closing(sqlite3.connect(cm.DATA/'snapshot.db')) as snapshot:
            c.execute('DROP TRIGGER IF EXISTS task_transition')
            c.execute('ALTER TABLE tasks DROP COLUMN timeline')
            c.commit()
            self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            c.backup(snapshot)
        with patch.object(database,'migrate_learning',side_effect=RuntimeError('fault')):
            with self.assertRaisesRegex(RuntimeError,'fault'):
                database.init()
        self.assertFalse(rows("SELECT 1 FROM pragma_table_info('tasks') WHERE name='timeline'"))
        database.init()
        database.init()
        self.assertEqual(self.wait()['timeline'],[])
        self.assertEqual(self.confirm(),200)
        self.assertEqual(self.wait()['timeline'][-1]['state'],self.j['state'])
        self.assertEqual(rows('PRAGMA integrity_check')[0]['integrity_check'],'ok')
        self.assertFalse(rows('PRAGMA foreign_key_check'))
        with closing(sqlite3.connect(cm.DATA/'snapshot.db')) as snapshot, closing(sqlite3.connect(cm.DATA/'downgrade.db')) as old_db:
            snapshot.backup(old_db)
            self.assertEqual(old_db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(old_db.execute('SELECT state FROM tasks').fetchone()[0],old['state'])
            self.assertEqual(old_db.execute('SELECT count(*) FROM schedule').fetchone()[0],1)
            self.assertFalse(old_db.execute("SELECT 1 FROM pragma_table_info('tasks') WHERE name='timeline'").fetchall())
