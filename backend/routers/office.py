"""Workspace's local Word / WPS bridge. The Markdown original remains authoritative."""
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date,datetime
from pathlib import Path

from bs4 import BeautifulSoup,NavigableString
from docx import Document
from docx.shared import Pt
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel

from .. import config_manager as cm
from .diary import md,read,save,Text,file

router=APIRouter(prefix='/office')


def _inline(p,tag,styles=()):
    if isinstance(tag,NavigableString):
        run=p.add_run(str(tag))
        if 'strong' in styles: run.bold=True
        if 'em' in styles: run.italic=True
        if 's' in styles: run.font.strike=True
        if 'code' in styles: run.font.name='Consolas'
    elif tag.name=='br':
        p.add_run().add_break()
    else:
        for child in tag.children:
            _inline(p,child,(*styles,tag.name))


def export_doc(body):
    doc=Document()
    doc.styles['Normal'].font.size=Pt(12)
    soup=BeautifulSoup(md.render(body),'html.parser')
    for tag in soup.find_all(recursive=False):
        if tag.name in ('ol','ul'):
            for li in tag.find_all('li',recursive=False):
                _inline(doc.add_paragraph(style='List Number' if tag.name=='ol' else 'List Bullet'),li)
        elif tag.name=='table':
            matrix=[r.find_all(['td','th']) for r in tag.find_all('tr')]
            if matrix and matrix[0]:
                t=doc.add_table(rows=len(matrix),cols=max(map(len,matrix)),style='Table Grid')
                for i,row in enumerate(matrix):
                    for j,cell in enumerate(row):
                        _inline(t.cell(i,j).paragraphs[0],cell)
        elif re.fullmatch('h[1-6]',tag.name):
            _inline(doc.add_heading('',int(tag.name[1])),tag)
        else:
            _inline(doc.add_paragraph(style='Quote' if tag.name=='blockquote' else 'Normal'),tag)
    out=io.BytesIO()
    doc.save(out)
    return out.getvalue()


def docx_text(data,formatted=False):
    # Read document XML only. Never load embedded objects, macros or linked resources.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info=z.getinfo('word/document.xml')
            if info.file_size>16*1024*1024:
                raise ValueError()
            raw=z.read(info)
        if b'<!DOCTYPE' in raw.upper():
            raise ValueError()
        root=ET.fromstring(raw)
        for el in root.iter():
            el.tag=el.tag.split('}')[-1]
            el.attrib={k.split('}')[-1]:v for k,v in el.attrib.items()}
        body=root.find('body')
        if body is None:
            raise ValueError()
    except (ET.ParseError,zipfile.BadZipFile,KeyError,ValueError,RuntimeError):
        raise HTTPException(422,'无法读取该 DOCX，可能已加密、过大或格式不完整。') from None

    def paragraph(node):
        text=''
        for run in node.iter('r'):
            part=''.join((x.text or '') if x.tag=='t' else '\n' if x.tag in ('br','cr') else
                         '\t' if x.tag=='tab' else '' for x in run)
            if formatted and part.strip():
                for name,mark in [('b','**'),('i','*'),('strike','~~')]:
                    flag=run.find('rPr/'+name)
                    if flag is not None and flag.get('val') not in ('0','false','off'):
                        part=mark+part+mark
            text+=part
        style=node.find('pPr/pStyle')
        name=style.get('val','').lower() if style is not None else ''
        if formatted:
            match=re.fullmatch(r'(?:heading|标题)?([1-6])',name)
            if match: return '#'*int(match[1])+' '+text
            if name=='quote': return '> '+text
            if name.startswith('listnumber'): return '1. '+text
            if name.startswith('listbullet') or node.find('pPr/numPr') is not None: return '- '+text
        return text

    blocks=[]
    for child in body:
        if child.tag=='p':
            blocks.append(paragraph(child))
        if child.tag=='tbl':
            lines=[]
            for row in child.findall('tr'):
                cells=[' '.join(paragraph(p) for p in cell.iter('p')).replace('|',r'\|') for cell in row.findall('tc')]
                lines.append('| '+' | '.join(cells)+' |')
                if formatted and len(lines)==1:
                    lines.append('|'+'---|'*len(cells))
            blocks.append('\n'.join(lines))
    return '\n\n'.join(blocks).strip()


def directory(day):
    return cm.DATA/'office'/day.isoformat()


def latest(day):
    return max(directory(day).glob(f'{day}_*.docx'),key=lambda p:p.stat().st_mtime_ns,default=None) if directory(day).is_dir() else None


@router.get('/{day}')
def status(day:date):
    path=latest(day)
    return dict(name=path.name if path else None)


class Export(BaseModel):
    version:str
    action:str='create'


@router.post('/{day}/open')
def open_document(day:date,req:Export):
    with cm.LOCK:
        entry=read(day)
        if entry['version']!=req.version:
            raise HTTPException(409,'日记已变更，请重新载入后再导出')
        target=directory(day)
        target.mkdir(exist_ok=True,parents=True)
        path=latest(day)
        if req.action=='folder':
            os.startfile(str(target))
            return True
        if req.action=='create':
            path=target/f"{day}_{datetime.now():%H%M%S_%f}.docx"
            path.write_bytes(export_doc(entry['body']))
        if not path or path.name.startswith('~$') or path.is_symlink():
            raise HTTPException(404,'请先生成当天的 DOCX 副本')
        try:
            os.startfile(str(path))
        except OSError:
            raise HTTPException(409,'DOCX 已保存，请在副本目录中选择 Word 或 WPS 打开') from None
        return dict(name=path.name)


@router.get('/{day}/preview')
def preview(day:date):
    path=latest(day)
    if not path or path.is_symlink():
        raise HTTPException(404,'找不到当天的 DOCX')
    try:
        body=docx_text(path.read_bytes(),True)
    except OSError:
        raise HTTPException(409,'请先保存并关闭 Word 或 WPS，再读取副本') from None
    return dict(body=body,name=path.name)


@router.put('/{day}/import')
def replace(day:date,text:Text):
    with cm.LOCK:
        current=read(day)
        if current['version']!=text.version or not text.body.strip():
            raise HTTPException(409,'日记已变更或副本为空，未覆盖原文')
        dest=directory(day)
        dest.mkdir(parents=True,exist_ok=True)
        if current['body']:
            original=file(day).read_bytes()
            (dest/f"导入前_{datetime.now():%H%M%S_%f}.md").write_bytes(original)
        return save(day,text)
