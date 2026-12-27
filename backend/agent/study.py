"""Deterministic, deadline-first study planning, independent of the model."""
from collections import Counter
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


# A deterministic trial budget keeps feedback verification and active confirmation
# reproducible even when the machine is under load.
MAX_REORDERS = 24
LOOKBACK = 6


def _minutes_on(e,day):
    return max(0,min(e['end'],day+86400)-max(e['start'],day))//60


def _greedy(order,needs,slots,limits,block,moves):
    """Run the deadline-first allocator on private copies of the free spans."""
    spans=[list(span) for span in slots]
    daily=limits.copy()
    missing=needs.copy()
    plan=[]
    for t in order:
        if len(plan)>=60:
            break
        key=t['id']
        cutoff=t['due']-1800
        options=moves.get(key,())
        placed=0
        for i,span in enumerate(spans):
            if not missing[key] or len(plan)>=60 or span[0]>=cutoff:
                break
            day=span[2]
            while missing[key] and len(plan)<60:
                # Only a proposed move can release its original daily charge.
                old=options[placed] if placed<len(options) else None
                available=daily[day]+(_minutes_on(old,day) if old else 0)
                capacity=min(available,block,(min(span[1],cutoff)-span[0])//60)
                left=missing[key]
                if capacity<min(15,left):
                    break
                length=min(capacity,left)
                if 0<left-length<15 and length>=30:
                    length=left-15
                a,b=span[0],span[0]+length*60
                entry=dict(title=('学习 · '+t['title'])[:250],start=a,end=b,
                           category='学习',reminder=-1,assignment=key,due=t['due'],course=t['course'])
                if old:
                    entry.update(move=old['id'],old=[old['start'],old['end']],title=old['title'])
                    for d in daily:
                        daily[d]+=_minutes_on(old,d)
                plan.append(entry)
                placed+=1
                missing[key]-=length
                daily[day]-=length
                span[0]=b+600
                # Adjacent day windows can be less than ten minutes apart.
                if i:
                    spans[i-1][1]=min(spans[i-1][1],a-600)
                if i+1<len(spans):
                    spans[i+1][0]=max(spans[i+1][0],b+600)
    plan.sort(key=lambda e:e['start'])
    return plan,missing


def _optimize(items,needs,slots,limits,block,moves):
    """Try local insertions without taking time from any baseline assignment."""
    order=[t for t in items if needs[t['id']]]
    args=(needs,slots,limits,block,moves)
    baseline,initial=_greedy(order,*args)
    if not any(initial.values()) or not baseline or len(order)<2:
        return baseline,initial

    def times(plan):
        return {(e['assignment'],e['start'],e['end']) for e in plan}

    original=times(baseline)

    def score(plan,gaps):
        return (sum(gaps.values()),sum('move' in e for e in plan),len(original-times(plan)))

    best_plan,best_gaps=baseline,initial
    best_score=score(baseline,initial)
    trials=0
    # Try the nearest earlier position first. Each insertion only changes the
    # prefix through j, so the next task is still in deadline order.
    for j in range(1,len(order)):
        if not best_gaps[order[j]['id']]:
            continue
        previous=order
        for i in reversed(range(max(0,j-LOOKBACK),j)):
            if trials>=MAX_REORDERS:
                return best_plan,best_gaps
            key=previous[i]['id']
            if needs[key]==best_gaps[key]:
                continue
            trial=previous.copy()
            trial.insert(i,trial.pop(j))
            trials+=1
            plan,gaps=_greedy(trial,*args)
            if any(gaps[k]>initial[k] for k in initial):
                continue
            candidate=score(plan,gaps)
            if candidate<best_score:
                best_score=candidate
                best_plan,best_gaps=plan,gaps
                order=trial
        if not best_score[0]:
            break
    return best_plan,best_gaps


def draft(s:Study, allowed=None, *, current=None, snapshot=None, estimates=None, moves=None):
    current=current or now()
    start=max(current.date(),s.first_day or current.date())
    until=start+timedelta(days=s.days)
    ts=stamp(current)
    tasks=snapshot[0] if snapshot else rows("""SELECT * FROM ddl WHERE source=? AND submitted=0 AND local=''
                ORDER BY due IS NULL,due,title""",(config().canvas_url,))
    tasks=[t for t in tasks if (allowed is None or t['id'] in allowed) and s.keyword.casefold() in (t['course']+' '+t['title']).casefold()]
    items=[t for t in tasks if t['due'] and t['due']>ts]
    items.sort(key=lambda t:t['due'])
    past=sum(bool(t['due'] and t['due']<=ts) for t in tasks)
    missing=sum(t['due'] is None for t in tasks)
    first,last=midnight(start),midnight(until)
    if snapshot:
        busy=snapshot[1]
    else:
        from ..routers.materials import _identity
        owner=_identity(config()).hex()
        busy=rows("""SELECT s.start,s.end,CASE WHEN o.owner=? THEN b.assignment END assignment,
                     b.assignment IS NOT NULL AS reserved FROM schedule s
                     LEFT JOIN study_blocks b ON s.id=b.event_id LEFT JOIN study_owners o ON o.event_id=s.id
                     WHERE s.end>? AND s.start<? ORDER BY s.start""",(owner,first-600,last+600))
    busy=sorted(busy,key=lambda e:e['start'])
    slots=[]
    limits={}
    for i in range(s.days):
        d=start+timedelta(days=i)
        if d in s.exclude or (not s.weekends and d.weekday()>=5):
            continue
        begin=max(stamp(datetime.combine(d,s.start_at,TZ)),((ts+599)//300)*300)
        end=stamp(datetime.combine(d,s.stop_at,TZ))
        day=midnight(d)
        used=sum(_minutes_on(e,day) for e in busy if e['assignment'] or e.get('reserved'))
        limits[day]=s.daily-used
        for e in busy:
            if e['end']+600<=begin or e['start']-600>=end:
                continue
            if e['start']-600>begin:
                slots.append((begin,e['start']-600,day))
            begin=max(begin,e['end']+600)
        if begin<end:
            slots.append((begin,end,day))
    assigned=Counter()
    for e in busy:
        # Active planning supplies its own horizon of valid future commitments.
        # In chat, the ten-minute margins are for conflict detection only.
        if not snapshot and (e['end']<=first or e['start']>=last):
            continue
        if e['assignment'] and e['end']>ts:
            assigned[e['assignment']]+=(e['end']-max(ts,e['start']))//60
    needs={}
    for t in items:
        estimate=next((v for k,v in s.workload.items() if k and k.casefold() in t['title'].casefold()),s.minutes)
        if estimates:
            estimate=estimates[t['id']]
        needs[t['id']]=max(0,estimate-assigned[t['id']])
    expected=sum(needs.values())
    plan,gaps=_optimize(items,needs,slots,limits,s.block,moves or {})
    notes=[f"当前方案中「{t['title']}」还差 {gaps[t['id']]} 分钟，可延长计划或调整每日上限。"
           for t in items if gaps[t['id']]]
    total=sum((e['end']-e['start'])//60 for e in plan)
    lines=[f'{start} 至 {until-timedelta(days=1)} · 建议 {len(plan)} 个学习时段，共 {total} 分钟。',
           f"优先安排临近截止的作业，有缺口时尝试调整顺序。{s.start_at:%H:%M}–{s.stop_at:%H:%M}，每项默认 {s.minutes} 分钟，每天最多 {s.daily} 分钟。已避开日程，预留 10 分钟间隔，最晚提前 30 分钟结束。"]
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
            if not row or e['old'][0]<=t:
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
