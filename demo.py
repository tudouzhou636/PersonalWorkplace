"""Run with python -B demo.py. Offline, temporary, local browser demo only."""
import asyncio
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import config_manager as cm, database as sql
from backend.agent import active, indexing
from backend.app import local_only, secret, validation
from backend.routers import dashboard, indexes, schedule, learning, search


def seed():
    current=sql.now()
    t=sql.stamp(current)
    today=sql.midnight(current.date())
    offset=(2-current.weekday())%7
    if offset==0 and current.hour>=17:
        offset=7
    wed=today+offset*86400
    thu=wed+86400
    base='https://campus.invalid'
    key=base+'/1/1'
    cm.write('config.json',dict(canvas_url=base,notifications=False,ai_briefing=False))
    sql.init()
    with sql.db() as c:
        c.executemany("INSERT INTO ddl VALUES(?,?,?,?,'',?,'',?)",[
            (key,'数据库','两阶段锁协议实验',thu+86400+18*3600,0,base),
            (base+'/2/1','计算机网络','可靠传输练习',today+17*3600,1,base)])
        c.execute("INSERT INTO sync VALUES('Canvas',?,'',1)",(t,))
        c.execute("INSERT INTO schedule(title,start,end,category,reminder) VALUES('核对数据库实验要求',?,?,'学习',-1)",
                  (today+12*3600,today+12*3600+1200))
        for start in (wed+19*3600,thu+20*3600):
            event=c.execute("""INSERT INTO schedule(title,start,end,category,reminder)
                               VALUES('学习 · 两阶段锁协议实验',?,?,'学习',-1)""",(start,start+2700)).lastrowid
            c.execute('INSERT INTO study_blocks VALUES(?,?)',(event,key))
        c.execute("INSERT INTO mail_accounts(address,credential,synced) VALUES('demo@example.invalid',X'',?)",(t,))
        c.executemany("""INSERT INTO mail_messages(account,validity,uid,received,subject,snippet,todo)
                         VALUES(1,1,?,?,?,'',?)""",[
            (1,t-120,'数据库 · 两阶段锁协议实验截止提前',0),
            (2,t-60,'填写本周实验室值日表',1),(3,t,'社团活动通讯',0)])
        # Authored, page-delimited text snapshots. Page numbers are part of
        # the fixture, not inferred from the result order or an external PDF.
        for ident,course,name,pages in [
            ('locks','数据库','事务与并发控制',[
                '从关系代数到事务隔离：本讲学习并发控制。',
                '两阶段锁协议：增长阶段可以申请锁，释放第一把锁后进入收缩阶段，不能再申请新锁。',
                '两阶段锁协议实验：为两个事务画出加锁、释放的时序，标出锁点并说明可能的死锁。']),
            ('network','计算机网络','传输层练习',['网络协议与重传。两阶段锁协议属于另一门课，不在本次网络练习范围。'])]:
            c.execute("""INSERT INTO kb_sources(id,name,course,term,origin,rev,parser,updated,allowed,state,raw,model,dim)
                         VALUES(?,?,?,'演示','',1,?,?,1,'就绪',?,'',0)""",
                      (ident,name,course,indexing.PARSER,t,'\f'.join(pages).encode()))
            for i,text in enumerate(pages):
                c.execute('INSERT INTO kb_chunks VALUES(?,?,?,?,?,NULL)',
                          (ident,i,f'第 {i+1} 页',text,' '.join(sorted(indexing.terms(text)))))
    token=active.preview(active.Rule(materials=True,mail=True))['token']
    active.control('enable',token)
    with sql.db() as c:
        rule=active.read(c)
        active.canvas_changes(c,rule,t,full=True)
        c.execute('UPDATE ddl SET due=? WHERE id=?',(thu+18*3600,key))
        active.canvas_changes(c,rule,t,full=True)
        rule['fresh']=t
        c.execute("INSERT INTO active_hours VALUES(?,?,90,NULL)",(rule['owner'],key))
        c.execute("""INSERT INTO schedule(title,start,end,category,reminder) VALUES('实验室组会',?,?,'会议',-1)""",
                  (wed+19*3600,wed+20*3600+1800))
        active.scan(c,rule,t)
        active.save(c,rule)


def new_room():
    room=TemporaryDirectory(prefix='personal-workspace-demo-')
    token=cm.demo_directory.set(Path(room.name))
    try:
        seed()
        return room
    except Exception:
        room.cleanup()
        raise
    finally:
        cm.demo_directory.reset(token)


class Meeting(BaseModel,extra='forbid'):
    token:str


def meeting(body:Meeting):
    with sql.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM active_plan WHERE token=?',(body.token,)).fetchone()
        t=sql.stamp(sql.now())
        active.check(row and 0<=t-row['at']<600)
        data=active.calculate(c,active.read(c),row['at'],row['weekly'])
        active.check(data['plan'] and active.digest(data)==row['digest'])
        p=data['plan'][0]
        active.check(p['start']>t)
        c.execute("""INSERT INTO schedule(title,start,end,category,reminder)
                     VALUES('临时会议',?,?,'会议',-1)""",(p['start'],p['end']))
        return dict(start=p['start'],end=p['end'])


def create_demo():
    @asynccontextmanager
    async def lifespan(app):
        app.state.lock=asyncio.Lock()
        app.state.room=new_room()
        try:
            yield
        finally:
            app.state.room.cleanup()

    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.add_exception_handler(RequestValidationError,validation)

    @app.middleware('http')
    async def isolate(request,call_next):
        # The reset and all readers share one gate. No client supplies a path.
        async with app.state.lock:
            token=cm.demo_directory.set(Path(app.state.room.name))
            try:
                return await call_next(request)
            finally:
                cm.demo_directory.reset(token)

    app.middleware('http')(local_only)

    @app.get('/')
    def index():
        page=(cm.ASSETS/'index.html').read_text('utf8').replace('SESSION_KEY',secret)
        return HTMLResponse(page.replace('<html ','<html data-demo ',1))

    @app.post('/api/demo/reset')
    def reset():
        previous=app.state.room
        app.state.room=new_room()
        previous.cleanup()
        return True

    @app.post('/api/indexes/query')
    def query(body:indexes.Query):
        if body.embedding:
            raise HTTPException(403,'离线演示仅使用本地词法检索')
        return indexes.rank(body)

    # No generic workspace router, uploads, integrations, scheduler or model.
    app.post('/api/demo/meeting')(meeting)
    app.get('/api/dashboard')(dashboard.home)
    app.get('/api/indexes')(indexes.listing)
    app.get('/api/indexes/{key}/{rev}/{seq}')(indexes.locate)
    app.get('/api/active')(active.center)
    app.post('/api/active/draft')(active.draft)
    app.post('/api/active/confirm')(active.confirm)
    app.post('/api/active/hours')(active.hours)
    app.include_router(schedule.router,prefix='/api')
    app.include_router(learning.router,prefix='/api')
    app.include_router(search.router,prefix='/api')
    app.mount('/ui',StaticFiles(directory=cm.ASSETS))
    return app


if __name__=='__main__':
    import uvicorn
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        port=listener.getsockname()[1]
        print(f'Offline demo: http://127.0.0.1:{port}/  (Ctrl+C to stop)',flush=True)
        server=uvicorn.Server(uvicorn.Config(create_demo(),host='127.0.0.1',port=port,
                                             access_log=False,log_level='warning',proxy_headers=False))
        server.run(sockets=[listener])
