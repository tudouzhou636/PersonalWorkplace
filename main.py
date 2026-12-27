import logging
import multiprocessing
import hashlib
import socket
import sys
import threading
import time
from pathlib import Path
from version import VERSION

TITLE = 'Personal Workspace'


class StatusFormatter(logging.Formatter):
    def format(self, record):
        kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else 'status'
        return f'{self.formatTime(record)} {record.levelname} {record.module}:{record.lineno} {kind}'


def run():
    import pystray
    import webview
    import uvicorn
    from PIL import Image
    from backend import config_manager as cm, scheduler
    from backend.app import create

    test = '--self-test' in sys.argv
    once = '--sync-once' in sys.argv
    import ctypes
    mutex_name = 'Local\\PersonalWorkspace-' + hashlib.sha256(str(cm.DATA).lower().encode()).hexdigest()
    create_mutex = ctypes.windll.kernel32.CreateMutexW
    create_mutex.restype = ctypes.c_void_p
    mutex = create_mutex(None,False,mutex_name)
    if mutex and ctypes.windll.kernel32.GetLastError()==183:
        if test or once:
            sys.exit(2)
        if not test:
            ctypes.windll.user32.MessageBoxW(None,'此目录的工作台已启动，请从系统托盘打开。',TITLE,64)
        return
    app = create()
    # Multipart buffers may spill to disk. Keep temporary files beside the database.
    import tempfile
    (cm.DATA/'temp').mkdir(exist_ok=True)
    tempfile.tempdir = str(cm.DATA/'temp')
    logging.basicConfig(filename=cm.DATA/'workspace.log',encoding='utf8',level=logging.WARNING)
    # Third-party exceptions may contain URLs, payloads or local paths.
    logging.getLogger().handlers[0].setFormatter(StatusFormatter())
    if test:
        import httpx
        import ssl
        from backend.fetchers.mail import parse, protect
        if protect(protect(b'mail-probe'),True)!=b'mail-probe' or not parse(b'Subject: Action required\r\n\r\nPlease submit the report')['todo']:
            raise RuntimeError('Local mail self-test failed')
        from backend.agent import indexing
        import sqlite3
        with sqlite3.connect(':memory:') as check_db:
            check_db.execute('CREATE VIRTUAL TABLE probe USING fts5(body)')
        if not indexing.parse(('probe.txt',b'workspace',100,10),lambda:True):
            raise RuntimeError('Index parser failed')
        from pypdf import PdfReader
        from backend.agent.study import draft,Study
        if not callable(PdfReader) or 'plan' not in draft(Study()):
            raise RuntimeError('Study planner self-test failed')
        from backend.routers.office import export_doc,docx_text
        if docx_text(export_doc('# 工作台'))!='工作台':
            raise RuntimeError('DOCX round-trip failed')
        context = httpx.create_ssl_context()
        if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
            raise RuntimeError('HTTPS certificate verification unavailable')
    if once:
        result = scheduler.sync_all()
        if result['busy'] or not all(row['ok'] for row in result['sync']):
            sys.exit(3)
        return
    host = '127.0.0.1'
    sock = socket.socket()
    sock.bind((host,0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host=host,port=port,log_config=None,
                                          access_log=False, loop='asyncio',http='h11',ws='none'))
    worker = threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
    worker.start()
    for i in range(200):
        if server.started:
            break
        time.sleep(.05)
    else:
        raise RuntimeError('本地服务启动失败')
    url=f'http://{host}:{port}/'+('?selftest' if test else '')
    window = webview.create_window(TITLE,url,width=1240,height=860,
                                   min_size=(920,660),text_select=True,hidden=test,background_color='#f4f7f8')
    quitting = threading.Event()
    passed = threading.Event()

    def show():
        window.show()
        window.restore()
        if not test and window.events.loaded.is_set():
            window.run_js('window.checkMorning?.()')

    def close():
        if not quitting.is_set() and icon.visible:
            window.hide()
            return False
        return True

    def quit_app():
        if window.events.loaded.is_set() and not test:
            try:
                window.run_js('window.saveBeforeExit()')
                for _ in range(50):
                    ready = window.evaluate_js('window.exitReady')
                    if ready is not None:
                        break
                    time.sleep(.1)
                if not ready:
                    show()
                    return
            except Exception:
                logging.exception('Could not flush draft')
                show()
                return
        quitting.set()
        window.destroy()

    icon = pystray.Icon('PersonalWorkspace',Image.open(cm.ASSETS/'logo.ico'),TITLE,
                        pystray.Menu(pystray.MenuItem('打开工作台',show,default=True),
                                    pystray.MenuItem('退出',quit_app)))
    window.events.closing += close
    icon.run_detached()
    jobs = scheduler.start(paused=test)

    def check():
        try:
            from backend.app import secret
            # An invalid local assignment ID exercises multipart parsing without a Canvas request.
            probe = httpx.post(f'http://{host}:{port}/api/ddl/submit', trust_env=False,
                               headers={'x-workspace':secret}, data={'id':'self-test','version':'self-test'},
                               files={'files':('probe.txt',b'local test')})
            if probe.status_code not in (400,404):
                raise RuntimeError('Multipart parser self-test failed')
            window.events.loaded.wait(15)
            for _ in range(30):
                if icon.visible and window.evaluate_js("document.querySelectorAll('.timeline .strip button').length===7 && document.querySelector('aside button').textContent.includes('工作台') && !document.querySelector('.timeline .tennis,.timeline .f1') && !!app.component('SubmissionDialog')"):
                    if not window.evaluate_js("!!app.component('ActiveCenter') && !!app.component('Knowledge') && !!app.component('MemoryCenter') && !!app.component('MorningBrief') && !!window.checkMorning && !!app.component('Mail') && !!app.component('WorkspaceChat') && !!app.component('AssignmentDetails') && !!toastui.Editor && !!DOMPurify.sanitize && !document.querySelector('.heroAsk') && document.querySelector('aside button:nth-of-type(2)').textContent.includes('AI 助手')"):
                        break
                    if window.evaluate_js("document.querySelector('footer span').textContent")!=VERSION:
                        break
                    window.destroy()
                    if window.events.closed.is_set() or len(jobs.get_jobs())!=4:
                        break
                    show()
                    window.resize(920,660)
                    # Exercise the packaged Vue component without reading any records.
                    for zoom in (1, 1.5):
                        window.run_js(f"document.documentElement.style.zoom='{zoom}'")
                        window.run_js("""document.querySelector('.quickTrigger').focus()
                            window.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true}))""")
                        if not window.evaluate_js("""document.activeElement.matches('.quickBox[open] input') &&
                                document.querySelector('.quickBox select').value==='workspace' &&
                                document.documentElement.scrollWidth<=innerWidth+1"""):
                            raise RuntimeError('Quick search did not open')
                        window.run_js("""document.activeElement.dispatchEvent(
                            new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))""")
                        if not window.evaluate_js("!document.querySelector('.quickBox[open]') && document.activeElement.matches('.quickTrigger')"):
                            raise RuntimeError('Quick search did not restore focus')
                    window.run_js("document.documentElement.style.zoom=''")
                    window.run_js("document.querySelector('aside button:nth-of-type(2)').click()")
                    time.sleep(.5)
                    if not window.evaluate_js("document.body.innerText.includes('学习计划')"):
                        break
                    passed.set()
                    break
                time.sleep(.3)
        except Exception:
            logging.exception('WebView2 self-test')
        finally:
            quit_app()

    try:
        webview.start(check if test else None,gui='edgechromium',private_mode=False,
                      storage_path=str(cm.DATA/'webview'))
    finally:
        icon.stop()
        if jobs:
            from backend.agent.active import stop
            stop()
            jobs.shutdown(wait=False)
        from backend.agent.runner import shutdown
        shutdown()
        server.should_exit = True
        worker.join(4)
    if test:
        if not passed.is_set():
            raise RuntimeError('WebView2 / tray self-test failed')
        (cm.DATA/'self-test.txt').write_text(f'OK {VERSION} restore + chat navigation + HTTPS + WebView2 + tray close + FastAPI + APScheduler + multipart + submission dialog + assignment details + document editor + DOCX + chat + PDF + study planner + Ctrl+K\n',encoding='utf8')


if __name__ == '__main__':
    multiprocessing.freeze_support()
    try:
        run()
    except Exception:
        root = Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
        error = type(sys.exception()).__name__
        try:
            (root/'data').mkdir(exist_ok=True)
            (root/'data'/'startup-error.log').write_text(error,encoding='utf8')
        except OSError:
            pass
        if '--self-test' not in sys.argv and '--sync-once' not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'请检查目录写权限和 WebView2 运行时。\n'+error[-600:],TITLE,16)
        sys.exit(1)
