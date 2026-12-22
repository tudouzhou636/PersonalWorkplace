"""Bounded SQLite provider. Never accept a client-supplied permission snapshot."""
from dataclasses import dataclass
from ..database import now, stamp
import json


@dataclass(frozen=True)
class Hit:
    kind: str
    key: str
    rev: int
    locator: str
    excerpt: str
    score: float


def policy(c):
    return dict(c.execute('SELECT * FROM memory_policy').fetchone())


def retrieve(query, scope, purpose, k=8):
    c,course,share=scope
    p=policy(c)
    if not p['enabled'] or purpose not in ('local','model') or (
            purpose=='model' and not (share and p['sharing'])):
        return []
    t=stamp(now())
    result=[]
    budget=512
    for r in c.execute("""SELECT *,priority-min(20,(?-coalesce(used,updated))/864000) AS score
        FROM memories WHERE kind=? AND state='active' AND expires>? AND scope IN ('',?)
        ORDER BY scope DESC,score DESC,updated DESC""",(t,query,t,course)):
        if len(result)>=min(8,k):
            break
        if query=='workflow' and not c.execute(
                "SELECT 1 FROM tasks WHERE id=? AND state='succeeded'",(r['source'].removeprefix('task/'),)).fetchone():
            continue
        if purpose=='model' and query!='study':
            continue
        if query=='episode' and not c.execute(
                'SELECT 1 FROM schedule WHERE id=? AND done=1',(r['key'],)).fetchone():
            continue
        excerpt=json.dumps([r['key'],json.loads(r['value'])],ensure_ascii=False)
        if len(excerpt)>budget:
            continue
        budget-=len(excerpt)
        result.append(Hit(query,r['id'],r['rev'],r['source'],excerpt,r['score']))
    return result
