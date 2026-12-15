from datetime import datetime
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, HTTPException
from ..database import db, rows, stamp

router = APIRouter(prefix='/schedule')


class Event(BaseModel):
    title: str = Field(min_length=1,max_length=250)
    start: datetime
    end: datetime
    category: str = '个人'
    reminder: int = Field(15,ge=-1,le=43200)
    done: bool = False

    @model_validator(mode='after')
    def check(self):
        self.title = self.title.strip()
        if not self.title or stamp(self.end)<=stamp(self.start):
            raise ValueError('请填写标题，结束时间需晚于开始时间')
        return self

    def values(self):
        return self.title,stamp(self.start),stamp(self.end),self.category,self.reminder,self.done


@router.get('')
def listing():
    return rows('SELECT * FROM schedule ORDER BY start')


@router.post('')
def add(item: Event):
    with db() as c:
        return c.execute('INSERT INTO schedule(title,start,end,category,reminder,done) VALUES(?,?,?,?,?,?)',item.values()).lastrowid


@router.put('/{id}')
def update(id: int, item: Event):
    with db() as c:
        if not c.execute('UPDATE schedule SET title=?,start=?,end=?,category=?,reminder=?,done=? WHERE id=?',(*item.values(),id)).rowcount:
            raise HTTPException(404,'日程已被删除')
    return True


@router.delete('/{id}')
def delete(id: int):
    with db() as c:
        c.execute('DELETE FROM schedule WHERE id=?',(id,))
    return True
