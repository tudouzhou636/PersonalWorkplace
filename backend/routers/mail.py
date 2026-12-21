"""Local inbox API with explicit single and batch read-state actions."""
import imaplib
import json
import re
import secrets
import threading
import time
import webbrowser
from datetime import date,datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, SecretStr, StrictBool, StrictInt

from .. import config_manager as cm
from ..database import db,rows,now,midnight,TZ
from ..fetchers import mail

router=APIRouter(prefix='/mail')

GUIDE_URLS={
    'qq':'https://help.mail.qq.com/detail/106/985',
    'sjtu':'https://net.sjtu.edu.cn/xxfw/dzyj.htm',
    'gmail':'https://support.google.com/accounts/answer/185833?hl=zh-Hans',
    'app-password':'https://myaccount.google.com/apppasswords',
    'netease':'https://help.mail.126.com/faqDetail.do?code=d7a5dc8471cd0c0e8b4b8f4f8e49998b374173cfe9171305fa1ce630d7f67ac286624f309a1a7089',
    'outlook':'https://support.microsoft.com/zh-cn/outlook/pop-imap-and-smtp-settings-for-outlook-com',
}


@router.post('/guide/{provider}')
def open_guide(provider:str):
    url=GUIDE_URLS.get(provider)
    if not url:
        raise HTTPException(404,'未找到对应的官方说明')
    if not webbrowser.open(url):
        raise HTTPException(500,'无法打开默认浏览器，请检查系统浏览器设置。')
    return True


class Login(BaseModel):
    address:str=Field(max_length=254)
    username:str=Field(default='',max_length=254)
    password:SecretStr
    host:str=Field(default='',max_length=253)
    port:int=Field(default=993,ge=1,le=65535)


@router.get('/accounts')
def accounts():
    return dict(hosts=mail.HOSTS,busy=mail.guard.locked(),accounts=rows("""
        SELECT a.id,address,username,host,port,synced,error,more,
          (SELECT count(*) FROM mail_messages WHERE account=a.id AND coalesce(local_unread,unread)=1) unread
        FROM mail_accounts a ORDER BY id"""))


@router.post('/accounts')
def connect(data:Login):
    address=data.address.strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',address):
        raise HTTPException(422,'请输入完整邮箱地址')
    domain=address.split('@')[1]
    if domain=='sjtu.edu.com':
        raise HTTPException(422,'请核对邮箱后缀。上海交通大学邮箱为 @sjtu.edu.cn。')
    host=mail.HOSTS.get(domain,data.host.strip().lower())
    port=993 if domain in mail.HOSTS else data.port
    username=data.username.strip() or address
    password=data.password.get_secret_value()
    if domain=='gmail.com':
        password=password.replace(' ','')
    if not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}',host):
        raise HTTPException(422,'请输入 IMAP 服务器域名')
    if not password or len(password)>1024 or re.search(r'[\x00-\x1f]',username+password):
        raise HTTPException(422,'请检查用户名和授权码')
    if not mail.guard.acquire(blocking=False):
        raise HTTPException(409,'邮箱正在同步，请稍后重试')
    try:
        try:
            credential=mail.protect(password.encode())
            with mail.inbox(dict(host=host,port=port,username=username),password):
                pass
        except Exception as e:
            raise HTTPException(400,mail.failure(e)) from None
        with db() as c:
            old=c.execute('SELECT * FROM mail_accounts WHERE address=?',(address,)).fetchone()
            if old:
                if (old['host'],old['port'],old['username'])!=(host,port,username):
                    raise HTTPException(409,'该地址已绑定其他服务器或用户名，请先移除原账号。')
                c.execute("UPDATE mail_accounts SET credential=?,error='' WHERE id=?",(credential,old['id']))
                return old['id']
            return c.execute('INSERT INTO mail_accounts(address,host,port,username,credential) VALUES(?,?,?,?,?)',
                             (address,host,port,username,credential)).lastrowid
    finally:
        mail.guard.release()


@router.delete('/accounts/{key}')
def remove(key:int):
    if not mail.guard.acquire(blocking=False):
        raise HTTPException(409,'邮箱正在同步，请稍后再移除')
    try:
        with db() as c:
            c.execute('DELETE FROM mail_messages WHERE account=?',(key,))
            c.execute('DELETE FROM mail_accounts WHERE id=?',(key,))
    finally:
        mail.guard.release()
    return True


@router.post('/sync')
def sync(account:int=0,older:bool=False):
    if not mail.sync(account,older):
        raise HTTPException(409,'后台正在同步邮箱，请稍后查看')
    return accounts()


Folder=Literal['all','unread','server_unread','important','todo','done','today']
COLUMNS='''m.id,account,address,received,sender,subject,snippet,coalesce(m.local_unread,m.unread) AS unread,
           m.unread AS server_unread,important,todo,done,truncated'''
FROM=' FROM mail_messages m JOIN mail_accounts a ON a.id=m.account '
FILTER={'all':'1','unread':'coalesce(m.local_unread,m.unread)=1','server_unread':'m.unread=1',
        'important':'important=1','todo':'todo=1 AND done=0','done':'done=1'}


def matching(account,folder,q):
    start=midnight(now().date())
    test=FILTER.get(folder,f'received>={start} AND received<{start+86400}')
    clause=FROM+'WHERE (?=0 OR account=?) AND '+test
    params=[account,account]
    if q.strip():
        clause+=" AND instr(lower(subject||' '||sender||' '||body), lower(?))>0"
        params.append(q.strip())
    return clause,params


@router.get('/messages')
def messages(account:int=0,folder:Folder='all',q:str='',offset:int=Query(0,ge=0)):
    clause,params=matching(account,folder,q)
    return dict(total=rows('SELECT count(*) n'+clause,params)[0]['n'],
                items=rows('SELECT '+COLUMNS+clause+' ORDER BY received DESC,m.id DESC LIMIT 60 OFFSET ?',params+[offset]))


@router.get('/messages/{key}')
def detail(key:int):
    data=rows('SELECT '+COLUMNS+',body'+FROM+'WHERE m.id=?',(key,))
    if not data:
        raise HTTPException(404,'本机未找到该邮件，可能已移出收件箱。')
    return data[0]


def original(key):
    data=rows('SELECT a.host,a.port,a.username,a.credential,m.uid,m.validity'+FROM+'WHERE m.id=?',(key,))
    if not data:
        raise HTTPException(404,'该邮件已不在本地收件箱。')
    try:
        return mail.full_message(data[0])
    except OverflowError:
        raise HTTPException(413,'原始邮件超过 32 MB，请在原邮箱查看。') from None
    except LookupError:
        raise HTTPException(409,'邮件已移动或邮箱索引已变化，请重新同步。') from None
    except Exception as e:
        raise HTTPException(502,mail.failure(e)) from None


def attachments(msg):
    for part in msg.walk():
        if not part.is_multipart() and (part.is_attachment() or part.get_filename()):
            yield part


@router.post('/messages/{key}/full')
def full(key:int):
    msg=original(key)
    files=[dict(key=i,mailId=key,name=part.get_filename() or f'附件 {i+1}')
           for i,part in enumerate(attachments(msg))]
    return dict(body=mail.message_text(msg),files=files)


@router.post('/messages/{key}/files/{index}/preview')
def preview(key:int,index:int):
    part=next((p for i,p in enumerate(attachments(original(key))) if i==index),None)
    if part is None:
        raise HTTPException(404,'未找到该附件。')
    data=part.get_payload(decode=True) or b''
    name=(part.get_filename() or '').lower()
    if name.endswith('.docx'):
        from .office import docx_text
        data=docx_text(data).encode()
    elif name.endswith(('.txt','.csv','.md','.log')):
        try:
            data.decode('utf8')
        except UnicodeDecodeError:
            data=data.decode('gb18030','replace').encode()
    return Response(data,media_type='application/octet-stream',
                    headers={'X-Content-Type-Options':'nosniff','Content-Disposition':'attachment'})


class ReadState(BaseModel):
    scope:Literal['local','server']
    read:StrictBool


@router.put('/messages/{key}/read')
def set_read(key:int,change:ReadState):
    unread=int(not change.read)
    if change.scope=='local':
        with db() as c:
            c.execute('UPDATE mail_messages SET local_unread=NULLIF(?,unread) WHERE id=?',(unread,key))
        return detail(key)
    if not mail.guard.acquire(blocking=False):
        raise HTTPException(409,'邮箱正在同步，请稍后再修改原邮箱。')
    try:
        data=rows('SELECT a.host,a.port,a.username,a.credential,m.uid,m.validity'+FROM+'WHERE m.id=?',(key,))
        if not data:
            raise HTTPException(404,'本机未找到这封邮件，请重新同步。')
        try:
            mail.set_seen(data[0],change.read)
        except (PermissionError,imaplib.IMAP4.readonly):
            raise HTTPException(403,'原邮箱未允许或未保存已读状态。可以仅在本机标记。') from None
        except LookupError:
            raise HTTPException(409,'邮件已移动或收件箱索引已变化，请重新同步。') from None
        except Exception:
            raise HTTPException(502,'未能确认原邮箱状态，本机标记已保留。请同步后核对或检查 IMAP 权限。') from None
        with db() as c:
            c.execute('UPDATE mail_messages SET unread=?,local_unread=NULL WHERE id=?',(unread,key))
        return detail(key)
    finally:
        mail.guard.release()


class BatchRead(BaseModel):
    scope:Literal['local','server']
    target:Literal['selected','matching']
    ids:list[StrictInt]=Field(default_factory=list)
    account:int=Field(default=0,ge=0)
    folder:Folder='all'
    q:str=''


# Short-lived, single-use previews. No IMAP passwords or message text are stored here.
previews={}
preview_lock=threading.Lock()


def batch_error(exc):
    if isinstance(exc,(PermissionError,imaplib.IMAP4.readonly)):
        return '原邮箱拒绝写入，可改用仅本机。'
    if isinstance(exc,LookupError):
        return '收件箱或账号已变化，请重新同步。'
    return '无法确认邮箱状态，请同步后核对。'


@router.post('/read-batch/preview')
def preview_read(change:BatchRead):
    selected=change.target=='selected'
    if selected!=bool(change.ids):
        raise HTTPException(422,'请选择邮件或明确选择全部。')
    clause,params=matching(change.account,change.folder,change.q)
    if selected:
        clause+=' AND m.id IN (SELECT value FROM json_each(?))'
        params.append(json.dumps(change.ids))
    server=change.scope=='server'
    whole=not selected and change.folder=='all' and not change.q.strip()
    clause+=' AND (m.unread=1 OR m.local_unread=1)' if server else ' AND coalesce(m.local_unread,m.unread)=1'
    targets={}
    for r in rows('SELECT m.id,m.account,m.uid,m.validity'+clause,params):
        targets.setdefault(r['account'],{}).setdefault(r['validity'],set()).add(r['uid'] if server else r['id'])
    summary=[]
    plan=[]
    columns='*' if server and whole else 'id,address'
    for a in rows('SELECT '+columns+' FROM mail_accounts WHERE ?=0 OR id=? ORDER BY id',(change.account,change.account)):
        epochs=targets.get(a['id'],{})
        error=''
        try:
            if len(epochs)>1:
                raise LookupError()
            epoch,ids=next(iter(epochs.items()),(None,set()))
            if whole and server:
                live,unseen=mail.unseen_uids(a)
                if epoch is not None and epoch!=live:
                    raise LookupError()
                epoch=live
                ids.update(unseen)
        except Exception as exc:
            error=batch_error(exc)
            ids=set()
        if ids:
            plan.append((a['id'],a['address'],epoch,sorted(ids)))
        if ids or error or whole:
            summary.append(dict(address=a['address'],count=len(ids),error=error))
    token=''
    if plan:
        token=secrets.token_urlsafe(24)
        with preview_lock:
            t=time.monotonic()
            for key in list(previews):
                if previews[key][0]<=t:
                    previews.pop(key)
            while len(previews)>=12:
                previews.pop(next(iter(previews)))
            previews[token]=(t+300,cm.DATA,server,plan)
    return dict(token=token,accounts=summary,total=sum(r['count'] for r in summary))


@router.post('/read-batch/confirm/{token}')
def confirm_read(token:str):
    with preview_lock:
        preview=previews.get(token)
        if not preview or preview[0]<=time.monotonic() or preview[1]!=cm.DATA:
            raise HTTPException(409,'本次确认已过期，请重新选择。')
        _,_,server,plan=preview
        if server and not mail.guard.acquire(blocking=False):
            raise HTTPException(409,'邮箱正在同步，请稍后再次确认。')
        previews.pop(token)
    results=[]
    try:
        for key,address,epoch,ids in plan:
            count=0
            error=''
            try:
                if server:
                    account=rows('SELECT * FROM mail_accounts WHERE id=? AND address=?',(key,address))
                    if not account:
                        raise LookupError()
                    for verified in mail.seen_batches(account[0],epoch,ids):
                        with db() as c:
                            c.execute('''UPDATE mail_messages SET unread=0,local_unread=NULL
                                WHERE account=? AND validity=? AND uid IN (SELECT value FROM json_each(?))''',
                                (key,epoch,json.dumps(verified)))
                        count+=len(verified)
                else:
                    with db() as c:
                        count=c.execute('''UPDATE mail_messages SET local_unread=NULLIF(0,unread)
                            WHERE account=? AND validity=? AND id IN (SELECT value FROM json_each(?))''',
                            (key,epoch,json.dumps(ids))).rowcount
                if count<len(ids):
                    error='部分邮件已移动或未确认，请同步后核对。'
            except Exception as exc:
                error=batch_error(exc)
            results.append(dict(address=address,count=count,failed=len(ids)-count,error=error))
    finally:
        if server:
            mail.guard.release()
    return dict(accounts=results,total=sum(r['count'] for r in results),failed=sum(r['failed'] for r in results))


class Mark(BaseModel):
    field:Literal['important','todo','done']
    value:bool


@router.put('/messages/{key}')
def mark(key:int,change:Mark):
    with db() as c:
        if change.field=='todo':
            c.execute('UPDATE mail_messages SET todo=?,done=0 WHERE id=?',(change.value,key))
        elif change.field=='done':
            c.execute('UPDATE mail_messages SET done=?,todo=1 WHERE id=?',(change.value,key))
        else:
            c.execute('UPDATE mail_messages SET important=? WHERE id=?',(change.value,key))
    return detail(key)


class MailQuery(BaseModel):
    first_day:date|None=None
    last_day:date|None=None
    keyword:str=''
    day:date|None=None
    category:Literal['all','important','todo','unread','done']='all'
    account:str=''


class Report(BaseModel):
    day:date|None=None


def report(query:MailQuery,daily=False):
    day=query.day or (now().date() if daily else None)
    clause=FROM+'WHERE '+FILTER[query.category]
    params=[]
    if day:
        t=midnight(day)
        clause+=' AND received>=? AND received<?'
        params.extend([t,t+86400])
    if query.first_day:
        clause+=' AND received>=?'
        params.append(midnight(query.first_day))
    if query.last_day:
        clause+=' AND received<?'
        params.append(midnight(query.last_day)+86400)
    if query.keyword:
        clause+=" AND instr(lower(subject||' '||sender||' '||body),lower(?))>0"
        params.append(query.keyword)
    if query.account:
        clause+=' AND instr(lower(address),lower(?))>0'
        params.append(query.account)
    status=accounts()
    if not status['accounts']:
        return dict(text='尚未添加邮箱。请在邮件中心添加账号并同步。',refs=[])
    summary=rows('SELECT count(*) n, sum(important) high, sum(todo AND NOT done) pending'+clause,params)[0]
    if daily:
        clause+=' AND (important OR (todo AND NOT done))'
    order=' ORDER BY (todo AND NOT done) DESC,important DESC,received DESC' if daily else ' ORDER BY received DESC'
    items=rows('SELECT '+COLUMNS+clause+order+' LIMIT 25',params)
    lines=[f"{day} 邮件日报" if daily else '邮件检索',
           f"共 {summary['n']} 封 · 重要 {summary['high'] or 0} 封 · 待办 {summary['pending'] or 0} 封"]
    refs=[]
    for r in items:
        tag='已处理' if r['done'] else '待办' if r['todo'] else '重要' if r['important'] else '邮件'
        when=datetime.fromtimestamp(r['received'],TZ).strftime('%m-%d %H:%M')
        refs.append(dict(kind='mail',key=r['id'],title=r['subject'],
                         detail=f"【{tag}】{when} · {r['sender']} → {r['address']}\n{r['snippet']}"))
    if daily and not refs:
        lines.append('当前缓存中未识别出重要或待办邮件。')
    if len(refs)==25:
        lines.append('展示前 25 封，完整列表请查看邮件中心。')
    if day and rows("""SELECT a.id FROM mail_accounts a WHERE more>0 AND
                       (SELECT min(received) FROM mail_messages WHERE account=a.id)>=?""",(midnight(day),)):
        lines.append('部分账号尚未同步到该日零点，请选中相应账号并同步更早的邮件。')
    if any(a['error'] or not a['synced'] for a in status['accounts']) or status['busy']:
        lines.append('有邮箱尚未同步完成或同步失败，结果可能不完整。')
    lines.append('基于本机已同步的收件箱，按北京时间统计。请核对原文与截止时间。')
    return dict(text='\n'.join(lines),refs=refs)


@router.get('/report')
def daily_report():
    return report(MailQuery(),True)
