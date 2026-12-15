import webbrowser
from typing import Literal
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException
from ..config_manager import config
from ..database import db,rows
from ..fetchers import canvas

router = APIRouter()


@router.get('/ddl')
def assignments():
    return rows('SELECT * FROM ddl WHERE source=? ORDER BY due IS NULL,due',(config().canvas_url,))


class Action(BaseModel):
    id: str
    action: Literal['done','ignore','','open']


@router.post('/ddl')
def change(item: Action):
    base = config().canvas_url
    with db() as c:
        r = c.execute('SELECT url FROM ddl WHERE id=? AND source=?',(item.id,base)).fetchone()
        if not r:
            raise HTTPException(404,'找不到作业')
        if item.action == 'open':
            if not r[0].startswith(base+'/') or not webbrowser.open(r[0]):
                raise HTTPException(400,'无法打开 Canvas 链接')
        else:
            c.execute('UPDATE ddl SET local=? WHERE id=?',(item.action,item.id))
    return True


@router.post('/ddl/sync')
def sync():
    try:
        return canvas.sync()
    except Exception:
        raise HTTPException(502,'Canvas 同步失败，请检查访问令牌、网络与课程权限')
