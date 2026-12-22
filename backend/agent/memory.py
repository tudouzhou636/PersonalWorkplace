"""Only typed preferences, verified events and fixed workflow signatures."""
import json
import re
import uuid
from fastapi import HTTPException
from ..database import stamp, now, db
from .retrieval import retrieve, policy
from ..config_manager import config

LIMITS={'block':180,'daily':720,'workload':1440}
FLOWS=[['study'],['search','study']]


def require(ok):
    if not ok:
        raise HTTPException(422,'请核对偏好格式、授权或任务证据')


def normalize(key,v):
    v=str(v)
    if key in ('start_at','stop_at'):
        require(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',v))
        return v
    if key in LIMITS:
        require(v.isdecimal() and len(v)<=4 and 15<=int(v)<=LIMITS[key])
        return int(v)
    if key=='weekends':
        require(v.lower() in ('true','false'))
        return v.lower()=='true'
    require(key=='period' and v=='晚上')
    return v


def invalidate(c,ids=None):
    for row in c.execute("""SELECT id,payload FROM turns WHERE payload LIKE '%"memory"%'""").fetchall():
        data=json.loads(row['payload'])
        if not data.get('memory') or ids is not None and not ids.intersection(data['memory']):
            continue
        c.execute("UPDATE tasks SET state='cancelled',revision=revision+1,checkpoint=NULL WHERE turn=? AND state='awaiting_confirmation'",(row['id'],))
        safe=dict(local=True,private_turn=True,withdrawn=True)
        if data.get('receipt'):
            safe['receipt']=data['receipt']
        c.execute("UPDATE turns SET answer='关联记忆已失效，请重新规划',payload=? WHERE id=?",
                  (json.dumps(safe),row['id']))


def forget(c,ids):
    invalidate(c,set(ids))
    c.executemany('DELETE FROM memories WHERE id=?',[(i,) for i in ids])


def sweep(c):
    t=stamp(now())
    ids=[r[0] for r in c.execute("""SELECT id FROM memories WHERE state!='expired'
        AND (expires<=? OR (kind='episode' AND NOT EXISTS
        (SELECT 1 FROM schedule WHERE id=memories.key AND done=1)))""",(t,))]
    for i in ids:
        invalidate(c,{i})
        c.execute("DELETE FROM memories WHERE state='expired' AND (kind,scope,key) IN (SELECT kind,scope,key FROM memories WHERE id=?)",(i,))
        c.execute("UPDATE memories SET state='expired',rev=rev+1 WHERE id=?",(i,))


def save(c,key,value,course='',days=30,source='manual',candidate=False,kind='study'):
    if kind=='study':
        value=normalize(key,value)
        require(not course or len(course)<=48 and c.execute('SELECT 1 FROM ddl WHERE course=?',(course,)).fetchone())
    state='candidate' if candidate else 'active'
    group=(kind,course,key)
    if not candidate:
        forget(c,[r[0] for r in c.execute("SELECT id FROM memories WHERE kind=? AND scope=? AND key=? AND state!='active'",group)])
    old=c.execute('SELECT * FROM memories WHERE kind=? AND scope=? AND key=? AND state=?',(*group,state)).fetchone()
    t=stamp(now())
    i=old['id'] if old else uuid.uuid4().hex
    encoded=json.dumps(value,ensure_ascii=False)
    if old and (old['value']!=encoded or old['source']!=source):
        invalidate(c,{i})
    basis='待核对' if candidate else {'episode':'已勾选完成，实际耗时未知','workflow':'成功任务，用户确认'}.get(kind,'用户明确指定')
    c.execute('INSERT OR REPLACE INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
              (i,kind,course,key,encoded,source,int(not candidate),state,basis,
               10 if candidate else 80,old['created'] if old else t,t,t+days*86400,
               old['used'] if old else None,old['rev']+int(old['value']!=encoded or old['source']!=source) if old else 1))
    return i


def command(text):
    return text.startswith(('记住','以后','忘掉','不要记住','别记住','我可能','我更喜欢','这次例外','仅明天'))


def interpret(c,text,temporary,cid):
    if temporary or text.startswith(('不要记住','别记住')):
        return '未读写长期记忆。'
    if text in ('忘掉晚上偏好','忘掉学习偏好','忘掉最早学习时间'):
        key={'忘掉晚上偏好':'period','忘掉最早学习时间':'start_at'}.get(text)
        forget(c,[r[0] for r in c.execute("SELECT id FROM memories WHERE kind='study' AND scope='' AND (? IS NULL OR key=?)",(key,key))])
        return '已移除对应的通用学习偏好。'
    if not policy(c)['extract']:
        return '自动提取未开启。可在记忆中心手动新增。'
    candidate=text.startswith(('我可能','我更喜欢'))
    body=re.sub('^(记住[：，]?(?:以后)?|以后|我可能)','',text).rstrip('。')
    items={}
    for part in re.split('[，,]',body):
        m=re.fullmatch(r'(?:不要安排|不安排|最早)(?:上午|早上)?([零一二三四五六七八九十]|\d{1,2})点(?:前的学习|前学习|开始学习|开始)',part)
        if part in ('我更喜欢晚上','更喜欢晚上','喜欢晚上学习','晚上学习'):
            items['period']='晚上'
        elif part in ('不再偏好晚上','不再喜欢晚上','不喜欢晚上学习') and not candidate and len(items)==0 and body==part:
            forget(c,[r[0] for r in c.execute("SELECT id FROM memories WHERE scope='' AND key='period'")])
            return '已撤回晚间偏好。'
        elif part in ('周末不学习','周末不安排学习','周末学习'):
            items['weekends']=part=='周末学习'
        elif m and part.startswith('最早')==('前' not in part):
            n=m[1]
            hour=int(n) if n.isdecimal() else '零一二三四五六七八九十'.index(n)
            items['start_at']=f'{hour:02}:00'
        elif re.fullmatch(r'(每天最多|每段)\d{2,3}分钟',part):
            items['daily' if part.startswith('每天') else 'block']=int(re.search(r'\d+',part)[0])
        else:
            return '未保存。请在记忆中心选择具体字段。'
    for key,value in items.items():
        normalize(key,value)
    for key,value in items.items():
        save(c,key,value,source='chat/'+cid,candidate=candidate)
    return '已列为候选，确认前不会使用。' if candidate else '已记住学习偏好，可在记忆中心纠正或删除。'


def valid(c,refs):
    return policy(c)['enabled'] and all(c.execute(
        "SELECT 1 FROM memories WHERE id=? AND rev=? AND state='active' AND expires>?",
        (i,v,stamp(now()))).fetchone() for i,v in refs.items())


def personalize(cmd,args,model=False,allowed=None):
    if cmd.temporary:
        return args,{}
    with db() as c:
        if not policy(c)['enabled']:
            return args,{}
        course=args.get('keyword','').strip()
        matches=[r for r in c.execute("SELECT id,course,title FROM ddl WHERE source=? AND submitted=0 AND local=''",(config().canvas_url,))
                 if (allowed is None or r[0] in allowed) and course.casefold() in (r[1]+' '+r[2]).casefold()]
        courses={r[1] for r in matches}
        course=next(iter(courses)) if len(courses)==1 else ''
        hits=retrieve('study',(c,course,False),'local')
        if not hits:
            return args,{}
        values=dict(args)
        explicit=set(args) if not model else set()
        if model:
            for key,pattern in [('daily','每天|每日'),('block','每段|单段'),('weekends','周末'),
                                ('minutes','每项|用时'),('workload','每项|用时'),('start_at','开始|早上|上午|最早'),('stop_at','结束|最晚')]:
                if key in args and re.search(pattern,cmd.text):
                    explicit.add(key)
        refs={}
        reasons=[]
        seen=set()
        for h in hits:
            key,v=json.loads(h.excerpt)
            if key in explicit or key in seen or key=='period' and 'start_at' in explicit:
                continue
            seen.add(key)
            if key=='workload':
                if 'minutes' in explicit:
                    continue
                values.update(minutes=v,workload={r[2]:v for r in matches[:8] if len(r[2])<=40})
            elif key!='period':
                values[key]=v
            refs[h.key]=h.rev
            scope=c.execute('SELECT scope FROM memories WHERE id=?',(h.key,)).fetchone()[0]
            reasons.append(f'{scope or "通用"}学习计划 · {key} = {v}')
        if 'period' in seen:
            values['start_at']=max('18:00',str(values.get('start_at','09:00')))
        if not refs:
            return args,{}
        c.executemany('UPDATE memories SET used=? WHERE id=?',[(stamp(now()),i) for i in refs])
        # Keep only user form fields for local editing. Never inherit recalled values.
        base={} if model else dict(args)
        return values,dict(memory=refs,reasons=reasons,private_turn=True,edit_base=base)
