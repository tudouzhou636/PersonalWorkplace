
import json
from fastapi import APIRouter, HTTPException
from .. import config_manager as cm
from ..database import db, rows, midnight, now, stamp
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


def overview(t):
    # Do not create an approval token, scan subscriptions or invalidate a draft
    # on a dashboard refresh. Only read an already enabled, bound rule.
    from ..agent import active
    review=dict(enabled=False,fresh=0,changes=[],moves=[],receipt=None,total=None)
    mail=[]
    with db() as c:
        c.execute('BEGIN')
        r=active.read(c)
        if active.closing or not r.get('enabled') or not active.binding_valid(c,r):
            return review,mail
        review.update(enabled=True,fresh=r['fresh'])
        receipt=c.execute("""SELECT at,after FROM active_events WHERE source='审批' AND account=?
                             AND status='已核实' ORDER BY rowid DESC LIMIT 1""",(r['owner'],)).fetchone()
        if receipt:
            review['receipt']=dict(at=receipt['at'],ids=json.loads(receipt['after']))
        for e in c.execute("""SELECT * FROM active_events WHERE source='Canvas' AND account=? AND status='待看'
                            AND kind IN ('截止提前','截止延期','新作业','作业变更') AND wake<=? AND at>=?
                            ORDER BY at DESC LIMIT 12""",(r['owner'],t,t-7*active.DAY)):
            if e['kind'] not in r['mute']:
                reason=active.evidence(c,r,e,t)
                if reason:
                    review['changes'].append(dict(kind=e['kind'],reason=reason,at=e['at']))
        titles=[]
        if r['fresh'] and 0<=t-r['fresh']<=active.DAY:
            try:
                data=active.calculate(c,r,t,False,include_citations=False)
            except HTTPException:
                review['error']='学习偏好有冲突，请检查起止时间'
            else:
                review['total']=data['total']
                titles=[a['title'] for a in data['risks'] if len(a['title'] or '')>=2]
                review['moves']=[dict(title=p['title'],old=p['old'],start=p['start'],end=p['end'],
                                      reason=p['reason']) for p in data['plan'] if 'move' in p]
        if r['rule']['mail']:
            # Only subscribed accounts. Match titles locally, never fetch a body.
            for account in r['accounts']:
                for m in c.execute("""SELECT m.id,m.subject,m.received,m.todo,a.synced,a.error!='' AS failed
                         FROM mail_messages m JOIN mail_accounts a ON a.id=m.account
                         WHERE m.account=? AND m.done=0 AND m.received BETWEEN ? AND ?
                         ORDER BY m.received DESC LIMIT 100""",(account,t-7*active.DAY,t)):
                    subject=m['subject'] or ''
                    matched=any(title in subject for title in titles)
                    if (matched or m['todo']) and ('已有待办' if m['todo'] else '邮件待办') not in r['mute']:
                        mail.append(dict(id=m['id'],subject=subject[:160],received=m['received'],
                                         synced=m['synced'],failed=bool(m['failed']),matched=matched))
            mail.sort(key=lambda m:(m['matched'],m['received']),reverse=True)
    return review,mail[:3]


@router.get('/dashboard')
def home():
    current = now()
    t = stamp(current)
    day = midnight(current.date())
    items = events(day,day+7*86400,include_done=True,include_sports=False)
    pending = rows("SELECT * FROM ddl WHERE source=? AND submitted=0 AND local='' AND due>=? ORDER BY due LIMIT 1",
                   (cm.config().canvas_url,t))
    tasks = [e for e in items if e['kind'] in ('schedule','ddl') and e['start']<day+86400]
    file = cm.data_dir()/'diary'/f'{current.date()}.md'
    review,mail=overview(t)
    return dict(items=items,review=review,mail=mail,todo=sum(not e['done'] for e in tasks),total=len(tasks),
                ddl=pending[0] if pending else None,written=file.exists() and file.stat().st_size>0,
                sync=rows('SELECT * FROM sync ORDER BY at DESC'))
