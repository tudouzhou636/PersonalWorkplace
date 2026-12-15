import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import zip_longest

import httpx

from .. import config_manager as cm
from ..database import db, rows, stamp, now

TIERS = {
    'ATP': {
        '1000':'indian wells|miami|monte carlo|monte-carlo|madrid|rome|toronto|montreal|cincinnati|shanghai|paris masters|rolex paris',
        '500':'rotterdam|dallas|doha|rio de janeiro|dubai|acapulco|barcelona|munich|hamburg|halle|queen.s club|london|washington|beijing|tokyo|basel|vienna',
        '250':'brisbane|auckland|adelaide|hong kong|montpellier|marseille|buenos aires|delray|santiago|bucharest|houston|marrakech|geneva|stuttgart|bosch|eastbourne|mallorca|bastad|gstaad|umag|kitzbuhel|los cabos|winston|chengdu|hangzhou|stockholm|almaty|antwerp|metz|athens|brussels'
    },
    'WTA': {
        '1000':'doha|dubai|indian wells|miami|madrid|rome|toronto|montreal|cincinnati|beijing|wuhan',
        '500':'brisbane|adelaide|abu dhabi|linz|charleston|stuttgart|strasbourg|berlin|bad homburg|london|washington|monterrey|guadalajara|seoul|ningbo|tokyo|san diego',
        '250':'auckland|hobart|singapore|cluj|merida|austin|bogota|rouen|rabat|hamburg|nottingham|eastbourne|bosch|prague|iasi|cleveland|sao paulo|guangzhou|hong kong|jiujiang|osaka|chennai|jiangxi|tianjin'
    }
}


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if c.isalnum())


def search(a,b,aliases):
    full = norm(a+' '+b)
    extra = [norm(v) for k,v in aliases.items() if norm(k) and
             (norm(k) in full or norm(''.join(reversed(k.split()))) in full)]
    return ' '.join([a.casefold(),b.casefold(),norm(a),norm(b),*extra])


def reindex(aliases):
    with db() as c:
        data = c.execute('SELECT match_id,p1_name,p2_name FROM tennis_matches').fetchall()
        c.executemany('UPDATE tennis_matches SET search_text=? WHERE match_id=?',
                      [(search(a,b,aliases),key) for key,a,b in data])


def tier(event,tour):
    text = event['name']+' '+(event.get('venue') or {}).get('displayName','')
    if event.get('major') or re.search(r'wimbledon|australian open|french open|roland garros|us open',text,re.I):
        return 'Grand Slam'
    if event.get('tier'):
        return str(event['tier'])
    text = ''.join(c for c in unicodedata.normalize('NFKD',text.lower()) if not unicodedata.combining(c))
    if re.search(r'\b125\b|limoges|atp finals|wta finals|davis cup|united cup',text):
        return '其他'
    for level,pattern in TIERS[tour].items():
        if re.search(pattern,text) or level in text:
            return level
    return '其他'


def player(p):
    team = p.get('roster') or p.get('athlete') or p.get('team') or {}
    name = team.get('displayName') or ' / '.join(x['displayName'] for x in team.get('athletes',[]))
    return name or team.get('fullName') or p.get('displayName') or '待定'


def status(c):
    s = (c.get('status') or {}).get('type',{})
    name = (s.get('name','')+' '+s.get('description','')).lower()
    if 'retir' in name:
        return 'Retired'
    if 'walk' in name:
        return 'Walkover'
    if 'cancel' in name:
        return None
    if s.get('completed') or s.get('state')=='post' or 'final' in name:
        return 'Final'
    return 'Live' if s.get('state')=='in' else 'Scheduled'


def round_rank(label, before_qf):
    text = label.lower()
    if 'qualif' in text:
        return 0
    for key,rank in [('quarter',3),('semi',4),('final',5),('of 16',2),('of 8',3)]:
        if key in text:
            return rank
    return 2 if text==before_qf else 1


def parse(data,tour,aliases):
    for event in data['events']:
        level = tier(event,tour)
        groups = event.get('groupings') or [event]
        for g in groups:
            games = g.get('competitions',[])
            labels = [((x.get('round') or {}).get('displayName','')).lower() for x in games]
            rounds = [int(t[6:]) for t in labels if re.fullmatch(r'round \d+',t)]
            last = 'round '+str(max(rounds)) if rounds and any('quarter' in s for s in labels) else ''
            for c in games:
                kind = (c.get('type') or {}).get('slug') or g.get('grouping',{}).get('slug','')
                if kind.startswith('womens') and tour=='ATP' or kind.startswith(('mens','mixed')) and tour=='WTA':
                    continue
                people = sorted(c.get('competitors',[]),key=lambda x:x.get('order',1))
                dt = c.get('startDate') or c.get('date')
                state = status(c)
                if not dt or not people or not state:
                    continue
                a,b = (people+[{}])[:2]
                p,q = player(a),player(b)
                scores = [[x.get('value'),y.get('value'),x.get('tiebreak'),y.get('tiebreak')]
                          for x,y in zip_longest(a.get('linescores',[]),b.get('linescores',[]),fillvalue={})]
                label = (c.get('round') or {}).get('displayName','')
                draw = 'Doubles' if 'double' in kind or 'roster' in a else 'Singles'
                yield (tour+':'+str(c['id']),tour,event['name'],level,draw,'qualif' in label.lower(),
                       label,p,(a.get('curatedRank') or {}).get('current'),q,(b.get('curatedRank') or {}).get('current'),
                       stamp(dt),state,1 if a.get('winner') else 2 if b.get('winner') else None,
                       json.dumps(scores),search(p,q,aliases),round_rank(label,last))


def sync():
    today = now().date()
    # ESPN returns whole tournament draws. Read today last to prefer the freshest scoreboard.
    dates = [(today+timedelta(days=i)).strftime('%Y%m%d') for i in sorted(range(-7,8),key=abs,reverse=True)]
    entries = {}
    failed = 0
    aliases = cm.aliases()
    with httpx.Client(timeout=14,follow_redirects=True) as client:
        def get(args):
            tour,day = args
            try:
                r = client.get(f'https://site.api.espn.com/apis/site/v2/sports/tennis/{tour.lower()}/scoreboard',
                               params={'dates':day})
                r.raise_for_status()
                return list(parse(r.json(),tour,aliases))
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                return None
        with ThreadPoolExecutor(3) as pool:
            for result in pool.map(get,[(t,d) for d in dates for t in ('ATP','WTA')]):
                if result is None:
                    failed += 1
                    continue
                for item in result:
                    entries[item[0]] = item
    if failed==len(dates)*2:
        raise RuntimeError('ESPN unavailable')
    with cm.LOCK, db() as conn:
        current = cm.aliases()
        data = [(*x[:15],search(x[7],x[9],current),x[16]) if current!=aliases else x for x in entries.values()]
        conn.executemany('INSERT OR REPLACE INTO tennis_matches VALUES('+','.join(['?']*17)+')',data)
    return f'{len(entries)} 场'+(f'，{failed} 次请求失败' if failed else '')


def follows(params):
    names = [norm(n) for n in cm.config().follows if norm(n)]
    params.extend(names)
    return '('+' OR '.join(['instr(search_text,?)>0']*len(names) or ['0'])+')'
