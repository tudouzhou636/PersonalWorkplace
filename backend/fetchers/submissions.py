"""Canvas online_upload. Only the final POST creates a submission attempt."""
import hashlib
import hmac
import json
import mimetypes
import re
import secrets
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException

from ..config_manager import config
from ..database import db, rows, now, stamp
from .canvas import write_lock

_key = secrets.token_bytes(32)
UNCERTAIN = '未能核实提交结果。请先在 Canvas 查看提交记录，避免重复提交。'


def _client():
    return httpx.Client(follow_redirects=False, timeout=httpx.Timeout(120, connect=15))


def _origin(url):
    u = urlsplit(url)
    if not u.hostname or u.username is not None or u.password is not None or '\\' in url or u.fragment:
        raise ValueError('URL')
    return u.scheme, u.hostname, u.port or (443 if u.scheme == 'https' else 80)


def _request(client, cfg, method, url, **kwargs):
    if _origin(url) != _origin(cfg.canvas_url):
        raise HTTPException(502, 'Canvas 确认地址与学校域名不符，已停止操作')
    response = client.request(method, url, headers={'Authorization':'Bearer '+cfg.canvas_token}, **kwargs)
    response.raise_for_status()
    return response.json()


def _info(client, cfg, key):
    if not cfg.canvas_token:
        raise HTTPException(400,'请先在工作台设置中填写 Canvas 令牌')
    match = re.fullmatch(re.escape(cfg.canvas_url)+r'/([0-9]+)/([0-9]+)', key)
    records = rows('SELECT title,course,submitted FROM ddl WHERE id=? AND source=?',(key,cfg.canvas_url))
    if not match or not records:
        raise HTTPException(404,'作业或 Canvas 地址已更改，请重新同步')
    cid,aid = match.groups()
    path = f'{cfg.canvas_url}/api/v1/courses/{cid}/assignments/{aid}'
    a = _request(client,cfg,'GET',path,params={'include[]':'submission'})
    if str(a.get('id'))!=aid or str(a.get('course_id',cid))!=cid:
        raise HTTPException(409,'作业信息不匹配，请重新同步')
    sub = a.get('submission')
    if not sub or 'attempt' not in sub:
        sub = _request(client,cfg,'GET',path+'/submissions/self')
    count = int(sub.get('attempt') or 0)
    limit = a.get('allowed_attempts')
    remaining = None if limit in (None,-1) else max(0,int(limit)-count)
    t = stamp(now())
    reason = ''
    if 'online_upload' not in (a.get('submission_types') or []):
        reason = '这份作业不支持直接上传文件，请在 Canvas 按课程要求完成。'
    elif a.get('locked_for_user') or a.get('published') is False or (
          a.get('lock_at') and stamp(a['lock_at']) <= t) or (
          a.get('unlock_at') and stamp(a['unlock_at']) > t):
        reason = '作业已锁定或尚未开放，当前无法提交。'
    elif remaining==0:
        reason = '已用完允许的提交次数。'
    elif sub.get('excused'):
        reason = '此作业已被标为免交。'
    due = stamp(a['due_at']) if a.get('due_at') else None
    info = dict(course=records[0]['course'], title=a['name'], due=due, late=bool(due and due<t),
                extensions=[s.lower().strip().lstrip('.') for s in a.get('allowed_extensions') or [] if s],
                attempt=count, remaining=remaining, group=bool(a.get('group_category_id')),
                submitted=bool(count or sub.get('submitted_at') or records[0]['submitted']), reason=reason)
    snapshot = [key, cfg.canvas_token, info, sub.get('user_id'), sub.get('submitted_at'), a.get('group_category_id')]
    info['version'] = hmac.new(_key,json.dumps(snapshot,sort_keys=True).encode(),hashlib.sha256).hexdigest()
    return path,info


def _validate(files,info):
    if not files:
        raise HTTPException(400,'请至少选择一个文件')
    names = set()
    for f in files:
        name = f.filename or ''
        if not name.strip() or re.search(r'[/\\\x00-\x1f]',name) or not f.size:
            raise HTTPException(400,'请检查文件名，不能上传空文件')
        if name.casefold() in names:
            raise HTTPException(400,'文件名重复，请先重命名')
        names.add(name.casefold())
        if info['extensions'] and not any(name.lower().endswith('.'+s) for s in info['extensions']):
            raise HTTPException(400,'文件格式不符合该作业要求')


def _upload(client,cfg,path,f):
    mime = mimetypes.guess_type(f.filename)[0] or 'application/octet-stream'
    ticket = _request(client,cfg,'POST',path+'/submissions/self/files',
                      data={'name':f.filename,'size':str(f.size),'content_type':mime})
    url = ticket['upload_url']
    if _origin(url)[0]!='https' and _origin(url)!=_origin(cfg.canvas_url):
        raise HTTPException(502,'Canvas 返回了不安全的文件上传地址')
    # The upload URL may be on external storage. Only use the signed form here.
    fields = [(name,(None,str(value))) for name,value in ticket['upload_params'].items()]
    fields.append(('file',(f.filename,f.file,mime)))
    with _client() as storage:
        r = storage.post(url,files=fields)
    location = r.headers.get('location')
    if r.status_code==201 and r.content and 'json' in r.headers.get('content-type','') and r.json().get('id'):
        result = r.json()
    elif location and r.status_code in (301,302,303,307,308,201):
        result = _request(client,cfg,'GET',urljoin(url,location))
    else:
        r.raise_for_status()
        result = r.json()
    if not str(result.get('id','')).isdigit():
        raise HTTPException(502,'Canvas 没有确认文件上传，尚未提交作业')
    return str(result['id'])


def _confirmed(result,aid,ids):
    if (str(result.get('assignment_id'))!=aid or not result.get('submitted_at')
            or result.get('submission_type')!='online_upload'):
        return False
    return {str(x.get('id')) for x in result.get('attachments') or []} == set(ids)


def _submit(client,cfg,path,key,info,files):
    _validate(files,info)
    ids = [_upload(client,cfg,path,f) for f in files]
    if len(set(ids))!=len(ids):
        raise HTTPException(409,'Canvas 返回重复的文件编号，请检查文件，尚未提交作业')
    # Re-check after slow uploads. Never silently consume another attempt.
    _,fresh = _info(client,cfg,key)
    current = config()
    if (fresh['version']!=info['version'] or current.canvas_url!=cfg.canvas_url or
            current.canvas_token!=cfg.canvas_token):
        raise HTTPException(409,'作业状态或账户已变更，未发起提交。请关闭后重新核对。')
    endpoint = path+'/submissions'
    aid = path.rsplit('/',1)[1]
    try:
        result = _request(client,cfg,'POST',endpoint,
                          data={'submission[submission_type]':'online_upload','submission[file_ids][]':ids})
        if not _confirmed(result,aid,ids):
            result = _request(client,cfg,'GET',endpoint+'/self')
        if not _confirmed(result,aid,ids):
            raise HTTPException(502,UNCERTAIN)
        submitted_at = stamp(result['submitted_at'])
        with db() as c:
            c.execute("UPDATE ddl SET submitted=1, local='' WHERE id=? AND source=?",(key,cfg.canvas_url))
        return dict(at=submitted_at, attempt=result.get('attempt'), count=len(ids))
    except httpx.HTTPStatusError as exc:
        if exc.request.method=='POST' and 400<=exc.response.status_code<500:
            raise HTTPException(409,f'Canvas 未接受提交（{exc.response.status_code}），请在课程网页查看限制。') from None
        raise HTTPException(502,UNCERTAIN) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502,UNCERTAIN) from None


def handle(key,version=None,files=None):
    cfg = config()
    sending = files is not None
    if sending and not write_lock.acquire(blocking=False):
        raise HTTPException(409,'正在同步或提交作业，请稍后重试')
    try:
        with _client() as client:
            path,info = _info(client,cfg,key)
            if not sending:
                return info
            if info['reason']:
                raise HTTPException(409,info['reason'])
            if not version or version != info['version']:
                raise HTTPException(409,'作业或提交记录有变化，请关闭后重新核对')
            return _submit(client,cfg,path,key,info,files)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        message = {401:'请检查 Canvas 令牌',403:'请检查作业权限或开放时间',413:'文件超过平台限制'}
        raise HTTPException(502,f"请求失败（{code}），{message.get(code,'请打开 Canvas 核对上传要求')}。未发起正式提交。") from None
    except (httpx.HTTPError,KeyError,ValueError,TypeError,AttributeError,OSError):
        raise HTTPException(502,'无法获取作业信息或上传文件。请检查网络与 Canvas 设置，未发起正式提交。') from None
    finally:
        if sending:
            write_lock.release()
