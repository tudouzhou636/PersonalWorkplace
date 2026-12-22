"""Deterministic, deadline-first study planning, independent of the model."""
from datetime import date, datetime, timedelta, time
from fastapi import HTTPException
from pydantic import BaseModel,Field,model_validator
from ..config_manager import config
from ..database import rows, stamp, now, midnight, TZ


class Study(BaseModel):
    first_day:date|None=None
    days:int=Field(14,ge=1,le=60)
    start_at:time=time(9)
    stop_at:time=time(22)
    minutes:int=Field(120,ge=15,le=1440)
    block:int=Field(45,ge=15,le=180)
    daily:int=Field(180,ge=15,le=720)
    weekends:bool=True
    keyword:str=''
    exclude:list[date]=[]
    workload:dict[str,int]={}

    @model_validator(mode='after')
    def check(self):
        if self.start_at>=self.stop_at or self.start_at.tzinfo or self.stop_at.tzinfo:
            raise ValueError('请检查学习时间范围')
        if any(not 15<=v<=1440 for v in self.workload.values()):
            raise ValueError('单项学习时间应为 15 至 1440 分钟')
        return self


def fmt(t):
    return datetime.fromtimestamp(t,TZ).strftime('%Y-%m-%d %H:%M')


def draft(s:Study, allowed=None, *, current=None, snapshot=None, estimates=None):
    current=current or now()
    start=max(current.date(),s.first_day or current.date())
    until=start+timedelta(days=s.days)
    ts=stamp(current)
    tasks=snapshot[0] if snapshot else rows("""SELECT * FROM ddl WHERE source=? AND submitted=0 AND local=''
                ORDER BY due IS NULL,due,title""",(config().canvas_url,))
    tasks=[t for t in tasks if (allowed is None or t['id'] in allowed) and s.keyword.casefold() in (t['course']+' '+t['title']).casefold()]
    items=[t for t in tasks if t['due'] and t['due']>ts]
    past=sum(bool(t['due'] and t['due']<=ts) for t in tasks)
    missing=sum(t['due'] is None for t in tasks)
    busy=snapshot[1] if snapshot else rows("""SELECT s.start,s.end,b.assignment FROM schedule s LEFT JOIN study_blocks b ON s.id=b.event_id
                 WHERE s.end>? AND s.start<? ORDER BY s.start""",(midnight(start),midnight(until)))
    slots=[]
    for i in range(s.days):
        d=start+timedelta(days=i)
        if d in s.exclude or (not s.weekends and d.weekday()>=5):
            continue
        begin=max(stamp(datetime.combine(d,s.start_at,TZ)),((ts+599)//300)*300)
        end=stamp(datetime.combine(d,s.stop_at,TZ))
        used=sum(max(0,min(e['end'],midnight(d)+86400)-max(e['start'],midnight(d)))//60 for e in busy if e['assignment'])
        free=[]
        for e in busy:
            if e['end']+600<=begin or e['start']-600>=end:
                continue
            if e['start']-600>begin:
                free.append([begin,e['start']-600])
            begin=max(begin,e['end']+600)
        if begin<end:
            free.append([begin,end])
        slots.append([free,max(0,s.daily-used)])
    plan=[]
    notes=[]
    expected=0
    for t in items:
        estimate=next((v for k,v in s.workload.items() if k and k.casefold() in t['title'].casefold()),s.minutes)
        if estimates:
            estimate=estimates[t['id']]
        assigned=sum((e['end']-e['start'])//60 for e in busy if e['assignment']==t['id'] and e['end']>ts)
        left=max(0,estimate-assigned)
        expected+=left
        cutoff=t['due']-1800
        for day in slots:
            if not left or len(plan)>=60:
                break
            for span in day[0]:
                while left and len(plan)<60:
                    capacity=min(day[1],s.block,(min(span[1],cutoff)-span[0])//60)
                    if capacity<min(15,left):
                        break
                    length=min(capacity,left)
                    if 0<left-length<15 and length>=30:
                        length=left-15
                    a,b=span[0],span[0]+length*60
                    plan.append(dict(title=('学习 · '+t['title'])[:250],start=a,end=b,
                                     category='学习',reminder=-1,assignment=t['id'],due=t['due'],course=t['course']))
                    span[0]=b+600
                    day[1]-=length
                    left-=length
        if left:
            notes.append(f"「{t['title']}」还差 {left} 分钟，可延长计划或调整每日上限。")
    plan.sort(key=lambda e:e['start'])
    total=sum((e['end']-e['start'])//60 for e in plan)
    lines=[f'{start} 至 {until-timedelta(days=1)} · 建议 {len(plan)} 个学习时段，共 {total} 分钟。',
           f"按截止时间排序，{s.start_at:%H:%M}–{s.stop_at:%H:%M}，每项默认 {s.minutes} 分钟，每天最多 {s.daily} 分钟。已避开日程，预留 10 分钟间隔，最晚提前 30 分钟结束。"]
    if not items:
        lines.append('没有匹配的未到期作业。可先同步 Canvas，或调整课程关键词。')
    elif not plan and not notes:
        lines.append('已有学习日程覆盖预计用时。')
    if past or missing:
        lines.append(f'未排入 {past} 项已过期、{missing} 项无截止时间的作业。')
    return dict(text='\n'.join(lines+notes[:8]),plan=plan,expected=expected,excluded=past+missing,settings=s.model_dump(mode='json'),
                refs=[dict(kind='ddl',key=t['id'],title=t['title'],detail=t['course']+' · 截止 '+fmt(t['due'])) for t in items[:12]])


def insert_checked(c,items,*,allow_moves=False):
    cfg=config()
    t=stamp(now())
    ids=[]
    for e in items:
        if e['start']<=t or e['end']<=e['start']:
            raise HTTPException(409,'部分时段已经过去，请重新生成建议')
        if e.get('assignment'):
            task=c.execute("SELECT due FROM ddl WHERE id=? AND source=? AND submitted=0 AND local=''",
                           (e['assignment'],cfg.canvas_url)).fetchone()
            if not task or task['due']!=e['due'] or e['end']>task['due']-1800:
                raise HTTPException(409,'作业状态或截止时间已变化，请重新规划')
        gap=600 if e.get('assignment') else 0
        if c.execute('SELECT 1 FROM schedule WHERE start<? AND end>?',(e['end']+gap,e['start']-gap)).fetchone():
            raise HTTPException(409,'该时段已有日程或间隔不足。没有写入，请重新规划或取消勾选冲突项。')
        if allow_moves and 'move' in e:
            row=c.execute('SELECT * FROM schedule WHERE id=? AND start=0 AND end=0 AND done=0',(e['move'],)).fetchone()
            if not row:
                raise HTTPException(409,'日程已变化')
            e.update(category=row['category'],location=row['location'],reminder=row['reminder'])
            c.execute('UPDATE schedule SET start=?,end=? WHERE id=?',(e['start'],e['end'],e['move']))
            ids.append(e['move'])
            continue
        event_id=c.execute('INSERT INTO schedule(title,start,end,category,reminder,location) VALUES(?,?,?,?,?,?)',
                           (e['title'],e['start'],e['end'],e['category'],e['reminder'],e.get('location',''))).lastrowid
        if e.get('assignment'):
            c.execute('INSERT INTO study_blocks VALUES(?,?)',(event_id,e['assignment']))

        ids.append(event_id)
    for key,e in zip(ids,items):
        row=c.execute('''SELECT s.title,s.start,s.end,s.category,s.reminder,s.location,b.assignment
                         FROM schedule s LEFT JOIN study_blocks b ON s.id=b.event_id WHERE s.id=?''',(key,)).fetchone()
        if not row or any(row[k]!=e.get(k,'' if k=='location' else None) for k in row.keys()):
            raise RuntimeError('verification')
    if len(set(ids))!=len(items):
        raise RuntimeError('count')
    return ids

def check_limits(c,settings,items):
    # Include study sessions added since drafting, even when they do not overlap.
    totals={}
    for item in items:
        if not item.get('assignment'):
            continue
        day=datetime.fromtimestamp(item['start'],TZ).date()
        a=midnight(day)
        if day not in totals:
            totals[day]=c.execute('''SELECT coalesce(sum((min(s.end,?)-max(s.start,?))/60),0)
                FROM schedule s JOIN study_blocks b ON b.event_id=s.id
                WHERE s.start<? AND s.end>?''',(a+86400,a,a+86400,a)).fetchone()[0]
        totals[day]+=(item['end']-item['start'])//60
        if totals[day]>settings.daily:
            raise HTTPException(409,'当天学习总时长已变化，请重新规划')
