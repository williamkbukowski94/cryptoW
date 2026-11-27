import copy
import tempfile
from pathlib import Path
import unittest
from rotator.core import DEFAULTS,D,initial_state,fill
from rotator.__main__ import demo_snapshots
from rotator.evaluation import evaluate
from rotator.operations import manual_order
from rotator.storage import connect,load
NOW=1800000000.
class PositionLimitTests(unittest.TestCase):
    def setUp(self):
        self.c={**copy.deepcopy(DEFAULTS),'max_positions':2}
        self.s=demo_snapshots(NOW)
    def test_legacy_two_position_setting_does_not_cap_all_watchlist_holdings(self):
        state=initial_state(self.c)
        for symbol in self.c['symbols']:
            snap=self.s[symbol];price=snap.ask*(1+D(self.c['slippage_rate']))
            fill(state,snap,'buy',D(3)/price,{**self.c,'_snapshots':self.s,'_now':NOW})
        self.assertEqual(len(state['positions']),5)
        self.assertGreaterEqual(D(state['cash']),D(self.c['cash_reserve_usd']))
    def test_automatic_entry_can_add_third_coin(self):
        state=initial_state(self.c)
        for symbol in self.c['symbols'][:2]:
            snap=self.s[symbol]
            fill(state,snap,'buy',D(3)/(snap.ask*(1+D(self.c['slippage_rate']))),{**self.c,'_snapshots':self.s,'_now':NOW})
        report=evaluate(state,self.s,self.c,NOW)
        self.assertIsNotNone(report['chosen'])
        self.assertTrue(report['best']['label'].startswith('Buy '))
        self.assertEqual(len(report['best']['state']['positions']),3)
    def test_manual_orders_also_allow_more_than_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'p.db'
            for symbol in self.c['symbols'][:3]:
                manual_order(path,self.c,symbol,'buy','3',execute=True,snapshots=self.s,now=NOW)
            db=connect(path)
            try:self.assertEqual(len(load(db,self.c)['positions']),3)
            finally:db.close()
    def test_other_allocation_and_reserve_limits_remain(self):
        state=initial_state(self.c);state['cash']='4.01'
        snap=self.s['BTC/USD']
        with self.assertRaisesRegex(ValueError,'reserve'):
            fill(state,snap,'buy',D(3)/snap.ask,{**self.c,'_snapshots':self.s})
