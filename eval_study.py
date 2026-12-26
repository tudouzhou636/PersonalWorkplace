"""Offline T05 allocator benchmark. See docs/STUDY_BENCHMARK.md."""
import argparse
import json
import platform
import random
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import cache
from itertools import product
from math import ceil
from statistics import median
from time import perf_counter_ns

from backend.agent import study
from backend.database import TZ, stamp


SEED = 20261226
DAY = stamp(datetime(2027, 3, 1, tzinfo=TZ))
START = DAY + 9 * 3600
OLD = DAY + 20 * 3600
BLOCK = 45


@dataclass(frozen=True)
class Case:
    key: str
    windows: tuple  # Disjoint free intervals after buffers, minutes from 09:00.
    jobs: tuple     # (remaining minutes, due minute from 09:00), deadline order.
    daily: int
    move: str = ''  # One replaceable late 15-minute block, or none.
    shape: str = ''
    density: str = ''


def generate():
    rng = random.Random(SEED)
    cases = []
    for shape, density, daily in product(('short','mixed','long'), ('shared','spread'), (60,90,120,150)):
        for trial in range(10):
            if shape == 'short':
                lengths = rng.choices((15,20,25,30,35), k=3)
            elif shape == 'mixed':
                lengths = [rng.choice((15,20,25)), rng.choice((30,35,40)), rng.choice((45,50,55))]
                rng.shuffle(lengths)
            else:
                lengths = rng.choices((45,50,55,60,65,70), k=2)
            windows = []
            start = 0
            for length in lengths:
                windows.append((start,start+length))
                start += length + rng.choice((30,45,55))
            count = 2 + trial % 2
            end = windows[-1][1]
            if density == 'shared':
                cutoffs = [end] * count
            else:
                cutoffs = [windows[0][1], end]
                if count == 3:
                    cutoffs.insert(1, windows[1][0] + 15)
            jobs = tuple((rng.choice((15,20,25,30,35,40,45,60)), cutoff+30) for cutoff in cutoffs)
            move = rng.choice('ABC'[:count]) if trial < 5 else ''
            cases.append(Case(f'S{len(cases)+1:03}',tuple(windows),jobs,daily,move,shape,density))
    return cases


def inputs(case):
    # Reject out-of-model cases instead of certifying them with this small oracle.
    if (not 1 <= len(case.jobs) <= 3 or not case.windows or case.daily%5 or case.daily < 15
            or any(m < 15 or m%5 or d%5 for m,d in case.jobs)
            or any(a%5 or b%5 or not 0 <= a < b <= 650 for a,b in case.windows)
            or any(a[1]+10 > b[0] for a,b in zip(case.windows,case.windows[1:]))
            or any(a[1] > b[1] for a,b in zip(case.jobs,case.jobs[1:]))):
        raise ValueError('expected ordered single-day 5-minute benchmark inputs')
    jobs = [dict(id=k, title=k, course='synthetic', due=START+due*60)
            for k, (_,due) in zip('ABC',case.jobs)]
    needs = {job['id']: minutes for job,(minutes,_) in zip(jobs,case.jobs,strict=True)}
    slots = [(START+a*60,START+b*60,DAY) for a,b in case.windows]
    moves = {}
    if case.move:
        if case.move not in needs:
            raise ValueError('unknown assignment for existing block')
        moves[case.move] = [dict(id=1,title=case.move,start=OLD,end=OLD+900)]
    limits = {DAY: case.daily - (15 if moves else 0)}
    return jobs, needs, slots, limits, BLOCK, moves


def exact(jobs, needs, slots, limits, block, moves):
    """Enumerate 5-minute lengths and task interleavings for this single-day set.

    For a chosen next segment within a free span the earliest start dominates:
    there are only upper deadlines, no releases or time-dependent costs. Skipping
    the rest of a span is always an option. Remaining work determines both the
    daily charge and whether the sole old block has already been replaced.
    """
    keys = tuple(job['id'] for job in jobs)
    initial = tuple(needs[k] for k in keys)
    cutoffs = tuple(job['due']-1800 for job in jobs)
    old_index = next((i for i,k in enumerate(keys) if k in moves), None)
    total = sum(initial)

    @cache
    def search(window, earliest, left):
        moved = old_index is not None and left[old_index] < initial[old_index]
        gap = sum(left)
        score = (gap, sum(x > 0 for x in left), int(moved))
        if window == len(slots) or not gap:
            return score, ()
        begin, end, day = slots[window]
        start = max(begin,earliest)
        # The generated spans are always separated by at least ten minutes.
        best, steps = search(window+1, 0, left)
        available = limits[day] + 15*int(moved) - (total-gap)
        for i, remaining in enumerate(left):
            if not remaining:
                continue
            release = i == old_index and not moved
            limit = min(block, remaining, available+15*int(release), (min(end,cutoffs[i])-start)//60)
            for length in range(limit, min(remaining,15)-1, -5):
                rest = left[:i] + (remaining-length,) + left[i+1:]
                stop = start + length*60
                value, tail = search(window, stop+600, rest)
                if value < best:
                    best, steps = value, ((i,start,stop,release),) + tail
                    if best == (0,0,int(bool(moves))):
                        return best, steps  # All jobs covered, hence all moves required.
        return best, steps

    _, steps = search(0,0,initial)
    search.cache_clear()
    plan, gaps = [], needs.copy()
    for i,start,end,release in steps:
        key = keys[i]
        entry = dict(assignment=key,start=start,end=end,due=jobs[i]['due'])
        if release:
            old = moves[key][0]
            entry.update(move=old['id'],old=[old['start'],old['end']])
        plan.append(entry)
        gaps[key] -= (end-start)//60
    return plan, gaps


def audit(case, plan):
    """Recompute coverage and rule breaches from original inputs, not solver gaps."""
    tasks = dict(zip('ABC',case.jobs))
    gaps = {key: job[0] for key,job in tasks.items()}
    errors = []
    previous = None
    moved = used = 0
    if len(plan) > 60:
        errors.append('count')
    for p in sorted(plan,key=lambda item:item['start']):
        key = p['assignment']
        start, end = p['start'], p['end']
        length = (end-start)//60
        if previous is not None and start < previous+600:
            errors.append('break')
        previous = max(previous or end, end)
        if not any(START+a*60 <= start < end <= START+b*60 for a,b in case.windows):
            errors.append('window')
        if (start-START)%300 or (end-START)%300 or not 0 < length <= BLOCK:
            errors.append('block')
        used += length
        if key not in tasks:
            errors.append('assignment')
            continue
        demand, due = tasks[key]
        if p['due'] != START+due*60 or end > START+(due-30)*60:
            errors.append('deadline')
        if length < min(15,gaps[key]) or length > gaps[key]:
            errors.append('demand')
        replace = case.move == key and gaps[key] == demand
        if replace != ('move' in p) or ('move' in p and
                (p['move'] != 1 or p.get('old') != [OLD, OLD+900])):
            errors.append('move')
        moved += int('move' in p)
        gaps[key] -= length
    if used + (15 if case.move and not moved else 0) > case.daily:
        errors.append('daily')
    return dict(gaps=gaps, full=sum(x==0 for x in gaps.values()), gap_minutes=sum(gaps.values()),
                moves=moved, violations=errors)


def p95(samples):
    return sorted(samples)[ceil(.95*len(samples))-1]


SOLVERS = {'greedy': study._greedy, 'T02': study._optimize, 'exact': exact}


def measure(case, args, solver, repeats):
    samples = []
    for _ in range(repeats):
        start = perf_counter_ns()
        solution = solver(*args)
        samples.append(perf_counter_ns()-start)
        plan, gaps = solution
    result = audit(case, plan)
    if result['gaps'] != gaps:
        result['violations'].append('reported_gap')
    result['ns'] = median(samples)
    return result, plan


def describe(runs):
    # Match the minute offsets in the printed input, without application payloads.
    return {name: dict(**outcome, plan=[
        dict(job=p['assignment'], start=(p['start']-START)//60,
             end=(p['end']-START)//60, move='move' in p) for p in plan])
        for name,(outcome,plan) in runs.items()}


def compare(cases, repeats=3, detail=False):
    results = {name: dict(violations=0, full=0, gap_minutes=0, moves=0, filled_cases=0,
                          missed_feasible=0, above_min_gap=0,
                          examples=dict(violations=[],missed_feasible=[],above_min_gap=[],unavoidable_gap=[]))
               for name in SOLVERS}
    timings = {name: [] for name in SOLVERS}
    report = dict(seed=SEED, cases=len(cases), jobs=sum(len(c.jobs) for c in cases),
                  demand_minutes=sum(m for c in cases for m,_ in c.jobs), feasible=0,
                  move_cases=sum(bool(c.move) for c in cases), repeats=repeats,
                  python=platform.python_version(), os=platform.platform(), results=results)
    if detail:
        report['details'] = {}
    for fn in SOLVERS.values():
        fn(*inputs(cases[0]))  # Untimed warm-up.
    for index, case in enumerate(cases):
        args = inputs(case)
        names = list(SOLVERS)
        shift = index % len(names)
        runs = {name: measure(case,args,SOLVERS[name],repeats) for name in names[shift:]+names[:shift]}
        minimum = runs['exact'][0]['gap_minutes']
        report['feasible'] += int(not minimum)
        if detail:
            report['details'][case.key] = dict(case=asdict(case), runs=describe(runs))
        for name,(outcome,_) in runs.items():
            row = results[name]
            timings[name].append(outcome['ns'])
            for field in ('full','gap_minutes','moves'):
                row[field] += outcome[field]
            gap = outcome['gap_minutes']
            row['violations'] += len(outcome['violations'])
            row['filled_cases'] += int(not gap)
            row['above_min_gap'] += int(gap > minimum)
            row['missed_feasible'] += int(gap > 0 and not minimum)
            for label, failed in [('violations',outcome['violations']), ('unavoidable_gap',minimum > 0),
                                  ('missed_feasible',gap > 0 and not minimum),('above_min_gap',gap > minimum)]:
                if failed and len(row['examples'][label]) < 3:
                    row['examples'][label].append(case.key)
    for name, row in results.items():
        row['p95_ms'] = round(p95(timings[name])/1_000_000,6)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', help='Show a single generated case and its three plans, e.g. S001')
    parser.add_argument('--details', action='store_true', help='Include all synthetic inputs and plans')
    options = parser.parse_args()
    batch = [c for c in generate() if not options.case or c.key == options.case]
    if not batch:
        parser.error('unknown case id')
    output = compare(batch,detail=bool(options.case or options.details))
    print(json.dumps(output,indent=2))
    if any(row['violations'] for row in output['results'].values()):
        raise SystemExit(1)
