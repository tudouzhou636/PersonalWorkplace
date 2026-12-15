import json
from fastapi import APIRouter, Query
from ..database import rows, now, stamp, midnight
from ..fetchers.tennis import norm, follows

router = APIRouter(prefix='/sports')


@router.get('/f1')
def sessions():
    events = rows('SELECT * FROM f1 WHERE season=? ORDER BY start',(now().year,))
    return dict(events=events,next=next((r['id'] for r in events if r['start']>=stamp(now())),None))


@router.get('/tennis')
def matches(q: str='', tour: str='', state: str='', tiers: str='', preset: str='', rank: int=0,
            singles: bool=False, main: bool=False, offset: int=Query(0,ge=0)):
    sql,params = ['rank_round>=?'],[rank]
    if tour:
        sql.append('tour=?')
        params.append(tour)
    if norm(q):
        sql.append('instr(search_text,?)>0')
        params.append(norm(q))
    if tiers:
        parts = tiers.split(',')
        sql.append('tier IN ('+','.join(['?']*len(parts))+')')
        params.extend(parts)
    if state=='future':
        sql.append("status IN ('Scheduled','Live')")
    if state=='done':
        sql.append("status IN ('Final','Retired','Walkover')")
    if singles:
        sql.append("draw='Singles'")
    if main or preset=='today':
        sql.append('is_qualifying=0')
    if preset=='today':
        day = midnight(now().date())
        sql.append('start_timestamp>=? AND start_timestamp<?')
        params.extend([day,day+86400])
    if preset=='focus':
        sql.append('is_qualifying=0 AND (rank_round>=3 OR (CAST(p1_seed AS INTEGER) BETWEEN 1 AND 16 AND CAST(p2_seed AS INTEGER) BETWEEN 1 AND 16))')
    if preset=='follow':
        sql.append(follows(params))
    base = ' FROM tennis_matches WHERE '+' AND '.join(sql)
    order = "CASE status WHEN 'Live' THEN 0 WHEN 'Scheduled' THEN 1 ELSE 2 END, CASE WHEN status='Scheduled' THEN start_timestamp ELSE -start_timestamp END"
    result = rows('SELECT *'+base+' ORDER BY '+order+',match_id LIMIT 60 OFFSET ?',(*params,offset))
    for row in result:
        row['set_scores'] = json.loads(row['set_scores'])
    return dict(total=rows('SELECT count(*) AS n'+base,params)[0]['n'],items=result)
