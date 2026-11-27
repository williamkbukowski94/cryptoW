import copy
from dataclasses import replace
import unittest
from rotator.core import DEFAULTS,D,initial_state,minimum_order,fill
from rotator.__main__ import demo_snapshots
from rotator.evaluation import evaluate
NOW=1800000000.
class MinimumOrderTests(unittest.TestCase):
    def setUp(self):
        self.c=copy.deepcopy(DEFAULTS);self.s=demo_snapshots(NOW);self.snap=self.s['BTC/USD']
    def test_quantity_minimum_controls_even_above_dollar_floor(self):
        snap=replace(self.snap,market=replace(self.snap.market,minimum_quantity=D('.08'),minimum_cost=D('.5')))
        r=minimum_order(snap,'buy',self.c,D('.05'))
        self.assertFalse(r['passed']);self.assertGreater(D(r['requested_notional']),D('.5'))
        self.assertEqual(D(r['required_quantity']),D('.08'))
        self.assertIn('requested',r['reason']);self.assertIn('needs >=',r['reason'])
    def test_notional_minimum_and_precision_are_both_enforced(self):
        snap=replace(self.snap,bid=D('3'),ask=D('3'),market=replace(self.snap.market,minimum_quantity=D('.01'),minimum_cost=D('1'),quantity_decimals=2))
        r=minimum_order(snap,'buy',self.c)
        self.assertGreaterEqual(D(r['minimum_notional']),D('1'))
        self.assertTrue(minimum_order(snap,'buy',self.c,D(r['required_quantity']))['passed'])
        self.assertFalse(minimum_order(snap,'buy',self.c,D(r['required_quantity'])-D('.01'))['passed'])
    def test_minimum_cash_includes_buy_fee_and_model_slippage(self):
        r=minimum_order(self.snap,'buy',self.c)
        self.assertEqual(D(r['price']),self.snap.ask*(1+D(self.c['slippage_rate'])))
        self.assertEqual(D(r['minimum_cash']),D(r['minimum_notional'])*(1+D(self.c['fee_rate'])))
    def test_below_minimum_never_mutates_balance(self):
        state=initial_state(self.c);before=copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError,'needs >='):
            fill(state,self.snap,'buy',D('.000001'),{**self.c,'_snapshots':self.s})
        self.assertEqual(state,before)
    def test_other_eligible_market_can_trade_when_first_market_minimum_fails(self):
        self.s['BTC/USD']=replace(self.snap,market=replace(self.snap.market,minimum_quantity=D(100)))
        r=evaluate(initial_state(self.c),self.s,self.c,NOW)
        self.assertIsNotNone(r['chosen'])
        self.assertNotEqual(r['best']['label'],'Buy BTC/USD')
        btc=next(c for c in r['candidates'] if c['label']=='Buy BTC/USD')
        self.assertFalse(btc['ready'])
        self.assertTrue(any(c['label']=='Market minimums' and not c['passed'] for c in btc['checks']))
    def test_cash_near_reserve_cannot_force_minimum_order(self):
        state=initial_state(self.c);state['cash']='4.01'
        r=evaluate(state,self.s,self.c,NOW)
        self.assertIsNone(r['chosen'])
        self.assertTrue(all(any(c['label']=='Market minimums' and not c['passed'] for c in candidate['checks']) for candidate in r['candidates']))
