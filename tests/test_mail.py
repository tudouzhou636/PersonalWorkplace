import json
import ssl
import tempfile
import unittest
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import config_manager as cm
from backend.app import create,secret
from backend.database import db,rows,now
from backend.fetchers import mail
from backend.routers import chat


class Inbox:
    commands=[]
    seen=False
    epoch=44
    example=[
        ('图书馆','阅读周活动预告','本周开放自习室预约，欢迎参加阅读活动。'),
        ('教务处','重要通知 · 考试安排','考试地点调整至东中院，请查看最新安排。'),
        ('课程助教','请提交实验报告','各位同学好，请于本周五 17:00 前提交实验报告。请在课程平台上传 PDF 文档。'),
    ]

    def __init__(self,host,port,ssl_context,timeout):
        assert ssl_context.check_hostname and ssl_context.verify_mode==ssl.CERT_REQUIRED
        assert host in mail.HOSTS.values() and port==993
        self.host=host
        self.capabilities=('IMAP4REV1',)

    def login(self,user,password):
        assert password=='demo-pass'
        if user.startswith('reject'):
            raise mail.imaplib.IMAP4.error('secret server response demo-pass')

    def select(self,name,readonly):
        assert name=='INBOX' and readonly is True
        return 'OK',[b'3']

    def response(self,name):
        assert name=='UIDVALIDITY'
        return name,[str(self.epoch).encode()]

    def uid(self,cmd,ids,fields):
        self.commands.append((cmd,fields))
        if cmd=='SEARCH':
            return 'OK',[b'1 2 3']
        assert cmd=='FETCH'
        assert fields=='(UID FLAGS)' or 'BODY.PEEK[]' in fields
        result=[]
        for n in map(int,ids.split(',')):
            flags=b'\\Seen' if n==1 or self.seen else b''
            meta=b'1 (UID '+str(n).encode()+b' FLAGS ('+flags+b')'
            if 'PEEK' not in fields:
                result.append(meta+b')')
                continue
            sender,subject,body=self.example[n-1]
            if self.host=='imap.qq.com':
                sender,subject,body=[
                    ('读书会','周末书单','本周书单已更新。'),
                    ('研讨会会务组','会议通知 · 冬季研讨会','本次会议将于下周一上午举行。'),
                    ('项目组','请确认下周讨论时间','请在本周五前回复是否能参加下周的讨论会。')
                ][n-1]
            msg=EmailMessage()
            msg['From']=sender+' <group@example.org>'
            msg['Subject']=subject
            msg['Date']='Tue, 01 Jan 2019 12:00:00 +0800'
            msg.set_content('<script>alert(1)</script><p>'+body+'</p><img src="https://example.org/t.gif">',subtype='html')
            if self.host=='mail.sjtu.edu.cn' and n==3:
                msg.add_attachment('课程资料示例'.encode(),maintype='text',subtype='plain',filename='课程资料.txt')
            dt=now()-timedelta(days=int(n==1))
            date=dt.strftime('%d-%b-%Y 09:0'+str(n)+':00 +0800')
            if self.host=='mail.sjtu.edu.cn':
                result.append((meta.split(b' FLAGS')[0]+b' INTERNALDATE "'+date.encode()+b'" BODY[]<0> {999}',msg.as_bytes()))
                result.append(b' FLAGS ('+flags+b'))')
            else:
                result.append((meta+b' INTERNALDATE "'+date.encode()+b'" BODY[]<0> {999}',msg.as_bytes()))
                result.append(b')')
        return 'OK',result

    def logout(self):
        pass


class WritableInbox(Inbox):
    stores=[]
    deny=False
    missing=False
    writable=True
    unseen=b'2 3 501'
    omit=set()

    def select(self,name,readonly):
        self.readonly=readonly
        assert name=='INBOX'
        return 'OK',[b'3']

    def response(self,name):
        if name=='PERMANENTFLAGS':
            return name,[b'(\\Seen \\Flagged)' if self.writable else b'(\\Flagged)']
        return super().response(name)

    def uid(self,cmd,ids,fields,*args):
        if cmd=='SEARCH' and fields=='UNSEEN':
            assert self.readonly
            return 'OK',[self.unseen]
        if cmd=='STORE':
            assert not self.readonly
            self.stores.append((self.host,ids,fields,args))
            if self.deny:
                return 'NO',[b'private error']
            if self.missing:
                return 'OK',[None]
            self.updated=(ids,fields=='+FLAGS.SILENT')
            return 'OK',[None]
        if not self.readonly:
            assert cmd=='FETCH' and fields=='(UID FLAGS)'
            if self.missing:
                return 'OK',[None]
            assert self.updated[0]==ids
            flags=b'\\Seen \\Flagged' if self.updated[1] else b'\\Flagged'
            return 'OK',[b'1 (UID '+uid.encode()+b' FLAGS ('+flags+b'))'
                         for uid in ids.split(',') if int(uid) not in self.omit]
        return super().uid(cmd,ids,fields)


class MailTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,cm,'DATA',cm.DATA)
        cm.DATA=Path(tmp.name)
        self.c=TestClient(create(),headers={'x-workspace':secret})
        self.mock=patch.object(mail.imaplib,'IMAP4_SSL',Inbox)
        self.mock.start()
        self.addCleanup(self.mock.stop)
        Inbox.seen=False
        Inbox.epoch=44
        Inbox.commands.clear()
        WritableInbox.stores.clear()

    def login(self,address='course@sjtu.edu.cn'):
        return self.c.post('/api/mail/accounts',json=dict(address=address,password='demo-pass'))

    def refresh(self):
        data=self.c.post('/api/mail/sync').json()
        self.assertTrue(all(a['synced'] and not a['error'] for a in data['accounts']),data)

    def test_multiple_readonly(self):
        for address in ['a@qq.com','course@sjtu.edu.cn','b@gmail.com']:
            self.assertEqual(self.login(address).status_code,200)
        self.refresh()
        self.assertEqual(self.c.get('/api/mail/messages?folder=unread').json()['total'],6)
        self.assertEqual(self.c.get('/api/mail/messages?account=1&folder=today').json()['total'],2)
        self.assertEqual(self.c.get('/api/mail/messages?folder=todo').json()['total'],3)
        id=self.c.get('/api/mail/messages?account=1&folder=todo').json()['items'][0]['id']
        path=f'/api/mail/messages/{id}'
        before=len(Inbox.commands)
        item=self.c.get(path).json()
        self.assertIn('讨论会',item['body'])
        self.assertNotIn('alert',item['body'])
        self.assertNotIn('t.gif',item['body'])
        self.assertTrue(self.c.put(path,json=dict(field='done',value=True)).json()['unread'])
        self.assertEqual(len(Inbox.commands),before)
        Inbox.seen=True
        self.refresh()
        self.assertFalse(self.c.get(path).json()['unread'])
        self.assertTrue(self.c.get(path).json()['done'])
        self.assertEqual(self.c.get('/api/mail/messages').json()['total'],9)
        self.c.delete('/api/mail/accounts/1')
        self.assertEqual(self.c.get(path).status_code,404)
        self.assertEqual(self.c.get('/api/mail/messages').json()['total'],6)

    def test_local_read_persists_and_tracks_server_after_convergence(self):
        self.login()
        self.refresh()
        item=self.c.get('/api/mail/messages?folder=unread').json()['items'][0]
        path=f"/api/mail/messages/{item['id']}/read"
        before=len(Inbox.commands)
        changed=self.c.put(path,json=dict(scope='local',read=True)).json()
        self.assertEqual((changed['unread'],changed['server_unread']),(0,1))
        self.assertEqual(len(Inbox.commands),before)
        create()
        self.refresh()
        self.assertEqual(self.c.get('/api/mail/accounts').json()['accounts'][0]['unread'],1)
        self.assertEqual(self.c.get('/api/mail/messages?folder=unread').json()['total'],1)
        self.assertEqual(self.c.get('/api/mail/messages?folder=server_unread').json()['total'],2)
        Inbox.seen=True
        self.refresh()
        self.assertEqual(rows('SELECT local_unread FROM mail_messages WHERE id=?',(item['id'],))[0]['local_unread'],None)
        Inbox.seen=False
        self.refresh()
        self.assertEqual(self.c.get('/api/mail/messages?folder=unread').json()['total'],2)

    def test_remote_changes_one_uid_and_can_reverse(self):
        self.login()
        self.login('other@qq.com')
        self.refresh()
        key=rows('SELECT id FROM mail_messages WHERE account=1 AND uid=3')[0]['id']
        path=f'/api/mail/messages/{key}/read'
        self.c.put(path,json=dict(scope='local',read=True)).raise_for_status()
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox):
            for read in [True,False]:
                item=self.c.put(path,json=dict(scope='server',read=read)).json()
                self.assertEqual((item['unread'],item['server_unread']),(int(not read),int(not read)))
                self.assertTrue(item['todo'])
                self.assertEqual(self.c.get('/api/mail/messages?folder=unread&account=2').json()['total'],2)
        self.assertEqual(WritableInbox.stores,[
            ('mail.sjtu.edu.cn','3','+FLAGS.SILENT',(r'(\Seen)',)),
            ('mail.sjtu.edu.cn','3','-FLAGS.SILENT',(r'(\Seen)',))])

    def test_server_mark_fails_closed(self):
        self.login()
        self.refresh()
        key=rows('SELECT id FROM mail_messages WHERE uid=3')[0]['id']
        path=f'/api/mail/messages/{key}'
        self.c.put(path+'/read',json=dict(scope='local',read=True)).raise_for_status()
        def change():
            return self.c.put(path+'/read',json=dict(scope='server',read=True))
        self.assertEqual(self.c.put(path+'/read',json=dict(read=True)).status_code,422)
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox):
            with mail.guard:
                self.assertEqual(change().status_code,409)
            with patch.object(WritableInbox,'epoch',45):
                self.assertEqual(change().status_code,409)
            with patch.object(WritableInbox,'writable',False):
                self.assertEqual(change().status_code,403)
            self.assertFalse(WritableInbox.stores)
            with patch.object(WritableInbox,'deny',True):
                r=change()
                self.assertEqual(r.status_code,403)
                self.assertNotIn('private error',r.text)
            with patch.object(WritableInbox,'missing',True):
                self.assertEqual(change().status_code,409)
        item=self.c.get(path).json()
        self.assertEqual((item['unread'],item['server_unread']),(0,1))

    def batch_preview(self,scope='local',target='matching',**kwargs):
        result=self.c.post('/api/mail/read-batch/preview',json=dict(scope=scope,target=target,**kwargs))
        result.raise_for_status()
        return result.json()

    def batch_apply(self,plan):
        return self.c.post('/api/mail/read-batch/confirm/'+plan['token'])

    def test_batch_local_all_pages_scope_and_snapshot(self):
        self.login()
        self.login('other@qq.com')
        self.refresh()
        with db() as c:
            c.executemany("INSERT INTO mail_messages(account,validity,uid,subject,sender,body,unread) VALUES(1,44,?,'材料','A','B',1)",
                          [(uid,) for uid in range(10,85)])
        before=len(Inbox.commands)
        self.assertEqual(len(self.c.get('/api/mail/messages?account=1').json()['items']),60)
        plan=self.batch_preview(account=1,q='材料')
        self.assertEqual(plan['total'],75)
        with db() as c:
            c.execute("INSERT INTO mail_messages(account,validity,uid,subject,sender,body,unread) VALUES(1,44,90,'材料','A','B',1)")
        self.assertEqual(self.batch_apply(plan).json()['total'],75)
        self.assertEqual(self.batch_apply(plan).status_code,409)
        self.assertEqual(self.batch_preview(account=1)['total'],3)
        all_plan=self.batch_preview()
        self.assertEqual(all_plan['total'],5)
        self.assertEqual(self.batch_apply(all_plan).json()['total'],5)
        self.assertEqual(self.batch_preview()['total'],0)
        self.assertEqual(self.c.get('/api/mail/messages?folder=server_unread').json()['total'],80)
        self.assertEqual(len(Inbox.commands),before)

    def test_batch_selected_filtered_and_missing_ids(self):
        self.login()
        self.login('other@qq.com')
        self.refresh()
        ids=[r['id'] for r in rows('SELECT id FROM mail_messages WHERE unread=1')]
        self.assertEqual(self.c.post('/api/mail/read-batch/preview',
                         json=dict(scope='server',target='selected',ids=[])).status_code,422)
        plan=self.batch_preview('local','selected',account=1,ids=ids+ids+[999],folder='todo')
        self.assertEqual(plan['total'],1)
        self.assertEqual(self.batch_apply(plan).json()['total'],1)
        self.assertEqual(self.batch_preview()['total'],3)
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox):
            plan=self.batch_preview('server','selected',ids=ids)
            self.assertEqual(plan['total'],4)
            self.assertFalse(WritableInbox.stores)
            with mail.guard:
                self.assertEqual(self.batch_apply(plan).status_code,409)
            self.assertEqual(self.batch_apply(plan).json()['total'],4)
        self.assertEqual({x[0] for x in WritableInbox.stores},{'imap.qq.com','mail.sjtu.edu.cn'})
        self.assertTrue(all(x[1:]==('2,3','+FLAGS.SILENT',(r'(\Seen)',)) for x in WritableInbox.stores))
        self.assertEqual(self.batch_preview()['total'],0)

    def test_batch_server_includes_uncached_but_not_new_arrivals(self):
        self.login()
        self.refresh()
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox):
            plan=self.batch_preview('server')
            self.assertEqual(plan['total'],3)
            self.assertFalse(WritableInbox.stores)
            with patch.object(WritableInbox,'unseen',b'2 3 501 502'),patch.object(WritableInbox,'omit',{2}):
                result=self.batch_apply(plan).json()
        self.assertEqual((result['total'],result['failed']),(2,1))
        self.assertEqual(WritableInbox.stores[0][1],'2,3,501')
        self.assertEqual(rows('SELECT uid FROM mail_messages WHERE unread=1'),[dict(uid=2)])

    def test_batch_server_chunking_and_reject_changed_mailbox(self):
        self.login()
        self.refresh()
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox),patch.object(
                WritableInbox,'unseen',' '.join(map(str,range(2,405))).encode()):
            plan=self.batch_preview('server')
            with patch.object(WritableInbox,'epoch',55):
                self.assertEqual(self.batch_apply(plan).json()['failed'],403)
            self.assertFalse(WritableInbox.stores)
            self.assertEqual(self.batch_apply(self.batch_preview('server')).json()['total'],403)
        self.assertEqual([len(x[1].split(',')) for x in WritableInbox.stores],[200,200,3])

    def test_second_batch_failure(self):
        self.login()
        self.refresh()
        class FailLast(WritableInbox):
            unseen=' '.join(map(str,range(2,203))).encode()
            def uid(self,cmd,ids,fields,*args):
                if cmd=='STORE' and ids=='202':
                    self.deny=True
                return super().uid(cmd,ids,fields,*args)
        with patch.object(mail.imaplib,'IMAP4_SSL',FailLast):
            plan=self.batch_preview('server')
            result=self.batch_apply(plan).json()
            self.assertEqual(result['failed'],1)
            self.assertEqual(result['total'],200)
            self.assertEqual([len(x[1].split(',')) for x in WritableInbox.stores],[200,1])
            self.assertEqual(self.batch_apply(plan).status_code,409)

    def test_batch_preview_expiry_and_partial_account_error(self):
        self.login()
        self.login('other@qq.com')
        self.refresh()
        with patch.object(mail.imaplib,'IMAP4_SSL',WritableInbox):
            expired=self.batch_preview('server')
            from backend.routers import mail as routes
            with patch.object(routes.time,'monotonic',return_value=routes.time.monotonic()+301):
                self.assertEqual(self.batch_apply(expired).status_code,409)
            self.assertFalse(WritableInbox.stores)
            with patch.object(mail,'unseen_uids',side_effect=[OSError('private'),(44,{2,3})]):
                partial=self.batch_preview('server')
            self.assertEqual(partial['total'],2)
            self.assertTrue(partial['accounts'][0]['error'])
            self.assertNotIn('private',str(partial))
            self.assertEqual(self.batch_apply(partial).json()['total'],2)
            self.assertEqual([x[0] for x in WritableInbox.stores],['imap.qq.com'])
        self.assertEqual(self.batch_preview(account=1)['total'],2)

    def test_guide_links(self):
        with patch('backend.routers.mail.webbrowser.open',return_value=True) as opener:
            for name,host in [('qq','help.mail.qq.com'),('sjtu','net.sjtu.edu.cn'),
                              ('gmail','support.google.com'),('app-password','myaccount.google.com'),
                              ('netease','help.mail.126.com'),('outlook','support.microsoft.com')]:
                self.assertEqual(self.c.post('/api/mail/guide/'+name).status_code,200)
                self.assertTrue(opener.call_args.args[0].startswith('https://'+host+'/'))
            self.assertEqual(self.c.post('/api/mail/guide/unknown').status_code,404)
            self.assertEqual(opener.call_count,6)

    def test_credentials(self):
        self.assertEqual(self.login('bad@sjtu.edu.com').status_code,422)
        denied=self.login('reject@qq.com')
        self.assertEqual(denied.status_code,400)
        self.assertNotIn('demo-pass',denied.text)
        self.login()
        data=self.c.get('/api/mail/accounts').text
        self.assertNotIn('credential',data)
        self.assertNotIn('demo-pass',data)
        stored=rows('SELECT credential FROM mail_accounts')[0]['credential']
        self.assertNotIn(b'demo-pass',stored)
        self.assertEqual(mail.protect(stored,True),b'demo-pass')

    def test_sjtu_flags_after_literal_and_attachments(self):
        self.login()
        self.refresh()
        self.assertEqual(rows('SELECT uid,unread FROM mail_messages ORDER BY uid'),
                         [dict(uid=1,unread=0),dict(uid=2,unread=1),dict(uid=3,unread=1)])
        key=rows('SELECT id FROM mail_messages WHERE uid=3')[0]['id']
        path=f'/api/mail/messages/{key}'
        msg=self.c.post(path+'/full').json()
        self.assertIn('17:00',msg['body'])
        self.assertEqual(msg['files'],[dict(key=0,mailId=key,name='课程资料.txt')])
        self.assertEqual(self.c.post(path+'/files/0/preview').content,'课程资料示例'.encode())
        self.assertTrue(self.c.get(path).json()['unread'])
        Inbox.epoch+=1
        self.assertEqual(self.c.post(path+'/full').status_code,409)

    def test_daily_and_agent(self):
        self.login()
        self.refresh()
        path='/api/chat/'+self.c.post('/api/chat').json()['id']
        with patch.object(chat,'complete') as model:
            answer=self.c.post(path,json=dict(text='日报')).json()
            model.assert_not_called()
        self.assertEqual(len(answer['refs']),2)
        self.assertIn('待办',answer['refs'][0]['detail'])
        self.assertIn('17:00',answer['refs'][0]['detail'])
        self.assertNotIn('17:00',str(chat.history([answer],False)))
        cm.write('config.json',dict(llm_key='fake'))
        call=dict(tool_calls=[dict(function=dict(name='mail_search',arguments=json.dumps(dict(category='todo'))))])
        with patch.object(chat,'complete',return_value=call) as model:
            r=self.c.post(path,json=dict(text='需要处理哪些邮件')).json()
            self.assertEqual(len(r['refs']),1)
            self.assertNotIn('实验报告',str(model.call_args_list))
        with patch.object(chat,'complete',return_value=dict(content='明细')) as model:
            r=self.c.post(path,json=dict(text='日报',share=True)).json()
            self.assertIn('实验报告',str(model.call_args_list))
            self.assertEqual(r['answer'],'明细')
            self.assertNotIn('demo-pass',str(model.call_args_list))

    def test_backfill_and_reset(self):
        self.login()
        with patch.object(mail,'PAGE',2):
            self.refresh()
            self.assertEqual(len(rows('SELECT id FROM mail_messages')),2)
            self.c.post('/api/mail/sync?older=true&account=1')
            self.assertEqual(len(rows('SELECT id FROM mail_messages')),3)
        Inbox.epoch=45
        self.refresh()
        self.assertEqual(rows('SELECT DISTINCT validity FROM mail_messages'),[{'validity':45}])

    def test_imap_wire_seen_only(self):
        import imaplib
        import socket
        import threading
        client,server=socket.socketpair()
        client.settimeout(8)
        server.settimeout(8)
        commands=[]
        def respond():
            with server,server.makefile('rb') as f:
                server.sendall(b'* OK local IMAP\r\n')
                for line in f:
                    tag,cmd=line.rstrip().split(b' ',1)
                    commands.append(b'LOGIN' if cmd.startswith(b'LOGIN') else cmd)
                    if cmd==b'CAPABILITY':
                        server.sendall(b'* CAPABILITY IMAP4rev1\r\n')
                    elif cmd.startswith(b'SELECT'):
                        server.sendall(b'* 1 EXISTS\r\n* OK [UIDVALIDITY 44] valid\r\n'
                                       b'* OK [PERMANENTFLAGS (\\Flagged \\Seen)] flags\r\n')
                    elif cmd.startswith(b'UID FETCH'):
                        server.sendall(b'* 1 FETCH (FLAGS (\\Flagged \\Seen) UID 3)\r\n')
                    elif cmd==b'LOGOUT':
                        server.sendall(b'* BYE bye\r\n'+tag+b' OK bye\r\n')
                        break
                    server.sendall(tag+b' OK complete\r\n')
        class Local(imaplib.IMAP4):
            def _create_socket(self,timeout):
                return client
        self.login()
        self.refresh()
        key=rows('SELECT id FROM mail_messages WHERE uid=3')[0]['id']
        t=threading.Thread(target=respond,daemon=True)
        t.start()
        with patch.object(mail.imaplib,'IMAP4_SSL',lambda *args,**kwargs:Local()):
            result=self.c.put(f'/api/mail/messages/{key}/read',json=dict(scope='server',read=True))
        t.join(2)
        self.assertEqual(commands,[b'CAPABILITY',b'LOGIN',b'SELECT INBOX',
                                   b'UID STORE 3 +FLAGS.SILENT (\\Seen)',b'UID FETCH 3 (UID FLAGS)',b'LOGOUT'])
        self.assertEqual(result.status_code,200,result.text)
        self.assertFalse(result.json()['server_unread'])

    def test_imap_wire_is_readonly(self):
        # Exercise the real imaplib command generator and response parser without a network mailbox.
        import imaplib
        import socket
        import threading
        client,server=socket.socketpair()
        client.settimeout(8)
        server.settimeout(8)
        commands=[]
        raw=b'Subject: Action required\r\nContent-Type: text/plain\r\n\r\nPlease submit today.'
        def respond():
            with server,server.makefile('rb') as f:
                server.sendall(b'* OK local IMAP\r\n')
                for line in f:
                    tag,cmd=line.rstrip().split(b' ',1)
                    commands.append(cmd.split()[0] if cmd.startswith(b'LOGIN') else cmd)
                    if cmd==b'CAPABILITY':
                        server.sendall(b'* CAPABILITY IMAP4rev1\r\n')
                    elif cmd.startswith(b'EXAMINE'):
                        server.sendall(b'* 1 EXISTS\r\n* OK [UIDVALIDITY 99] valid\r\n')
                    elif cmd.startswith(b'UID SEARCH'):
                        server.sendall(b'* SEARCH 10\r\n')
                    elif cmd.startswith(b'UID FETCH'):
                        server.sendall(b'* 1 FETCH (UID 10 FLAGS () INTERNALDATE "18-Dec-2026 16:01:00 +0000" BODY[]<0> {'+str(len(raw)).encode()+b'}\r\n'+raw+b')\r\n')
                    elif cmd==b'LOGOUT':
                        server.sendall(b'* BYE bye\r\n'+tag+b' OK bye\r\n')
                        break
                    server.sendall(tag+b' OK complete\r\n')
        class Local(imaplib.IMAP4):
            def _create_socket(self,timeout):
                return client
        self.login()
        t=threading.Thread(target=respond,daemon=True)
        t.start()
        with patch.object(mail.imaplib,'IMAP4_SSL',lambda *args,**kwargs:Local()):
            self.refresh()
        t.join(2)
        self.assertEqual(commands,[b'CAPABILITY',b'LOGIN',b'EXAMINE INBOX',b'UID SEARCH ALL',
                                   b'UID FETCH 10 (UID FLAGS INTERNALDATE BODY.PEEK[]<0.196608>)',b'LOGOUT'])
        self.assertEqual(rows('SELECT unread,todo FROM mail_messages'),[dict(unread=1,todo=1)])
        self.assertEqual(len(self.c.get('/api/mail/messages').json()['items']),1)
        from backend.database import stamp
        self.assertEqual(rows('SELECT received FROM mail_messages')[0]['received'],stamp('2026-12-19T00:01:00'))
