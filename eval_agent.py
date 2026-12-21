"""Offline regression checks, no hosted model or live accounts."""
import unittest
from collections import Counter


class Metrics(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.total=Counter()
        self.passed=Counter()

    def stopTest(self,test):
        name=test.id().split('.')[-1]
        group=name.split('_')[1] if name.startswith('test_') else 'load'
        self.total[group]+=1
        ok=not any(item[0] is test for item in self.errors+self.failures+self.skipped)
        self.passed[group]+=int(ok)
        steps=getattr(test,'j',{}).get('steps',[])
        print(name,'PASS' if ok else 'FAIL','model',getattr(getattr(test,'model',None),'call_count','?'),
              'details',getattr(getattr(test,'details',None),'call_count','?'),
              'tools',sum(s.get('attempts',0) for s in steps))
        super().stopTest(test)


if __name__=='__main__':
    report=Metrics()
    unittest.defaultTestLoader.discover('tests',pattern='test_feedback.py').run(report)
    for key,n in sorted(report.total.items()):
        print(key,f'{report.passed[key]}/{n}')
    print('scripted only',sum(report.passed.values()),'/',report.testsRun,'usage and cost unknown')
    raise SystemExit(int(not report.wasSuccessful() or not report.testsRun))
