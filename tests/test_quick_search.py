"""Ctrl+K uses only bounded local queries and separately authorized knowledge."""
import unittest
from unittest.mock import patch

from backend import config_manager as cm
from backend.database import db, rows
from backend.agent import indexing
from backend.routers import indexes
import test_integration
import test_retrieval
import test_tasks


class QuickSearch(unittest.TestCase):
    wait = test_retrieval.Retrieval.wait
    add = test_retrieval.Retrieval.add
    demo = test_integration.Integration.demo

    def setUp(self):
        test_tasks.Tasks.setUp(self)
        self.addCleanup(self.c.close)
        self.addCleanup(self.wait)
        self.embed = self.enterContext(patch.object(indexing,'embed',side_effect=AssertionError))
        self.enterContext(patch('httpx.HTTPTransport.handle_request',side_effect=AssertionError))
        self.model.side_effect = AssertionError
        self.details.side_effect = AssertionError
        with db() as c:
            c.execute("UPDATE schedule SET title='MARK · 复习'")
            c.execute("INSERT INTO notes VALUES('2030-01-01','笔记 MARK')")
        (cm.DATA/'diary'/'2030-01-01.md').write_text('日记 MARK',encoding='utf8')

    def tearDown(self):
        self.model.assert_not_called()
        self.embed.assert_not_called()
        self.details.assert_not_called()

    def find(self, q='MARK', source='workspace', client=None):
        response = (client or self.c).post('/api/search',json=dict(q=q,source=source))
        self.assertEqual(response.status_code,200)
        return response.json()['refs']

    def kb(self, q='锁协议'):
        response = self.c.post('/api/search/knowledge',json=dict(q=q))
        self.assertEqual(response.status_code,200)
        return response.json()['refs']

    def test_sources_empty_and_no_history(self):
        with patch.object(indexes,'rank',side_effect=AssertionError):
            hits = self.find('  mArk  ')
            self.assertEqual({r['kind'] for r in hits},{'notes','diary','schedule','ddl'})
            for name in ('notes','diary','schedule','ddl','mail'):
                self.assertEqual([r['kind'] for r in self.find(source=name)],[name])
            for name in ('tennis','f1'):
                self.assertEqual(self.find(source=name),[])
            self.assertEqual(self.find('absent'),[])
            self.assertEqual(self.find('锁协议'),[])
        self.assertFalse(rows('SELECT id FROM tasks'))
        self.assertFalse(rows('SELECT id FROM turns'))
        self.assertEqual(len(rows('SELECT id FROM schedule')),1)

    def test_bounds_and_scope(self):
        with db() as c:
            c.executemany("INSERT INTO schedule(title,start,end) VALUES('MARK',?,?)",[(i,i+1) for i in range(1,40)])
        self.assertEqual(len(self.find()),24)
        self.assertIn('diary',[r['kind'] for r in self.find()])
        for bad in [dict(q='  '),dict(q='x'*161),dict(q='x',source='knowledge'),
                    dict(q='x',embedding=True),dict(q='x',source='all'),dict(q='x',share=True)]:
            self.assertEqual(self.c.post('/api/search',json=bad).status_code,422)
        for path in ('/api/search','/api/search/knowledge'):
            self.assertEqual(self.c.post(path,json={'q':'x'},headers={'x-workspace':'wrong'}).status_code,403)
            self.assertEqual(self.c.post(path,json={'q':'x','embedding':True}).status_code,422)
        self.assertEqual(self.c.get('/api/search').status_code,405)
        self.assertEqual(self.c.post('/api/search',json={'q':'MARK'},headers={'host':'example.invalid'}).status_code,403)

    def test_knowledge_revocation_and_version(self):
        key = self.add('锁协议 PRIVATE_EXCERPT',course='数据库')
        self.assertEqual(self.find('锁协议'),[])
        ref, = self.kb()
        self.assertEqual(ref['key'],key)
        self.assertEqual(set(ref),{'kind','key','rev','seq','name','course','locator'})
        old = f"/api/indexes/{key}/{ref['rev']}/{ref['seq']}"
        self.assertIn('PRIVATE_EXCERPT',self.c.get(old).json()['excerpt'])
        self.c.post('/api/indexes/'+key+'/pause').raise_for_status()
        self.assertEqual(self.kb(),[])
        self.assertEqual(self.c.get(old).status_code,410)
        self.c.post('/api/indexes/'+key+'/enable').raise_for_status()
        self.wait()
        new, = self.kb()
        self.assertGreater(new['rev'],ref['rev'])
        self.assertEqual(self.c.get(old).status_code,410)
        self.c.delete('/api/indexes/'+key).raise_for_status()
        self.assertEqual(self.kb(),[])
        self.assertEqual(self.c.get(f"/api/indexes/{key}/{new['rev']}/{new['seq']}").status_code,410)

    def test_knowledge_owner_change(self):
        key = self.add('锁协议')
        with db() as c:
            c.execute("UPDATE kb_sources SET origin=(SELECT id FROM ddl LIMIT 1),owner=X'00' WHERE id=?",(key,))
        self.assertEqual(self.kb(),[])

    def test_demo_isolation(self):
        self.add('PRIVATE_MARK')
        demo = self.demo()
        self.assertEqual(self.find(client=demo),[])
        self.assertEqual({r['kind'] for r in self.find('实验',client=demo)},{'ddl','schedule'})
        for name in ('diary','notes','mail','tennis','f1'):
            self.assertEqual(demo.post('/api/search',json=dict(q='MARK',source=name)).status_code,403)
        self.assertEqual(demo.post('/api/search/knowledge',json=dict(q='PRIVATE_MARK')).json()['refs'],[])
        self.assertTrue(demo.post('/api/search/knowledge',json=dict(q='锁协议')).json()['refs'])
        self.assertTrue(self.find(source='diary'))
