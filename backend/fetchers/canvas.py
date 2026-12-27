import httpx
from threading import Lock
from urllib.parse import urljoin, urlsplit
from ..database import db, stamp, bind_study
from ..config_manager import config

write_lock = Lock()


def pages(client, url, params):
    origin = urlsplit(url).netloc
    while url:
        if urlsplit(url).netloc != origin or urlsplit(url).scheme != str(client.base_url.scheme):
            raise ValueError('分页地址不匹配')
        response = client.get(url, params=params)
        response.raise_for_status()
        yield from response.json()
        nxt = response.links.get('next',{}).get('url')
        url = urljoin(url,nxt) if nxt else None
        params = None


def sync():
    # Keep a snapshot taken before a submission from overwriting its receipt.
    with write_lock:
        return _sync()


def _sync():
    cfg = config()
    if not cfg.canvas_token:
        return '未配置访问令牌'
    base = cfg.canvas_url
    entries = []
    with httpx.Client(base_url=base,headers={'Authorization':'Bearer '+cfg.canvas_token},timeout=16) as client:
        for course in pages(client, base+'/api/v1/courses',dict(enrollment_state='active',per_page=100)):
            if course.get('access_restricted_by_date') or course.get('locked_for_user') or not course.get('name'):
                continue
            cid = course['id']
            url = f'{base}/api/v1/courses/{cid}/assignments'
            for a in pages(client,url,{'include[]':'submission','per_page':100}):
                sub = a.get('submission') or {}
                done = bool(sub.get('submitted_at') or sub.get('excused') or
                            sub.get('workflow_state') in ('submitted','pending_review') or
                            (sub.get('workflow_state')=='graded' and not sub.get('missing')))
                link = a.get('html_url') or f"{base}/courses/{cid}/assignments/{a['id']}"
                if not link.startswith(base+'/'):
                    link = ''
                entries.append((f"{base}/{cid}/{a['id']}", course['name'], a['name'],
                                stamp(a['due_at']) if a.get('due_at') else None, link, done, base))
    if (config().canvas_url, config().canvas_token) != (base, cfg.canvas_token):
        return '地址已变更，请重新同步'
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        bind_study(c,cfg)
        c.execute('CREATE TEMP TABLE seen(id TEXT PRIMARY KEY)')
        c.executemany('INSERT OR IGNORE INTO seen VALUES(?)',[(e[0],) for e in entries])
        c.executemany("""INSERT INTO ddl(id,course,title,due,url,submitted,source) VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(id) DO UPDATE SET title=excluded.title, due=excluded.due,
          course=excluded.course,url=excluded.url,submitted=excluded.submitted""", entries)
        c.execute('DELETE FROM ddl WHERE source=? AND id NOT IN (SELECT id FROM seen)',(base,))
    from ..agent.active import synced
    synced('Canvas',cfg)
    return f'{len(entries)} 项作业'
