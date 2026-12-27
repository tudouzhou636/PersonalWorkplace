"""Offline retrieval benchmark invariants. No live service or user database."""
import unittest
from unittest.mock import patch

import eval_retrieval as bench
from backend import config_manager as cm
from backend.routers import indexes as api


class RetrievalEvaluation(unittest.TestCase):
    def test_frozen_cases(self):
        cases = bench.questions()
        self.assertEqual(len({q['id'] for q in cases}),60)
        self.assertEqual(len({q['q'] for q in cases}),60)
        groups = []
        for split in ('dev','test'):
            part = [q for q in cases if q['split']==split]
            self.assertEqual((len(part),sum(not q['gold'] for q in part)),(30,10))
            self.assertEqual(sum(len(q['gold']) for q in part),30)
            self.assertTrue({'alias','synonym','course','summary','conflict','replaced','account',
                             'term','paused','deleted'} <= {q['tag'] for q in part})
            groups.append({q['course'] for q in part})
        self.assertTrue(groups[0].isdisjoint(groups[1]))

    def test_metrics_count_misses_and_bad_citations(self):
        with bench.fixture(False):
            cases = bench.questions()
            question = cases[0]
            ref = api.rank(bench.query(question,False))['refs'][0]
            no = next(q for q in cases if q['tag']=='paused')
            pair = next(q for q in cases if q['tag']=='conflict')
            one = api.rank(bench.query(pair,False))['refs'][:1]
            data = bench.metrics([(question,[ref],1),(no,[ref],3),(pair,one,2)])
            self.assertEqual(data['recall5'],[2,3])
            self.assertEqual(data['precision'],[2,3])
            self.assertEqual(data['false_positive'],[1,1])
            self.assertEqual(data['failures'],[no['id'],pair['id']])
            self.assertEqual(data['p95_ms'],3)
            self.assertEqual(data['revoked_hits'],[0,1])
            stale = dict(ref,key='DP',rev=1)
            bad = bench.metrics([(no,[stale],1)])
            self.assertEqual(bad['revoked_hits'],[1,1])
            self.assertEqual(bad['precision'],[0,1])

    def test_labels_resolve_and_temp_restores(self):
        old = cm.DATA
        with bench.fixture(False):
            self.assertNotEqual(cm.DATA,old)
            for q in bench.questions():
                for point in q['gold']:
                    source, index = point.split(':')
                    key,rev = source.split('@')
                    loc = api.locate(key,int(rev),int(index)-1)
                    self.assertEqual(loc['course'],q['course'])
                    self.assertEqual(loc['locator'],f'第 {index} 页')
        self.assertEqual(cm.DATA,old)

    def test_one_sort_and_materialize_selected_only(self):
        with bench.fixture(False,100), patch.object(api,'_cite',wraps=api._cite) as cite:
            q = api.Query(q='关系代数',course='数据库')
            result = api.rank(q)
            self.assertEqual(len(result['refs']),5)
            self.assertEqual(cite.call_count,5)
            self.assertEqual(len({r['key'] for r in result['refs']}),5)
            self.assertEqual(result,bench.baseline(q))

    def test_quotas_dedup_budget_and_late_revocation(self):
        with bench.fixture(False):
            q = api.Query(q='重点',course='数据库',term='秋',k=8)
            with bench.sql.db() as c:
                c.execute("UPDATE kb_chunks SET excerpt=? WHERE source='D' AND seq=0",('重点'*800,))
                c.execute("UPDATE kb_chunks SET excerpt=? WHERE source='D' AND seq=1",('重点'*750,))
                c.execute("UPDATE kb_chunks SET excerpt='重点重复' WHERE source='D' AND seq IN (2,3)")
            refs = api.rank(q)['refs']
            self.assertEqual(refs,bench.baseline(q)['refs'])
            self.assertEqual(len({h['excerpt'] for h in refs}),len(refs))
            self.assertGreater(len(refs),2)
            self.assertLessEqual(sum(len(h['excerpt']) for h in refs),3000)
            original = api.locate
            def withdraw(key,rev,seq):
                api.change(key,'pause')
                return original(key,rev,seq)
            with patch.object(api,'locate',withdraw), self.assertRaises(api.HTTPException) as ctx:
                api.rank(q)
            self.assertEqual(ctx.exception.status_code,410)

    def test_all_strategies_obey_revocation_and_filters(self):
        for vectors in (False,True):
            with bench.fixture(vectors):
                if not vectors:
                    bench.build_fts()
                methods = bench.methods(vectors)
                def ask(fn,text,**kw):
                    return fn(api.Query(q=text,course='数据库',term='秋',embedding=vectors,**kw))['refs']
                for name,fn in methods.items():
                    with self.subTest(method=name):
                        self.assertFalse(ask(fn,'时间片轮转'))
                        self.assertFalse(ask(fn,'对象数据库'))
                        self.assertFalse(ask(fn,'空间索引'))
                        self.assertFalse(ask(fn,'缓冲池置换'))
                        self.assertFalse(ask(fn,'两阶段锁协议',source='DL'))
                        self.assertFalse(ask(fn,'两阶段锁协议',first='2099-01-01'))
                        self.assertEqual(ask(fn,'两阶段锁协议')[0]['rev'],2)
                api.revoke('D')
                for fn in methods.values():
                    self.assertFalse(ask(fn,'两阶段锁协议'))
                with self.assertRaises(api.HTTPException) as ctx:
                    api.locate('D',2,0)
                self.assertEqual(ctx.exception.status_code,410)

    def test_offline_and_model_mismatch_preserve_lexical(self):
        with bench.fixture(True):
            q = api.Query(q='脏读现象',course='数据库',term='秋',embedding=True)
            expected = api.rank(q.model_copy(update={'embedding':False}))['refs']
            self.assertTrue(expected)
            with patch.object(bench.ix,'embed',side_effect=ValueError) as embed:
                for fn in bench.methods(True).values():
                    self.assertEqual(fn(q)['refs'],expected)
                embed.reset_mock()
                with bench.sql.db() as c:
                    c.execute("UPDATE kb_sources SET version='2' WHERE id='DL'")
                for fn in bench.methods(True).values():
                    self.assertEqual(fn(q)['refs'],expected)
                embed.assert_not_called()
