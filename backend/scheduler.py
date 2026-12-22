import logging
import re
import threading
import traceback
import httpx
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import APIRouter
from .config_manager import config
from .database import db, now, stamp, TZ, rows
from .fetchers import canvas, tennis, f1, mail
from .routers.dashboard import events

router = APIRouter()
lock = threading.Lock()
sources = {'Canvas':canvas.sync,'F1':f1.sync,'网球':tennis.sync}


def describe_error(name, exc):
    if isinstance(exc, FileNotFoundError):
        return '缺少本地运行文件，请检查程序版本和 HTTPS 证书资源'
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if name == 'Canvas' and status == 401:
            return 'Canvas 拒绝了访问令牌（401），请检查令牌是否有效或已过期'
        if name == 'Canvas' and status == 403:
            return 'Canvas 拒绝访问（403），请检查课程和作业权限'
        return f'服务返回 HTTP {status}，请检查地址或稍后重试'
    if isinstance(exc, httpx.TimeoutException):
        return '请求超时，请检查网络或稍后重试'
    if isinstance(exc, httpx.RequestError):
        return '无法连接服务，请检查网络、代理与证书'
    return '同步失败 · '+type(exc).__name__


def run_source(pair):
    name,fetch = pair
    try:
        msg = fetch()
        ok = True
    except Exception as exc:
        ok = False
        msg = describe_error(name, exc)
        # Never log response bodies, auth headers, query strings or exception text.
        frames = traceback.extract_tb(exc.__traceback__)
        logging.warning('%s %s %s',name,type(exc).__name__,
                        ' > '.join(f'{f.name}:{f.lineno}' for f in frames))
    with db() as c:
        c.execute('INSERT OR REPLACE INTO sync VALUES(?,?,?,?)',(name,stamp(now()),msg,ok))
    return ok,msg


@router.post('/sync')
def sync_all():
    result=sync_sources(sources)
    if not result['busy']:
        mail.sync()
    return result


@router.post('/sports/sync')
def sync_sports():
    return sync_sources({k:sources[k] for k in ('F1','网球')})


def sync_sources(selected):
    if not lock.acquire(blocking=False):
        return dict(busy=True)
    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(run_source,selected.items()))
        return dict(busy=False,sync=[r for r in rows('SELECT * FROM sync') if r['source'] in selected])
    finally:
        lock.release()


def auto():
    last = rows('SELECT min(at) AS t FROM sync')[0]['t'] or 0
    if stamp(now())-last>=config().interval*60:
        sync_sources(sources)


def notify(e):
    from winotify import Notification
    labels = {'ddl':'作业截止','f1':'F1','tennis':'网球','schedule':'日程'}
    title = labels[e['kind']]+' · '+datetime.fromtimestamp(e['start'],TZ).strftime('%m-%d %H:%M')
    content = e['title']+' '+e['detail']
    content = re.sub(r'[\x00-\x1f$`"\[\]<>]', ' ', content)[:180]
    Notification(app_id='Personal Workspace',title=title,msg=content).show()


def reminders():
    if not config().notifications:
        return
    t = stamp(now())
    for e in events(t-60,t+31*86400):
        if e['advance']<0 or not e['start']-e['advance']*60<=t<e['start']+60:
            continue
        key = f"{e['kind']}:{e['id']}:{e['start']}"
        with db() as c:
            if c.execute('SELECT 1 FROM notices WHERE id=?',(key,)).fetchone():
                continue
            try:
                notify(e)
                c.execute('INSERT OR IGNORE INTO notices VALUES(?,?)',(key,t))
            except Exception:
                logging.exception('Notification failed')


def start(paused=False):
    scheduler = BackgroundScheduler(timezone=TZ)
    from .agent.active import tick
    for job,seconds in [(tick,60),(auto,60),(reminders,20),(mail.sync,600)]:
        scheduler.add_job(job,'interval',seconds=seconds,next_run_time=now(),coalesce=True,max_instances=1)
    scheduler.start(paused=paused)
    return scheduler
