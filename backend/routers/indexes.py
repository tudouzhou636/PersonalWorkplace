"""Local-only evidence tool. No access from automatic model dispatch."""
import hashlib
import io
import re
import uuid
from array import array
from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import config_manager as cm
from ..agent import indexing as ix
from ..agent.retrieval import Hit
from ..agent.tools import Spec
from ..database import db, rows, now, stamp, midnight
from . import materials

router=APIRouter(prefix='/indexes')
fields='id,name,course,term,origin,fingerprint,rev,parser,updated,allowed,state,note,width,overlap,model,version,dim'
gone='资料已更新、撤权或不可用，请重新检索'


def validate_canvas():
    if not rows("SELECT 1 FROM kb_sources WHERE origin<>'' LIMIT 1"):
        return
    owner=materials._identity(cm.config())
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for r in c.execute("""SELECT id FROM kb_sources WHERE origin<>'' AND
                (owner<>? OR origin NOT IN (SELECT id FROM ddl))""",(owner,)).fetchall():
            ix.clear(c,r['id'])
            c.execute('DELETE FROM kb_sources WHERE id=?',(r['id'],))


@router.get('')
def listing():
    validate_canvas()
    return rows(f'SELECT {fields} FROM kb_sources ORDER BY updated DESC')


@router.get('/{key}')
def status(key:str):
    validate_canvas()
    found=rows(f'SELECT {fields} FROM kb_sources WHERE id=?',(key,))
    if not found:
        raise HTTPException(410,gone)
    return found[0]


@router.delete('/{key}')
def revoke(key:str):
    with db() as c:
        ix.clear(c,key)
        c.execute('DELETE FROM kb_sources WHERE id=?',(key,))
    return True


def capacity(c,key):
    if c.execute("SELECT count(*) FROM kb_sources WHERE id<>? AND state IN ('等待','解析','向量化')",(key,)).fetchone()[0]>=8:
        raise HTTPException(429,'已有八份资料在处理，请稍后再试')


@router.post('')
def index(file:UploadFile|None=File(None),ticket:str=Form(''),course:str=Form('',max_length=100),
          term:str=Form('',max_length=60),replace:str=Form(''),width:int=Form(480,ge=80,le=1000),
          overlap:int=Form(60,ge=0),model:str=Form('',max_length=100),version:str=Form('',max_length=64),
          allow:bool=Form(False),embedding:bool=Form(False)):
    if overlap>=width or bool(ticket)==bool(file) or not allow:
        raise HTTPException(422,'请授权一个来源，重叠须小于块长')
    if model and (not embedding or not version.strip() or not re.fullmatch(r'[\w./:-]+',model)):
        raise HTTPException(403,'请单独授权本机向量并指定模型和版本')
    origin=''
    owner=b''
    if file:
        name=materials._safe_name(re.split(r'[/\\]',file.filename or '')[-1])
        raw=file.file.read(ix.LIMIT+1)
    else:
        cfg,_,item=materials._lookup(ticket)
        origin=item.get('kb_assignment')
        rec=rows('SELECT course FROM ddl WHERE id=? AND source=?',(origin,cfg.canvas_url))
        if not rec:
            raise HTTPException(403,'仅限当前课程资料')
        owner=materials._identity(cfg)
        course=rec[0]['course']
        name=item['save_name']
        if 'description_text' in item:
            try:
                with materials._client() as client:
                    cid,aid=origin.rsplit('/',2)[1:]
                    a=materials._request(client,cfg,'GET',f'{cfg.canvas_url}/api/v1/courses/{cid}/assignments/{aid}')
                    raw=materials.soup_text(materials._requirements(cfg,a)[0]).encode()
            except (httpx.HTTPError,KeyError,ValueError):
                raise HTTPException(502,'无法读取课程说明') from None
        else:
            buf=io.BytesIO()
            try:
                materials._copy(cfg,item,buf,ix.LIMIT)
            except (httpx.HTTPError,ValueError,KeyError):
                raise HTTPException(502,'课程附件下载失败') from None
            raw=buf.getvalue()
    if len(raw)>ix.LIMIT:
        raise HTTPException(413,'单份上限 12 MiB')
    key=replace or uuid.uuid4().hex
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT * FROM kb_sources WHERE id=?',(key,)).fetchone()
        if replace and not old:
            raise HTTPException(410,gone)
        digest=hashlib.sha256(raw).hexdigest()
        metadata=(name,course.strip(),term.strip(),origin,owner,digest)
        options=(width,overlap,model,version)
        if old and old['state']=='就绪' and tuple(old)[1:7]==metadata and tuple(old)[13:17]==options and old['parser']==ix.PARSER:
            return dict(id=key)
        capacity(c,key)
        ix.clear(c,key)
        c.execute("""INSERT OR REPLACE INTO kb_sources VALUES(?,?,?,?,?,?,?,?,?,?,1,'等待','',?,?,?,?,?,0)""",
                  (key,*metadata,old['rev']+1 if old else 1,ix.PARSER,stamp(now()),raw,*options))
    ix.start()
    return dict(id=key)


@router.post('/{key}/{action}')
def change(key:str,action:Literal['cancel','retry','pause','enable','rebuild']):
    validate_canvas()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        source=c.execute('SELECT allowed FROM kb_sources WHERE id=?',(key,)).fetchone()
        if not source:
            raise HTTPException(410,gone)
        if action in ('retry','rebuild','enable'):
            if not source[0] and action!='enable':
                raise HTTPException(403,'请先重新授权')
            capacity(c,key)
        ix.clear(c,key)
        state={'cancel':'已取消','pause':'停用'}.get(action,'等待')
        c.execute("""UPDATE kb_sources SET rev=rev+1,state=?,note='',dim=0,parser=?,
                     allowed=CASE WHEN ?='停用' THEN 0 WHEN ?='enable' THEN 1 ELSE allowed END WHERE id=?""",
                  (state,ix.PARSER,state,action,key))
    if state=='等待':
        ix.start()
    return True


@router.get('/{key}/{rev}/{seq}')
def locate(key:str,rev:int,seq:int):
    validate_canvas()
    result=rows("""SELECT name,course,locator,excerpt FROM kb_sources JOIN kb_chunks ON source=id
                WHERE id=? AND rev=? AND seq=? AND allowed=1 AND state='就绪' AND parser=?""",
                (key,rev,seq,ix.PARSER))
    if not result:
        raise HTTPException(410,gone)
    return result[0]


class Query(BaseModel,extra='forbid'):
    q:str=Field(min_length=1,max_length=300)
    course:str=''
    term:str=''
    source:str=''
    first:date|None=None
    last:date|None=None
    k:int=Field(default=5,ge=1,le=8)
    embedding:bool=False


def summary_topic(q,course):
    """None for ordinary search, empty only for an unqualified overview."""
    if not re.search('复习重点|复习提纲|总结|整课概览',q):
        return None
    # Strip framing only at the edges. Keep content between the instructions,
    # including a course name used as part of a more specific topic.
    text=q.strip(' \t\n。！？?!')
    text=re.sub(r'^(?:请问|请|帮我|根据|本学期|总结一下|总结|\s)+','',text)
    if course:
        text=re.sub('^'+re.escape(course)+r'(?=\s*(?:的|课件|课程|总结|复习|整课|$))','',text)
    text=re.sub(r'^(?:的?课件(?:中的?|里的?)?|的?课程|总结一下|总结|关于|\s)+','',text)
    text=re.sub(r'[\s，,]*(?:并)?标注来源$','',text)
    text=re.sub(r'\s*的?\s*(?:复习重点|复习提纲|整课概览|总结)$','',text)
    return text.strip(' \t\n，,：:「」“”')


def summary_point(excerpt,topic,words):
    sentences=re.split(r'[。；\n]',excerpt)
    if not topic:
        line=next((s for s in sentences if re.search('重点|掌握|复习|key point',s,re.I)),sentences[0])
        return line.strip()[:140]
    line=max(sentences,key=lambda s:(topic in s.casefold(),len(words & ix.terms(s))))
    start=max(0,line.casefold().find(topic)-30)
    return line[start:start+140].strip()


def rank(query):
    return _rank(query,_retrieve)


def _rank(query,retrieve):
    validate_canvas()
    sql="""SELECT id,name,course,term,rev,model,version,dim FROM kb_sources
           WHERE allowed=1 AND state='就绪' AND parser=?"""
    params=[ix.PARSER]
    for column,value in [('course',query.course),('term',query.term),('id',query.source),
                         ('updated>',midnight(query.first) if query.first else None),
                         ('updated<',midnight(query.last)+86399 if query.last else None)]:
        if value not in ('',None):
            sql+=' AND '+column+'=?'
            params.append(value)
    docs=rows(sql,params)
    q=query.q.strip().casefold()
    if '本学期' in q and not query.term:
        return dict(mode='词法',answer='请先选定本学期标签',refs=[])
    mentioned=max((d['course'] for d in docs if d['course'] and d['course'].casefold() in q),
                  key=len,default='')
    if mentioned:
        docs=[d for d in docs if d['course']==mentioned]
    topic=summary_topic(q,mentioned.casefold())
    overview=topic==''
    if topic is not None and not (mentioned or query.course or query.source):
        return dict(mode='词法',answer='请限定复习课程或选择来源',refs=[])
    if not q:
        raise HTTPException(422,'请输入问题')
    needle=topic if topic is not None else q
    words=ix.terms(topic if topic is not None else re.sub('请问|是什么|如何|什么是|根据|本学期|标注来源|课件','',q))
    models={(d['model'],d['version'],d['dim']) for d in docs if d['dim']}
    vector=None
    mode='词法'
    if query.embedding:
        mode='词法 · 无可用向量或模型版本不一致'
        if len(models)==1:
            model,_,dim=next(iter(models))
            try:
                vector=ix.embed(model,[topic or q],dim)[0]
                mode='混合 · 词法 + 余弦'
            except Exception:
                mode='词法 · 服务离线、超时或维度异常'
    refs=retrieve(docs,needle,words,vector,overview,query.k)
    return _answer(mode,topic,words,refs)


@dataclass(slots=True)
class _Match:
    score:float
    doc:dict
    seq:int
    locator:str
    text:str
    coverage:float
    cosine:float
    exact:bool


def _scan(docs,needle,words,vector,overview):
    with db() as c:
        for d in docs:
            for r in c.execute("""SELECT seq,locator,excerpt,terms,vector FROM kb_chunks
                    JOIN kb_sources ON id=source WHERE source=? AND rev=? AND allowed=1""",(d['id'],d['rev'])):
                text=r['excerpt']
                exact=bool(needle and needle in text.casefold())
                coverage=len(words.intersection(r['terms'].split()))/max(1,len(words))
                cosine=0
                if vector is not None and r['vector']:
                    cosine=sum(a*b for a,b in zip(vector,array('f',r['vector']),strict=True))
                if not (exact or coverage>=.6 or cosine>=.72 or overview):
                    continue
                priority=int(overview and bool(re.search('重点|复习|掌握|key point',text,re.I)))
                score=round(coverage+exact+.85*max(0,cosine)+priority,4)
                yield _Match(score,d,r['seq'],r['locator'],text,coverage,cosine,exact)


def _cite(m):
    d=m.doc
    hit=Hit('knowledge',d['id'],d['rev'],m.locator,m.text,m.score)
    return dict(**asdict(hit),name=d['name'],course=d['course'],seq=m.seq,
                reason=f'覆盖 {m.coverage:.0%} · 余弦 {m.cosine:.2f}'+(' · 精确' if m.exact else ''))


def _retrieve(docs,needle,words,vector,overview,k):
    matches=_scan(docs,needle,words,vector,overview)
    return _select(sorted(matches,key=lambda m:-m.score),k)


def _select(ordered,k):
    # Keep the same stable order in all quota rounds. Only materialize selected
    # citations, after rereading the authorized version and its exact excerpt.
    refs=[]
    seen=set()
    counts={}
    budget=3000
    for limit in (1,2,8):
        for m in ordered:
            key=m.doc['id']
            text=m.text
            if counts.get(key,0)>=limit or text in seen or len(text)>budget:
                continue
            if locate(key,m.doc['rev'],m.seq)['excerpt']!=text:
                raise HTTPException(410,gone)
            counts[key]=counts.get(key,0)+1
            seen.add(text)
            refs.append(_cite(m))
            budget-=len(text)
            if len(refs)>=k:
                return refs
    return refs


def _answer(mode,topic,words,refs):
    answer='证据不足，未找到可核对的资料'
    if topic and not refs:
        answer+='。如需浏览全部主题，请选定课程或来源，另行查询「整课概览」。'
    if refs:
        answer='复习重点 · 原文摘录' if topic is not None else '相关原文'
        if len(refs)>1:
            answer+='（不同说法并列，请核对版本）'
            values={}
            for ref in refs:
                for label,value in re.findall(r'([一-鿿a-zA-Z]{2,20})\s*[:：=]\s*([^。；，,;\n]+)',ref['excerpt']):
                    values.setdefault(label,set()).add(value.strip())
            conflicts=[k for k,v in values.items() if len(v)>1]
            if conflicts:
                answer+=' · 表述冲突，请核实「'+'、'.join(conflicts[:3])+'」'
    if topic is not None:
        # Extractive only. Every bullet is a substring of its version-checked citation.
        for h in refs:
            h['point']=summary_point(h['excerpt'],topic,words)
    return dict(mode=mode,answer=answer,refs=refs)


# Separate registry prevents old planner/explain/history from inheriting consent.
LOCAL_TOOLS={'knowledge':(Spec('知识库原文检索',Query,'knowledge'),rank)}


@router.post('/query')
def query(body:Query):
    return LOCAL_TOOLS['knowledge'][1](body)

