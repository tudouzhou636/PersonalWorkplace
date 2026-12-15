import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import APIRouter
from .config_manager import config
from .database import db, now, stamp, TZ, rows
from .fetchers import canvas, tennis, f1
from .routers.dashboard import events

router = APIRouter()
lock = threading.Lock()
sources = {'Canvas':canvas.sync,'F1':f1.sync,'网球':tennis.sync}


def run_source(pair):
    name,fetch = pair
    try:
        msg = fetch()
        ok = True
    except Exception as exc:
        ok = False
        msg = '同步失败，请检查网络或设置 · '+type(exc).__name__
    with db() as c:
        c.execute('INSERT OR REPLACE INTO sync VALUES(?,?,?,?)',(name,stamp(now()),msg,ok))


@router.post('/sync')
def sync_all():
    if not lock.acquire(blocking=False):
        return dict(busy=True)
    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(run_source,sources.items()))
        return dict(busy=False,sync=rows('SELECT * FROM sync'))
    finally:
        lock.release()


def auto():
    last = rows('SELECT min(at) AS t FROM sync')[0]['t'] or 0
    if stamp(now())-last>=config().interval*60:
        sync_all()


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
    for job,seconds in [(auto,60),(reminders,20)]:
        scheduler.add_job(job,'interval',seconds=seconds,next_run_time=now(),coalesce=True,max_instances=1)
    scheduler.start(paused=paused)
    return scheduler
