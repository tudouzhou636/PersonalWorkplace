import logging
import multiprocessing
import hashlib
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

TITLE = 'Personal Workspace'


def run():
    import pystray
    import webview
    import uvicorn
    from PIL import Image
    from backend import config_manager as cm, scheduler
    from backend.app import create

    test = '--self-test' in sys.argv
    import ctypes
    mutex_name = 'Local\\PersonalWorkspace-' + hashlib.sha256(str(cm.DATA).lower().encode()).hexdigest()
    create_mutex = ctypes.windll.kernel32.CreateMutexW
    create_mutex.restype = ctypes.c_void_p
    mutex = create_mutex(None,False,mutex_name)
    if mutex and ctypes.windll.kernel32.GetLastError()==183:
        if not test:
            ctypes.windll.user32.MessageBoxW(None,'此目录的工作台已启动，请从系统托盘打开。',TITLE,64)
        return
    app = create()
    logging.basicConfig(filename=cm.DATA/'workspace.log',encoding='utf8',level=logging.WARNING)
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
    window = webview.create_window(TITLE,f'http://{host}:{port}/',width=1240,height=860,
                                   min_size=(920,660),text_select=True,hidden=test,background_color='#f4f7f8')
    quitting = threading.Event()
    passed = threading.Event()

    def show():
        window.show()
        window.restore()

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
            window.events.loaded.wait(15)
            for _ in range(30):
                if icon.visible and window.evaluate_js("document.querySelectorAll('.timeline .strip button').length===7 && document.querySelector('aside button').textContent.includes('工作台')"):
                    window.destroy()
                    if window.events.closed.is_set() or len(jobs.get_jobs())!=2:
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
            jobs.shutdown(wait=False)
        server.should_exit = True
        worker.join(4)
    if test:
        if not passed.is_set():
            raise RuntimeError('WebView2 / tray self-test failed')
        (cm.DATA/'self-test.txt').write_text(f'OK WebView2 + tray close + FastAPI + APScheduler\n{cm.DATA}',encoding='utf8')


if __name__ == '__main__':
    multiprocessing.freeze_support()
    try:
        run()
    except Exception:
        root = Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
        error = traceback.format_exc()
        try:
            (root/'data').mkdir(exist_ok=True)
            (root/'data'/'startup-error.log').write_text(error,encoding='utf8')
        except OSError:
            pass
        if '--self-test' not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'请检查目录写权限和 WebView2 运行时。\n'+error[-600:],TITLE,16)
        sys.exit(1)
