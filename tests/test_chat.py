import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import config_manager as cm
from backend.app import create,secret
from backend.database import db,now,midnight,rows
from backend.routers import chat
from backend.agent.library import search,Search,parse_file
from backend.routers.office import export_doc,docx_text


def seed():
    cm.write('config.json',dict(llm_key='mock',canvas_token='mock'))
    base=cm.config().canvas_url
    start=midnight(now().date()+timedelta(days=1))
    with db() as c:
        for i,title in enumerate(['实验报告','课程设计']):
            c.execute("INSERT INTO ddl VALUES(?,?,?,?,?,0,'',?)",(base+'/10/'+str(i+1),'数据结构',title,start+86400*(i+1),base,base))
        c.execute("INSERT INTO schedule(id,title,start,end,category,reminder,done) VALUES(1,'实验组会',?,?,'学业',15,0)",(start+36000,start+39600))
        c.execute("INSERT INTO notes VALUES(?,?)",(str(now().date()),'实验记录 alpha'))
    (cm.DATA/'diary'/f'{now().date()}.md').write_text('实验日记 private-test',encoding='utf8')


def mock_call(name,**args):
    return dict(tool_calls=[dict(function=dict(name=name,arguments=json.dumps(args)))])


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.c=TestClient(create(),headers={'x-workspace':secret})
        seed()
        self.path='/api/chat/'+self.c.post('/api/chat').json()['id']

    def send(self,text='测试',**kw):
        r=self.c.post(self.path,json=dict(text=text,**kw))
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_response_preferences(self):
        url='/api/chat/preferences'
        defaults=self.c.get(url).json()
        self.assertEqual(defaults['length'],'适中')
        prefs=dict(length='详细',language='English',tone='专业',layout='先说结论',custom='给出一个具体例子')
        self.assertEqual(self.c.put(url,json=prefs).json(),prefs)
        self.assertEqual(self.c.put(url,json=dict(prefs,length='bad')).status_code,422)
        self.assertEqual(self.c.put(url,json=dict(prefs,custom='x'*801)).status_code,422)
        self.assertEqual(self.c.get(url).json(),prefs)
        with patch.object(chat,'complete',return_value=dict(content='Reply')) as model:
            self.send('第一问')
            first=model.call_args.args[1][0]['content']
            self.path='/api/chat/'+self.c.post('/api/chat').json()['id']
            result=self.send('检索',mode='search',options=dict(keyword='实验'))
            self.assertEqual(model.call_count,1)
            self.send('解释',mode='explain',options={'turn':result['id']},share=True)
            summary=model.call_args.args[1][0]['content']
            for value in prefs.values():
                self.assertIn(value,first)
                self.assertIn(value,summary)
            self.c.put(url,json=defaults)
            self.send('另一个问题')
            self.assertNotIn(prefs['custom'],model.call_args.args[1][0]['content'])

    def test_conversation_and_bound(self):
        with patch.object(chat,'complete',return_value={'content':'回复'}) as model:
            for i in range(10):
                self.send('第'+str(i)+'次')
            msgs=model.call_args.args[1]
            self.assertEqual(len(msgs),18)
            self.assertEqual(msgs[1]['content'],'第1次')
            old=self.path
            self.path='/api/chat/'+self.c.post('/api/chat').json()['id']
            self.send('新会话')
            self.assertEqual(len(model.call_args.args[1]),2)
            self.assertEqual(len(self.c.get(old).json()['turns']),10)
            self.c.delete(old)
            self.assertEqual(self.c.get(old).status_code,404)
        records=[dict(local=False,question='x'*2200,answer='y'*4000) for _ in range(10)]
        self.assertLessEqual(sum(len(m['content']) for m in chat.history(records,False)),12000)

    def test_retrieval_privacy(self):
        with patch.object(chat,'complete',side_effect=[mock_call('search',keyword='实验'),{'content':'好'}]) as model:
            results=self.send('搜实验')
            self.assertEqual({x['kind'] for x in results['refs']},{'ddl','schedule','diary','notes'})
            self.send('先这样')
            self.assertNotIn('private-test',str(model.call_args_list))
        with patch.object(chat,'complete',return_value=dict(content='摘要')) as model:
            response=self.send('总结',mode='explain',share=True,options={'turn':results['id']})
            self.assertIn('private-test',str(model.call_args_list))
            self.assertEqual(response['answer'],'摘要')

    def test_plan_and_conflicts(self):
        day=now().date()+timedelta(days=1)
        r=self.send(mode='study',options=dict(first_day=str(day),days=2,daily=180))
        self.assertEqual(sum(e['end']-e['start'] for e in r['plan']),240*60)
        self.assertEqual(len(rows('select * from schedule')),1)
        occupied=rows('select * from schedule')[0]
        for e in r['plan']:
            self.assertEqual(e['reminder'],-1)
            self.assertLessEqual(e['end'],e['due']-1800)
            self.assertTrue(e['end']<=occupied['start']-600 or e['start']>=occupied['end']+600)
        url=self.path+'/'+str(r['id'])+'/confirm'
        e=r['plan'][1]
        with db() as c:
            c.execute("INSERT INTO schedule(id,title,start,end,category,reminder,done) VALUES(2,'插入',?,?,'个人',15,0)",(e['start'],e['end']))
        self.assertEqual(self.c.post(url,json=dict(indexes=[0,1])).status_code,409)
        self.assertEqual(len(rows('select * from schedule')),2)
        self.assertEqual(self.c.post(url,json=dict(indexes=[0])).status_code,200)
        self.assertEqual(self.c.post(url,json=dict(indexes=[0])).status_code,409)
        self.assertEqual(len(rows('select * from schedule')),3)

    def test_fragmented_plan_and_confirmation(self):
        from backend.agent import study
        from datetime import datetime
        clock=datetime(2027,3,1,8,tzinfo=study.TZ)
        self.enterContext(patch.object(study,'now',return_value=clock))
        start=midnight(clock.date())
        with db() as c:
            c.execute("UPDATE ddl SET due=CASE title WHEN '实验报告' THEN ? ELSE ? END",
                      (start+12*3600,start+12*3600+1800))
            c.execute('UPDATE schedule SET start=?,end=?',(start+595*60,start+630*60))
        opts=dict(days=1,stop_at='11:10',daily=75,workload={'实验报告':30,'课程设计':45})
        draft=self.send(mode='study',options=opts)
        self.assertEqual([(e['start']-start,e['end']-start) for e in draft['plan']],
                         [(540*60,585*60),(640*60,670*60)])
        self.assertEqual(rows('SELECT id FROM schedule'),[dict(id=1)])
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        url=self.path+'/'+str(draft['id'])+'/confirm'
        with db() as c:
            c.execute("INSERT INTO schedule(title,start,end) VALUES('临时会议',?,?)",(start+645*60,start+660*60))
        self.assertEqual(self.c.post(url,json=dict(indexes=[0,1])).status_code,409)
        self.assertFalse(rows('SELECT * FROM study_blocks'))
        self.assertEqual(len(rows('SELECT id FROM schedule')),2)
        # A new, non-overlapping block also invalidates the full daily budget.
        with db() as c:
            c.execute('UPDATE schedule SET start=?,end=? WHERE id=2',(start+7*3600,start+7*3600+900))
            c.execute("INSERT INTO study_blocks VALUES(2,'other')")
        self.assertEqual(self.c.post(url,json=dict(indexes=[0,1])).status_code,409)
        self.assertEqual(len(rows('SELECT id FROM schedule')),2)
        self.assertEqual(self.c.post(url,json=dict(indexes=[0])).status_code,200)
        self.assertEqual(self.c.post(url,json=dict(indexes=[0])).status_code,409)
        self.assertEqual(len(rows('SELECT * FROM study_blocks')),2)

    def test_deadlines(self):
        with db() as c:
            c.execute('UPDATE ddl SET due=?',(midnight(now().date()),))
        r=self.send(mode='study')
        self.assertFalse(r['plan'])
        self.assertIn('2 项已过期',r['answer'])

    def test_canvas_follow_up(self):
        from backend.routers import materials
        from fastapi.responses import Response
        data=dict(title='实验报告',course='数据结构',html='<p>按要求完成</p>',due=None,extensions=['docx'],files=[dict(name='要求.docx',key='dummy')])
        with patch.object(materials,'details',return_value=data),patch.object(materials,'material',return_value=Response('附件材料')):
            one=self.send(mode='read',options={'keyword':'实验报告'})
            self.assertIn('附件材料',one['answer'])
            two=self.send(mode='read')
            self.assertEqual(one['assignment'],two['assignment'])

    def test_create_is_proposal(self):
        with patch.object(chat,'complete',return_value=mock_call('event',title='开会',location='东中院',start='2030-01-02T10:00',end='2030-01-02T11:00')):
            r=self.send('添加会议')
        self.assertEqual(len(r['plan']),1)
        self.assertEqual(len(rows('select * from schedule')),1)
        url=self.path+'/'+str(r['id'])+'/confirm'
        self.assertEqual(self.c.post(url,json=dict(indexes=[0])).status_code,200)
        self.assertEqual(rows("SELECT location,reminder FROM schedule WHERE title='开会'"),
                         [dict(location='东中院',reminder=-1)])
