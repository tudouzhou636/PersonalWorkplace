"""Local shortcuts only. No conversation, task runner, sync or model dispatch."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import config_manager as cm
from ..agent import library
from . import indexes, mail

router = APIRouter(prefix='/search')


class Keyword(BaseModel, extra='forbid', str_strip_whitespace=True):
    q: str = Field(min_length=1, max_length=160)


class Search(Keyword):
    source: Literal['workspace','ddl','schedule','notes','diary','f1','tennis','mail'] = 'workspace'


@router.post('')
def find(body: Search):
    # In particular, the demo must never enter the personal diary reader.
    kinds = ['ddl', 'schedule'] if cm.demo_directory.get() else library.ALL
    if body.source == 'mail' and not cm.demo_directory.get():
        result = mail.report(mail.MailQuery(keyword=body.q))
    else:
        if body.source != 'workspace':
            if body.source not in kinds:
                raise HTTPException(403, '演示不提供此来源')
            kinds = [body.source]
        result = library.search(library.Search(keyword=body.q, kinds=kinds))
    return dict(refs=result['refs'][:24])


@router.post('/knowledge')
def knowledge(body: Keyword):
    # A separate, explicit search. Open the exact authorized version via indexes.locate.
    result = indexes.rank(indexes.Query(q=body.q, embedding=False, k=8))
    fields = ('kind','key','rev','seq','name','course','locator')
    return dict(refs=[{key: ref[key] for key in fields} for ref in result['refs']])
