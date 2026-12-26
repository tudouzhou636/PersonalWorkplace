"""Deterministic planning fixtures, with no application or disk access."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from backend.agent import study
from backend.database import TZ, stamp


NOW = datetime(2027, 3, 1, 8, tzinfo=TZ)


def at(hour, minute=0, day=0):
    return stamp(NOW.replace(hour=hour, minute=minute) + timedelta(days=day))


def task(key, due):
    return dict(id=key, title=key, course='课程', due=due)


def event(start, end, assignment=None):
    return dict(start=start, end=end, assignment=assignment)


class Planning(unittest.TestCase):
    def setUp(self):
        self.tasks = [task('A', at(12)), task('B', at(12, 30))]
        self.busy = [event(at(9, 55), at(10, 30))]
        self.options = dict(days=1, stop_at='11:10', workload={'A': 30, 'B': 45})

    def plan(self, **changes):
        settings = study.Study(**(self.options | changes))
        result = study.draft(settings, current=NOW, snapshot=(self.tasks, self.busy))
        plan = result['plan']
        for a,b in zip(plan, plan[1:]):
            self.assertLessEqual(a['end'] + 600, b['start'])
        for p in plan:
            self.assertLessEqual(p['end'], p['due'] - 1800)
            self.assertLessEqual(p['end'] - p['start'], settings.block * 60)
            self.assertGreater(p['end'], p['start'])
            for b in self.busy:
                self.assertTrue(p['end'] + 600 <= b['start'] or p['start'] >= b['end'] + 600)
        self.text = result['text']
        self.gap = result['expected'] - sum((p['end']-p['start'])//60 for p in plan)
        return [(p['assignment'],p['start'],p['end']) for p in plan]

    def test_fragmented_day_and_budget(self):
        with patch.object(study, 'MAX_REORDERS', 0):
            self.plan()
            self.assertEqual(self.gap, 15)
        expected = [('B', at(9), at(9,45)), ('A', at(10,40), at(11,10))]
        with patch.object(study, 'MAX_REORDERS', 1):
            self.assertEqual(self.plan(), expected)
        self.assertEqual(self.plan(), expected)
        self.assertEqual(self.gap, 0)
        self.assertNotIn('还差', self.text)
        self.assertEqual([a['id'] for a in self.tasks], ['A','B'])

    def test_urgent_work_is_protected(self):
        self.tasks[0]['due'] = at(10)
        # A later task could take the first 45 minutes but A would miss its cutoff.
        self.assertEqual(self.plan(stop_at='10:40'), [('A',at(9),at(9,30))])
        self.assertEqual(self.gap, 45)
        self.assertIn('当前方案', self.text)
        self.assertIn('还差 45 分钟', self.text)
        self.assertFalse(self.plan(stop_at='09:10'))
        self.assertEqual(self.gap, 75)

    def test_existing_block_consumes_demand_and_daily_limit(self):
        self.busy.insert(0, event(at(8,10),at(8,25),'B'))
        self.options['workload']['B'] = 60
        self.plan(daily=75)
        self.assertEqual(self.gap, 15)
        self.assertEqual(self.plan(daily=90), [('B',at(9),at(9,45)), ('A',at(10,40),at(11,10))])
        self.assertEqual(self.gap, 0)

    def test_skip_excluded_day_and_split_daily_capacity(self):
        self.tasks[1]['due'] = at(12,day=2)
        self.busy.append(event(at(23,45,1),at(0,15,2),'other'))
        result = self.plan(days=3, daily=45, exclude=['2027-03-02'])
        self.assertEqual(result, [('A',at(9),at(9,30)), ('B',at(10,40),at(10,55)),
                                  ('B',at(9,day=2),at(9,30,2))])
        self.assertEqual(self.gap, 0)

    def test_ten_minute_break_across_midnight(self):
        self.tasks = [task('A',at(8,day=1))]
        self.busy = [event(at(8),at(23,4))]
        result = self.plan(days=2, start_at='00:00', stop_at='23:59', workload={'A':75})
        self.assertEqual(result, [('A',at(23,14),at(23,59)), ('A',at(0,9,1),at(0,39,1))])

    def test_budget_keeps_a_partial_improvement(self):
        self.tasks.append(task('C',at(13)))
        with patch.object(study, 'MAX_REORDERS', 1):
            self.assertEqual(self.plan(), [('B',at(9),at(9,45)), ('A',at(10,40),at(11,10))])
        self.assertEqual(self.gap, 120)

    def test_equal_gap_prefers_fewer_moves(self):
        # Three free spans of 30, 40 and 30 minutes. Both alternatives fit,
        # but only the second leaves one of A's old events untouched.
        self.tasks.append(task('C',at(13)))
        busy=[event(at(9,40),at(9,50)),event(at(10,50),at(11))]
        old=[dict(event(at(hour),at(hour,20)),id=hour,title='A',reserved=True) for hour in (14,15)]
        settings=study.Study(days=1,stop_at='11:40',workload={'A':35,'B':25,'C':15})
        for budget,count in [(1,2),(2,1)]:
            with patch.object(study,'MAX_REORDERS',budget):
                result=study.draft(settings,current=NOW,snapshot=(self.tasks,busy+old),moves={'A':old})
            self.assertEqual(sum(e['end']-e['start'] for e in result['plan']),75*60)
            self.assertEqual(sum('move' in e for e in result['plan']),count)
        self.assertEqual([e['assignment'] for e in result['plan']],['C','A','B'])
