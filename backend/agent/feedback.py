"""Local evidence and bounded replay. No model messages or document bodies in checkpoints."""
import json
from datetime import date
from email.utils import parsedate_to_datetime
import httpx
from fastapi import HTTPException
from ..database import rows,stamp
from .. import config_manager as cm
from ..fetchers.mail import protect
from .policy import Stop,authorize
from .study import Study,draft,fmt
from .store import digest

TABLES={'schedule':('schedule','id'),'ddl':('ddl','id'),'notes':('notes','day'),
        'tennis':('tennis_matches','match_id'),'f1':('f1','id'),'mail':('mail_messages','id')}


def transient(exc,clock):
    if isinstance(exc,Stop) and str(exc)=='timeout' or isinstance(exc,(TimeoutError,httpx.TimeoutException,httpx.NetworkError)):
        return 'timeout',.5
    if isinstance(exc,httpx.HTTPStatusError):
        exc=exc.response
    if getattr(exc,'status_code',0) in (408,429,502,503,504):
        hint=(exc.headers or {}).get('Retry-After','0')
        try:
            delay=int(hint)
        except ValueError:
            try:
                delay=parsedate_to_datetime(hint).timestamp()-clock
            except Exception:
                delay=.5
        return ('rate_limit' if exc.status_code==429 else 'offline'),max(.5,delay)
    if getattr(exc,'status_code',0)==409:
        raise Stop('conflict')
    if getattr(exc,'status_code',0) in (400,404,410,422):
        raise Stop('missing')
    if getattr(exc,'status_code',0) in (401,403):
        raise Stop('denied')
    raise exc


def sources(name,args):
    if name=='search':
        return set(args['kinds'])
    if name=='study':
        return {'ddl','schedule'}
    if name=='read':
        return {'ddl'}
    return {'mail'} if name.startswith('mail') else {'schedule'}


def version(kinds):
    result={}
    for k in kinds:
        if k=='diary':
            result[k]=sorted((p.name,p.stat().st_mtime_ns,p.stat().st_size)
                             for p in (cm.DATA/'diary').glob('????-??-??.md') if not p.is_symlink())
        elif k=='mail':
            result[k]=[rows('SELECT id,synced,more,error FROM mail_accounts'),
                       rows('SELECT id,account,received,important,todo,done,unread,local_unread FROM mail_messages')]
        else:
            result[k]=rows('SELECT * FROM '+TABLES[k][0])
    if 'ddl' in kinds:
        result['source']=cm.config().canvas_url
    return digest(result)


def verify(job,step,result,clock):
    name,args=step['name'],job.current
    kinds=sources(name,args)
    refs=result.get('refs',[])
    plan=result.get('plan',[])
    if not isinstance(result.get('text'),str) or not result['text'].strip():
        raise Stop('invalid_output')
    for ref in refs:
        k,key=ref['kind'],ref['key']
        if k not in kinds or name=='study' and k!='ddl':
            raise Stop('bad_reference')
        if k=='diary':
            valid=(cm.DATA/'diary'/(date.fromisoformat(key).isoformat()+'.md')).is_file()
        else:
            table,col=TABLES[k]
            valid=rows(f'SELECT 1 FROM {table} WHERE {col}=?',(key,))
            if k=='ddl':
                valid=rows('SELECT 1 FROM ddl WHERE id=? AND title=? AND source=?',
                           (key,ref['title'],job.cfg.canvas_url))
        if not valid:
            raise Stop('bad_reference')
    if name=='read' and refs and (len(refs)!=1 or result.get('assignment')!=refs[0]['key']):
        raise Stop('bad_reference')
    if name not in ('study','event') and plan:
        raise Stop('invalid_output')
    actual=sum((e['end']-e['start'])//60 for e in plan)
    expected=actual
    if name=='study':
        canonical=draft(Study.model_validate(args),job.selected or job.allowed)
        expected=canonical['expected']
        if plan!=canonical['plan'] or result.get('settings')!=canonical['settings']:
            raise Stop('conflict')
        result['partial']=bool(result.get('partial') or canonical['excluded'] or expected!=actual)
    if name=='event':
        if len(plan)!=1 or any(plan[0].get(k)!=(stamp(v) if k in ('start','end') else v)
                              for k,v in args.items() if k!='done'):
            raise Stop('invalid_output')
    for i,e in enumerate(plan):
        gap=600 if name=='study' else 0
        if (e['start']<=clock or e['end']<=e['start'] or
            rows('SELECT 1 FROM schedule WHERE start<? AND end>?',(e['end']+gap,e['start']-gap)) or
            any(x['start']<e['end']+gap and x['end']>e['start']-gap
                for x in job.data.get('plan',[])+plan[:i])):
            raise Stop('conflict')
    step.update(request_ok=True,at=clock,refs=len(refs),expected=expected,minutes=actual,retryable=False)
    stale=False
    if name in ('study','search'):
        for k,label in [('ddl','Canvas'),('tennis','网球'),('f1','F1')]:
            if k not in kinds:
                continue
            sync=rows('SELECT at,ok FROM sync WHERE source=?',(label,))
            at=sync[0]['at'] if sync else 0
            risk=not at or not sync[0]['ok'] or clock-at>86400
            step.setdefault('cache',[]).append(dict(source=label,at=at,stale=risk))
            if risk:
                stale=True
                result['text']+=f"\n{label} 本地缓存 · {fmt(at) if at else '同步时间未知'}，可能过期。"
    if 'mail' in kinds:
        acc=rows('SELECT synced,error,more FROM mail_accounts')
        at=min((a['synced'] or 0 for a in acc),default=0)
        stale=not at or clock-at>86400 or any(a['error'] for a in acc)
        step.update(source='本地邮件缓存',source_at=at)
        result['partial']=result.get('partial') or any(a['more'] for a in acc)
        result['text']='本地邮件缓存 · '+(fmt(at) if at else '未同步')+(' · 可能过期' if stale else '')+'\n'+result['text']
    empty=not refs and not plan and not args.get('conflict')
    code='empty' if empty else 'stale_cache' if stale else 'partial' if result.get('partial') else 'draft' if plan else 'ok'
    step.update(code=code,next={'stale_cache':'缓存可能过期，请核对同步时间','empty':'请调整范围','partial':'请核对缺项',
                               'draft':'等待勾选确认','ok':'已核验'}[code])
    result['partial']=bool(result.get('partial') or stale or empty)


def checkpoint(job):
    if job.data.get("private_turn") or job.cmd.temporary:
        return None
    pending=[]
    for s in job.steps:
        if s['state'] in ('succeeded','partial') or s['name']=='model':
            continue
        try:
            args=authorize(s['name'],job.inputs[s['id']].copy(),job.scope)
        except Exception:
            return None
        pending.append([s['id'],args])
    if not pending or job.data.get('plan') or job.used>=job.limits.tools or job.remaining()<=0:
        return None
    value=dict(v=1,owner=[job.cid,job.id],pending=pending,scope=sorted(job.scope),used=job.used,rounds=job.rounds,
               tokens=job.tokens,context=job.context,remaining=job.remaining(),versions=job.versions,
               allowed=None if job.allowed is None else list(job.allowed),selected=list(job.selected),
               previous=job.previous,gap=job.gap,mode=job.cmd.mode,repairs=job.repairs)
    try:
        return protect(json.dumps(value).encode())
    except (ValueError,OSError):
        return None


def restore(job,row):
    cp=json.loads(protect(row['checkpoint'],True))
    if cp.get('owner')!=[row['chat'],row['id']]:
        raise HTTPException(409,'恢复点归属错误')
    if cp['v']!=1 or sorted(job.scope)!=cp['scope']:
        raise HTTPException(403,'请重新勾选原工具范围，资料不会共享给模型')
    job.steps=json.loads(row['steps'])
    job.id=row['id']
    job.cmd.mode=cp['mode']
    job.cfg=cm.config()
    for k in ('used','rounds','tokens','context','previous','gap','repairs','versions'):
        setattr(job,k,cp[k])
    for key,old in job.versions.items():
        if version(key.split(','))!=old:
            raise HTTPException(409,'来源已变更，请重新发起任务')
    job.selected=set(cp['selected'])
    job.allowed=None if cp['allowed'] is None else set(cp['allowed'])
    if cp['remaining']<=0 or job.used>=job.limits.tools:
        raise HTTPException(409,'任务预算耗尽，请重新发起')
    job.deadline=job.started+min(cp['remaining'],job.limits.seconds)
    for i,args in cp['pending']:
        step=job.steps[i-1]
        authorize(step['name'],args.copy(),job.scope)
        for key in ('skip_reason','next','code','retryable','request_ok'):
            step.pop(key,None)
        step.update(state='queued',summary='')
        job.inputs[i]=args
        job.batch.append((step,args,None))
    first=job.batch[0][0]
    first['resumes']=first.get('resumes',0)+1
    job.parts=['已保留已核验步骤，仅继续已授权工具，未恢复模型共享。']
    for step in job.steps:
        if step['state'] in ('succeeded','partial') and step['name']!='model':
            step['skip_reason']='verified'
            job.parts.append(step['label']+' · '+step['summary'])
        elif step['name']=='model':
            step['skip_reason']='no_model'
    job.restored=True
