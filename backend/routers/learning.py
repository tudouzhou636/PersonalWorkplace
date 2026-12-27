"""Local assignment review. Links carry identifiers only. No model or network."""
from contextlib import contextmanager
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from ..agent import active
from ..database import db, stamp
from .materials import _identity
from .indexes import gone

router=APIRouter(prefix='/learning')


def identity():
    return _identity(active.config()).hex()


def scope(owner,obj):
    return active.digest(['learning',owner,obj])


@contextmanager
def transaction(obj,token=None,*,recover=False):
    with db() as c:
        c.execute('BEGIN IMMEDIATE' if token is not None else 'BEGIN')
        cfg=active.config()
        owner=_identity(cfg).hex()
        if token is not None:
            active.check(token==scope(owner,obj))
        a=c.execute('''SELECT d.* FROM ddl d JOIN study_accounts b ON d.source=b.source
                       WHERE d.id=? AND d.source=? AND b.owner=?''',(obj,cfg.canvas_url,owner)).fetchone()
        # A sync may have removed the DDL while its timer was open. Only the
        # owner can review/close that session, without regaining document access.
        if not a and not (recover and c.execute('SELECT 1 FROM study_timers WHERE owner=? AND obj=?',
                                               (owner,obj)).fetchone()):
            raise HTTPException(409,'作业或账号已变化，请同步后重新打开')
        yield c,owner,dict(a) if a else None
        active.check(identity()==owner)


def blocks(c,owner,obj):
    return [dict(b) for b in c.execute('''SELECT s.id,s.start,s.end,s.done,s.title
                FROM schedule s JOIN study_blocks b ON b.event_id=s.id JOIN study_owners o ON o.event_id=s.id
                WHERE b.assignment=? AND o.owner=? ORDER BY s.start,s.id''',(obj,owner))]


def timer_info(row,t):
    if not row or row['phase']=='closed':
        return None
    running=row['phase'] in ('running','review')
    return dict(event=row['event_id'],obj=row['obj'],session=row['session'],phase=row['phase'],
                started=row['started'],confirmed=row['elapsed'],
                seconds=row['elapsed']+(max(0,t-row['started']) if running else 0))


@router.get('/blocks')
def listing():
    with db() as c:
        owner=identity()
        events={b[0]:b[1] for b in c.execute('''SELECT b.event_id,b.assignment FROM study_blocks b
                JOIN study_owners o ON o.event_id=b.event_id JOIN ddl d ON d.id=b.assignment
                JOIN study_accounts a ON a.source=d.source
                WHERE o.owner=? AND a.owner=? AND d.source=?''',(owner,owner,active.config().canvas_url))}
        row=c.execute("SELECT * FROM study_timers WHERE owner=? AND phase!='closed'",(owner,)).fetchone()
        active.check(identity()==owner)
        return dict(events=events,open=timer_info(row,stamp(active.now())))


@router.get('')
def overview(id:str,materials:bool=False):
    with transaction(id,recover=True) as (c,owner,a):
        t=stamp(active.now())
        row=c.execute('SELECT * FROM study_timers WHERE owner=? AND obj=?',(owner,id)).fetchone()
        if not a:
            return dict(detached=True,blocks=[],refs=[],timer=timer_info(row,t),
                        session=row['session'],scope=scope(owner,id))
        rule=active.read(c)
        enabled=rule.get('enabled') and active.binding_valid(c,rule)
        opts=rule['rule'] if enabled else {}
        local=dict(owner=owner,fresh=t,rule=dict(memory=bool(opts.get('memory')),materials=False))
        warning=''
        try:
            data=active.calculate(c,local,t,False,include_citations=False)
        except HTTPException as exc:
            if not local['rule']['memory'] or exc.status_code!=409:
                raise
            local['rule']['memory']=False
            warning='学习偏好存在冲突，暂按默认时段估算。'
            data=active.calculate(c,local,t,False,include_citations=False)
        risk=next((r for r in data['risks'] if r['id']==id),None)
        if risk is None:
            logged={r['obj']:dict(r) for r in c.execute('SELECT * FROM active_hours WHERE owner=?',(owner,))}
            estimate,basis=active.estimate_for(a,active.assignments(c),logged,data['prefs'],120)
            actual=logged.get(id,{}).get('actual')
            risk=dict(id=id,title=a['title'],course=a['course'],estimate=estimate,basis=basis,actual=actual,
                      remaining=max(0,estimate-(actual or 0)),arranged=0,free=0)
        items=blocks(c,owner,id)
        for b in items:
            b['refs']=[]
            for link in c.execute('SELECT source,rev,seq FROM study_refs WHERE event_id=?',(b['id'],)):
                source=active.source_rows(c,owner,a,tuple(link)).fetchone()
                if source:
                    b['refs'].append(active.citation(source))
        local['rule']['materials']=materials
        # Here the gap excludes unconfirmed proposals. A separate field shows
        # the projected gap if the full suggestion were accepted.
        risk.update(blocks=items,refs=active.citations(c,local,a),scope=scope(owner,id),warning=warning,
                    session=row['session'] if row else '',timer=timer_info(row,t),
                    carry=row['carry'] if row else 0,projected=risk.get('gap'),
                    gap=max(0,risk['remaining']-risk['arranged']))
        return risk


class Target(active.Strict):
    obj:str
    scope:str


class Point(active.Strict):
    id:str
    rev:int
    seq:int


class Reading(Target):
    ref:Point


def resolve(c,owner,a,ref):
    if not a['course']:
        raise HTTPException(410,gone)
    row=active.source_rows(c,owner,a,(ref.id,ref.rev,ref.seq)).fetchone()
    if not row:
        raise HTTPException(410,gone)
    return row


@router.post('/page')
def page(data:Reading):
    with transaction(data.obj,data.scope) as (c,owner,a):
        row=resolve(c,owner,a,data.ref)
        return dict(**active.citation(row),excerpt=row['excerpt'])


class Link(Target):
    event:int
    refs:list[Point]=Field(max_length=8)


@router.post('/link')
def attach(data:Link):
    with transaction(data.obj,data.scope) as (c,owner,a):
        active.check(any(b['id']==data.event for b in blocks(c,owner,data.obj)))
        points=set()
        for ref in data.refs:
            resolve(c,owner,a,ref)
            points.add((data.event,ref.id,ref.rev,ref.seq))
        c.execute('DELETE FROM study_refs WHERE event_id=?',(data.event,))
        c.executemany('INSERT INTO study_refs VALUES(?,?,?,?)',sorted(points))
    return True


class Correction(Target):
    actual:int|None=Field(ge=0,le=10000)
    expected:int|None


@router.post('/correct')
def correct(data:Correction):
    with transaction(data.obj,data.scope) as (c,owner,a):
        active.correct_hours(c,owner,data.obj,data.actual,data.expected)
    return True


class Clock(Target):
    event:int
    action:Literal['start','pause','resume','finish','discard']
    session:str=''
    minutes:int|None=Field(None,ge=0,le=10000)


@router.post('/clock')
def clock(data:Clock):
    with transaction(data.obj,data.scope,recover=data.action in ('finish','discard')) as (c,owner,a):
        key=(owner,data.obj)
        t=stamp(active.now())
        row=c.execute('SELECT * FROM study_timers WHERE owner=? AND obj=?',key).fetchone()
        active.check(data.session==(row['session'] if row else ''))
        if data.action=='start':
            active.check(any(b['id']==data.event for b in blocks(c,owner,data.obj)))
            if c.execute("SELECT 1 FROM study_timers WHERE owner=? AND phase!='closed'",(owner,)).fetchone():
                raise HTTPException(409,'已有未结束的学习计时，请先在日程管理中核对')
            session=uuid4().hex
            c.execute("""INSERT OR REPLACE INTO study_timers VALUES(?,?,?,?,'running',?,0,?)""",
                      (*key,data.event,session,t,row['carry'] if row else 0))
            return dict(session=session)
        active.check(row and row['event_id']==data.event)
        phase=row['phase']
        if phase=='closed':
            active.check(data.action in ('finish','discard'))
            return dict(session=data.session)
        elapsed=row['elapsed']
        carry=row['carry']
        if phase=='running':
            active.check(t>=row['started'] or data.action=='discard' or data.minutes is not None)
            elapsed+=max(0,t-row['started'])
        if data.action=='pause':
            active.check(phase=='running')
            phase='paused'
        elif data.action=='resume':
            active.check(phase=='paused')
            phase='running'
        else:
            if data.action=='finish':
                if phase=='review' and data.minutes is None:
                    raise HTTPException(409,'上次计时中断，请核对本次总分钟后再保存')
                if data.minutes is not None:
                    elapsed=data.minutes*60
                minutes,carry=divmod(elapsed+carry,60)
                old=c.execute('SELECT actual FROM active_hours WHERE owner=? AND obj=?',key).fetchone()
                total=((old[0] or 0) if old else 0)+minutes
                if total>10000:
                    raise HTTPException(409,'累计超过 10000 分钟，请先核对本次时长')
                c.execute('''INSERT INTO active_hours VALUES(?,?,NULL,?)
                             ON CONFLICT(owner,obj) DO UPDATE SET actual=excluded.actual''',(*key,total))
            phase='closed'
        c.execute('''UPDATE study_timers SET phase=?,started=?,elapsed=?,carry=?
                     WHERE owner=? AND obj=?''',(phase,t,elapsed,carry,*key))
        return dict(session=data.session)
