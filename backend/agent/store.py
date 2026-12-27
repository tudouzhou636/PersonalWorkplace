import hashlib
import json
from fastapi import HTTPException
from ..database import db, stamp, now


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def get(c,cid,tid):
    row=c.execute('SELECT * FROM tasks WHERE chat=? AND id=?',(cid,tid)).fetchone()
    if not row:
        raise HTTPException(404,'任务不存在')
    return row


def history(c,cid):
    tasks=c.execute("""SELECT t.*,json_extract(r.payload,'$.receipt') AS receipt
                       FROM tasks t LEFT JOIN turns r
                       ON t.state IN ('succeeded','partial') AND r.id=t.turn AND r.chat=t.chat
                       AND json_extract(r.payload,'$.task')=t.id
                       WHERE t.chat=? ORDER BY t.rowid DESC""",(cid,))
    return [view(c,row) for row in tasks]


def view(c,row):
    result={k:row[k] for k in ('id','chat','state','revision','error','updated','turn')}
    result['steps']=json.loads(row['steps'])
    result['timeline']=json.loads(row['timeline'])
    if row['turn'] and row['state'] in ('succeeded','partial'):
        # The original turn remains authoritative even when step history expires.
        if 'receipt' in row.keys():
            receipt=row['receipt']
        else:
            turn=c.execute("""SELECT json_extract(payload,'$.receipt') FROM turns
                              WHERE id=? AND chat=? AND json_extract(payload,'$.task')=?""",
                           (row['turn'],row['chat'],row['id'])).fetchone()
            receipt=turn[0] if turn else None
        if receipt:
            data=json.loads(receipt)
            if data.get('code')=='confirmed':
                result['receipt']={k:data[k] for k in ('code','at','ids','minutes')}
    result['recoverable']=bool(row['checkpoint']) and row['state'] in ('interrupted','failed','partial')
    if result['recoverable']:
        from ..fetchers.mail import protect
        try:
            cp=json.loads(protect(row['checkpoint'],True))
            result.update(required=cp['scope'],cursor=cp['pending'][0][0],used=cp['used'])
        except (KeyError,ValueError):
            result['recoverable']=False
    return result


def save(job,state,error='',result=None,*,internal=False):
    t=stamp(now())
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=get(c,job.cid,job.id)
        if row['state'] in ('cancelled','interrupted','succeeded','failed','partial'):
            raise HTTPException(409,'任务已结束')
        tid=key=None
        if result:
            if result.get('memory'):
                from .memory import valid
                if not valid(c,result['memory']):
                    result=dict(text='偏好已失效，请重新规划。',private_turn=True)
                    state,error='cancelled','stale'
            cmd=job.cmd
            payload=dict(result,task=job.id,mode=cmd.mode)
            answer=payload.pop('text')
            tid=c.execute('INSERT INTO turns(chat,question,answer,payload,created) VALUES(?,?,?,?,?)',
                          (job.cid,cmd.text,answer,json.dumps(payload,ensure_ascii=False),t)).lastrowid
            key=digest([job.cid,tid,payload.get('plan'),payload.get('settings')])
            c.execute("UPDATE chats SET updated=?,title=CASE WHEN title='新对话' THEN ? ELSE title END WHERE id=?",
                      (t,cmd.text.strip().splitlines()[0][:24],job.cid))
        from .feedback import checkpoint
        cp=None if state in ('cancelled','succeeded','awaiting_confirmation') or error in (
            'denied','invalid','invalid_output','budget','expired','bad_reference','loop','stale','conflict') else checkpoint(job)
        c.execute("""UPDATE tasks SET checkpoint=?,state=?,revision=revision+?,steps=?,error=?,updated=?,
                     turn=?,digest=? WHERE id=?""",
                  (cp,state,int(not internal),json.dumps(job.steps),error,t,tid,key,job.id))
    job.state=state


def validate_draft(c,cid,tid,data):
    row=c.execute('SELECT * FROM tasks WHERE turn=?',(tid,)).fetchone()
    if not row and 'task' not in data:
        return
    if (not row or row['chat']!=cid or row['id']!=data.get('task')
            or row['state']!='awaiting_confirmation' or stamp(now())-row['updated']>=86400
            or row['digest'] not in (digest([cid,tid,data['plan']]),
                                     digest([cid,tid,data['plan'],data.get('settings')]))):
        raise HTTPException(409,'提案已失效，请重新规划')
