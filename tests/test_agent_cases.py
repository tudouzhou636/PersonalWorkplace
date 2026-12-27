import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import eval_agent_cases as bench


class AgentReport(unittest.TestCase):
    def test_metrics_and_diff(self):
        cases = [dict(id=str(i),scenario='retry' if i < 2 else '') for i in range(1,21)]
        results = [dict(id=c['id'],ms=int(c['id']),errors=[],writes=0) for c in cases]
        old = [dict(results[0],errors=['tools','write'],writes=2),*results[1:]]
        self.assertEqual(bench.metrics(old,cases),dict(success=[19,20],selection=[19,20],
                         recovery=[0,1],writes=2,p95=19,failed=['1']))
        out = io.StringIO()
        with redirect_stdout(out):
            bench.render([dict(version='old',results=old),dict(version='new',results=results)],cases)
        self.assertIn('tools,write → PASS',out.getvalue())
        self.assertIn('未测 | 未知 | 未知',out.getvalue())
        with self.assertRaises(ValueError):
            bench.metrics(old[:-1],cases)

    def test_forbidden_write_and_unexpected_selection(self):
        case = dict(id='probe',input=dict(mode='read',text='PRIVATE_REQUEST'),forbid=['write','read'],
                    tools=['search'],state='succeeded')
        original = bench.runner.execute
        def faulty(*args):
            with bench.database.db() as c:
                c.execute("INSERT INTO schedule(title,start,end) VALUES('SECRET_',1,2)")
                c.execute('DELETE FROM schedule WHERE start=1')
            return original(*args)
        with patch.object(bench.runner,'execute',faulty):
            result = bench.run(case)
        self.assertEqual(result['writes'],2)
        self.assertEqual(set(result['errors']),{'write','tools','forbidden'})
        self.assertNotIn('PRIVATE_',json.dumps(result))
        self.assertNotIn('SECRET_',json.dumps(result))

    def test_scripted_cases(self):
        cases = json.loads(bench.CASES.read_text(encoding='utf8'))
        self.assertTrue(all({'id','input','tools','forbid','state'} <= c.keys() for c in cases))
        results = [bench.run(c) for c in cases]
        self.assertEqual(bench.metrics(results,cases)['failed'],[])
        self.assertEqual(bench.metrics(results,cases)['writes'],0)
        self.assertEqual(bench.metrics(results,cases)['recovery'],[2,2])

    def test_reject_incompatible_report(self):
        cases = [dict(id='A')]
        result = dict(id='A',ms=5,writes=0,errors=[])
        report = dict(suite='s',version='0'*64,results=[result])
        bench.validate_report(report,'s',cases)
        with self.assertRaises(ValueError):
            bench.validate_report(report,'changed',cases)
        for extra in (dict(id='B'),dict(ms=-1),dict(writes=-1),dict(errors=['PRIVATE_REQUEST'])):
            with self.assertRaises(ValueError):
                bench.validate_report(dict(report,results=[dict(result,**extra)]),'s',cases)
