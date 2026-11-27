import unittest
from dataclasses import replace
from rotator.core import DEFAULTS,D
from rotator.evaluation import align_market_data,evaluate,public_report
from rotator.core import initial_state
from rotator.__main__ import demo_snapshots
from rotator.derivatives import candles
NOW=1800000000.
class AlignmentTests(unittest.TestCase):
    def frames(self):
        out={}
        end=int(NOW//60)*60-60
        for symbol,snap in demo_snapshots(NOW).items():
            rows=tuple((end-(19-i)*60,D(100+i)) for i in range(20))
            out[symbol]=replace(snap,bar_seconds=60,candles=rows)
        return out
    def test_boundary_skew_uses_latest_shared_bar_without_mutation(self):
        s=self.frames();s['BTC/USD']=replace(s['BTC/USD'],candles=s['BTC/USD'].candles[:-1])
        original=s['ETH/USD'].candles
        a,info=align_market_data(s,DEFAULTS,NOW)
        self.assertEqual(len({v.candles[-1][0] for v in a.values()}),1)
        self.assertEqual(s['ETH/USD'].candles,original)
        self.assertEqual(info['trimmed_bars']['ETH/USD'],1)
        r=public_report(evaluate(initial_state(DEFAULTS),s,DEFAULTS,NOW))
        self.assertEqual(r['alignment']['common_bar_open'],s['BTC/USD'].candles[-1][0])
    def test_stale_quotes_or_common_bar_still_rejected(self):
        s=self.frames();s['BTC/USD']=replace(s['BTC/USD'],observed_at=NOW-61)
        with self.assertRaisesRegex(ValueError,'stale quote'):align_market_data(s,DEFAULTS,NOW)
        s=self.frames();s['BTC/USD']=replace(s['BTC/USD'],candles=s['BTC/USD'].candles[:-3])
        with self.assertRaises(ValueError):align_market_data(s,DEFAULTS,NOW)
    def test_gaps_and_actual_duration_mismatch_rejected(self):
        s=self.frames();v=s['BTC/USD'];rows=list(v.candles);rows[-2]=(rows[-2][0]-1,rows[-2][1]);s['BTC/USD']=replace(v,candles=tuple(rows))
        with self.assertRaisesRegex(ValueError,'gap'):align_market_data(s,DEFAULTS,NOW)
    def test_chart_intervals_change_aggregation(self):
        points=[(300*i,D(i)) for i in range(1,13)]
        self.assertEqual(len(candles(points,3600,interval_seconds=300)),12)
        self.assertEqual(len(candles(points,3600,interval_seconds=1800)),2)
        self.assertEqual(candles(points,3600,interval_seconds=1800)[0].count,6)
        with self.assertRaises(ValueError):candles(points,3600,interval_seconds=60)
