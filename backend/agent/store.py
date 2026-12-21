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


def view(row):
    result={k:row[k] for k in ('id','chat','state','revision','error','updated','turn')}
    result['steps']=json.loads(row['steps'])
    return result


def save(job,state,error='',result=None):
    t=stamp(now())
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=get(c,job.cid,job.id)
        if row['state'] in ('cancelled','interrupted','succeeded','failed','partial'):
            raise HTTPException(409,'任务已结束')
        tid=key=None
        if result:
            cmd=job.cmd
            payload=dict(result,task=job.id,mode=cmd.mode)
            answer=payload.pop('text')
            tid=c.execute('INSERT INTO turns(chat,question,answer,payload,created) VALUES(?,?,?,?,?)',
                          (job.cid,cmd.text,answer,json.dumps(payload,ensure_ascii=False),t)).lastrowid
            key=digest([job.cid,tid,payload.get('plan')])
            c.execute("UPDATE chats SET updated=?,title=CASE WHEN title='新对话' THEN ? ELSE title END WHERE id=?",
                      (t,cmd.text.strip().splitlines()[0][:24],job.cid))
        c.execute("""UPDATE tasks SET state=?,revision=revision+1,steps=?,error=?,updated=?,
                     turn=?,digest=? WHERE id=?""",
                  (state,json.dumps(job.steps),error,t,tid,key,job.id))
    job.state=state


def approve(c,cid,tid,data):
    row=c.execute('SELECT * FROM tasks WHERE turn=?',(tid,)).fetchone()
    if not row and 'task' not in data:
        return
    if (not row or row['chat']!=cid or row['id']!=data.get('task')
            or row['state']!='awaiting_confirmation' or stamp(now())-row['updated']>=86400
            or row['digest']!=digest([cid,tid,data['plan']])):
        raise HTTPException(409,'提案已失效，请重新规划')
    c.execute("UPDATE tasks SET state=?,revision=revision+1 WHERE turn=?",
              ('partial' if data.get('partial') else 'succeeded',tid))
