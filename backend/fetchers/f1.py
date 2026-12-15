import httpx
from ..database import db, stamp, now

LABELS = {'FirstPractice':'一练','SecondPractice':'二练','ThirdPractice':'三练',
          'SprintQualifying':'冲刺排位赛','SprintShootout':'冲刺排位赛','Sprint':'冲刺赛',
          'Qualifying':'排位赛','Race':'正赛'}


def parse(payload):
    for race in payload['MRData']['RaceTable']['Races']:
        for key, label in LABELS.items():
            part = race if key == 'Race' else race.get(key)
            if part and part.get('time'):
                yield (f"{race['season']}-{race['round']}-{label}", int(race['season']),
                       race['raceName'], label, stamp(part['date']+'T'+part['time']))


def sync():
    season = now().year
    response = httpx.get(f'https://api.jolpi.ca/ergast/f1/{season}/?limit=100', timeout=20,follow_redirects=True)
    response.raise_for_status()
    data = list(parse(response.json()))
    if not data:
        return '尚未公布赛程，保留已有数据'
    with db() as c:
        c.execute('DELETE FROM f1 WHERE season=?',(season,))
        c.executemany('INSERT OR REPLACE INTO f1 VALUES(?,?,?,?,?)',data)
    return f'{len(data)} 场'
