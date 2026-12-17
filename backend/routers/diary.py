from datetime import date
from hashlib import sha256
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from markdown_it import MarkdownIt
from .. import config_manager as cm
from ..database import rows, db

router = APIRouter()
md = MarkdownIt('commonmark',{'html':False,'breaks':True}).enable(['table','strikethrough'])
md.renderer.rules['link_open'] = lambda *args: '<span>'
md.renderer.rules['link_close'] = lambda *args: '</span>'
md.renderer.rules['image'] = lambda tokens,idx,*args: '[图片]'


class Text(BaseModel):
    body: str
    version: str = ''


@router.post('/preview')
def preview(text: Text):
    return md.render(text.body)


def file(day):
    return cm.DATA/'diary'/f'{day.isoformat()}.md'


@router.get('/diary/{day}')
def read(day: date):
    with cm.LOCK:
        path = file(day)
        raw = path.read_bytes() if path.exists() else b''
        return dict(body=raw.decode('utf-8-sig').replace('\r\n','\n'),version=sha256(raw).hexdigest())


@router.put('/diary/{day}')
def save(day: date, text: Text):
    with cm.LOCK:
        if read(day)['version'] != text.version:
            raise HTTPException(409,'文件已在外部修改，请复制当前内容后重新载入')
        cm.atomic(file(day),text.body.replace('\r\n','\n'))
        return read(day)


@router.get('/notes/{day}')
def note(day: date):
    result = rows('SELECT body FROM notes WHERE day=?',(day.isoformat(),))
    return result[0] if result else dict(body='')


@router.put('/notes/{day}')
def save_note(day: date, text: Text):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO notes VALUES (?,?)',(day.isoformat(),text.body))
    return text
