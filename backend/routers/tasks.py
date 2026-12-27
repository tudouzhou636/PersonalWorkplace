from ..agent import memory
from datetime import timedelta
import threading
import time
from fastapi import APIRouter,HTTPException
from pydantic import Field,BaseModel
from . import chat
from ..agent import runner,store,feedback
from ..database import cleanup_tasks
import json
from ..database import db,stamp,now

router=APIRouter()


class Request(chat.Message):
    request_id:str=Field(min_length=1,max_length=80)
    scope:list[str]=Field(default_factory=list,max_length=12)
    workflow:str=''
    template:bool=False
    attachments:bool=False
    week:bool=False


class Control(BaseModel):
    revision:int
    choice:str=''
    scope:list[str]=Field(default_factory=list,max_length=12)


@router.post('/chat/{cid}/tasks',status_code=202)
def start(cid:str,cmd:Request):
    with runner.changed:
        chat.ensure(cid)
        fingerprint=store.digest(cmd.model_dump())
        with db() as c:
            old=c.execute('SELECT * FROM tasks WHERE chat=? AND request=?',(cid,cmd.request_id)).fetchone()
            if old:
                if old['fingerprint']!=fingerprint:
                    raise HTTPException(409,'请求内容已变更')
                return store.view(c,old)
            if runner.closing or cid in chat.active:
                raise HTTPException(409,'当前会话正在执行')
            if len(runner.live)>=16:
                raise HTTPException(429,'任务队列已满')
            if not set(cmd.scope)<=set('ddl schedule notes diary f1 tennis mail study event canvas'.split()):
                raise HTTPException(422,'来源无效')
            local=''
            flow=None
            if cmd.workflow:
                if cmd.temporary or cmd.template:
                    raise HTTPException(403,'本次不能读取流程')
                flow=next((h for h in memory.retrieve('workflow',(c,'',False),'local') if h.key==cmd.workflow),None)
                steps=json.loads(flow.excerpt)[1] if flow else []
                required={'study','ddl'} if 'search' in steps else {'study'}
                if steps not in memory.FLOWS or not required<=set(cmd.scope):
                    raise HTTPException(403,'请开启读取并勾选排程及所需作业权限')
                cmd.mode='study'
                cmd.share=False
            elif not cmd.template and cmd.mode=='auto' and memory.command(cmd.text.strip()):
                if cmd.text.strip() in ('仅明天早上八点可以','这次例外，仅明天早上八点可以','这次例外，早上八点开始'):
                    cmd.mode='study'
                    if 'study' not in cmd.scope:
                        raise HTTPException(403,'请在多步任务中勾选排程权限，再生成单次例外计划')
                    cmd.options=dict(start_at='08:00',days=1,first_day=str(now().date()+timedelta(days=int('明天' in cmd.text))))
                else:
                    c.execute('BEGIN IMMEDIATE')
                    local=memory.interpret(c,cmd.text.strip(),cmd.temporary,cid)
                    cmd.text='管理学习偏好'
                    cmd.mode='study'
                cmd.share=False
            if cmd.template:
                cmd.scope=['mail','ddl','study']+(['canvas'] if cmd.attachments else [])
                cmd.share=False
            elif cmd.mode=='auto' and cmd.text.strip() in ('日报','今日日报','邮件日报','今日邮件日报','今天的邮件日报'):
                cmd.mode='mail_daily'
                cmd.options={}
            if not cmd.template and cmd.mode in ('auto','explain') and not chat.configured(chat.config()):
                raise HTTPException(400,'请配置模型，或使用本地工具')
            if cmd.mode=='explain' and not cmd.share:
                raise HTTPException(403,'请先授权解读')
            if not cmd.template and not flow and cmd.mode!='auto':
                cmd.scope={'search':['ddl','schedule','notes','diary','f1','tennis'],'read':['canvas'],
                           'study':['study'],'mail_search':['mail'],'mail_daily':['mail']}.get(cmd.mode,[])
            job=runner.Job(cid,cmd)
            if cmd.text.strip().startswith(('仅明天','这次例外')) and cmd.mode=='study':
                job.data['private_turn']=True
            if local:
                job.reply=local
                job.data['private_turn']=True
            if flow:
                c.execute('UPDATE memories SET used=? WHERE id=?',(stamp(now()),flow.key))
                job.data.update(memory={flow.key:flow.rev},private_turn=True,reasons=['用户选择的流程'])
                job.plan([('search',dict(kinds=['ddl'],status='pending'),None)] if 'search' in steps else [])
            c.execute("""INSERT INTO tasks(id,chat,request,fingerprint,state,revision,steps,error,updated,turn,digest,timeline)
                         VALUES(?,?,?,?,'queued',0,'[]','',?,NULL,NULL,json_array(json_object('state','queued','at',unixepoch())))""",
                      (job.id,cid,cmd.request_id,fingerprint,stamp(now())))
            result=store.view(c,store.get(c,cid,job.id))
        runner.live[job.id]=job
        chat.active[cid]='任务处理中'
        threading.Thread(target=job.run,daemon=True).start()
        return result


@router.get('/chat/{cid}/tasks')
def latest(cid:str):
    with db() as c:
        row=c.execute('SELECT * FROM tasks WHERE chat=? ORDER BY rowid DESC LIMIT 1',(cid,)).fetchone()
        return store.view(c,row) if row else None


@router.get('/tasks/{tid}')
def status(tid:str,cid:str):
    with runner.changed,db() as c:
        result=store.view(c,store.get(c,cid,tid))
        job=runner.live.get(tid)
        if job:
            if job.cmd.share and time.monotonic()<job.lease:
                job.lease=time.monotonic()+job.limits.lease
            result['choices']=job.choices
        return result


@router.post('/tasks/{tid}/{action}')
def control(tid:str,action:str,cid:str,body:Control):
    with runner.changed:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            row=store.get(c,cid,tid)
            if action!='cancel' and row['revision']!=body.revision:
                raise HTTPException(409,'进度已更新')
            state=row['state']
            if action=='replan' and state=='awaiting_confirmation':
                if cid in chat.active:
                    raise HTTPException(409,'请等待当前任务结束')
                payload=json.loads(c.execute("SELECT payload FROM turns WHERE id=? AND chat=?",(row['turn'],cid)).fetchone()[0])
                if not payload.get('settings') or payload.get('replanned'):
                    raise HTTPException(409,'请调整参数重新发起')
                store.validate_draft(c,cid,row['turn'],payload)
                chat.redraft(c,cid,row['turn'],payload)
                return store.view(c,store.get(c,cid,tid))
            if action in ('continue','retry') and state in ('interrupted','failed','partial') and row['checkpoint']:
                if runner.closing or cid in chat.active or len(runner.live)>=16:
                    raise HTTPException(409,'任务忙')
                if stamp(now())-row['updated']>=7*86400:
                    raise HTTPException(409,'恢复点已过期')
                job=runner.Job(cid,Request(text='继续未完成步骤',request_id=row['request'],scope=body.scope))
                try:
                    feedback.restore(job,row)
                except (ValueError,KeyError):
                    raise HTTPException(409,'恢复点不可用，请重新发起') from None
                c.execute("""UPDATE tasks SET state='queued',steps=?,revision=revision+1,error='',turn=NULL,digest=NULL
                             WHERE id=?""",(json.dumps(job.steps),tid))
                result=store.view(c,store.get(c,cid,tid))
                c.commit()
                runner.live[tid]=job
                chat.active[cid]='任务处理中'
                threading.Thread(target=job.run,daemon=True).start()
                return result
            if (state=='awaiting_confirmation' or state in ('interrupted','failed','partial') and row['checkpoint']) and action=='cancel':
                c.execute("UPDATE tasks SET state='cancelled',checkpoint=NULL,revision=revision+1 WHERE id=?",(tid,))
                return store.view(c,store.get(c,cid,tid))
        job=runner.live.get(tid)
        if not job:
            raise HTTPException(409,'任务已结束')
        if action=='cancel':
            job.cancel()
        elif action=='pause' and state in ('queued','running'):
            job.since=time.monotonic()
            if not job.cmd.share:
                job.lease=job.since+86400
            store.save(job,'paused')
        elif (action,state) in (('resume','paused'),('input','needs_input')):
            if time.monotonic()>=job.lease:
                raise HTTPException(409,'授权已过期')
            if action=='input':
                if body.choice not in [r['key'] for r in job.choices]:
                    raise HTTPException(422,'请选择列出的作业')
                job.choice=body.choice
            elapsed=time.monotonic()-job.since
            job.paused_time+=elapsed
            job.deadline+=elapsed
            store.save(job,'running')
        else:
            raise HTTPException(409,'当前状态无法操作')
        runner.changed.notify_all()
        with db() as c:
            return store.view(c,store.get(c,cid,tid))

@router.get('/chat/{cid}/history/tasks')
def history_tasks(cid:str):
    with db() as c:
        return store.history(c,cid)


@router.post('/chat/{cid}/clear-checkpoints')
def clear(cid:str):
    with db() as c:
        return cleanup_tasks(c,stamp(now()),cid)
