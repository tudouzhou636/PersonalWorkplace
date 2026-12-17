"""Run with the same Python environment used for requirements.txt."""
import os
import ssl
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def main():
    # Some Python builds load a policy PEM next to ssl.py at SSLContext creation.
    policy = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
    extra = ['--add-data', str(policy)+os.pathsep+'.'] if policy.is_file() else []
    ssl.create_default_context()
    with tempfile.TemporaryDirectory(prefix='pwbuild-') as work:
        subprocess.run([
            sys.executable,'-m','PyInstaller','--onefile','--windowed','--noconfirm',
            '--name','PersonalWorkspace','--icon',str(ROOT/'frontend/logo.ico'),
            '--add-data',str(ROOT/'frontend')+os.pathsep+'frontend',
            *extra, '--collect-data','certifi',
            '--collect-all','python_multipart',
            '--collect-data','docx',
            '--collect-all','webview','--collect-all','pythonnet','--collect-all','clr_loader',
            '--hidden-import','pystray._win32','--hidden-import','uvicorn.loops.asyncio',
            '--hidden-import','uvicorn.protocols.http.h11_impl','--hidden-import','uvicorn.lifespan.on',
            '--workpath',str(Path(work)/'build'),'--specpath',work,'--distpath',str(ROOT/'dist'),
            str(ROOT/'main.py')
        ],cwd=ROOT,check=True)


if __name__=='__main__':
    main()
