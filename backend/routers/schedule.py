from datetime import date, datetime, timedelta
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, HTTPException
from ..database import TZ, db, rows, stamp

router = APIRouter(prefix='/schedule')


class Event(BaseModel):
    title: str = Field(min_length=1,max_length=250)
    start: datetime
    end: datetime
    category: str = '个人'
    location: str | None = Field(None,max_length=250,description='地点，未说明时留空')
    reminder: int | None = Field(None,ge=-1,le=43200,description='提前分钟数，未要求提醒时留空或填 -1，0 为准时')
    done: bool = False

    @model_validator(mode='after')
    def check(self):
        self.title = self.title.strip()
        self.location = (self.location or '').strip()
        if self.reminder is None:
            self.reminder = -1
        if not self.title or stamp(self.end)<=stamp(self.start):
            raise ValueError('请填写标题，结束时间需晚于开始时间')
        return self

    def values(self):
        return self.title,stamp(self.start),stamp(self.end),self.category,self.reminder,self.done,self.location


class ScheduleInput(Event):
    weekly_until: date | None = None


Scope = Literal['single','following']
WEEK = timedelta(days=7)
WEEK_SECONDS = int(WEEK.total_seconds())


@router.get('')
def listing():
    return rows("""SELECT s.*,w.series,w.slot,w.weekly_until FROM schedule s
                 LEFT JOIN weekly_events w ON w.event_id=s.id ORDER BY s.start,s.id""")


def save_one(c, values, key=None):
    if key is None:
        return c.execute("""INSERT INTO schedule(title,start,end,category,reminder,done,location)
                         VALUES(?,?,?,?,?,?,?)""",values).lastrowid
    if not c.execute("""UPDATE schedule SET title=?,start=?,end=?,category=?,reminder=?,done=?,location=?
                     WHERE id=?""",(*values,key)).rowcount:
        raise HTTPException(404,'日程已被删除')
    return key


def erase(c, key):
    if c.execute("SELECT 1 FROM study_timers WHERE event_id=? AND phase!='closed'",(key,)).fetchone():
        raise HTTPException(409,'请先结束或放弃该学习块的计时')
    c.execute('DELETE FROM study_refs WHERE event_id=?',(key,))
    c.execute('DELETE FROM study_owners WHERE event_id=?',(key,))
    c.execute('DELETE FROM weekly_events WHERE event_id=?',(key,))
    c.execute('DELETE FROM study_blocks WHERE event_id=?',(key,))
    c.execute('DELETE FROM schedule WHERE id=?',(key,))


def split_tail(c, current):
    # Use the original weekly slot, even when a single class was rescheduled.
    series,slot=current['series'],current['slot']
    tail=c.execute("""SELECT w.event_id,w.slot,s.done FROM weekly_events w
                    JOIN schedule s ON s.id=w.event_id WHERE series=? AND slot>=?""",
                   (series,slot)).fetchall()
    c.execute('DELETE FROM weekly_events WHERE series=? AND slot>=?',(series,slot))
    cutoff=date.fromisoformat(slot)-timedelta(days=1)
    c.execute('UPDATE weekly_events SET weekly_until=? WHERE series=?',(cutoff.isoformat(),series))
    return {(date.fromisoformat(r['slot'])-date.fromisoformat(slot))//WEEK:r for r in tail}


def save_weekly(c, item, key=None, current=None):
    first=datetime.fromtimestamp(stamp(item.start),TZ).date()
    until=item.weekly_until
    if until is None or until<first:
        raise HTTPException(422,'重复截止日期不能早于首次开始日期')
    count=(until-first)//WEEK+1
    if count>1000:
        raise HTTPException(422,'单次最多安排 1000 次，请缩短重复范围')
    if stamp(item.end)+(count-1)*WEEK_SECONDS>stamp(datetime.max.replace(tzinfo=TZ,microsecond=0)):
        raise HTTPException(422,'最后一次日程超出日期范围')
    series=uuid4().hex
    previous=split_tail(c,current) if current else {}
    last_index=((date.fromisoformat(current['weekly_until'])-date.fromisoformat(current['slot']))//WEEK
                if current else -1)
    # Keep IDs and completion state. A previously skipped week stays skipped.
    for i in range(count):
        old=previous.pop(i,None)
        if old is None and i<=last_index:
            continue
        values=list(item.values())
        values[1]+=i*WEEK_SECONDS
        values[2]+=i*WEEK_SECONDS
        if i:
            values[5]=old['done'] if old else False
        if i==0:
            key=saved=save_one(c,values,key)
        else:
            saved=save_one(c,values,old['event_id'] if old else None)
        c.execute('INSERT INTO weekly_events(event_id,series,slot,weekly_until) VALUES(?,?,?,?)',
                  (saved,series,(first+i*WEEK).isoformat(),until.isoformat()))
    for r in previous.values():
        erase(c,r['event_id'])
    return key


@router.post('')
def add(item: ScheduleInput):
    with db() as c:
        if getattr(item,'weekly_until',None):
            return save_weekly(c,item)
        return save_one(c,item.values())


@router.put('/{id}')
def update(id: int, item: ScheduleInput, scope: Scope='single'):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        current=c.execute('SELECT * FROM weekly_events WHERE event_id=?',(id,)).fetchone()
        if scope=='following' and not current:
            raise HTTPException(409,'重复日程已变更，请刷新后重试')
        if scope=='following' or (not current and item.weekly_until):
            save_weekly(c,item,id,current)
        else:
            save_one(c,item.values(),id)
    return True


@router.delete('/{id}')
def delete(id: int, scope: Scope='single'):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if scope=='following':
            current=c.execute('SELECT * FROM weekly_events WHERE event_id=?',(id,)).fetchone()
            if not current:
                raise HTTPException(409,'重复日程已变更，请刷新后重试')
            for r in split_tail(c,current).values():
                erase(c,r['event_id'])
        else:
            erase(c,id)
    return True
