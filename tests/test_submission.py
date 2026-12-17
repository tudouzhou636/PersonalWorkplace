import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient

from backend import config_manager as cm
from backend.app import create,secret
from backend.database import db,rows,now,stamp
from backend.fetchers import submissions


class CanvasStub:
    base='https://canvas.example'
    key=base+'/10/21'
    path='/api/v1/courses/10/assignments/21'

    def __init__(self):
        self.assignment=dict(id=21,course_id=10,name='实验报告',submission_types=['online_upload'],
                            allowed_extensions=['pdf','zip'],allowed_attempts=2,
                            submission={'attempt':0,'user_id':3})
        self.tickets=[]
        self.posts=[]
        self.receipt={}
        self.mode='normal'

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.respond))

    def respond(self,r):
        path=r.url.path
        if r.url.host=='store.example':
            assert 'authorization' not in r.headers
            body=r.read()
            assert body.index(b'name="signature"')<body.index(b'name="file"')
            assert b'signed-value' in body
            assert b'file-bytes' in body
            if self.mode=='redirect':
                return httpx.Response(302,headers={'location':'https://other.example/final'})
            if self.mode=='direct':
                return httpx.Response(201,json={'id':len(self.tickets)})
            return httpx.Response(302,headers={'location':self.base+'/api/v1/files/'+str(len(self.tickets))})
        assert r.url.host=='canvas.example'
        assert r.headers['authorization']=='Bearer demo'
        if r.method=='GET':
            if path==self.path:
                return httpx.Response(200,json=self.assignment)
            if path==self.path+'/submissions/self':
                return httpx.Response(200,json=self.receipt)
            if path.startswith('/api/v1/files/'):
                return httpx.Response(200,json={'id':path.rsplit('/',1)[1]})
        if path==self.path+'/submissions/self/files':
            self.tickets.append(parse_qs(r.read().decode())['name'][0])
            return httpx.Response(200,json=dict(upload_url='https://store.example/send',
                                                upload_params={'signature':'signed-value'}))
        if path==self.path+'/submissions':
            payload=parse_qs(r.read().decode())
            self.posts.append(payload)
            if self.mode=='timeout':
                raise httpx.ReadTimeout('private')
            if self.mode=='refused':
                return httpx.Response(422,json={'error':'secret'})
            self.receipt=dict(assignment_id=21,attempt=1,submission_type='online_upload',
                              submitted_at='2026-12-17T12:00:00Z',
                              attachments=[{'id':x} for x in payload['submission[file_ids][]']])
            self.assignment['submission']=self.receipt
            if self.mode=='bad':
                self.receipt['attachments']=[]
            return httpx.Response(201,json={} if self.mode=='direct' else self.receipt)
        raise AssertionError(path)


def seed(fake):
    cm.write('config.json',dict(canvas_url=fake.base,canvas_token='demo',follows=['Sinner']))
    t=stamp(now())+3600
    with db() as c:
        c.execute("INSERT INTO ddl VALUES (?,?,?,?,?,0,'',?)",
                  (fake.key,'计算机系统','实验报告',t,fake.base+'/courses/10/assignments/21',fake.base))
        c.execute("INSERT INTO tennis_matches(match_id,start_timestamp,status,search_text) VALUES('t',?,'Scheduled','sinner')",(t,))
        c.execute("INSERT INTO f1 VALUES ('1',2026,'GP','正赛',?)",(t,))


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.client=TestClient(create(),headers={'x-workspace':secret})
        self.fake=CanvasStub()
        seed(self.fake)
        stub=patch.object(submissions,'_client',self.fake.client)
        stub.start()
        self.addCleanup(stub.stop)

    def info(self):
        return self.client.get('/api/ddl/submission',params={'id':self.fake.key}).json()

    def submit(self,names,version=None):
        return self.client.post('/api/ddl/submit',data=dict(id=self.fake.key,version=version or self.info()['version']),
                                files=[('files',(name,b'file-bytes')) for name in names])

    def test_timeline_and_two_files(self):
        self.assertEqual([x['kind'] for x in self.client.get('/api/dashboard').json()['items']],['ddl'])
        version=self.info()['version']
        self.assertEqual(self.fake.tickets,[])
        result=self.submit(['报告.pdf','code.zip'],version)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['count'],2)
        self.assertEqual(self.fake.tickets,['报告.pdf','code.zip'])
        self.assertEqual(self.fake.posts,[{'submission[submission_type]':['online_upload'],'submission[file_ids][]':['1','2']}])
        self.assertTrue(rows('SELECT submitted FROM ddl')[0]['submitted'])
        self.assertEqual(self.client.get('/api/dashboard').json()['items'],[])
        self.assertEqual(self.submit(['again.pdf'],version).status_code,409)
        self.assertEqual(len(self.fake.posts),1)

    def test_invalid_files_and_attempts(self):
        for names in [['a.pdf','x.exe'],['a.pdf','A.PDF'],['../a.pdf']]:
            self.assertEqual(self.submit(names).status_code,400)
        for change in [dict(locked_for_user=True),dict(allowed_attempts=0),dict(submission_types=['online_quiz'])]:
            with patch.dict(self.fake.assignment,change):
                self.assertTrue(self.info()['reason'])
                self.assertEqual(self.submit(['a.pdf']).status_code,409)
        self.assertEqual(self.fake.tickets,[])

    def test_direct_upload_and_receipt_lookup(self):
        self.fake.mode='direct'
        self.assertEqual(self.submit(['a.pdf']).status_code,200)
        self.assertEqual(self.info()['remaining'],1)

    def test_failures_no_false_success(self):
        for mode in ['redirect','refused','timeout','bad']:
            self.fake.mode=mode
            r=self.submit(['a.pdf'])
            self.assertGreaterEqual(r.status_code,400)
            self.assertNotIn('secret',r.text)
            self.assertFalse(rows('SELECT submitted FROM ddl')[0]['submitted'])
        self.assertEqual(len(self.fake.posts),3)
