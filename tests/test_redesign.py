import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from rotator.core import DEFAULTS,D,initial_state,step,validate
from rotator.evaluation import evaluate,public_report
from rotator.evidence import history_evidence
from rotator.__main__ import demo_snapshots
from rotator.storage import connect,load,commit,effective_config,save_thresholds,THRESHOLD_KEYS
from rotator.telemetry import record,remember_bars,market_record,export_bundle

NOW=1800000000.0

def historical(rate='.001',count=10080):
    original=demo_snapshots(NOW)['BTC/USD']
    end=int(NOW//60)*60-60
    rows=tuple((end-(count-1-i)*60,D(100)*(1+D(rate))**i) for i in range(count))
    last=rows[-1][1]
    return replace(original,candles=rows,bar_seconds=60,bid=last,ask=last*D('1.0001'))

class RedesignTests(unittest.TestCase):
    def setUp(self):
        self.c=copy.deepcopy(DEFAULTS);self.s=demo_snapshots(NOW);self.state=initial_state(self.c)

    def holding(self,cost='4',age=0):
        self.state['positions']['BTC/USD']=dict(quantity='.05',cost=cost,opened_at=NOW-age,position_id='p1')
        self.state['cash']='16'

    def test_profit_exit_needs_no_destination_and_is_linked(self):
        self.holding()
        e=step(self.state,self.s,self.c,NOW)[0]
        self.assertEqual(e['side'],'sell');self.assertEqual(e['exit_reason'],'profit_target')
        self.assertEqual(e['position_id'],'p1');self.assertGreater(D(e['realized_pnl']),0)
        self.assertNotIn('BTC/USD',self.state['positions'])

    def test_loss_halt_sells_instead_of_freezing_holdings(self):
        self.holding(cost='6')
        self.state['halted']=True
        e=step(self.state,self.s,self.c,NOW)[0]
        self.assertEqual(e['exit_reason'],'risk_halt')
        self.assertEqual(e['side'],'sell')

    def test_stop_exit_bypasses_buy_cooldown(self):
        self.holding(cost='6');self.state['last_trade']=NOW-1
        e=step(self.state,self.s,self.c,NOW)[0]
        self.assertEqual(e['exit_reason'],'stop_loss')
        self.assertLess(D(e['realized_pnl']),0)

    def test_time_exit_can_accept_loss_below_stop_threshold(self):
        snap=self.s['BTC/USD'];cost=D('.05')*snap.bid*D('.999')*D('.992')+D('.001')
        self.holding(str(cost),4000)
        e=step(self.state,self.s,self.c,NOW)[0]
        self.assertEqual(e['exit_reason'],'holding_deadline')

    def test_user_pause_still_blocks_exit(self):
        self.holding()
        self.assertIsNone(evaluate(self.state,self.s,self.c,NOW,paused=True)['chosen'])

    def test_full_exit_can_clear_appreciated_holding_above_buy_order_cap(self):
        self.holding(cost='1');self.state['positions']['BTC/USD']['quantity']='.08'
        self.assertGreater(D('.08')*self.s['BTC/USD'].bid,D(8))
        self.assertEqual(step(self.state,self.s,self.c,NOW)[0]['side'],'sell')

    def test_two_positions_do_not_prevent_closing_one(self):
        self.holding();self.state['positions']['LTC/USD']=dict(quantity='.02',cost='3',opened_at=NOW)
        self.assertEqual(step(self.state,self.s,self.c,NOW)[0]['side'],'sell')

    def test_exit_unexecutable_liquidity_never_mutates_holding(self):
        self.holding();self.s['BTC/USD']=replace(self.s['BTC/USD'],bid_quantity=D('.001'))
        before=copy.deepcopy(self.state['positions'])
        events=step(self.state,self.s,self.c,NOW)
        self.assertFalse(any(e.get('symbol')=='BTC/USD' and e.get('side')=='sell' for e in events))
        self.assertEqual(self.state['positions']['BTC/USD'],before['BTC/USD'])

    def test_history_evidence_is_chronological_and_nonoverlapping(self):
        c={**self.c,'fee_rate':'.0001','slippage_rate':'.0001'}
        report=history_evidence(historical(),c)
        self.assertEqual(report['status'],'supported')
        self.assertGreaterEqual(report['validation']['count'],10)
        e=report['episodes']
        self.assertTrue(all(a['exit_at']<b['signal_at'] for a,b in zip(e,e[1:])))
        self.assertGreater(report['validation']['lower_mean_95'],0)

    def test_negative_history_is_not_clamped_into_positive_evidence(self):
        report=history_evidence(historical('-.001',500),self.c)
        self.assertNotEqual(report['status'],'supported')

    def test_small_history_is_diagnostic_only(self):
        for c in (self.c,{**self.c,'profit_horizon_seconds':1}):
            self.assertNotEqual(history_evidence(historical(count=40),c)['status'],'supported')
        self.assertIsNotNone(evaluate(self.state,self.s,self.c,NOW)['chosen'])

    def test_costs_can_turn_historical_support_into_rejection(self):
        snap=historical('.0001')
        cheap=history_evidence(snap,{**self.c,'fee_rate':'.0001','slippage_rate':'.0001'})
        expensive=history_evidence(snap,{**self.c,'fee_rate':'.1','slippage_rate':'.1'})
        self.assertEqual(cheap['status'],'supported')
        self.assertNotEqual(expensive['status'],'supported')

    def test_reserve_floor_and_saved_settings(self):
        validate({**self.c,'cash_reserve_usd':'.10'})
        with self.assertRaises(ValueError):validate({**self.c,'cash_reserve_usd':'.09'})
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'p.db')
            try:
                v={k:self.c[k] for k in THRESHOLD_KEYS};v['cash_reserve_usd']='.10'
                save_thresholds(db,self.c,v)
                self.assertEqual(effective_config(db,self.c)['cash_reserve_usd'],'0.10')
            finally:db.close()

    def test_audit_commit_link_pause_and_lossless_split_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'p.db')
            try:
                state=load(db,self.c)
                s=remember_bars(db,self.s)
                report=evaluate(state,s,self.c,NOW)
                events=step(state,s,self.c,NOW,report=report)
                events=commit(db,state,events,audit=dict(time=NOW,source='runner',settings=self.c,before=initial_state(self.c),market=market_record(s),result=public_report(report)))
                self.assertIn('evaluation_id',events[0])
                with db:
                    db.execute('UPDATE flags SET paused=1')
                commit(db,state,events,audit=dict(time=NOW+10,before=state,status='pause_race'))
                values=[json.loads(r[0]) for r in db.execute('SELECT value FROM evaluations')]
                self.assertFalse(values[-1]['committed'])
                root=export_bundle(db,Path(tmp)/'export','report',chunk_records=1)
                files=list(root.glob('evaluations-*.jsonl'))
                self.assertEqual(len(files),2)
                self.assertEqual(gzip.open(str(files[0])+'.gz','rt').read(),files[0].read_text())
                manifest=json.loads((root/'manifest.json').read_text())
                self.assertEqual(sum(f['records'] for f in manifest['files'] if f['name'].startswith('evaluations')),2)
                self.assertTrue(list(root.glob('bars-*.jsonl')))
            finally:db.close()

    def test_corrected_candles_keep_reconstructible_revisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'p.db')
            try:
                first=remember_bars(db,self.s)
                changed=copy.deepcopy(self.s)
                snap=changed['BTC/USD'];rows=list(snap.candles);rows[-1]=(rows[-1][0],rows[-1][1]+D(1))
                changed['BTC/USD']=replace(snap,candles=tuple(rows))
                second=remember_bars(db,changed)
                self.assertGreater(second['BTC/USD'].history_revision,first['BTC/USD'].history_revision)
                old=db.execute('SELECT price FROM bar_revisions WHERE symbol=? AND time=? AND id<=? ORDER BY id DESC LIMIT 1',('BTC/USD',rows[-1][0],first['BTC/USD'].history_revision)).fetchone()[0]
                self.assertEqual(D(old),snap.candles[-1][1])
            finally:db.close()
