"""Local subscriptions. The scheduler never calls a model or writes business records."""
import hashlib
import json
import logging
import re
import threading
import uuid
from datetime import datetime, timedelta
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..database import db, now, midnight, stamp, TZ
from ..config_manager import config
from ..routers.materials import _identity
from . import study, indexing, retrieval

router=APIRouter(prefix='/active')
guard=threading.RLock()
closing=False
DAY=86400


def migrate(c):
    c.execute('CREATE TABLE IF NOT EXISTS active_rule(id INTEGER PRIMARY KEY, body TEXT)')
    c.execute('''CREATE TABLE IF NOT EXISTS active_events(
        key TEXT PRIMARY KEY,source TEXT,account TEXT,obj TEXT,kind TEXT,
        before TEXT,after TEXT,at INTEGER,status TEXT,wake INTEGER,sent INTEGER)''')
    c.execute('CREATE INDEX IF NOT EXISTS active_objects ON active_events(source,account,obj)')
    c.execute('CREATE INDEX IF NOT EXISTS active_queue ON active_events(status,wake,at)')
    c.execute('''CREATE TABLE IF NOT EXISTS active_hours(
        owner TEXT,obj TEXT,estimate INTEGER,actual INTEGER,PRIMARY KEY(owner,obj))''')
    c.execute('''CREATE TABLE IF NOT EXISTS active_plan(
        token TEXT PRIMARY KEY,at INTEGER,digest TEXT,weekly INTEGER)''')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def read(c):
    r=c.execute('SELECT body FROM active_rule WHERE id=1').fetchone()
    return json.loads(r[0]) if r else {}


def save(c,r):
    c.execute('INSERT OR REPLACE INTO active_rule VALUES(1,?)',(json.dumps(r),))


def check(ok,code=409):
    if not ok:
        raise HTTPException(code,'规则、授权或数据已变化，请刷新并重新预览')


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class Rule(Strict):
    text:str=Field('',max_length=64)
    weekday:int=Field(6,ge=0,le=6)
    hour:int=Field(19,ge=0,le=23)
    mail:bool=False
    memory:bool=False
    materials:bool=False
    notify:bool=False
    quiet:int=Field(22,ge=0,le=23)
    resume:int=Field(8,ge=0,le=23)
    limit:int=Field(3,ge=1,le=10)


def parse(rule):
    v=rule.model_dump()
    if rule.text:
        m=re.fullmatch(r'每周([一二三四五六日天])(?:晚上([一二三四五六七八九十])点|([01]?\d|2[0-3]):00)检查下周作业[，,]?生成计划让我确认[。]?',rule.text)
        if not m:
            raise HTTPException(422,'仅支持示例句式，或清空文字使用表单')
        v.update(weekday=min(6,'一二三四五六日天'.index(m[1])),
                 hour=13+'一二三四五六七八九十'.index(m[2]) if m[2] else int(m[3]))
    return v


@router.post('/preview')
def preview(rule:Rule):
    v=parse(rule)
    with guard,db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        accounts=[a[0] for a in c.execute('SELECT id FROM mail_accounts ORDER BY id')] if v['mail'] else []
        binding=dict(owner=_identity(config()).hex(),accounts=accounts)
        token=uuid.uuid4().hex
        r['preview']=[token,stamp(now()),v,binding]
        save(c,r)
    current=now()
    day=current.date()+timedelta(days=(v['weekday']-current.weekday())%7)
    due=midnight(day)+v['hour']*3600
    if due<stamp(current):
        due+=7*DAY
    return dict(token=token,rule=v,accounts=accounts,next=study.fmt(due),action='本地提醒和计划预览，逐项确认。无模型、无自动写入')


def emit(c,source,account,obj,kind,before,after,t,status='待看'):
    obj=str(obj)
    account=str(account)
    previous=c.execute('SELECT key,kind,after,at FROM active_events WHERE source=? AND account=? AND obj=? ORDER BY rowid DESC LIMIT 1',
                       (source,account,obj)).fetchone()
    if previous and previous['kind']==kind and previous['after']==json.dumps(after) and previous['at']>=t:
        return
    key=digest([source,account,obj,kind,before,after,t,previous['key'] if previous else ''])
    c.execute("""UPDATE active_events SET status='失效' WHERE source=? AND account=? AND obj=?
                 AND status='待看'""",(source,account,obj))
    c.execute('INSERT OR IGNORE INTO active_events VALUES(?,?,?,?,?,?,?,?,?,?,0)',
              (key,source,account,obj,kind,json.dumps(before),json.dumps(after),t,status,t))


def cancel(c,r):
    c.execute("UPDATE active_events SET status='取消' WHERE status='待看'")
    c.execute('DELETE FROM active_plan')
    r.update(enabled=False,seen={},water={},fresh=0)
    for k in ('preview','general','weekly'):
        r.pop(k,None)


@router.post('/rule/{action}')
def control(action:Literal['enable','pause','delete'],token:str=''):
    with guard,db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        t=stamp(now())
        if action=='enable':
            p=r.get('preview')
            check(p and p[0]==token and 0<=t-p[1]<600 and p[3]['owner']==_identity(config()).hex())
            check(all(c.execute('SELECT 1 FROM mail_accounts WHERE id=?',(i,)).fetchone() for i in p[3]['accounts']))
            counts={k:r[k] for k in ('day','count','sent') if k in r}
            cancel(c,r)
            r=dict(**p[3],**counts,rule=p[2],enabled=True,seen={},water={},fresh=0,start=t,mute=[])
            scan(c,r,t,initial=True)
        else:
            cancel(c,r)
            if action=='delete':
                r={}
        emit(c,'规则','','rule',{'enable':'启用','pause':'暂停','delete':'删除'}[action],None,r.get('rule'),t,'记录')
        save(c,r)
    return True


def binding_valid(c,r):
    return r['owner']==_identity(config()).hex() and all(c.execute(
        'SELECT 1 FROM mail_accounts WHERE id=?',(i,)).fetchone() for i in r['accounts'])


def authorized(c,r):
    if closing or not r.get('enabled'):
        return False
    if not binding_valid(c,r):
        cancel(c,r)
        save(c,r)
        return False
    return True


def assignments(c):
    return [dict(a) for a in c.execute('SELECT id,course,title,due,local,submitted FROM ddl WHERE source=? ORDER BY due,id',
                                      (config().canvas_url,))]


def canvas_changes(c,r,t,full=False):
    old=r['seen'].get('Canvas')
    cur={}
    for a in assignments(c):
        k=a['id']
        due=a['due']
        val=[due,a['local'],a['submitted'],digest([a['course'],a['title']])]
        cur[k]=val
        if old is None or old.get(k)==val:
            continue
        prev=old.get(k)
        kind='新作业'
        if a['submitted'] or a['local']:
            kind='已提交' if a['submitted'] else ('已完成' if a['local']=='done' else '已忽略')
        elif prev:
            kind=('截止提前' if due<prev[0] else '截止延期') if due and prev[0] and due!=prev[0] else '作业变更'
        emit(c,'Canvas',r['owner'],k,kind,prev,val,t)
    # Only the full Canvas fetch replaces the snapshot.
    if old and not full:
        cur={**old,**cur}
    if old and full:
        for k in old.keys()-cur.keys():
            c.execute("UPDATE active_events SET status='失效' WHERE source='Canvas' AND obj=? AND status='待看'",(k,))
    r['seen']['Canvas']=cur


def mail_changes(c,r,t,key):
    if key not in r['accounts']:
        return
    row=c.execute('SELECT validity,max(uid) FROM mail_messages WHERE account=?',(key,)).fetchone()
    validity,high=row
    old=r['water'].get(str(key))
    if old and high and old[0] in (None,validity):
        for m in c.execute("""SELECT uid,subject,todo,done FROM mail_messages
                WHERE account=? AND validity=? AND uid>? AND received>=? ORDER BY uid DESC LIMIT 50""",
                (key,validity,old[1],max(r['start'],t-2*DAY))):
            if not m['done'] and re.search('截止|作业|提交|提前|延期|deadline|due|请回复|请确认|请填写|please reply',m['subject'] or '',re.I):
                emit(c,'邮件',key,f"{validity}/{m['uid']}",'已有待办' if m['todo'] else '邮件待办',None,[m['todo']],t)
    if high or not old:
        r['water'][str(key)]=[validity,max(high or 0,old[1] if old and old[0]==validity else 0)]


def synced(source,value):
    try:
        with guard,db() as c:
            c.execute('BEGIN IMMEDIATE')
            r=read(c)
            if closing or not authorized(c,r):
                return
            t=stamp(now())
            if t<r.get('last',0):
                return
            if source=='Canvas' and _identity(value).hex()==r['owner']:
                canvas_changes(c,r,t,full=True)
                r['fresh']=t
            elif source=='mail':
                mail_changes(c,r,t,value)
            r['last']=t
            save(c,r)
    except Exception:
        logging.warning('Active snapshot failed')


def scan(c,r,t,initial=False):
    current=datetime.fromtimestamp(t,TZ)
    v=r['rule']
    if r['fresh']:
        canvas_changes(c,r,t)
    old=r['seen'].get('local',{})
    cur={}
    end=0
    other=None
    for a in c.execute("""SELECT id,start,end,done FROM schedule WHERE end>? AND start<? ORDER BY start,id""",(t-7*DAY,t+14*DAY)):
        k='日程/'+str(a['id'])
        clash=other if not a['done'] and a['start']<end else None
        if not a['done'] and a['end']>end:
            end,other=a['end'],a['id']
        cur[k]=[a['start'],a['end'],a['done'],clash,a['end']<=t]
    for a in c.execute('SELECT id,state,revision FROM tasks ORDER BY updated DESC LIMIT 100'):
        cur['任务/'+a[0]]=[a[1],a[2]]
    for k,val in cur.items():
        if old.get(k)==val or initial:
            continue
        src,obj=k.split('/',1)
        if src=='日程':
            kind='已完成' if val[2] else '未完成跟进' if val[4] else '日程冲突' if val[3] else '日程变动'
        else:
            kind='任务跟进' if val[0] in ('paused','needs_input','awaiting_confirmation','interrupted','failed','partial') else '任务状态'
        emit(c,src,'local',obj,kind,old.get(k),val,t,'记录' if kind in ('任务状态','日程变动') else '待看')
    for k in old.keys()-cur.keys():
        c.execute("UPDATE active_events SET status='失效' WHERE source=? AND obj=? AND status='待看'",k.split('/',1))
    r['seen']['local']=cur
    when=midnight(current.date())-((current.weekday()-v['weekday'])%7)*DAY+v['hour']*3600
    if not initial and r['start']<=when<=t and when>r.get('week',0):
        r['week']=when
        emit(c,'每周','local','week','下周计划',None,when,t)
    # Keep only a digest of the local projection. Recompute on access and approval.
    if not initial and r['fresh'] and 0<=t-r['fresh']<=DAY:
        checked=set()
        for event in c.execute("""SELECT * FROM active_events WHERE status='待看'
                AND source IN ('Canvas','每周') AND wake<=? AND at>=?
                ORDER BY rowid DESC LIMIT 60""",(t,t-7*DAY)).fetchall():
            if event['kind'] in r['mute'] or event['kind'] in ('已提交','已完成','已忽略'):
                continue
            slot='weekly' if event['source']=='每周' else 'general'
            if slot in checked:
                continue
            checked.add(slot)
            if r.get(slot,{}).get('key')==event['key']:
                continue
            try:
                proposal=calculate(c,r,t,slot=='weekly')
                r[slot]=dict(key=event['key'],at=t,digest=digest(proposal))
            except HTTPException:
                r[slot]=dict(key=event['key'],at=t,error=True)
    c.execute("UPDATE active_events SET status='失效' WHERE status='待看' AND (at<? OR key IN (SELECT key FROM active_events WHERE status='待看' ORDER BY at DESC,rowid DESC LIMIT -1 OFFSET 60))",(t-7*DAY,))
    c.execute("DELETE FROM active_events WHERE at<? OR rowid IN (SELECT rowid FROM active_events WHERE status!='待看' ORDER BY rowid DESC LIMIT -1 OFFSET 1000)",(t-35*DAY,))


def toast():
    from winotify import Notification
    Notification(app_id='Personal Workspace',title='主动建议',msg='有新的本地建议，请打开工作台查看。').show()


def tick():
    try:
        _tick()
    except Exception:
        logging.warning('Active check failed')


def _tick():
    with guard:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            r=read(c)
            if closing or not authorized(c,r):
                return
            current=now()
            t=stamp(current)
            if t<r.get('last',0):
                return
            scan(c,r,t)
            r['last']=t
            save(c,r)
            v=r['rule']
            if not v['notify'] or (current.hour-v['quiet'])%24<(v['resume']-v['quiet'])%24:
                return
            if r.get('day')!=str(current.date()):
                r.update(day=str(current.date()),count=0)
            if t-r.get('sent',0)<3600 or r['count']>=v['limit']:
                return
            keys=[(e['key'],) for e in c.execute("SELECT * FROM active_events WHERE status='待看' AND sent=0 AND wake<=?",(t,))
                  if e['kind'] not in r['mute'] and evidence(c,r,e,t)]
            if not keys:
                return
            c.executemany('UPDATE active_events SET sent=1 WHERE key=?',keys)
            r.update(sent=t,count=r['count']+1)
            save(c,r)
        with db() as c:
            if not authorized(c,read(c)):
                return
        try:
            toast()
        except Exception:
            with db() as c:
                emit(c,'规则','','notify','通知失败，未重发',None,None,t,'记录')


def stop():
    global closing
    with guard:
        closing=True


def message(c,e):
    return c.execute("""SELECT id,subject,received,todo,done FROM mail_messages
                        WHERE account=? AND validity=? AND uid=?""",(e['account'],*e['obj'].split('/'))).fetchone()


def evidence(c,r,e,t):
    obj=e['obj']
    src=e['source']
    stale=' · Canvas 未同步或已过期' if not r['fresh'] and src in ('邮件','Canvas') else ''
    if r['fresh'] and t-r['fresh']>DAY and src in ('邮件','Canvas'):
        stale=' · Canvas 同步过期'
    if src=='邮件':
        if int(e['account']) not in r['accounts']:
            return ''
        m=message(c,e)
        if not m or m['done'] or (e['status']=='已采纳' and not m['todo']):
            return ''
        subject=m['subject'] or ''
        matches=[]
        exact=[]
        if r['fresh']:
            for a in assignments(c):
                if re.search(re.escape(a['id'])+r'(?![0-9])',subject):
                    exact.append(a)
                elif a['title'] and a['course'] and a['title'] in subject and a['course'] in subject:
                    matches.append(a)
        matches=exact or matches
        link='同名或证据不足'
        dates=re.findall(r'\d{4}-\d{2}-\d{2}',subject)
        if len(matches)>1 and len(dates)==1 and ('北京时间' in subject or '+08:00' in subject):
            matches=[a for a in matches if a['due'] and study.fmt(a['due'])[:10]==dates[0]]
        if len(matches)==1:
            a=matches[0]
            link=f"{a['course']} · {a['title']} · Canvas "+(study.fmt(a['due']) if a['due'] else '日期未知')
            if dates and a['due'] and study.fmt(a['due'])[:10] not in dates:
                link+=' · 来源日期冲突'
            if a['submitted'] or a['local']:
                link+=' · 已处理'
        account=c.execute('SELECT synced,error FROM mail_accounts WHERE id=?',(e['account'],)).fetchone()
        if not account or account['error'] or t-account['synced']>DAY:
            stale+=' · 邮箱同步状态待核对'
        return f"账号 {e['account']} · {study.fmt(m['received'])} · {subject[:160]} → {link}。仅线索，日期和时区请核对，不改截止时间"+stale
    if src=='Canvas':
        if e['account']!=r['owner']:
            return ''
        a=c.execute('SELECT * FROM ddl WHERE id=?',(obj,)).fetchone()
        if not a:
            return ''
        prev=json.loads(e['before'])
        return a['course']+' · '+a['title']+' · '+(study.fmt(prev[0]) if prev and prev[0] else '未知')+' → '+(study.fmt(a['due']) if a['due'] else '未知')+stale
    if src=='日程':
        a=c.execute('SELECT title,start FROM schedule WHERE id=?',(obj,)).fetchone()
        other=json.loads(e['after'])[3]
        return (a[0]+' · '+study.fmt(a[1])+(f' 与日程 #{other} 重叠' if other else '')) if a else ''
    if src=='任务':
        return obj[:8]+' · '+json.loads(e['after'])[0]
    return '每周检查已到时间，查看下周截止的作业'


@router.get('')
def center():
    with guard,db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        enabled=authorized(c,r)
        current=now()
        t=stamp(current)
        items=[]
        report={}
        if enabled:
            scan(c,r,t)
            save(c,r)
            projections={}
            for e in c.execute("SELECT * FROM active_events WHERE status IN ('待看','已采纳') ORDER BY at DESC"):
                if e['wake']>t or e['kind'] in r['mute'] or (e['status']=='已采纳' and e['kind']!='邮件待办'):
                    continue
                reason=evidence(c,r,e,t)
                if reason:
                    if e['source'] in ('Canvas','每周') and r['fresh'] and 0<=t-r['fresh']<=DAY:
                        weekly=e['source']=='每周'
                        if weekly not in projections:
                            try:
                                projections[weekly]=calculate(c,r,t,weekly)
                            except HTTPException:
                                projections[weekly]=None
                        data=projections[weekly]
                        if data is None:
                            reason+=' · 偏好冲突，请检查时间设置'
                        elif weekly:
                            reason+=f" · 建议 {len(data['plan'])} 段，缺口 {data['total']} 分钟"
                        else:
                            risk=next((a for a in data['risks'] if a['id']==e['obj']),None)
                            if risk:
                                reason+=f" · 剩余 {risk['remaining']} 分钟，已排 {risk['arranged']}，可补 {risk['free']}，缺口 {risk['gap']}"
                    items.append(dict(key=e['key'],source=e['source'],kind=e['kind'],at=e['at'],status=e['status'],reason=reason))
            start=midnight(current.date())-current.weekday()*DAY
            summary=c.execute("""SELECT count(*),sum(done),sum(end<? AND done=0)
                   FROM schedule WHERE start>=? AND start<?""",(t,start,start+7*DAY)).fetchone()
            delayed=c.execute("SELECT count(*) FROM active_events WHERE account=? AND kind='截止延期' AND at>=?",(r['owner'],start)).fetchone()[0]
            due=[a for a in assignments(c) if not a['submitted'] and not a['local']] if r['fresh'] else []
            upcoming=[a for a in due if a['due'] and start+7*DAY<=a['due']<start+14*DAY]
            report=dict(total=summary[0],done=summary[1] or 0,late=summary[2] or 0,delayed=delayed,
                        missing=sum(not a['due'] for a in due),coverage=len(due),next=len(upcoming),
                        first=upcoming[0]['title'] if upcoming else '',fresh=r['fresh'])
        history=[dict(e) for e in c.execute("SELECT kind,at,status,source,sent FROM active_events ORDER BY rowid DESC LIMIT 30")]
        return dict(enabled=enabled,rule=r.get('rule'),items=items,history=history,report=report,mute=r.get('mute',[]))


@router.post('/item/{key}/{action}')
def respond(key:str,action:Literal['accept','undo','mute','later','ignore']):
    with guard,db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        check(authorized(c,r))
        t=stamp(now())
        scan(c,r,t)
        e=c.execute('SELECT * FROM active_events WHERE key=?',(key,)).fetchone()
        check(e and e['status']==('已采纳' if action=='undo' else '待看') and evidence(c,r,e,t))
        if action=='mute':
            r['mute'].append(e['kind'])
        if e['kind']=='邮件待办' and action in ('accept','undo'):
            m=message(c,e)
            check(not json.loads(e['after'])[0] and m['todo']==int(action=='undo'))
            c.execute('UPDATE mail_messages SET todo=? WHERE id=?',(int(action=='accept'),m['id']))
        check(action!='undo' or e['kind']=='邮件待办')
        status=dict(accept='已采纳',undo='已撤销',mute='静音',later='待看',ignore='忽略')[action]
        c.execute('UPDATE active_events SET status=?,wake=?,sent=0 WHERE key=?',(status,t+3600,key))
        if action=='accept':
            c.execute('UPDATE active_events SET wake=? WHERE key=?',(t,key))
        save(c,r)
    return True


class Hours(Strict):
    obj:str
    estimate:int|None=Field(None,ge=15,le=1440)
    actual:int|None=Field(None,ge=0,le=10000)
    expected:int|None=None


def correct_hours(c,owner,obj,actual,expected,check_expected=True):
    if c.execute("SELECT 1 FROM study_timers WHERE owner=? AND obj=? AND phase!='closed'",(owner,obj)).fetchone():
        raise HTTPException(409,'请先核对并结束计时，再修正累计分钟')
    row=c.execute('SELECT actual FROM active_hours WHERE owner=? AND obj=?',(owner,obj)).fetchone()
    check(not check_expected or (row[0] if row else None)==expected)
    if not row or row[0]!=actual:
        c.execute('UPDATE study_timers SET carry=0 WHERE owner=? AND obj=?',(owner,obj))
    c.execute('''INSERT INTO active_hours VALUES(?,?,NULL,?)
                 ON CONFLICT(owner,obj) DO UPDATE SET actual=excluded.actual''',(owner,obj,actual))


@router.post('/hours')
def hours(data:Hours):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        check(authorized(c,r) and r['fresh'] and any(a['id']==data.obj for a in assignments(c)))
        if 'actual' in data.model_fields_set:
            correct_hours(c,r['owner'],data.obj,data.actual,data.expected,'expected' in data.model_fields_set)
        if 'estimate' in data.model_fields_set:
            c.execute('''INSERT INTO active_hours VALUES(?,?,?,NULL)
                         ON CONFLICT(owner,obj) DO UPDATE SET estimate=excluded.estimate''',
                      (r['owner'],data.obj,data.estimate))
    return True


def source_rows(c,owner,a,point=None):
    # Local documents are explicitly assigned a course. Canvas snapshots also
    # need the same account and numeric course path, even for equal display names.
    query="""SELECT s.id,s.name,s.rev,b.seq,b.locator,b.terms,b.excerpt,s.updated
             FROM kb_sources s JOIN kb_chunks b ON b.source=s.id
             WHERE s.allowed=1 AND s.state='就绪' AND s.course=? AND s.parser=?
             AND (s.origin='' OR (s.owner=? AND EXISTS(
               SELECT 1 FROM ddl d WHERE d.id=s.origin AND d.course=s.course AND d.source=?
               AND (d.id=? OR substr(d.id,1,?)=?))))"""
    prefix=a['id'].rsplit('/',1)[0]+'/' if '/' in a['id'] else ''
    params=[a['course'],indexing.PARSER,bytes.fromhex(owner),config().canvas_url,a['id'],
            len(prefix),prefix or None]
    if point:
        query+=' AND s.id=? AND s.rev=? AND b.seq=?'
        params.extend(point)
    return c.execute(query,params)


def citation(h):
    return {k:h[k] for k in ('id','name','rev','seq','locator')}


def citations(c,r,a):
    if not r['rule']['materials'] or not a['course']:
        return []
    title=a['title'].casefold().strip()
    topic=re.sub(r'^(?:第[一二三四五六七八九十\d]+次)?(?:作业|实验|练习)[\d：:、.\s-]*|(?:实验报告|实验|作业|练习)$','',title).strip()
    if len(topic)<2:
        topic=title
    words=indexing.terms(topic)
    if not words:
        return []
    hits=[]
    for h in source_rows(c,r['owner'],a):
        text=(h['excerpt'] or '').casefold()
        coverage=len(words.intersection((h['terms'] or '').split()))/len(words)
        if topic in text or coverage>=.6:
            score=(title in text,topic in text,coverage,h['updated'] or 0)
            hits.append((score,citation(h)))
    hits.sort(key=lambda x:(x[1]['id'],x[1]['seq']))
    hits.sort(key=lambda x:x[0],reverse=True)
    return [dict(h,scope=digest(['learning',r['owner'],a['id']])) for _,h in hits[:5]]


def same_course(a,b):
    if not a['course'] or b['course']!=a['course']:
        return False
    # Canvas assignment IDs include the course path. Older local keys may not.
    return ('/' not in a['id'] or '/' not in b['id'] or
            a['id'].rsplit('/',1)[0]==b['id'].rsplit('/',1)[0])


def estimate_for(a,tasks,logged,opts,default):
    manual=logged.get(a['id'],{}).get('estimate')
    if manual:
        return manual,'用户估计'
    if 'minutes' in opts:
        return opts['minutes'],'授权偏好'
    samples=[logged[b['id']]['actual'] for b in tasks if b['id']!=a['id'] and same_course(a,b)
             and (b['submitted'] or b['local']=='done') and (logged.get(b['id'],{}).get('actual') or 0)>0]
    if len(samples)>=3:
        return min(1440,int(median(samples))),f'同课 {len(samples)} 项实际中位数'
    return default,'样本不足，默认估算'


def calculate(c,r,at,weekly,*,include_citations=True):
    current=datetime.fromtimestamp(at,TZ)
    monday=midnight(current.date())+(7-current.weekday())*DAY
    tasks=assignments(c) if r['fresh'] else []
    active=[a for a in tasks if not a['submitted'] and not a['local'] and
            (not weekly or a['due'] and monday<=a['due']<monday+7*DAY)]
    courses={a['course'] for a in active}
    opts={}
    refs={}
    if r['rule']['memory']:
        for h in retrieval.retrieve('study',(c,next(iter(courses)) if len(courses)==1 else '',False),'local'):
            k,v=json.loads(h.excerpt)
            opts.setdefault('minutes' if k=='workload' else k,v)
            refs[h.key]=h.rev
    if opts.pop('period',None):
        opts['start_at']=max('18:00',opts.get('start_at','09:00'))
    try:
        settings=study.Study(**opts)
    except ValidationError:
        raise HTTPException(409,'学习偏好有冲突，请检查起止时间')
    logged={e['obj']:dict(e) for e in c.execute('SELECT obj,estimate,actual FROM active_hours WHERE owner=?',(r['owner'],))}
    busy=[dict(e) for e in c.execute("""SELECT s.*,CASE WHEN o.owner=? THEN b.assignment END assignment,
            CASE WHEN b.assignment IS NOT NULL AND o.owner IS NOT ? THEN 1 ELSE 0 END reserved,w.series FROM schedule s
            LEFT JOIN study_blocks b ON b.event_id=s.id LEFT JOIN weekly_events w ON w.event_id=s.id
            LEFT JOIN study_owners o ON o.event_id=s.id
            WHERE s.end>? AND s.start<? ORDER BY s.start,s.id""",(r['owner'],r['owner'],at-30*DAY,midnight(current.date())+60*DAY))]
    estimates={}
    risks=[]
    moves={}
    # Earlier sessions count towards today's cap, even when they no longer
    # reduce the remaining work. Keep original timestamps for the daily totals.
    day_start=midnight(current.date())
    usable=[dict(e) for e in busy if e['end']>day_start-600]
    for a in active:
        k=a['id']
        log=logged.get(k,{})
        estimate,basis=estimate_for(a,tasks,logged,opts,settings.minutes)
        actual=log.get('actual')
        estimates[k]=max(0,estimate-(actual or 0))
        blocks=[b for b in busy if b['assignment']==k]
        arranged=0
        for b in usable:
            if b['assignment']!=k or b['end']<=at:
                continue
            conflict=next((e for e in busy if e['id']!=b['id'] and e['start']<b['end'] and e['end']>b['start']),None)
            if b['done'] or not a['due'] or b['end']>a['due']-1800 or conflict:
                b['reserved']=True
                b['assignment']=None
                if not b['done'] and not b['series'] and b['start']>at:
                    b['reason']=('与「'+conflict['title']+'」重叠' if conflict else '未在截止前 30 分钟结束')
                    moves.setdefault(k,[]).append(b)
            else:
                arranged+=(b['end']-max(at,b['start']))//60
        risks.append(dict(**a,estimate=estimate,manual=log.get('estimate'),actual=actual,basis=basis,
                          remaining=estimates[k],arranged=arranged,completed=sum(b['done'] for b in blocks),
                          unknown=sum(b['end']<=at and not b['done'] for b in blocks),
                          refs=citations(c,r,a) if include_citations else []))
    plan=study.draft(settings,current=current,snapshot=(active,usable),estimates=estimates,moves=moves)['plan']
    reasons={b['id']:b['reason'] for blocks in moves.values() for b in blocks}
    for p in plan:
        if 'move' in p:
            p['reason']=reasons[p['move']]
    for a in risks:
        a['free']=sum((p['end']-p['start'])//60 for p in plan if p['assignment']==a['id'])
        a['gap']=max(0,a['remaining']-a['arranged']-a['free'])
    finished=[dict(id=a['id'],title=a['title'],course=a['course'],actual=logged.get(a['id'],{}).get('actual'),
                   manual=logged.get(a['id'],{}).get('estimate')) for a in tasks if a['submitted'] or a['local']=='done']
    return dict(plan=plan,finished=finished,risks=risks,total=sum(a['gap'] for a in risks),prefs=opts,refs=refs,
                fresh=r['fresh'],snapshot=digest([tasks,busy,logged,r['rule']]))


@router.post('/draft')
def draft(weekly:bool=False):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        check(authorized(c,r))
        t=stamp(now())
        result=calculate(c,r,t,weekly)
        token=uuid.uuid4().hex
        c.execute('DELETE FROM active_plan')
        c.execute('INSERT INTO active_plan VALUES(?,?,?,?)',(token,t,digest(result),weekly))
        return dict(**result,token=token,stale=not 0<=t-r['fresh']<=DAY or not r['fresh'])


class Approval(Strict):
    token:str
    selected:list[int]=Field(min_length=1,max_length=60)


@router.post('/confirm')
def confirm(body:Approval):
    with guard,db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=read(c)
        p=c.execute('SELECT * FROM active_plan WHERE token=?',(body.token,)).fetchone()
        t=stamp(now())
        check(p and authorized(c,r) and 0<=t-p['at']<600 and r['fresh'] and 0<=t-r['fresh']<=DAY)
        data=calculate(c,r,p['at'],p['weekly'])
        check(digest(data)==p['digest'])
        ids=body.selected
        check(len(set(ids))==len(ids) and min(ids)>=0 and max(ids)<len(data['plan']))
        items=[data['plan'][i] for i in ids]
        for e in items:
            if 'move' in e:
                changed=c.execute("""UPDATE schedule SET start=0,end=0
                    WHERE id=? AND start=? AND end=? AND start>? AND done=0
                    AND NOT EXISTS (SELECT 1 FROM weekly_events WHERE event_id=schedule.id)""",
                    (e['move'],*e['old'],t))
                check(changed.rowcount==1)
        study.check_limits(c,study.Study(**data['prefs']),items)
        result=study.insert_checked(c,items,allow_moves=True)
        check(r['owner']==_identity(config()).hex())
        c.execute('DELETE FROM active_plan')
        scan(c,r,t)
        save(c,r)
        emit(c,'审批',r['owner'],'plan','确认调整',None,result,t,'已核实')
        return dict(ids=result)
