from datetime import date,datetime
from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..agent.assistant import call, Tasks
from ..database import db,TZ
from .diary import read

router = APIRouter(prefix='/agent')


class Command(BaseModel):
    text: str = Field(min_length=1,max_length=5000)


@router.post('')
def ask(cmd: Command):
    return call(cmd.text)


@router.post('/extract/{day}')
def extract(day: date):
    body = read(day)['body']
    if not body.strip():
        return []
    tasks = call(body,day).tasks
    return [dict(**item.model_dump(exclude={'start','end','done'}),
                 start=datetime.fromtimestamp(item.values()[1],TZ).strftime('%Y-%m-%dT%H:%M'),
                 end=datetime.fromtimestamp(item.values()[2],TZ).strftime('%Y-%m-%dT%H:%M')) for item in tasks]


@router.post('/import')
def import_tasks(payload: Tasks):
    with db() as c:
        before = c.total_changes
        for item in payload.tasks:
            item.done = False
            c.execute("""INSERT INTO schedule(title,start,end,category,reminder,done,location)
                       SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM schedule WHERE title=? AND start=?)""",
                      (*item.values(),*item.values()[:2]))
        return c.total_changes-before
