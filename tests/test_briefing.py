import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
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
