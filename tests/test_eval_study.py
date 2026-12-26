"""T05 synthetic, in-memory comparison. No application or workspace data."""
import unittest
from copy import deepcopy
from unittest.mock import patch

import eval_study as bench
from backend.agent import study


def grid_optimum(case):
    """Independent reachability check, allowing an idle step at every grid point."""
    end = case.windows[-1][1]
    reachable = [set() for _ in range(end//5+1)]
    reachable[0].add((0,)*len(case.jobs))
    for tick, states in enumerate(reachable[:-1]):
        reachable[tick+1].update(states)
        t = tick*5
        stop = next((b for a,b in case.windows if a<=t<b),t)
        if stop == t:
            continue
        for filled in states:
            for i,(need,due) in enumerate(case.jobs):
                left = need-filled[i]
                if left <= 0:
                    continue
                for n in range(min(left,15),min(45,left,stop-t,due-30-t)+1,5):
                    new = filled[:i]+(filled[i]+n,)+filled[i+1:]
                    next_tick = min((t+n+10)//5,end//5)
                    reachable[next_tick].add(new)
    def score(filled):
        moved = bool(case.move and filled['ABC'.index(case.move)])
        if sum(filled) + (15 if case.move and not moved else 0) > case.daily:
            return (float('inf'),0,0)
        gaps = [need-n for (need,_),n in zip(case.jobs,filled)]
        return sum(gaps), sum(g>0 for g in gaps), int(moved)
    return min(map(score,reachable[-1]))


class StudyComparison(unittest.TestCase):
    def setUp(self):
        # Minutes from 09:00. Due at 12:00 and 12:30.
        self.fragmented = bench.Case('fragment', ((0,45),(100,130)), ((30,180),(45,210)), 90)

    def test_fragmentation_against_independent_reference(self):
        inputs = bench.inputs(self.fragmented)
        plan, gaps = study._greedy(*inputs)
        self.assertEqual(sum(gaps.values()), 15)
        self.assertEqual(bench.audit(self.fragmented, plan)['full'], 1)
        for solver in (study._optimize, bench.exact):
            plan, gaps = solver(*inputs)
            self.assertEqual(gaps, {'A':0, 'B':0})
            self.assertEqual([p['assignment'] for p in plan], ['B','A'])
            self.assertFalse(bench.audit(self.fragmented, plan)['violations'])

    def test_reference_splits_and_deadline(self):
        # Two 30-minute segments with the break fit exactly. The first cutoff
        # leaves only 15 minutes for A even if all other work is dropped.
        for case, gap in [
            (bench.Case('split', ((0,70),), ((60,100),), 90), 0),
            (bench.Case('early', ((0,70),), ((30,45),(30,100)), 90), 15),
            (bench.Case('cap', ((0,70),), ((30,100),(30,100)), 45), 15),
            (bench.Case('tail', ((0,25),(60,65)), ((30,95),), 45), 0),
        ]:
            with self.subTest(case=case.key), patch.object(study,'_greedy',side_effect=AssertionError):
                plan, gaps = bench.exact(*bench.inputs(case))
                self.assertEqual(sum(gaps.values()), gap)
                self.assertFalse(bench.audit(case,plan)['violations'])

    def test_releasing_old_charge_and_audit(self):
        case = bench.Case('move', ((0,80),), ((30,110),(30,110)), 60, 'B')
        plan, gaps = bench.exact(*bench.inputs(case))
        self.assertEqual(sum(gaps.values()), 0)
        result = bench.audit(case, plan)
        self.assertEqual(result['moves'], 1)
        self.assertFalse(result['violations'])
        moved = next(p for p in plan if 'move' in p)
        moved.pop('move')
        failed = bench.audit(case, plan)['violations']
        self.assertIn('move', failed)
        self.assertIn('daily', failed)
        plan[1]['start'] = plan[0]['end']
        plan[1]['end'] += 3600
        failed = bench.audit(case, plan)['violations']
        for rule in ('break','window','block','deadline','demand'):
            self.assertIn(rule, failed)

    def test_shared_batch_and_bounds(self):
        cases = bench.generate()
        self.assertEqual(cases, bench.generate())
        self.assertGreaterEqual(len({c.key for c in cases}), 200)
        self.assertGreaterEqual(len({(c.windows,c.jobs,c.daily,c.move) for c in cases}), 200)
        self.assertEqual(len({(c.shape,c.density,c.daily) for c in cases}), 24)
        self.assertTrue(any(c.move for c in cases))
        for case in cases:
            with self.subTest(case=case.key):
                args = bench.inputs(case)
                before = deepcopy(args)
                base, opt, ref = [solver(*args) for solver in (study._greedy,study._optimize,bench.exact)]
                self.assertEqual(args,before)
                for plan, gaps in (base, opt, ref):
                    audit = bench.audit(case, plan)
                    self.assertFalse(audit['violations'])
                    self.assertEqual(audit['gaps'], gaps)
                self.assertTrue(all(opt[1][k] <= base[1][k] for k in base[1]))
                self.assertLessEqual(sum(ref[1].values()), sum(opt[1].values()))

    def test_report_and_nearest_rank(self):
        self.assertEqual(bench.p95(list(range(20,0,-1))),19)
        impossible = bench.Case('short', ((0,15),), ((30,90),), 60)
        report = bench.compare([self.fragmented, impossible], repeats=1)
        self.assertEqual(report['jobs'], 3)
        self.assertEqual(report['feasible'], 1)
        self.assertEqual(report['results']['greedy']['missed_feasible'], 1)
        self.assertEqual(report['results']['greedy']['examples']['missed_feasible'], ['fragment'])
        for name in ('greedy','T02','exact'):
            row = report['results'][name]
            self.assertEqual(row['violations'], 0)
            self.assertEqual(row['examples']['unavoidable_gap'], ['short'])
            self.assertEqual(row['gap_minutes'], 30 if name=='greedy' else 15)
            self.assertEqual(row['full'], 1 if name=='greedy' else 2)
            self.assertGreater(row['p95_ms'], 0)
            self.assertEqual(row['moves'], 0)

    def test_reference_matches_grid_with_idle_steps(self):
        for case in bench.generate():
            with self.subTest(case=case.key):
                plan, gaps = bench.exact(*bench.inputs(case))
                score = sum(gaps.values()), sum(g>0 for g in gaps.values()), sum('move' in p for p in plan)
                self.assertEqual(score, grid_optimum(case))
