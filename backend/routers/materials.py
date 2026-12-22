"""Read-only Canvas assignment details and file access."""
import hashlib
import io
import os
import re
import secrets
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from contextlib import ExitStack
from urllib.parse import urljoin,urlsplit,unquote

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response

from .. import config_manager as cm
from ..database import rows
from ..fetchers.submissions import _client,_origin,_request

router=APIRouter(prefix='/ddl')
_tickets={}
_lock=RLock()
_file_pattern=re.compile(r'/(?:api/v1/)?(?:(?:courses|groups|users)/[^/]+/)?files/(\d+)(?:/|$)')
PREVIEW_LIMIT=32*1024*1024


def _identity(cfg):
    return hashlib.sha256((cfg.canvas_url+'\n'+cfg.canvas_token).encode()).digest()


def _ticket(cfg,folder,item):
    key=secrets.token_urlsafe(24)
    with _lock:
        now=time.monotonic()
        for old,entry in list(_tickets.items()):
            if entry[0]<now:
                del _tickets[old]
        _tickets[key]=(now+1800,_identity(cfg),folder,item)
    return key


def _lookup(key):
    cfg=cm.config()
    with _lock:
        entry=_tickets.get(key)
    if not entry or entry[0]<time.monotonic() or _identity(cfg)!=entry[1]:
        raise HTTPException(410,'文件链接已过期，请刷新作业详情')
    return cfg,entry[2],entry[3]


def _safe_name(name):
    name=re.sub(r'[\x00-\x1f<>:"/\\|?*]','_',name).strip(' .') or '附件'
    if Path(name).is_reserved():
        name='_'+name
    if len(name)>108:
        name=name[:90]+Path(name).suffix[-16:]
    return name


def _describe(cfg,folder,item,assignment=None):
    item={**item,'kb_assignment':assignment}
    name=_safe_name(item.get('display_name') or unquote(item.get('filename') or '') or f"附件-{item['id']}")
    return dict(name=name,size=item.get('size'),key=_ticket(cfg,folder,{**item,'save_name':name}),
                locked=bool(item.get('locked_for_user')),inline=bool(item.get('inline')))


def _requirements(cfg,a):
    soup=BeautifulSoup(a.get('description') or '','html.parser')
    refs={}
    for node in soup.find_all(['script','style','iframe','object','embed','svg','form','template']):
        node.decompose()
    for node in soup.find_all(['a','img']):
        inline=node.name=='img'
        label=node.get_text(' ',strip=True) or node.get('alt') or node.get('title') or ''
        match=None
        for link in [node.get('data-api-endpoint'),node.get('href'),node.get('src')]:
            if not link:
                continue
            url=urljoin(cfg.canvas_url+'/',link)
            try:
                if _origin(url)==_origin(cfg.canvas_url):
                    match=_file_pattern.search(urlsplit(url).path)
                    if match:
                        break
            except ValueError:
                continue
        if match:
            fid=match.group(1)
            refs[fid]=dict(id=fid,display_name=label,inline=inline)
            node.replace_with(label or '[见下方附件]')
        elif inline:
            node.replace_with(label or '[图片请在 Canvas 查看]')
        else:
            url=urljoin(cfg.canvas_url+'/',node.get('href') or '')
            node.replace_with((label+' '+url).strip() if url.startswith(('https://','http://')) else label)
    for f in a.get('attachments') or []:
        if str(f.get('id','')).isdigit():
            refs[str(f['id'])]=f
    allowed=set('p br hr span div strong em b i u s del sub sup ul ol li h1 h2 h3 h4 h5 h6 pre code blockquote table thead tbody tr td th'.split())
    for tag in soup.find_all(True):
        if tag.name not in allowed:
            tag.unwrap()
        else:
            tag.attrs={}
    return str(soup),refs


def soup_text(html):
    return BeautifulSoup(html,'html.parser').get_text('\n',strip=True)


@router.get('/details')
def details(id:str):
    cfg=cm.config()
    m=re.fullmatch(re.escape(cfg.canvas_url)+r'/(\d+)/(\d+)',id)
    record=rows('SELECT course FROM ddl WHERE id=? AND source=?',(id,cfg.canvas_url))
    if not m or not record:
        raise HTTPException(404,'请先同步作业')
    if not cfg.canvas_token:
        raise HTTPException(400,'请先设置 Canvas 令牌')
    cid,aid=m.groups()
    path=f'{cfg.canvas_url}/api/v1/courses/{cid}/assignments/{aid}'
    folder=f'{cid}-{aid}'
    warnings=[]
    with _client() as client:
        try:
            a=_request(client,cfg,'GET',path,params={'include[]':'submission'})
            html,refs=_requirements(cfg,a)
        except httpx.HTTPStatusError as exc:
            status=exc.response.status_code
            headers={'Retry-After':exc.response.headers.get('Retry-After','0')}
            raise HTTPException(status if status in (401,403,408,429,502,503,504) else 400,
                                'Canvas 请求受限',headers=headers) from None
        except (httpx.TimeoutException,httpx.NetworkError):
            raise HTTPException(504,'Canvas 暂时不可用') from None
        except (httpx.HTTPError,ValueError,KeyError):
            raise HTTPException(400,'无法读取作业要求，请检查网络、课程权限及 Canvas 令牌') from None
        try:
            sub=_request(client,cfg,'GET',path+'/submissions/self',params={'include[]':'submission_history'})
        except (httpx.HTTPError,ValueError):
            sub=a.get('submission') or {}
            warnings.append('无法获取全部提交历史，仅显示当前可用记录。')
        materials=[]
        for fid,ref in refs.items():
            try:
                meta=_request(client,cfg,'GET',cfg.canvas_url+'/api/v1/files/'+fid)
                ref={**ref,**meta}
            except (httpx.HTTPError,ValueError):
                pass
            materials.append(_describe(cfg,folder,ref,id))
    attempts={}
    for s in [*(sub.get('submission_history') or []),sub]:
        if not s or not (s.get('submitted_at') or s.get('attachments') or s.get('attempt')):
            continue
        n=int(s.get('attempt') or 1)
        files=[_describe(cfg,folder,f) for f in s.get('attachments') or [] if str(f.get('id','')).isdigit()]
        if n not in attempts or files:
            attempts[n]=dict(attempt=n,at=s.get('submitted_at'),files=files,
                             body=BeautifulSoup(s.get('body') or '','html.parser').get_text('\n',strip=True))
    return dict(title=a['name'],course=record[0]['course'],html=html,files=materials,
                description_key=_ticket(cfg,folder,dict(kb_assignment=id,description_text=True,locked_for_user=True,
                    save_name=_safe_name(a['name'])+'.txt')),
                history=[attempts[k] for k in sorted(attempts,reverse=True)],warnings=warnings,
                due=a.get('due_at'),points=a.get('points_possible'),extensions=a.get('allowed_extensions') or [],
                can_upload='online_upload' in (a.get('submission_types') or []) and not a.get('locked_for_user'))


def _copy(cfg,item,out,limit=None):
    if item.get('locked_for_user'):
        raise HTTPException(403,'老师设置了文件访问限制')
    with _client() as client:
        src=item.get('url') or f"{cfg.canvas_url}/files/{item['id']}/download"
        url=urljoin(cfg.canvas_url+'/',src)
        for _ in range(6):
            origin=_origin(url)
            same=origin==_origin(cfg.canvas_url)
            if not same and origin[0]!='https':
                raise HTTPException(502,'下载地址不安全')
            headers={'Authorization':'Bearer '+cfg.canvas_token} if same else {}
            with ExitStack() as stack:
                try:
                    r=stack.enter_context(client.stream('GET',url,headers=headers))
                except (httpx.ConnectError,httpx.ConnectTimeout):
                    if same or origin!=('https','s3.jcloud.sjtu.edu.cn',443):
                        raise
                    direct=stack.enter_context(httpx.Client(trust_env=False,timeout=90,follow_redirects=False))
                    r=stack.enter_context(direct.stream('GET',url))
                if r.is_redirect:
                    url=urljoin(url,r.headers['location'])
                    continue
                r.raise_for_status()
                if 'text/html' in r.headers.get('content-type','') and not item['save_name'].lower().endswith(('.html','.htm')):
                    raise HTTPException(403,'下载返回了登录页面，请在 Canvas 确认文件权限')
                for chunk in r.iter_bytes(65536):
                    if limit and out.tell()+len(chunk)>limit:
                        raise HTTPException(413,f'文件大于 {limit//1024**2} MB，请下载后查看')
                    out.write(chunk)
                return
        raise HTTPException(502,'下载跳转次数过多，请刷新详情')


@router.post('/materials/{key}/{action}')
def material(key:str,action:str):
    cfg,folder,item=_lookup(key)
    if 'description_text' in item:
        raise HTTPException(403,'仅供知识库使用')
    dest=cm.DATA/'downloads'/folder
    name=item['save_name']
    try:
        if action=='folder' and dest.is_dir():
            os.startfile(str(dest))
            return True
        if action=='preview':
            buf=io.BytesIO()
            _copy(cfg,item,buf,PREVIEW_LIMIT)
            if name.lower().endswith('.docx'):
                from .office import docx_text
                return Response(docx_text(buf.getvalue()),media_type='text/plain')
            return Response(buf.getvalue(),media_type='application/octet-stream',
                            headers={'X-Content-Type-Options':'nosniff','Content-Disposition':'attachment'})
        if action!='download':
            raise HTTPException(400,'操作不可用')
        dest.mkdir(exist_ok=True,parents=True)
        temp=None
        try:
            with NamedTemporaryFile(dir=dest,delete=False,suffix='.part') as out:
                temp=Path(out.name)
                _copy(cfg,item,out)
            with _lock:
                path=dest/name
                n=1
                while path.exists():
                    path=dest/f'{Path(name).stem} ({n}){Path(name).suffix}'
                    n+=1
                temp.rename(path)
            return dict(path=str(path))
        finally:
            if temp:
                temp.unlink(missing_ok=True)
    except (httpx.HTTPError,ValueError,KeyError):
        raise HTTPException(502,'文件读取失败，请刷新详情或在 Canvas 检查权限') from None
    except OSError:
        raise HTTPException(500,'无法保存文件，请检查磁盘空间和目录权限') from None
