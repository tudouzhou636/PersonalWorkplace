"""Read-only IMAP by default. Explicit read-state actions can change the Seen flag."""
import ctypes
import imaplib
import re
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from ..database import db, rows, now, stamp

HOSTS={'qq.com':'imap.qq.com','gmail.com':'imap.gmail.com','sjtu.edu.cn':'mail.sjtu.edu.cn'}
LIMIT=196608
FULL_LIMIT=32*1024*1024
PAGE=200
guard=threading.Lock()


class Blob(ctypes.Structure):
    _fields_=[('size',ctypes.c_uint32),('data',ctypes.c_void_p)]


def protect(value, decrypt=False):
    """DPAPI current-user scope. Never fall back to a plaintext password."""
    buf=ctypes.create_string_buffer(value)
    source=Blob(len(value),ctypes.addressof(buf))
    target=Blob()
    api=ctypes.windll.crypt32
    fn=api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):
        raise ValueError('DPAPI')
    try:
        return ctypes.string_at(target.data,target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(target.data))


@contextmanager
def inbox(a, password, *, readonly=True):
    client=imaplib.IMAP4_SSL(a['host'],a['port'],ssl_context=ssl.create_default_context(),timeout=20)
    try:
        if 'AUTH=PLAIN' in client.capabilities:
            client.authenticate('PLAIN',lambda _: ('\0'+a['username']+'\0'+password).encode())
        else:
            client.login(a['username'],password)
        if client.select('INBOX',readonly=readonly)[0]!='OK':
            raise imaplib.IMAP4.error('INBOX')
        validity=int(client.response('UIDVALIDITY')[1][0])
        yield client,validity
    finally:
        try:
            client.logout()
        except Exception:
            client.shutdown()


def failure(e):
    if isinstance(e,ssl.SSLCertVerificationError):
        return '证书验证失败，请检查服务器名称和系统时间。'
    if isinstance(e,(OSError,imaplib.IMAP4.abort)):
        return '无法连接邮箱，请检查网络、IMAP 服务器和 SSL 端口。'
    if isinstance(e,imaplib.IMAP4.error):
        return 'IMAP 请求被拒绝，请检查账号、授权码及收信权限。'
    if isinstance(e,ValueError) and str(e)=='DPAPI':
        return '无法使用 Windows 凭据保护，请在当前 Windows 用户下重新配置授权码。'
    if isinstance(e,ValueError) and str(e) in ('incomplete fetch','INTERNALDATE'):
        return '已连接收件箱，但邮件数据或收件时间不完整。请重新同步。'
    return '读取邮箱失败，请检查 IMAP 服务后重试。'


ACTION=re.compile(r'请(?:您|各位|大家|同学们|务必|尽快|于|在|及时|完成|提交|回复|确认|填写|上传|报名|查收并|缴|签|反馈|参加|办理|补|于)|务必|待办|需(?:要|在|于|提交|回复|确认)|截止|截至|限期|逾期|补交|催办|due by|deadline|action required|please (?:submit|reply|respond|complete|confirm|fill|sign|pay|send|register)',re.I)
IMPORTANT=re.compile(r'重要|紧急|面试|考试|答辩|录取|奖学金|选课|停课|调课|缴费|账单|安全警报|会议通知|urgent|important|interview|security alert|exam\b',re.I)
PROMO=re.compile(r'促销|限时优惠|折扣|优惠券|特卖|验证码|verification code|newsletter|% off',re.I)


def classify(subject,body,priority=False):
    text=(subject+'。'+body[:12000])
    text=re.split(r'-----Original Message-----|原始邮件|\nFrom:|\n发件人：',text,1)[0]
    parts=[p.strip() for p in re.split(r'[。！？\n]|(?<=\.)\s+',text) if p.strip()]
    action=next((p for p in parts if ACTION.search(p) and not re.search('无需回复|无需操作|no action required',p,re.I)),None)
    if PROMO.search(subject):
        action=None
    important=bool(priority or action or IMPORTANT.search(subject))
    snippet=' '.join((action if action and action!=subject else body or subject).split())[:240]
    return snippet,important,bool(action)


def message_text(msg):
    try:
        for kind in ('plain','html'):
            part=msg.get_body(preferencelist=(kind,))
            if not part:
                continue
            data=part.get_payload(decode=True) or b''
            charset=part.get_content_charset() or 'utf-8'
            try:
                body=data.decode('gb18030' if charset in ('gb2312','gbk') else charset,errors='replace')
            except (LookupError,UnicodeError):
                body=data.decode('utf8','replace')
            if part.get_content_subtype()=='html':
                soup=BeautifulSoup(body,'html.parser')
                for tag in soup(['script','style','head','iframe','object','svg','form']):
                    tag.decompose()
                body=soup.get_text('\n',strip=True)
            body=body.replace('\x00','').replace('\r','').strip()
            if body:
                return body
    except Exception:
        pass
    return ''


def parse(raw,flagged=False):
    msg=BytesParser(policy=policy.default).parsebytes(raw)
    def header(k):
        try:
            return ' '.join(str(msg.get(k,'')).split())[:500]
        except Exception:
            return ''
    sender=header('From') or '未知发件人'
    subject=header('Subject') or '无主题'
    body=message_text(msg)
    snippet,important,todo=classify(subject,body,flagged or header('Importance').lower()=='high' or header('X-Priority').startswith(('1','2')))
    return dict(subject=subject,sender=sender,body=body[:60000],snippet=snippet,
                important=important,todo=todo,truncated=len(raw)>=LIMIT or len(body)>60000)


def fetch_parts(parts):
    # imaplib splits a FETCH response at each literal. UID, FLAGS and
    # INTERNALDATE may follow the message bytes rather than precede them.
    for i,part in enumerate(parts):
        if isinstance(part,tuple):
            meta,raw=part
            tail=parts[i+1] if i+1<len(parts) else None
            if isinstance(tail,bytes) and not re.match(rb'\s*\d+\s+\(',tail):
                meta+=b' '+tail
            yield meta,raw
        elif part and re.match(rb'\s*\d+\s+\(',part):
            yield part,None


def full_message(a):
    with inbox(a,protect(a['credential'],True).decode()) as (client,validity):
        if validity!=a['validity']:
            raise LookupError()
        status,parts=client.uid('FETCH',str(a['uid']),f'(UID RFC822.SIZE BODY.PEEK[]<0.{FULL_LIMIT+1}>)')
        if status!='OK':
            raise imaplib.IMAP4.error('fetch')
        for meta,raw in fetch_parts(parts):
            uid=re.search(rb'\bUID (\d+)',meta,re.I)
            if raw is None or not uid or int(uid[1])!=a['uid']:
                continue
            size=re.search(rb'RFC822\.SIZE (\d+)',meta,re.I)
            if len(raw)>FULL_LIMIT or (size and int(size[1])>FULL_LIMIT):
                raise OverflowError()
            if size and len(raw)<int(size[1]):
                raise ValueError('incomplete fetch')
            return BytesParser(policy=policy.default).parsebytes(raw)
    raise LookupError()


def fetch(client,ids,body):
    # EXAMINE plus BODY.PEEK: neither background sync nor reading can set Seen.
    spec=f'(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{LIMIT}>)' if body else '(UID FLAGS)'
    size=8 if body else 200
    for start in range(0,len(ids),size):
        chunk=ids[start:start+size]
        status,parts=client.uid('FETCH',','.join(map(str,chunk)),spec)
        if status!='OK':
            raise imaplib.IMAP4.error('fetch')
        for meta,raw in fetch_parts(parts):
            if body and raw is None:
                continue
            uid=re.search(rb'\bUID (\d+)',meta,re.I)
            flags=re.search(rb'FLAGS \(([^)]*)\)',meta,re.I)
            if not uid or not flags or int(uid[1]) not in chunk:
                continue
            flags=flags[1].lower().split()
            record=dict(uid=int(uid[1]),unread=b'\\seen' not in flags)
            if body:
                date=re.search(rb'INTERNALDATE "([^"]+)"',meta,re.I)
                if not date:
                    raise ValueError('INTERNALDATE')
                record.update(parse(raw,b'\\flagged' in flags))
                record['received']=stamp(parsedate_to_datetime(date[1].decode('ascii').replace('-',' ',2)))
            yield record


def unseen_uids(a):
    """Freeze the current unread set before confirmation, including uncached mail."""
    with inbox(a,protect(a['credential'],True).decode()) as (client,validity):
        status,data=client.uid('SEARCH',None,'UNSEEN')
        if status!='OK' or not data or data[0] is None:
            raise imaplib.IMAP4.error('search')
        ids=set(map(int,data[0].split()))
        if any(not 0<uid<2**32 for uid in ids):
            raise ValueError()
        return validity,ids


def seen_batches(a,epoch,ids,read=True):
    """One connection per account; return only UIDs verified in the same epoch."""
    if not ids or any(type(uid) is not int or not 0<uid<2**32 for uid in ids):
        raise LookupError()
    with inbox(a,protect(a['credential'],True).decode(),readonly=False) as (client,validity):
        if validity!=epoch:
            raise LookupError()
        flags=client.response('PERMANENTFLAGS')[1]
        if flags and flags[0] is not None and b'\\seen' not in flags[0].lower().strip(b'() ').split():
            raise PermissionError()
        op='+FLAGS.SILENT' if read else '-FLAGS.SILENT'
        for offset in range(0,len(ids),200):
            chunk=ids[offset:offset+200]
            status,_=client.uid('STORE',','.join(map(str,chunk)),op,r'(\Seen)')
            if status!='OK':
                raise PermissionError()
            # STORE may return OK for messages that no longer exist.
            actual={r['uid']:r['unread'] for r in fetch(client,chunk,False)}
            if len(ids)==1 and not actual:
                raise LookupError()
            yield [uid for uid in chunk if actual.get(uid)==(not read)]


def set_seen(a,read):
    for verified in seen_batches(a,a['validity'],[a['uid']],read):
        if not verified:
            raise PermissionError()


def refresh(a,older=False):
    key=a['id']
    try:
        with inbox(a,protect(a['credential'],True).decode()) as (client,validity):
            status,data=client.uid('SEARCH',None,'ALL')
            if status!='OK' or not data or data[0] is None:
                raise imaplib.IMAP4.error('search')
            available=set(map(int,(data[0] or b'').split()))
            cached={r['uid'] for r in rows('SELECT uid FROM mail_messages WHERE account=? AND validity=?',(key,validity))}
            known=cached & available
            missing=sorted(available-known,reverse=True)
            # New mail has priority. One explicit request loads another older page.
            oldest=min(known,default=0)
            n=sum(uid>oldest for uid in missing) if known else PAGE
            if older and known:
                n+=PAGE
            wanted=missing[:min(n,1000)]
            fresh=list(fetch(client,wanted,True))
            if len({r['uid'] for r in fresh})!=len(wanted):
                raise ValueError('incomplete fetch')
            flags=list(fetch(client,sorted(known),False))
        with db() as c:
            if not c.execute('SELECT 1 FROM mail_accounts WHERE id=? AND credential=?',(key,a['credential'])).fetchone():
                return
            c.execute('DELETE FROM mail_messages WHERE account=? AND validity<>?',(key,validity))
            c.executemany('DELETE FROM mail_messages WHERE account=? AND uid=?',[(key,uid) for uid in cached-available])
            c.executemany("""UPDATE mail_messages SET unread=:unread,
                            local_unread=CASE WHEN local_unread=:unread THEN NULL ELSE local_unread END
                            WHERE account=:account AND validity=:validity AND uid=:uid""",
                          [dict(r,account=key,validity=validity) for r in flags])
            c.executemany("""INSERT INTO mail_messages(account,validity,uid,received,sender,subject,body,snippet,truncated,unread,important,todo)
                VALUES(:account,:validity,:uid,:received,:sender,:subject,:body,:snippet,:truncated,:unread,:important,:todo)""",
                [dict(r,account=key,validity=validity) for r in fresh])
            c.execute("UPDATE mail_accounts SET synced=?,error='',more=? WHERE id=?",
                      (stamp(now()),len(missing)-len(wanted),key))
        if not older:
            from ..agent.active import synced
            synced('mail',key)
    except Exception as e:
        with db() as c:
            c.execute('UPDATE mail_accounts SET error=? WHERE id=?',(failure(e),key))


def sync(account=0,older=False):
    if not guard.acquire(blocking=False):
        return False
    try:
        accounts=rows('SELECT * FROM mail_accounts WHERE ?=0 OR id=?',(account,account))
        if accounts:
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(lambda a:refresh(a,older),accounts))
        return True
    finally:
        guard.release()
