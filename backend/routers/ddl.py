import webbrowser
from typing import Literal
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Form, File, UploadFile
from ..config_manager import config
from ..database import db,rows
from ..fetchers import canvas, submissions
from ..scheduler import run_source

router = APIRouter()


@router.get('/ddl/submission')
def submission(id: str):
    return submissions.handle(id)


@router.post('/ddl/submit')
def submit(id: str = Form(), version: str = Form(), files: list[UploadFile] = File()):
    return submissions.handle(id,version,files)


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
    ok,msg = run_source(('Canvas',canvas.sync))
    if not ok:
        raise HTTPException(502,msg)
    return msg
