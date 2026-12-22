"""User-selected snapshots. A single daemon drains a bounded SQLite queue."""
import io
import json
import logging
import math
import multiprocessing
import posixpath
import re
import threading
import time
import zipfile
from array import array
from xml.etree import ElementTree as ET

import httpx

from ..database import db, rows
from .library import parse_file

LIMIT = 12 * 1024**2
PARSER = 'units-1'
_lock = threading.Lock()
_running = False


class Problem(Exception):
    pass


def units(name, data):
    ext = name.rsplit('.', 1)[-1].lower()
    if data.startswith(bytes.fromhex('d0cf11e0')) and ext in ('docx','pptx'):
        raise Problem('Office 文件已加密或为旧格式')
    if ext == 'pdf':
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted:
            raise Problem('PDF 已加密')
        for i, page in enumerate(pdf.pages, 1):
            yield f'第 {i} 页', page.extract_text() or ''
    elif ext in ('docx', 'pptx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = z.infolist()
            if len(files)>2000 or sum(f.file_size for f in files)>40*1024**2:
                raise Problem('解压量超过 40 MiB 或文件数量超限')
            if any(f.flag_bits & 1 for f in files):
                raise Problem('压缩包已加密')

            def xml(path):
                b = z.read(path)
                if b'<!DOCTYPE' in b.replace(b'\0', b'').upper():
                    raise Problem('文档含不安全 XML')
                return ET.fromstring(b)

            if ext == 'docx':
                for i, p in enumerate(xml('word/document.xml').iterfind('.//{*}p'), 1):
                    yield f'段落 {i}', ''.join(t.text or '' for t in p.findall('.//{*}t'))
            else:
                rels = {r.get('Id'):r.get('Target') for r in xml('ppt/_rels/presentation.xml.rels')}
                slides = xml('ppt/presentation.xml').findall('.//{*}sldId')
                for i, slide in enumerate(slides, 1):
                    rid = next(v for k,v in slide.attrib.items() if k.endswith('}id'))
                    path = posixpath.normpath(posixpath.join('ppt',rels[rid])).lstrip('/')
                    if not re.fullmatch(r'ppt/slides/slide\d+\.xml',path):
                        raise Problem('幻灯片关系无效')
                    yield f'幻灯片 {i}', ' '.join(t.text or '' for t in xml(path).findall('.//{*}t'))
    elif ext in ('txt','md','markdown'):
        heading = ''
        for i,line in enumerate(parse_file('a.txt',data,1).splitlines(),1):
            if line.startswith('#'):
                heading = line[:60]+' · '
            yield f'{heading}第 {i} 行', line
    else:
        raise Problem('不支持的格式')


def chunks(name,data,width,overlap):
    result = []
    for loc,text in units(name,data):
        if not text.strip():
            continue
        for start in range(0,len(text),width-overlap):
            if len(result)>=1200:
                raise Problem('超过 1200 块，请拆分文件')
            result.append((f'{loc} · 字符 {start+1}',text[start:start+width]))
            if start+width>=len(text):
                break
    if not result:
        raise Problem('未提取到文本，可能为扫描件或空文件')
    return result


def _child(pipe,*args):
    logging.disable(logging.CRITICAL)
    try:
        pipe.send(('',chunks(*args)))
    except Problem as e:
        pipe.send((str(e),[]))
    except Exception:
        pipe.send(('文档损坏、加密或结构不支持',[]))


def parse(args,active):
    recv,send = multiprocessing.Pipe(False)
    p = multiprocessing.Process(target=_child,args=(send,*args),daemon=True)
    with recv,send:
        p.start()
        send.close()
        try:
            deadline = time.monotonic()+25
            while not recv.poll(.15):
                if not active() or time.monotonic()>deadline:
                    raise Problem('解析超时或已取消')
            error,result = recv.recv()
            if error:
                raise Problem(error)
            return result
        finally:
            if p.is_alive():
                p.terminate()
            p.join(1)


def terms(text):
    out=set()
    for word in re.findall(r'[一-鿿]+|[a-z0-9_]+',text.casefold()):
        if '一'<=word[0]<='鿿' and len(word)>1:
            out.update(word[i:i+2] for i in range(len(word)-1))
        else:
            out.add(word)
    return out


def embed(model, texts, dim=0):
    # Fixed loopback endpoint. No proxy, redirect, service discovery or model pull.
    with httpx.Client(trust_env=False,timeout=3) as client:
        with client.stream('POST','http://127.0.0.1:11434/v1/embeddings',
                           json={'model':model,'input':texts}) as res:
            res.raise_for_status()
            raw=bytearray()
            for part in res.iter_bytes(65536):
                raw.extend(part)
                if len(raw)>2_000_000:
                    raise ValueError
    data=sorted(json.loads(raw)['data'],key=lambda x:x['index'])
    if [x['index'] for x in data]!=list(range(len(texts))):
        raise ValueError
    vectors=[]
    for item in data:
        a=array('f',item['embedding'])
        dim=dim or len(a)
        length=math.hypot(*a)
        if not 1<=dim<=4096 or len(a)!=dim or not length or not math.isfinite(length):
            raise ValueError
        vectors.append(array('f',(v/length for v in a)))
    return vectors


def clear(c,key):
    c.execute('DELETE FROM kb_chunks WHERE source=?',(key,))


def build(r):
    key=(r['id'],r['rev'])

    def active():
        return bool(rows("SELECT 1 FROM kb_sources WHERE id=? AND rev=? AND state IN ('解析','向量化')",key))

    try:
        parts=parse(tuple(r[k] for k in ('name','raw','width','overlap')),active)
        vectors=[]
        note=''
        if r['model'] and active():
            with db() as c:
                c.execute("UPDATE kb_sources SET state='向量化' WHERE id=? AND rev=?",key)
            try:
                deadline=time.monotonic()+90
                for i in range(0,len(parts),16):
                    if time.monotonic()>deadline:
                        raise TimeoutError
                    if not active():
                        return
                    vectors.extend(embed(r['model'],[t for _,t in parts[i:i+16]],len(vectors[0]) if vectors else 0))
            except Exception:
                note='向量服务不可用或维度异常，仅词法，请重建'
                vectors=[]
        items=[(key[0],i,loc,t,' '.join(terms(t)),vectors[i].tobytes() if vectors else None)
               for i,(loc,t) in enumerate(parts)]
        with db() as c:
            if c.execute("""UPDATE kb_sources SET state='就绪',note=?,dim=?
                          WHERE id=? AND rev=? AND state IN ('解析','向量化')""",
                         (note,len(vectors[0]) if vectors else 0,*key)).rowcount:
                c.executemany('INSERT INTO kb_chunks VALUES(?,?,?,?,?,?)',items)
    except Exception as e:
        with db() as c:
            c.execute("UPDATE kb_sources SET state='失败',note=? WHERE id=? AND rev=?",
                      (str(e) if isinstance(e,Problem) else '解析进程或存储失败',*key))


def _drain():
    global _running
    try:
        while True:
            with _lock,db() as c:
                c.execute('BEGIN IMMEDIATE')
                r=c.execute("SELECT * FROM kb_sources WHERE state='等待' ORDER BY updated LIMIT 1").fetchone()
                if not r:
                    _running=False
                    return
                c.execute("UPDATE kb_sources SET state='解析' WHERE id=?",(r['id'],))
            build(r)
    except Exception:
        with _lock:
            _running=False


def start():
    global _running
    with _lock:
        if not _running:
            _running=True
            threading.Thread(target=_drain,daemon=True).start()

