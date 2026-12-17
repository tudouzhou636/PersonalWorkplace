import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from backend import config_manager as cm
from backend.app import create,secret
from backend.routers import materials,office
from backend.database import db

BASE='https://canvas.example'
KEY=BASE+'/20/31'


def seed_docs():
    cm.write('config.json',dict(canvas_url=BASE,canvas_token='mock'))
    with db() as c:
        c.execute("INSERT INTO ddl VALUES(?,?,?,?,?,0,'',?)",(KEY,'数据结构','课程设计',None,BASE,BASE))


def respond(req):
    if req.url.host=='cdn.example':
        assert 'authorization' not in req.headers
        return httpx.Response(200,content='作业文档测试'.encode())
    assert req.headers.get('authorization')=='Bearer mock'
    path=req.url.path
    if path.endswith('/assignments/31'):
        return httpx.Response(200,json=dict(name='课程设计',points_possible=100,submission_types=['online_upload'],
          description='<p onclick="alert(1)"><strong>实验要求</strong> 请阅读附件，完成报告。</p><script>secret</script><a href="/courses/20/files/42/download">要求.txt</a>'))
    if path.endswith('/files/42'):
        return httpx.Response(200,json={'id':42,'display_name':'要求.txt','url':BASE+'/files/42/download'})
    if path.endswith('/submissions/self'):
        return httpx.Response(200,json=dict(attempt=2,attachments=[dict(id=54,display_name='报告.docx',url=BASE+'/mine')],
                      submission_history=[dict(attempt=1,attachments=[dict(id=55,display_name='初稿.pdf',url=BASE+'/pdf')])]))
    if path=='/mine':
        return httpx.Response(200,content=office.export_doc('# 提交记录'))
    if path=='/pdf':
        return httpx.Response(200,content=(cm.DATA/'ui.pdf').read_bytes())
    if path=='/files/42/download':
        return httpx.Response(302,headers={'location':'https://cdn.example/signed'})
    raise AssertionError(path)


class DocsTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.client=TestClient(create(),headers={'x-workspace':secret})
        seed_docs()

    def test_details_download(self):
        with patch.object(materials,'_client',lambda:httpx.Client(transport=httpx.MockTransport(respond))):
            r=self.client.get('/api/ddl/details',params={'id':KEY})
            self.assertEqual(r.status_code,200)
            self.assertNotIn('onclick',r.text)
            self.assertNotIn('secret',r.text)
            self.assertNotIn('signed',r.text)
            result=r.json()
            self.assertEqual([h['attempt'] for h in result['history']],[2,1])
            url='/api/ddl/materials/'+result['files'][0]['key']
            for _ in range(2):
                path=Path(self.client.post(url+'/download').json()['path'])
                self.assertEqual(path.read_text('utf8'),'作业文档测试')
            self.assertEqual(path.name,'要求 (1).txt')
            mine=result['history'][0]['files'][0]['key']
            self.assertIn('提交记录',self.client.post('/api/ddl/materials/'+mine+'/preview').text)
            cm.write('config.json',dict(canvas_url=BASE,canvas_token='changed'))
            self.assertEqual(self.client.post(url+'/download').status_code,410)

    def test_office(self):
        day='2026-12-17'
        diary='/api/diary/'+day
        office_url='/api/office/'+day
        initial=self.client.get(diary).json()
        initial['body']='# 日记\n\n**正文**'
        entry=self.client.put(diary,json=initial).json()
        original=(cm.DATA/'diary'/f'{day}.md').read_bytes()
        with patch('os.startfile',create=True) as opener:
            resp=self.client.post(office_url+'/open',json={'version':entry['version']})
            target=Path(opener.call_args.args[0])
            self.assertEqual(resp.status_code,200)
            self.assertEqual(office.docx_text(target.read_bytes(),True),initial['body'])
            target.write_bytes(office.export_doc('## WPS 编辑后'))
            change=self.client.get(office_url+'/preview').json()
            self.assertIn('WPS 编辑后',change['body'])
            self.assertEqual(self.client.get(diary).json(),entry)
            payload=dict(version=entry['version'],body=change['body'])
            self.assertTrue(self.client.put(office_url+'/import',json=payload).is_success)
            self.assertEqual(self.client.put(office_url+'/import',json=payload).status_code,409)
            self.assertEqual(next(target.parent.glob('*.md')).read_text('utf8'),initial['body'])
            self.assertEqual(next(target.parent.glob('*.md')).read_bytes(),original)
