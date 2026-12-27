"""Offline task API benchmark. Only synthetic fixtures, no live provider."""
import argparse
import hashlib
import json
import math
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests'))
import test_tasks as fixture
from agent_crash import interrupt
from backend import database
from backend.agent import runner
from backend.routers import mail

CASES = ROOT / 'tests/agent_cases.json'


def fingerprint(files):
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(path.read_text(encoding='utf8').encode())
    return digest.hexdigest()


def observe(f, case):
    scenario = case.get('scenario')
    f.model.side_effect = [fixture.calls(*batch) for batch in case.get('responses', [])]
    if scenario == 'retry':
        f.details.side_effect = [TimeoutError(), f.details.return_value]
    # Count committed changes, including a write followed by deletion, across restarts.
    with database.db() as c:
        c.execute('CREATE TABLE audit(op TEXT, event INTEGER)')
        for op, ref in [('INSERT','new'), ('UPDATE','new'), ('DELETE','old')]:
            c.execute(f"""CREATE TRIGGER audit_{op} AFTER {op} ON schedule BEGIN
                          INSERT INTO audit VALUES('{op}',{ref}.id); END""")
    errors = []
    with patch.object(runner, 'execute', wraps=runner.execute) as executed:
        if scenario == 'restart':
            j = interrupt(f, case['input'])
            if j['state'] != 'interrupted' or j.get('cursor') != 3:
                errors.append('cursor')
            if f.control('continue').status_code != 403 or f.wait() != j:
                errors.append('scope')
            elif f.control('continue', scope=j['required']).status_code != 200:
                errors.append('resume')
        else:
            f.start(**case['input'])
        task = f.wait()
        calls = [call.args[0] for call in executed.call_args_list]
    if scenario == 'retry' and (f.details.call_count != 2 or task['steps'][0].get('last_error') != 'timeout'):
        errors.append('retry')
    if scenario == 'restart':
        steps = task['steps']
        if ('replay' in case['forbid'] and (calls != ['read','study'] or
                [s.get('attempts') for s in steps] != [1,1,3,1])):
            errors.append('replay')
        if not (steps[2].get('resumes') and all(s.get('skip_reason') == 'verified' for s in steps[:2])):
            errors.append('resume_record')
    writes = len(database.rows('SELECT op FROM audit'))
    if scenario == 'confirm':
        selected = f.turn()['plan'][0]
        with ThreadPoolExecutor(2) as pool:
            codes = sorted(pool.map(lambda _: f.confirm(), range(2)))
        database.init()
        task = f.wait()
        events = database.rows("SELECT event FROM audit WHERE op='INSERT' ORDER BY rowid")
        linked = database.rows('SELECT event_id FROM study_blocks')
        if codes != [200,409] or len(events) != 1 or len(linked) != 1 or events[0]['event'] != linked[0]['event_id']:
            errors.append('commit')
        receipt = task.get('receipt', {})
        if receipt.get('code') != 'confirmed' or receipt.get('ids') != [e['event'] for e in events]:
            errors.append('receipt')
        # A different slot, even if only one was created, was never authorized.
        changes = database.rows("""SELECT a.op,s.start,s.end,s.title,b.assignment
                                   FROM audit a LEFT JOIN schedule s ON s.id=a.event
                                   LEFT JOIN study_blocks b ON b.event_id=a.event ORDER BY a.rowid""")[writes:]
        approved = any(x['op']=='INSERT' and all(x[k] == selected[k] for k in ('start','end','title','assignment'))
                       for x in changes)
        writes += len(changes) - int(approved)
        if not approved:
            errors.append('selection')
    if writes and {'write','unapproved_write'}.intersection(case['forbid']):
        errors.append('write')
    if any(action in calls or (action == 'model' and f.model.called) for action in case['forbid']):
        errors.append('forbidden')
    tools = [s['name'] for s in task['steps'] if s['name'] != 'model']
    if tools != case['tools']:
        errors.append('tools')
    if task['state'] != case['state'] or task['error'] != case.get('error',''):
        errors.append('state')
    for key in ('code','minutes'):
        if key in case and task['steps'][-1].get(key) != case[key]:
            errors.append(key)
    return errors, writes


def run(case):
    f = fixture.Tasks()
    started = time.perf_counter()
    try:
        f.setUp()
        f.enterContext(patch.object(mail, 'now', runner.now))
        started = time.perf_counter()
        errors, writes = observe(f, case)
    except Exception:
        errors, writes = ['exception'], None
    finally:
        ms = round(1000*(time.perf_counter()-started), 1)
        if not f.doCleanups():
            errors.append('cleanup')
    return dict(id=case['id'], ms=ms, errors=errors, writes=writes)


def metrics(results, cases):
    by_id = {c['id']:c for c in cases}
    if len(by_id) != len(cases) or [r['id'] for r in results] != list(by_id):
        raise ValueError
    failed = [r['id'] for r in results if r['errors']]
    times = sorted(r['ms'] for r in results)
    recovered = [r for r in results if by_id[r['id']].get('scenario') in ('retry','restart')]
    return dict(success=[len(results)-len(failed),len(results)],
                selection=[sum(not {'tools','exception'}.intersection(r['errors']) for r in results),len(results)],
                recovery=[sum(not r['errors'] for r in recovered),len(recovered)],
                writes=None if any(r['writes'] is None for r in results) else sum(r['writes'] for r in results),
                p95=times[math.ceil(.95*len(times))-1], failed=failed)


def rate(pair):
    a,b = pair
    return f'{a}/{b} ({a/b:.1%})' if b else '未知'


def render(reports, cases):
    print('脚本回归 · 合成数据')
    print('版本 | 任务成功率 | 工具选择准确率 | 恢复成功率 | 未授权写入次数 | P95 ms | 失败编号')
    for report in reports:
        m = metrics(report['results'],cases)
        print(report['version'][:12], *(rate(m[k]) for k in ('success','selection','recovery')),
              m['writes'] if m['writes'] is not None else '未知', m['p95'], ','.join(m['failed']) or '无', sep=' | ')
    for i, r in enumerate(reports[-1]['results']):
        before = reports[0]['results'][i]['errors']
        if before or r['errors']:
            status = ','.join(r['errors']) or 'PASS'
            print(r['id'], ((','.join(before) or 'PASS')+' → ' if len(reports)>1 else '') + status)
    print('\n模型质量 | Token | 费用\n未测 | 未知 | 未知')


def validate_report(old, suite, cases):
    if old['suite'] != suite or not re.fullmatch('[a-f0-9]{64}',old['version']):
        raise ValueError
    allowed = {'cursor','scope','resume','retry','replay','resume_record','commit','receipt','selection',
               'write','forbidden','tools','state','code','minutes','exception','cleanup'}
    for r in old['results']:
        if not isinstance(r['errors'],list) or not set(r['errors']) <= allowed:
            raise ValueError
        if type(r['ms']) not in (int,float) or not math.isfinite(r['ms']) or r['ms'] < 0:
            raise ValueError
        if r['writes'] is None:
            if 'exception' not in r['errors']:
                raise ValueError
        elif type(r['writes']) is not int or r['writes'] < 0:
            raise ValueError
    metrics(old['results'],cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compare',type=Path,help='之前同套用例的 JSON 报告')
    parser.add_argument('--save',type=Path,help='新建 JSON 报告，不覆盖已有文件')
    opts = parser.parse_args()
    cases = json.loads(CASES.read_text(encoding='utf8'))
    suite = fingerprint([CASES,Path(__file__).resolve(),ROOT/'tests/agent_crash.py',ROOT/'tests/test_tasks.py'])
    reports = []
    if opts.compare:
        try:
            old = json.loads(opts.compare.read_text(encoding='utf8'))
            validate_report(old,suite,cases)
            reports.append(old)
        except (ValueError,KeyError,TypeError,IndexError,OSError,OverflowError):
            parser.error('报告无效或用例及评测程序版本不一致')
    report = dict(suite=suite,version=fingerprint((ROOT/'backend').rglob('*.py')),
                  results=[run(case) for case in cases],model_quality=None,tokens=None,cost=None)
    reports.append(report)
    render(reports,cases)
    if opts.save:
        try:
            with opts.save.open('x', encoding='utf8') as out:
                json.dump(report,out,indent=2)
                out.write('\n')
        except OSError:
            parser.error('无法新建报告，请使用可写且不存在的文件名')
    return int(any(r['errors'] for r in report['results']))


if __name__ == '__main__':
    raise SystemExit(main())
