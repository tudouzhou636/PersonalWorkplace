"""Generate a local, dated assistant message when the workspace comes to the foreground."""
import json
import re
import secrets
from datetime import datetime,timedelta

from fastapi import APIRouter,HTTPException

from .. import config_manager as cm
from ..database import TZ,db,midnight,now,rows,stamp

router=APIRouter(prefix='/briefing')


def short(text,size=115):
    text=' '.join((text or '').split())
    return text if len(text)<=size else text[:size-1]+'…'


def hm(t):
    return datetime.fromtimestamp(t,TZ).strftime('%H:%M')


def diary(day,notes):
    path=cm.DATA/'diary'/(day.isoformat()+'.md')
    try:
        if path.is_symlink() or not path.is_file():
            return '',[]
        with path.open(encoding='utf-8-sig') as f:
            body=f.read(120000)
    except (OSError,UnicodeError):
        notes.append(f'{day} 日记读取失败')
        return '',[]
    body=re.sub(r'(?ms)^```.*?^```[^\n]*','',body)
    body=re.sub(r'!?\[([^\]]*)\]\([^)]*\)',r'\1',body)
    summary=[]
    tasks=[]
    for line in body.splitlines():
        text=re.sub(r'^\s*(?:[-+*>]|\d+[.)])\s*','',line).strip()
        if not text or text.startswith(('#','|','---')):
            continue
        text=text.replace('**','').replace('`','')
        if re.match(r'^\[ \]\s*',text):
            tasks.append(short(text[3:]))
            continue
        if re.match(r'^(?:明天|明日|待办|TODO)\s*[:：]',text,re.I):
            tasks.append(short(text))
            continue
        for part in re.split(r'(?<=[。！？])',text):
            if len(part.strip())<3:
                continue
            score=bool(re.search(r'完成|提交|解决|推进|整理|复习|实现|学习|讨论|实验|进展|\[[xX]\]',part))
            summary.append((score,short(re.sub(r'^\[[xX]\]\s*','',part),95)))
    highlights=list(dict.fromkeys(x for _,x in sorted(summary,key=lambda v:not v[0])))[:2]
    return ' '.join(highlights),list(dict.fromkeys(t for t in tasks if t))


def compose(current):
    day=current.date()
    yesterday=day-timedelta(days=1)
    start=midnight(day)
    prev=start-86400
    end=start+86400
    ts=stamp(current)
    cfg=cm.config()
    review,follow,notes=[],[],[]

    def item(label,title,record=None,kind='',detail=''):
        return dict(label=label,title=title,kind=kind,key=record,detail=detail)

    schedule=rows('SELECT * FROM schedule WHERE start<? AND end>? ORDER BY start,id',(end,prev))
    past=[s for s in schedule if s['start']<start and s['end']<=start]
    complete=[s for s in past if s['done']]
    pending=[s for s in past if not s['done']]
    if past:
        review.append(item('日程',f'完成 {len(complete)} / {len(past)} 项',
                           detail='、'.join(short(s['title'],42) for s in complete[:5])+
                           (' 等' if len(complete)>5 else '')))
    if pending:
        for s in pending[:5]:
            follow.append(item('昨日未勾选',s['title'],s['id'],'schedule'))
        if len(pending)>5:
            notes.append(f'昨日另有 {len(pending)-5} 项未勾选，请在日程管理查看')
    timeline=[]
    for s in schedule:
        if s['end']<=start or s['done']:
            continue
        when=('之前 '+hm(s['start']) if s['start']<prev else '昨日 '+hm(s['start']) if s['start']<start else hm(s['start']))
        until=(datetime.fromtimestamp(s['end'],TZ).strftime('%m-%d ') if s['end']>=end else '')+hm(s['end'])
        detail=' · '.join(x for x in (s['location'],'已过时段' if s['end']<=ts else '进行中' if s['start']<=ts else '') if x)
        timeline.append((s['start'],item(when+'–'+until,s['title'],s['id'],'schedule',detail)))
    ddl=rows("SELECT * FROM ddl WHERE source=? AND local!='ignore' AND due>=? AND due<? ORDER BY due",
             (cfg.canvas_url,prev,end))
    for d in ddl:
        handled=d['submitted'] or d['local']=='done'
        if d['due']<start:
            if handled:
                review.append(item('昨日截止',d['title'],d['id'],'ddl','已提交或免交' if d['submitted'] else '已在本地完成'))
            else:
                follow.append(item('昨日已截止',d['title'],d['id'],'ddl',d['course']))
        elif not handled:
            timeline.append((d['due'],item(hm(d['due'])+(' 已截止' if d['due']<=ts else ' 截止'),
                                          d['title'],d['id'],'ddl',d['course'])))
    agenda=[x for _,x in sorted(timeline,key=lambda t:t[0])]
    excerpt,tasks=diary(yesterday,notes)
    if excerpt:
        review.append(item('日记摘录',excerpt,str(yesterday),'diary'))
    seen={x['title'] for x in agenda+follow}
    for text in tasks[:8]:
        text=re.sub(r'^(明天|明日)\s*[:：]\s*','',text)
        if text and text not in seen:
            follow.append(item('昨日日记',text,str(yesterday),'diary','待确认'))
            seen.add(text)
    if len(tasks)>8:
        notes.append('日记待办仅列前 8 条')
    accounts=rows('SELECT error,synced FROM mail_accounts')
    if accounts:
        counts=rows('SELECT count(*) n,sum(important) high,sum(done) done FROM mail_messages WHERE received>=? AND received<?',(prev,start))[0]
        review.append(item('收件箱',f"收到 {counts['n']} 封邮件，重要 {counts['high'] or 0} 封，已处理 {counts['done'] or 0} 封"))
        for m in rows('''SELECT id,subject,snippet FROM mail_messages WHERE received>=? AND received<?
                         AND important=1 AND (todo=0 OR done=1) ORDER BY received DESC LIMIT 3''',(prev,start)):
            review.append(item('重要邮件',short(m['subject'],90),m['id'],'mail',short(m['snippet'],95)))
        messages=rows('''SELECT id,received,subject,snippet FROM mail_messages WHERE received>=? AND received<=?
                         AND todo=1 AND done=0 ORDER BY important DESC,received DESC''',(prev,ts))
        for m in messages[:8]:
            follow.append(item('邮件待办',short(m['subject'],90),m['id'],'mail',short(m['snippet'],110)))
        if len(messages)>8:
            notes.append(f'还有 {len(messages)-8} 封待办邮件，请在邮件中心查看')
        if any(a['error'] or (a['synced'] or 0)<start for a in accounts):
            notes.append('部分邮箱尚未在今天成功同步')
    if cfg.canvas_token and not rows("SELECT 1 FROM sync WHERE source='Canvas' AND ok=1 AND at>=?",(start,)):
        notes.append('Canvas 今日尚未同步成功')
    groups=[dict(name='昨日回顾',items=review,empty='昨天没有可汇总的工作记录。'),
            dict(name='今日待办',items=agenda,empty='今天没有未完成的日程或待交的到期作业。')]
    if follow:
        groups.append(dict(name='还需跟进',items=follow))
    note=' · '.join([f'北京时间 {hm(ts)} 的本地记录',*notes])
    greeting='早上好' if current.hour<11 else '中午好' if current.hour<14 else '下午好' if current.hour<18 else '晚上好'
    lead=f'{greeting}，今天有 {len(agenda)} 项待办。' if agenda else f'{greeting}，今天暂时没有排定的待办。'
    upcoming=next((x for t,x in sorted(timeline,key=lambda pair:pair[0]) if t>=ts),None)
    if upcoming:
        lead+=f"接下来是 {upcoming['label']} 的「{short(upcoming['title'],32)}」。"
    elif follow:
        lead+='还有一些事项需要你确认。'
    lines=[f'{day} 早间简报',lead]
    refs=[]
    for group in groups:
        lines.append(group['name'])
        if not group['items']:
            lines.append(group['empty'])
        for entry in group['items']:
            lines.append(' · '.join(filter(None,(entry['label'],entry['title'],entry['detail']))))
            if entry['kind']:
                refs.append(entry)
    lines.append(note)
    return dict(day=str(day),lead=lead,groups=groups,note=note), '\n'.join(lines),refs


@router.post('')
def deliver(refresh:bool=False,day:str=''):
    current=now()
    today=current.date().isoformat()
    if refresh and day and day!=today:
        raise HTTPException(409,'只能更新今天的简报。')
    if current.hour<8:
        return dict(day=today,available=False,early=True)
    existing=rows('SELECT chat FROM briefings WHERE day=?',(today,))
    if refresh and not existing:
        raise HTTPException(404,'今天的简报还没有生成。')
    if existing and not refresh:
        return dict(day=today,available=False)
    brief,answer,refs=compose(current)
    payload=json.dumps(dict(mode='briefing',local=True,brief=brief,refs=refs),ensure_ascii=False)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        prior=c.execute('SELECT chat FROM briefings WHERE day=?',(today,)).fetchone()
        if prior:
            if not refresh:
                return dict(day=today,available=False)
            cid=prior['chat']
            if not c.execute('UPDATE turns SET answer=?,payload=? WHERE chat=? AND id=(SELECT min(id) FROM turns WHERE chat=?)',
                             (answer,payload,cid,cid)).rowcount:
                raise HTTPException(404,'今天的简报已删除。')
        else:
            cid=secrets.token_hex(12)
            ts=stamp(current)
            c.execute('INSERT INTO briefings(day,chat) VALUES(?,?)',(today,cid))
            c.execute('INSERT INTO chats VALUES(?,?,?)',(cid,'早间简报 · '+today,ts))
            c.execute("INSERT INTO turns(chat,question,answer,payload,created) VALUES(?,'',?,?,?)",
                      (cid,answer,payload,ts))
    return dict(day=today,available=True,chat=cid,brief=brief)
