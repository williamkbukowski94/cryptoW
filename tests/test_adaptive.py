import copy
from dataclasses import replace
import unittest
from rotator.core import DEFAULTS,initial_state,adaptive_signal,check_snapshot,step
from rotator.exchange import D
from rotator.__main__ import demo_snapshots
from rotator.evaluation import evaluate,public_report,entry_scenario

NOW=1800000000.0

def minute_snapshots(count=121):
    result={}
    for name,snap in demo_snapshots(NOW).items():
        end=int(NOW//60)*60-60
        rows=tuple((end-(count-1-i)*60,D('100')*(D('1.0003')**i)) for i in range(count))
        result[name]=replace(snap,candles=rows,bar_seconds=60,bid=rows[-1][1],ask=rows[-1][1]*D('1.0001'))
    return result

class AdaptiveTests(unittest.TestCase):
    def test_twelve_minutes_suffice_immediately(self):
        snap=minute_snapshots(13)['BTC/USD']
        check_snapshot(snap,NOW)
        sig,window=adaptive_signal(snap,{},NOW)
        self.assertEqual(window['trend_seconds'],720)
        self.assertEqual(sig.momentum_seconds,360)
        self.assertAlmostEqual(float(sig.change),float(D('1.0003')**12-1))

    def test_growth_to_hour_and_history_cap(self):
        snap=minute_snapshots()['BTC/USD']
        for elapsed,expected in ((0,12),(600,22),(2880,60),(86400,60)):
            _,window=adaptive_signal(snap,dict(signal_started_at=NOW-elapsed),NOW)
            self.assertEqual(window['trend_seconds'],expected*60)
        _,window=adaptive_signal(minute_snapshots(13)['BTC/USD'],dict(signal_started_at=NOW-86400),NOW)
        self.assertEqual(window['trend_seconds'],720)

    def test_minute_gaps_and_insufficient_history_fail_closed(self):
        snap=minute_snapshots(12)['BTC/USD']
        with self.assertRaises(ValueError):
            check_snapshot(snap,NOW)
        snap=minute_snapshots(13)['BTC/USD']
        rows=list(snap.candles);rows[-2]=(rows[-2][0]-1,rows[-2][1])
        with self.assertRaisesRegex(ValueError,'gap'):
            check_snapshot(replace(snap,candles=tuple(rows)),NOW)

    def test_window_is_exported_and_used_for_cost_scaling(self):
        c=copy.deepcopy(DEFAULTS)
        state=initial_state(c)
        snapshots=minute_snapshots(13)
        report=evaluate(state,snapshots,c,NOW)
        exported=public_report(report)
        self.assertEqual(exported['signal_windows']['BTC/USD']['trend_seconds'],720)
        candidate=next(c for c in report['candidates'] if c['label']=='Buy BTC/USD')
        details=candidate['profit_scenario']
        self.assertEqual(details['momentum_window_seconds'],360)
        self.assertEqual(D(details['assumed_horizon_return']),D(details['observed_momentum_return'])*10)
        self.assertTrue(any(c['label']=='Destination trend gain' for c in candidate['checks']))
        step(state,snapshots,c,NOW)
        self.assertEqual(state['signal_started_at'],NOW)

    def test_short_window_does_not_override_profit_target(self):
        c={**DEFAULTS,'target_profit_usd':'100'}
        report=evaluate(initial_state(c),minute_snapshots(13),c,NOW)
        self.assertIsNone(report['chosen'])
        self.assertTrue(all(not c['ready'] for c in report['candidates']))
