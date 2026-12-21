"""Read-only, bounded retrieval for the assistant."""
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date,timedelta
from typing import Literal
from bs4 import BeautifulSoup
from pydantic import BaseModel,Field
from fastapi import HTTPException
from .. import config_manager as cm
from ..database import rows,now,midnight,stamp
from ..fetchers.tennis import norm
from ..routers import materials
from .study import fmt
from .assistant import Query,query

ALL=['ddl','schedule','notes','diary','f1','tennis']


class Search(BaseModel):
    keyword:str=''
    first_day:date|None=None
    last_day:date|None=None
    kinds:list[Literal['ddl','schedule','notes','diary','f1','tennis']]=[]
    status:Literal['all','pending','done']='all'
    conflict:bool=False


class Reading(BaseModel):
    keyword:str=''
    assignment_id:str=''
    file_keyword:str=''
    attachments:bool=True
    page:int=Field(1,ge=1,le=10000)
    focus:str=''


def excerpt(s,q='',size=200):
    s=s.strip()
    i=max(0,s.casefold().find(q.casefold())-size//4) if q else 0
    return ('…' if i else '')+s[i:i+size]+('…' if i+size<len(s) else '')


def search(s):
    kinds=s.kinds or ALL
    q=s.keyword.strip().casefold()
    today=now().date()
    first=s.first_day or (s.last_day-timedelta(days=365) if s.last_day else date(1970,1,1))
    last=s.last_day or date(2099,12,31)
    if first>last:
        raise ValueError('日期范围无效')
    if s.conflict:
        start=s.first_day or today
        r=query(Query(first_day=start,last_day=s.last_day or start+timedelta(days=6),keyword=q,
                      kinds=[k for k in kinds if k not in ('diary','notes')],conflict=True))
        return dict(text=r['message'],refs=[])
    a,b=midnight(first),midnight(last)+86400
    groups={k:[] for k in kinds}
    def add(kind,key,title,detail,done=None,extra=''):
        if done is not None and s.status!='all' and bool(done)!=(s.status=='done'):
            return
        if q and q not in (title+' '+detail).casefold() and not (extra and norm(q) and norm(q) in extra):
            return
        groups[kind].append(dict(kind=kind,key=key,title=title,detail=excerpt(detail,q)))
    if 'ddl' in groups:
        for r in rows('SELECT * FROM ddl WHERE source=? ORDER BY due IS NULL,due',(cm.config().canvas_url,)):
            if not (a<=(r['due'] or 0)<b or (not r['due'] and not s.first_day and not s.last_day)):
                continue
            if r['local']=='ignore' and s.status!='all':
                continue
            state='已提交' if r['submitted'] else {'done':'本地完成','ignore':'已忽略'}.get(r['local'],'待交')
            due=fmt(r['due']) if r['due'] else '无截止时间'
            add('ddl',r['id'],r['title'],f"{r['course']} · {state} · {due}",r['submitted'] or r['local']=='done')
    if 'schedule' in groups:
        for r in rows('SELECT * FROM schedule WHERE start<? AND end>? ORDER BY start',(b,a)):
            add('schedule',r['id'],r['title'],f"{fmt(r['start'])} 至 {fmt(r['end'])} · {r['category']} · "+(r['location']+' · ' if r['location'] else '')+('已完成' if r['done'] else '未完成'),r['done'])
    if 'notes' in groups:
        for r in rows('SELECT day,body FROM notes WHERE day BETWEEN ? AND ? ORDER BY day DESC',(str(first),str(last))):
            if r['body'].strip():
                add('notes',r['day'],r['day']+' 随手记',r['body'])
    if 'diary' in groups:
        for p in sorted((cm.DATA/'diary').glob('????-??-??.md'),reverse=True):
            if not p.is_symlink() and str(first)<=p.stem<=str(last):
                try:
                    body=p.read_text('utf-8-sig')
                except (OSError,UnicodeError):
                    continue
                if body.strip():
                    add('diary',p.stem,p.stem+' 日记',body)
    t=stamp(now())
    if 'f1' in groups:
        for r in rows('SELECT * FROM f1 WHERE start>=? AND start<? ORDER BY start',(a,b)):
            add('f1',r['id'],r['race']+' · '+r['session'],fmt(r['start']),r['start']<t)
    if 'tennis' in groups:
        for r in rows('SELECT * FROM tennis_matches WHERE start_timestamp>=? AND start_timestamp<? ORDER BY start_timestamp DESC',(a,b)):
            score=' '.join(f'{x[0]}-{x[1]}' for x in json.loads(r['set_scores'] or '[]'))
            title=f"{r['p1_name']} vs {r['p2_name']}"
            detail=f"{fmt(r['start_timestamp'])} · {r['tour']} {r['tournament_name']} {r['round']} {r['status']} {score}"
            add('tennis',r['match_id'],title,detail,r['status'] not in ('Scheduled','Live'),r['search_text'])
    total=sum(map(len,groups.values()))
    refs=[g[i] for i in range(24) for g in groups.values() if i<len(g)][:24]
    summary=f'找到 {total} 条记录'+('，展示前 24 条。' if total>24 else '。')
    if not total:
        summary+='可以换个关键词，或放宽日期范围。'
    return dict(text=summary,refs=refs)


def parse_file(name,data,first):
    ext=name.lower().rsplit('.',1)[-1]
    if ext=='pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            return 'PDF 已加密，请在原文件中查看。'
        total=len(reader.pages)
        if first>total:
            return f'只有 {total} 页。'
        chunks=[]
        for i in range(first-1,min(first+10,total)):
            text=reader.pages[i].extract_text() or ''
            chunks.append(f'第 {i+1} 页\n'+(text[:5000] if text.strip() else '未检测到文本，可能是扫描页。'))
        return f'共 {total} 页\n'+'\n'.join(chunks)
    if ext=='pptx':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            slides=sorted((int(m.group(1)),n) for n in z.namelist() if (m:=re.fullmatch(r'ppt/slides/slide(\d+)\.xml',n)))
            parts=[]
            for i,n in slides[first-1:first+10]:
                if z.getinfo(n).file_size<4*1024*1024:
                    raw=z.read(n)
                    if b'<!DOCTYPE' not in raw.upper():
                        parts.append(f'第 {i} 张 '+ ' '.join(x.text or '' for x in ET.fromstring(raw).iter() if x.tag.endswith('}t'))[:3500])
            return f'共 {len(slides)} 张\n'+'\n'.join(parts)
    if ext in ('docx','txt','md','csv','py','java','c','cpp','h','js','ts','json','sql','tex','rs','go','m','log'):
        try:
            return data.decode('utf-8-sig')
        except UnicodeError:
            return data.decode('gb18030',errors='replace')
    return '暂不支持此格式，请在作业详情中查看。'


def read_assignment(s,previous,check=lambda: None,allowed=None):
    pool=rows('SELECT * FROM ddl WHERE source=? ORDER BY submitted,due IS NULL,due',(cm.config().canvas_url,))
    if allowed is not None:
        pool=[r for r in pool if r['id'] in allowed]
    q=s.keyword.strip().casefold()
    if s.assignment_id:
        matches=[r for r in pool if r['id']==s.assignment_id or r['id'].split('/')[-1]==s.assignment_id]
    elif not q and previous:
        matches=[r for r in pool if r['id']==previous]
    else:
        matches=[r for r in pool if q in (r['course']+' '+r['title']).casefold()]
        exact=[r for r in matches if q==r['title'].casefold()]
        matches=exact or matches
    refs=[dict(kind='ddl',key=x['id'],title=x['title'],detail=x['course']+' · '+(fmt(x['due']) if x['due'] else '无截止时间')) for x in matches[:24]]
    if len(matches)!=1:
        return dict(text='请选择要阅读的作业。' if refs else '没有匹配的作业，请先同步或换一个标题关键词。',refs=refs,pick=True)
    x=matches[0]
    check()
    data=materials.details(x['id'])
    body=BeautifulSoup(data['html'],'html.parser').get_text('\n',strip=True)
    parts=[f"{data['course']} · {data['title']}",'截止时间：'+(fmt(stamp(data['due'])) if data['due'] else '未设置'),
           '格式：'+('、'.join(data['extensions']) or '未列明'),'作业要求\n'+excerpt(body,s.focus,4000)]
    files=data['files']
    parts.append('老师的附件：'+('、'.join(f['name'] for f in files) or '未找到'))
    partial=bool(data.get('warnings'))
    if s.attachments:
        chosen=[f for f in files if s.file_keyword.casefold() in f['name'].casefold()]
        partial=partial or not chosen or len(chosen)>4
        if s.file_keyword and not chosen:
            parts.append('未找到指定附件。')
        if len(chosen)>4:
            parts.append('本次只读取前四份，可指定其余文件名追问。')
        for f in chosen[:4]:
            try:
                if f.get('size') and int(f['size'])>materials.PREVIEW_LIMIT:
                    text='文件超过 32 MB，请下载查看。'
                else:
                    # The shared preview route has already converted DOCX to plain text.
                    check()
                    text=parse_file(f['name'],materials.material(f['key'],'preview').body,s.page)
                value=excerpt(text.strip(),s.focus, max(2800,11000//max(1,len(chosen)))) or '没有可提取的正文。'
            except HTTPException as exc:
                partial=True
                value='附件读取受限'
            except Exception:
                partial=True
                value='无法读取此附件，请打开原文件核对。'
            parts.append(f"【{f['name']}】\n{value}")
    return dict(text='\n\n'.join(parts),refs=refs,partial=partial,assignment=x['id'])
