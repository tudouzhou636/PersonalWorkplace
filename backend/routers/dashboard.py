
from fastapi import APIRouter
from .. import config_manager as cm
from ..database import rows, midnight, now, stamp
from ..fetchers.tennis import follows

router = APIRouter()


def events(start,end,follow_only=True,include_done=False,include_sports=True):
    result = []
    def push(kind,key,title,at,until,detail='',done=False,advance=None):
        result.append(dict(kind=kind,id=key,title=title,start=at,end=until,
                           detail=detail,done=bool(done),advance=advance))
    for r in rows('SELECT * FROM schedule WHERE end>? AND start<?',(start,end)):
        if include_done or not r['done']:
            push('schedule',r['id'],r['title'],r['start'],r['end'],' · '.join(filter(None,(r['category'],r['location']))),r['done'],r['reminder'])
    cfg = cm.config()
    for r in rows("SELECT * FROM ddl WHERE source=? AND local='' AND submitted=0 AND due>=? AND due<?",
                  (cfg.canvas_url,start,end)):
        push('ddl',r['id'],r['title'],r['due'],r['due'],r['course'],advance=cfg.ddl_minutes)
    if not include_sports:
        return sorted(result,key=lambda e:e['start'])
    for r in rows('SELECT * FROM f1 WHERE start>=? AND start<?',(start,end)):
        push('f1',r['id'],r['race'],r['start'],r['start']+(7200 if r['session']=='正赛' else 3600),
             r['session'],advance=cfg.sport_minutes)
    params = [start,end]
    condition = " AND status IN ('Scheduled','Live') AND "+follows(params) if follow_only else ''
    for r in rows("SELECT * FROM tennis_matches WHERE start_timestamp>=? AND start_timestamp<?"+condition,params):
        push('tennis',r['match_id'],r['p1_name']+' vs '+r['p2_name'],r['start_timestamp'],
             r['start_timestamp']+7200,r['tour']+' · '+r['tournament_name']+' · '+r['round'],advance=cfg.sport_minutes)
        if not follow_only:
            result[-1]['search'] = r['search_text']
    return sorted(result,key=lambda e:e['start'])


@router.get('/dashboard')
def home():
    current = now()
    t = stamp(current)
    day = midnight(current.date())
    items = events(day,day+7*86400,include_done=True,include_sports=False)
    pending = rows("SELECT * FROM ddl WHERE source=? AND submitted=0 AND local='' AND due>=? ORDER BY due LIMIT 1",
                   (cm.config().canvas_url,t))
    tasks = [e for e in items if e['kind'] in ('schedule','ddl') and e['start']<day+86400]
    file = cm.DATA/'diary'/f'{current.date()}.md'
    return dict(items=items, todo=sum(not e['done'] for e in tasks),total=len(tasks),
                ddl=pending[0] if pending else None,written=file.exists() and file.stat().st_size>0,
                sync=rows('SELECT * FROM sync ORDER BY at DESC'))
