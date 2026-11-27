import copy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from rotator.core import DEFAULTS, initial_state, step, fill, validate, check_snapshot, signal
from rotator.exchange import D, Kraken
from rotator.__main__ import demo_snapshots, connect, load, commit

NOW = 1800000000.0

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.c = copy.deepcopy(DEFAULTS)
        self.s = demo_snapshots(NOW)
        self.state = initial_state(self.c)

    def test_initial_fill_charges_fee_and_respects_budget(self):
        events = step(self.state, self.s, self.c, NOW)
        event = events[0]
        self.assertEqual(event['kind'], 'paper_fill')
        self.assertEqual(D(event['fee']), D(event['notional']) * D('.008'))
        self.assertEqual(D(self.state['cash']), D('20') - D(event['notional']) - D(event['fee']))
        self.assertLessEqual(D(event['notional']), D('8'))
        self.assertGreaterEqual(D(self.state['cash']), D('4'))

    def test_duplicate_evaluation_never_trades(self):
        step(self.state, self.s, self.c, NOW)
        cash = self.state['cash']
        self.assertIn('already evaluated', step(self.state, self.s, self.c, NOW)[0]['reason'])
        self.assertEqual(cash, self.state['cash'])

    def test_bad_snapshot_stops_entire_cycle(self):
        self.s['BTC/USD'] = replace(self.s['BTC/USD'], observed_at=NOW-90)
        with self.assertRaisesRegex(ValueError, 'stale quote'):
            step(self.state, self.s, self.c, NOW)
        self.assertEqual(self.state['cash'], '20')

    def test_candle_gap_rejected(self):
        s = self.s['BTC/USD']
        rows = list(s.candles)
        rows[-3] = (rows[-3][0]-1, rows[-3][1])
        with self.assertRaisesRegex(ValueError, 'gap'):
            check_snapshot(replace(s, candles=tuple(rows)), NOW)

    def test_incomplete_watchlist_rejected(self):
        del self.s['XMR/USD']
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            step(self.state, self.s, self.c, NOW)

    def test_minimum_does_not_upsize_order(self):
        self.s = {k: replace(s, market=replace(s.market, minimum_quantity=D('10'))) for k,s in self.s.items()}
        events = step(self.state, self.s, self.c, NOW)
        self.assertEqual(events[0]['kind'], 'skip')
        self.assertEqual(self.state['cash'], '20')
        self.assertFalse(self.state['positions'])

    def test_spread_filter(self):
        self.s = {k: replace(s, ask=s.bid*D('1.10')) for k,s in self.s.items()}
        self.assertEqual(step(self.state, self.s, self.c, NOW)[0]['kind'], 'skip')

    def test_daily_loss_latches(self):
        self.state.update(day='2027-01-15', day_open='22')
        # Use the actual UTC day at this deterministic timestamp.
        from datetime import datetime, timezone
        self.state['day'] = datetime.fromtimestamp(NOW, timezone.utc).date().isoformat()
        self.assertIn('Loss limit', step(self.state, self.s, self.c, NOW)[0]['reason'])
        self.assertTrue(self.state['daily_halted'])

    def test_drawdown_halt_persists_across_day_boundary(self):
        self.state['high_water'] = '30'
        step(self.state, self.s, self.c, NOW)
        self.assertTrue(self.state['halted'])
        self.state['day'] = '2000-01-01'
        step(self.state, self.s, self.c, NOW)
        self.assertTrue(self.state['halted'])

    def test_sell_accounts_basis_and_fee(self):
        s = self.s['BTC/USD']
        self.state['positions']['BTC/USD'] = {'quantity': '.02', 'cost': '1'}
        c = {**self.c, '_snapshots': self.s}
        event = fill(self.state, s, 'sell', D('.01'), c)
        self.assertEqual(D(self.state['positions']['BTC/USD']['cost']), D('0.5'))
        self.assertEqual(D(self.state['realized_pnl']), D(event['notional']) - D(event['fee']) - D('.5'))

    def test_live_mode_rejected(self):
        self.c['mode'] = 'live'
        with self.assertRaisesRegex(ValueError, 'paper mode only'):
            validate(self.c)

    def test_invalid_settings_rejected(self):
        for key, value in [('fee_rate', 'NaN'), ('rotation_fraction','1.1'), ('initial_usd','-2'), ('poll_seconds', 0)]:
            c = {**self.c, key:value}
            with self.assertRaises(ValueError):
                validate(c)

    def test_pause_during_fetch_prevents_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp)/'paper.db')
            state = load(db, self.c)
            events = step(state, self.s, self.c, NOW)
            with db:
                db.execute('UPDATE flags SET paused=1')
            commit(db, state, events)
            self.assertEqual(load(db, self.c)['cash'], '20')
            self.assertIn('Paused', json.loads(db.execute('SELECT value FROM events').fetchone()[0])['reason'])
            db.close()

    def test_restart_preserves_money_and_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'paper.db'
            db = connect(path)
            state = load(db, self.c)
            events = step(state, self.s, self.c, NOW)
            commit(db, state, events)
            db.close()
            db = connect(path)
            self.assertEqual(load(db, self.c), state)
            with self.assertRaisesRegex(ValueError, 'identity'):
                load(db, {**self.c, 'initial_usd':'100'})
            db.close()


    def rotation_setup(self):
        for name, snap in list(self.s.items()):
            if name == 'BTC/USD':
                prices = [D('100') + D(i)*D('.8') + (D('.1') if i % 2 else D(0)) for i in range(13)]
                prices += [prices[-1] + D(i)*D('.1') for i in range(1,5)]
            elif name == 'ETH/USD':
                prices = [D('100') + D(i)*D('.1') for i in range(17)]
            else:
                prices = [D('100') - D(i)*D('.1') for i in range(17)]
            prices = [prices[i//3] + (prices[min(i//3+1,16)]-prices[i//3])*D(i%3)/3 for i in range(49)]
            rows = tuple((stamp, p) for (stamp,_),p in zip(snap.candles, prices))
            self.s[name] = replace(snap, candles=rows, bid=prices[-1], ask=prices[-1]*D('1.0001'))
        self.state['positions']['BTC/USD'] = {'quantity': '.05', 'cost':'4'}
        self.state['cash'] = '16'

    def test_rotation_moves_only_requested_slice(self):
        self.rotation_setup()
        events = step(self.state, self.s, self.c, NOW)
        self.assertEqual([e['side'] for e in events if e['kind']=='paper_fill'], ['sell','buy'])
        self.assertEqual(D(self.state['positions']['BTC/USD']['quantity']), D('.0375'))
        self.assertIn('ETH/USD', self.state['positions'])

    def test_rotation_target_counts_new_purchase_fee(self):
        from rotator.evaluation import evaluate
        self.rotation_setup()
        report=evaluate(self.state,self.s,self.c,NOW)
        plan=report['candidates'][report['chosen']]
        sold,bought=plan['events'][:2]
        after_fee=D(sold['realized_pnl'])-D(bought['fee'])
        self.c['target_profit_usd']=str(after_fee+D('.000001'))
        blocked=evaluate(self.state,self.s,self.c,NOW)
        same=next(c for c in blocked['candidates'] if c['label']==plan['label'])
        self.assertFalse(same['ready'])
        self.assertTrue(any(c['label']=='Net profit on sold portion' and not c['passed'] for c in same['checks']))
        self.c['target_profit_usd']=str(after_fee)
        allowed=evaluate(self.state,self.s,self.c,NOW)
        same=next(c for c in allowed['candidates'] if c['label']==plan['label'])
        self.assertTrue(same['ready'])

    def test_failed_second_leg_rolls_back_paper_rotation(self):
        self.rotation_setup()
        snap = self.s['ETH/USD']
        self.s['ETH/USD'] = replace(snap, market=replace(snap.market, minimum_quantity=D('100')))
        before = copy.deepcopy(self.state)
        events = step(self.state, self.s, self.c, NOW)
        self.assertEqual(events[0]['kind'], 'skip')
        self.assertEqual(self.state['cash'], before['cash'])
        self.assertEqual(self.state['positions'], before['positions'])
        self.assertEqual(self.state['fees'], '0')

    def test_new_five_minute_candle_is_evaluated(self):
        self.c['fee_rate']='.001'  # Fixture opportunity covers the new entry cost hurdle.
        self.c['cooldown_seconds'] = 1
        step(self.state, self.s, self.c, NOW)
        later = {name: replace(s, observed_at=NOW+300,
                 candles=tuple((t+300,p) for t,p in s.candles)) for name,s in self.s.items()}
        events = step(self.state,later,self.c,NOW+300)
        self.assertEqual(events[0]['kind'],'paper_fill')
        self.assertEqual(len(self.state['positions']),2)

    def test_signal_retains_four_hour_and_hour_windows(self):
        snap = self.s['BTC/USD']
        values = [D(100)+i for i in range(49)]
        snap = replace(snap,candles=tuple((t,p) for (t,_),p in zip(snap.candles,values)))
        result = signal(snap)
        self.assertEqual(result.change,D(148)/100-1)
        self.assertEqual(result.recent,D(148)/136-1)
        self.assertEqual(result.previous,D(136)/124-1)

    def test_kraken_drops_unfinished_candle(self):
        adapter = Kraken()
        market = self.s['BTC/USD'].market
        rows = [[stamp,0,0,0,str(price)] for stamp, price in self.s['BTC/USD'].candles]
        rows.append([rows[-1][0]+300,0,0,0,'999999'])
        with patch.object(adapter, '_get', side_effect=[{'pair':rows,'last':1}, {'pair': {'bids':[['100','2',NOW]],'asks':[['101','2',NOW]]}}]):
            snapshot = adapter.snapshot(market)
        self.assertEqual(len(snapshot.candles), 49)
        self.assertNotEqual(snapshot.candles[-1][1], D('999999'))

if __name__ == '__main__':
    unittest.main()
