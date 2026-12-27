"""Offline T06 benchmark. Only synthetic text and ephemeral SQLite indexes."""
import argparse
import hashlib
import json
import math
import platform
import sqlite3
from array import array
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from backend import config_manager as cm, database as sql
from backend.agent import indexing as ix
from backend.routers import indexes as api

DATASET = Path(__file__).parent / 'tests' / 'retrieval_cases.json'
DIM = 32
# Deliberately limited bilingual mock. Never uses a question ID or a gold label.
CONCEPTS = ('wal 预写日志','lru 最近最少使用','上下文切换 进程切换','dns 域名系统',
            'rtt 往返时延 往返延迟','svm 支持向量机','mse 均方误差','下坡优化 梯度下降',
            '死锁','滚动窗口 滑动窗口','虚拟内存','事务隔离')


def mock_vectors(model, texts, dim=0):
    if model != 'mock' or dim not in (0,DIM):
        raise ValueError('mock model mismatch')
    result = []
    for text in texts:
        v = [0.0]*DIM
        for i,aliases in enumerate(CONCEPTS):
            if any(alias in text.casefold() for alias in aliases.split()):
                v[i] = 8.0
        for term in sorted(ix.terms(text)):
            code = hashlib.blake2s(term.encode(),digest_size=2).digest()
            v[len(CONCEPTS)+code[0]%(DIM-len(CONCEPTS))] += 1 if code[1]%2 else -1
        norm = math.hypot(*v) or 1
        result.append(array('f',(x/norm for x in v)))
    return result


def records():
    return json.loads(DATASET.read_text(encoding='utf8'))


def questions():
    return [dict(id=f"{r['key']}{i:02}",course=r['course'],split=r['split'],
                 tag=tag,q=text,gold=set(gold.split()))
            for r in records() for i,(tag,text,gold) in enumerate(r['cases'],1)]


def query(q, vectors):
    return api.Query(q=q['q'],course=q['course'],term='秋',k=5,embedding=vectors)


def seed(c, vectors, count):
    def book(key,course,pages,rev=1,term='秋',origin=''):
        c.execute("""INSERT INTO kb_sources
            (id,name,course,term,origin,owner,rev,parser,updated,allowed,state,model,version,dim)
            VALUES(?,?,?,?,?,?,?,?,1,1,'就绪',?,?,?)""",
            (key,key,course,term,origin,b'other' if origin else b'',rev,ix.PARSER,
             'mock' if vectors else '','1' if vectors else '',DIM if vectors else 0))
        chunks = []
        for seq, text in enumerate(pages):
            vec = mock_vectors('mock',[text])[0].tobytes() if vectors else None
            chunks.append((key,seq,f'第 {seq+1} 页',text,' '.join(sorted(ix.terms(text))),vec))
        c.executemany('INSERT INTO kb_chunks VALUES (?,?,?,?,?,?)',chunks)

    if count:
        for j in range(10):
            pages = []
            for i in range(count//10):
                title = '脏读现象' if i==j==0 else '数据库原理'
                pages.append(f'{title} 第{j}章第{i}节 '+'关系代数、实体完整性与表结构设计。查询执行计划和统计信息。'*6)
            book(f'book{j}','数据库',pages)
        return

    for r in records():
        key,course = r['key'],r['course']
        book(key,course,[r['prior']])
        ix.clear(c,key)
        c.execute('DELETE FROM kb_sources WHERE id=?',(key,))
        book(key,course,r['slides'],rev=2)
        book(key+'L',course,r['lab'])
        book(key+'S',course,[r['archive']],term='春')
        book(key+'P',course,[r['paused']])
        book(key+'X',course,[r['deleted']])
        c.execute("INSERT INTO ddl VALUES(?,?,?,1,'',0,'',?)",(key,course,key,cm.config().canvas_url))
        book(key+'F',course,[r['foreign']],origin=key)


@contextmanager
def fixture(vectors, count=0):
    with TemporaryDirectory() as tmp, patch.object(cm,'DATA',Path(tmp)), \
            patch.object(ix,'embed',mock_vectors), \
            patch('httpx.HTTPTransport.handle_request',side_effect=AssertionError('offline')):
        if cm.data_dir() != Path(tmp):
            raise RuntimeError('unexpected data scope')
        sql.init()
        empty_bytes = db_bytes()
        with sql.db() as c:
            if Path(c.execute('PRAGMA database_list').fetchone()[2]).resolve().parent != Path(tmp).resolve():
                raise RuntimeError('unexpected database')
            seed(c,vectors,count)
        if not count:
            for r in records():
                api.change(r['key']+'P','pause')
                api.revoke(r['key']+'X')
            api.validate_canvas()
        yield empty_bytes


def p95(times):
    return round(sorted(times)[math.ceil(.95*len(times))-1],3)


def metrics(samples):
    hit = gold = correct = returned = neg = false = revoked = probes = 0
    answered = 0
    failures, scope = [], []
    times = []
    for q,refs,elapsed in samples:
        times.append(elapsed)
        wanted = q['gold']
        gold += len(wanted)
        neg += int(not wanted)
        false += int(not wanted and bool(refs))
        probes += int(q['tag'] in ('paused','deleted'))
        if len(refs)>5:
            raise AssertionError('expected at most five citations')
        returned += len(refs)
        found = set()
        for ref in refs:
            key,rev,seq = ref['key'],ref['rev'],ref['seq']
            point = f'{key}@{rev}:{seq+1}'
            if key.endswith(('P','X')):
                revoked += 1
            try:
                original = api.locate(key,rev,seq)
            except api.HTTPException as exc:
                if exc.status_code != 410:
                    raise
                original = None
            if (not original or original['course'] != q['course'] or key not in (q['id'][0],q['id'][0]+'L')
                    or original['locator'] != ref['locator'] or ref['locator'] != f'第 {seq+1} 页'
                    or original['excerpt'] != ref['excerpt'] or ref.get('point','') not in ref['excerpt']):
                scope.append(q['id'])
                continue
            if point in wanted and point not in found:
                correct += 1
                found.add(point)
        hit += len(found)
        answered += int(bool(found))
        if found != wanted or len(refs) != len(found):
            failures.append(q['id'])
    return dict(recall5=[hit,gold],hit5=[answered,len(samples)-neg],
                precision=[correct,returned],false_positive=[false,neg],
                revoked_hits=[revoked,probes],p95_ms=p95(times),failures=failures,scope=scope)


def evaluate(rank, vectors, split):
    cases = [q for q in questions() if split=='all' or q['split']==split]
    for q in cases[:3]:
        rank(query(q,vectors))
    samples = []
    signature = hashlib.sha256()
    for q in cases:
        request = query(q,vectors)
        start = perf_counter_ns()
        result = rank(request)
        elapsed = (perf_counter_ns()-start)/1e6
        if vectors and not result['mode'].startswith('混合'):
            raise RuntimeError('mock vectors unexpectedly unavailable')
        signature.update(json.dumps(result,sort_keys=True).encode())
        samples.append((q,result['refs'],elapsed))
    report = {part:metrics([s for s in samples if s[0]['split']==part])
              for part in ('dev','test') if part in (split,) or split=='all'}
    if split=='all':
        report['all'] = metrics(samples)
    return dict(**report,signature=signature.hexdigest())


def eager(docs,needle,words,vector,overview,k,*,reuse=False):
    """Pre-T06 selection, with an optional single-sort ablation."""
    candidates = [api._cite(m) for m in api._scan(docs,needle,words,vector,overview)]
    def ordered():
        return sorted(candidates,key=lambda h:-h['score'])
    cached = ordered() if reuse else None
    refs, seen, counts, budget = [], set(), {}, 3000
    for limit in (1,2,8):
        for h in cached if reuse else ordered():
            key, text = h['key'], h['excerpt']
            if len(refs)>=k or counts.get(key,0)>=limit or text in seen or len(text)>budget:
                continue
            if api.locate(key,h['rev'],h['seq'])['excerpt']!=text:
                raise api.HTTPException(410,api.gone)
            counts[key] = counts.get(key,0)+1
            seen.add(text)
            refs.append(h)
            budget -= len(text)
    return refs


def baseline(q):
    return api._rank(q,eager)


def build_fts():
    # Static external-content index only in the disposable experiment database.
    with sql.db() as c:
        c.execute("CREATE VIRTUAL TABLE trial_fts USING fts5(terms,content='kb_chunks',content_rowid='rowid')")
        c.execute("INSERT INTO trial_fts(trial_fts) VALUES('rebuild')")


def bm25(docs,needle,words,vector,overview,k):
    if overview or not words or not docs:
        return api._retrieve(docs,needle,words,None,overview,k)
    docmap = {d['id']:d for d in docs}
    placeholders = ','.join('?' for _ in docs)
    expr = ' OR '.join('"'+word+'"' for word in sorted(words))
    candidates = []
    with sql.db() as c:
        for r in c.execute(f"""SELECT source,rev,seq,locator,excerpt,b.terms,bm25(trial_fts) AS cost
                FROM trial_fts JOIN kb_chunks b ON b.rowid=trial_fts.rowid
                JOIN kb_sources ON id=source
                WHERE trial_fts MATCH ? AND allowed=1 AND state='就绪' AND parser=?
                AND source IN ({placeholders})""",(expr,ix.PARSER,*docmap)):
            d = docmap.get(r['source'])
            if not d or d['rev']!=r['rev']:
                continue
            exact = bool(needle and needle in r['excerpt'].casefold())
            coverage = len(words.intersection(r['terms'].split()))/len(words)
            if exact or coverage>=.6:
                candidates.append(api._Match(-r['cost'],d,r['seq'],r['locator'],r['excerpt'],coverage,0,exact))
    return api._select(sorted(candidates,key=lambda m:-m.score),k)


def rrf(docs,needle,words,vector,overview,k):
    if vector is None or overview:
        return api._retrieve(docs,needle,words,vector,overview,k)
    matches = list(api._scan(docs,needle,words,vector,overview))
    lexical = [m for m in matches if m.exact or m.coverage>=.6]
    semantic = [m for m in matches if m.cosine>=.72]
    lexical.sort(key=lambda m:-(m.coverage+m.exact))
    semantic.sort(key=lambda m:-m.cosine)
    for m in matches:
        m.score = 0
    for ranking in (lexical,semantic):
        for position,m in enumerate(ranking,1):
            m.score += 1/(60+position)
    return api._select(sorted(matches,key=lambda m:-m.score),k)


def methods(vectors):
    if vectors:
        return dict(hybrid=baseline,hybrid_lazy=api.rank,rrf=lambda q:api._rank(q,rrf))
    return dict(lex=baseline,once=lambda q:api._rank(q,lambda *a:eager(*a,reuse=True)),
                lazy=api.rank,bm25=lambda q:api._rank(q,bm25))


def db_bytes():
    with sql.db() as c:
        c.execute('VACUUM')
        return c.execute('PRAGMA page_count').fetchone()[0]*c.execute('PRAGMA page_size').fetchone()[0]


def hot(fn,vectors):
    results = {}
    for label,text,n in [('rare','脏读现象',1),('common','关系代数',5)]:
        q = api.Query(q=text,course='数据库',k=5,embedding=vectors)
        times = []
        for i in range(33):
            start = perf_counter_ns()
            refs = fn(q)['refs']
            elapsed = (perf_counter_ns()-start)/1e6
            if len(refs)!=n or any(text not in ref['excerpt'] for ref in refs):
                raise AssertionError(label+' unexpected citations')
            if i>=3:
                times.append(elapsed)
        results[label] = p95(times)
        ordered = sorted(times)
        results[label+'_median'] = round((ordered[14]+ordered[15])/2,3)
        results[label+'_max'] = round(ordered[-1],3)
    return results


def benchmark(split,scale):
    result = dict(python=platform.python_version(),os=platform.platform(),sqlite=sqlite3.sqlite_version,
                  dataset=hashlib.sha256(DATASET.read_bytes()).hexdigest(),chunks=scale,results={})
    for vectors in (False,True):
        with fixture(vectors,scale) as empty:
            size = db_bytes()
            for name,fn in methods(vectors).items():
                if name=='bm25':
                    build_fts()
                    size = db_bytes()
                row = hot(fn,vectors) if scale else evaluate(fn,vectors,split)
                result['results'][name] = dict(row,db_bytes=size,index_bytes=size-empty)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split',choices=('dev','test','all'),default='dev')
    parser.add_argument('--scale',type=int,choices=(100,1000,10000),default=0,
                        help='Instead run the two hot queries on N chunks')
    options = parser.parse_args()
    report = benchmark(options.split,options.scale)
    print(json.dumps(report,indent=2))
    if not options.scale:
        rows = report['results']
        for a,b in [('lex','once'),('lex','lazy'),('hybrid','hybrid_lazy')]:
            if rows[a]['signature']!=rows[b]['signature']:
                raise SystemExit('unexpected change in selected citations')
        if any(row[part]['scope'] or row[part]['revoked_hits'][0]
               for row in rows.values() for part in ('dev','test') if part in row):
            raise SystemExit('source boundary violation')
