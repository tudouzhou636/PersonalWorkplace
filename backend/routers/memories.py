import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from ..agent import memory as m
from ..database import db

router=APIRouter(prefix='/memories')


class Rule(BaseModel):
    enabled:bool
    extract:bool
    sharing:bool


class Entry(BaseModel):
    model_config=ConfigDict(extra='forbid')
    key:str
    value:str
    course:str=''
    days:int=Field(30,ge=1,le=365)


@router.get('')
def listing():
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        m.sweep(c)
        items=[dict(r,value=json.loads(r['value'])) for r in c.execute('SELECT * FROM memories ORDER BY updated DESC')]
        return dict(policy=m.policy(c),items=items)


@router.put('/policy')
def change(rule:Rule):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not rule.enabled and m.policy(c)['enabled']:
            m.invalidate(c)
        c.execute('UPDATE memory_policy SET enabled=?,extract=?,sharing=?',(rule.enabled,rule.extract,rule.sharing))
    return True


@router.post('')
def add(e:Entry):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        return m.save(c,e.key,e.value,e.course,e.days)


@router.post('/workflow/{task}')
def workflow(task:str):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute("""SELECT steps,payload FROM tasks JOIN turns ON turns.id=tasks.turn
            WHERE tasks.id=? AND state='succeeded'""",(task,)).fetchone()
        m.require(r and json.loads(r['payload']).get('receipt'))
        steps=[s['name'] for s in json.loads(r['steps']) if s['name']!='model']
        m.require(steps in m.FLOWS)
        return m.save(c,'+'.join(steps),steps,source='task/'+task,kind='workflow')


@router.post('/episode/{event}')
def episode(event:int):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        m.require(c.execute('SELECT 1 FROM schedule JOIN study_blocks ON event_id=id WHERE id=? AND done=1',(event,)).fetchone())
        return m.save(c,str(event),dict(done=True,actual_minutes=None),source=f'schedule/{event}',kind='episode')


@router.post('/{i}/confirm')
def confirm(i:str):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        m.sweep(c)
        r=c.execute("SELECT * FROM memories WHERE id=? AND state='candidate'",(i,)).fetchone()
        m.require(r)
        return m.save(c,r['key'],json.loads(r['value']),r['scope'],source=r['source'])


@router.delete('/{i}')
def remove(i:str,confirm:bool=False):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if i=='all' and confirm:
            m.invalidate(c)
            c.execute('DELETE FROM memories')
        else:
            r=c.execute('SELECT * FROM memories WHERE id=?',(i,)).fetchone()
            if not r:
                raise HTTPException(404,'记录不存在')
            ids=[i]
            if r['state']!='candidate':
                ids.extend(x[0] for x in c.execute("SELECT id FROM memories WHERE kind=? AND scope=? AND key=? AND state='candidate'",
                                                    (r['kind'],r['scope'],r['key'])))
            m.forget(c,ids)
    return True
