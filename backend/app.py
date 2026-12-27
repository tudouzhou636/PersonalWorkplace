import secrets
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from . import config_manager as cm, database
from .routers import settings, schedule, diary, ddl, sports
from .fetchers import tennis
from .routers import dashboard, agent
from .routers import materials, office, chat, mail, briefing, tasks, memories, indexes
from .routers import learning, search
import mimetypes
mimetypes.add_type('text/javascript','.mjs')
from . import scheduler
from .agent import active

settings.on_alias_change.append(tennis.reindex)

secret = secrets.token_urlsafe(32)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local_only(req: Request, call_next):
    host = req.headers.get('host','')
    name, sep, port = host.partition(':')
    if len(req.headers.getlist('host')) != 1 or (sep and not (
        port.isascii() and port.isdigit() and len(port) <= 5 and 0 < int(port) <= 65535
    )) or name not in ('127.0.0.1','localhost','testserver') or (
        req.url.path.startswith('/api') and req.headers.get('x-workspace') != secret
    ):
        return JSONResponse({'detail':'拒绝访问'},403)
    res = await call_next(req)
    res.headers['X-Frame-Options'] = 'DENY'
    res.headers['Cache-Control'] = 'no-store'
    res.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'"
    return res


@app.exception_handler(RequestValidationError)
async def validation(req, exc):
    err = exc.errors()[0]
    return JSONResponse({'detail': f"{err['loc'][-1]} · {err['msg']}"},422)


@app.get('/')
def index():
    return HTMLResponse((cm.ASSETS/'index.html').read_text('utf8').replace('SESSION_KEY',secret))


for mod in (settings, schedule, diary, ddl, sports, dashboard, agent, scheduler, materials, office, chat, mail, briefing, tasks, memories, indexes, active):
    app.include_router(mod.router, prefix='/api')
app.mount('/ui', StaticFiles(directory=cm.ASSETS), name='ui')
app.include_router(learning.router,prefix='/api')
app.include_router(search.router,prefix='/api')


def create():
    database.init()
    return app
