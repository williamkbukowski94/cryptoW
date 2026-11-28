import copy
import fcntl
import json
from pathlib import Path
import tempfile
import unittest
from rotator.core import DEFAULTS, initial_state, step
from rotator.evaluation import evaluate, public_report
from rotator.operations import manual_order
from rotator.storage import connect,load,commit,effective_config,save_thresholds,THRESHOLD_KEYS
from rotator.__main__ import demo_snapshots
from rotator.exchange import D

NOW=1800000000.0

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.config=copy.deepcopy(DEFAULTS)
        self.state=initial_state(self.config)
        self.snapshots=demo_snapshots(NOW)

    def test_readonly_evaluation_and_execution_choose_the_same_order(self):
        self.state['positions']['BTC/USD']=dict(quantity='.05',cost='1',opened_at=NOW-100)
        before=copy.deepcopy(self.state)
        report=evaluate(self.state,self.snapshots,self.config,NOW)
        self.assertEqual(self.state,before)
        candidate=report['candidates'][report['chosen']]
        self.assertTrue(candidate['ready'])
        self.assertTrue(all(item['passed'] for item in candidate['checks']))
        events=step(self.state,self.snapshots,self.config,NOW)
        self.assertEqual(events[0],candidate['events'][0])

    def test_strict_entry_threshold_blocks_evaluation_and_trade(self):
        self.config['entry_return']='.15'
        self.config['required_conditions']=3
        report=evaluate(self.state,self.snapshots,self.config,NOW)
        self.assertIsNone(report['chosen'])
        self.assertTrue(all(not value['ready'] for value in report['candidates']))
        self.assertEqual(step(self.state,self.snapshots,self.config,NOW)[0]['kind'],'skip')
        self.assertFalse(self.state['positions'])

    def test_stopped_or_paused_trader_cannot_show_ready(self):
        for args in (dict(running=False),dict(paused=True)):
            report=evaluate(self.state,self.snapshots,self.config,NOW,**args)
            self.assertIsNone(report['chosen'])
            self.assertLess(report['best']['readiness'],100)

    def test_percent_attainment_is_bounded(self):
        report=public_report(evaluate(self.state,self.snapshots,self.config,NOW))
        for candidate in report['candidates']:
            self.assertNotIn('state',candidate)
            self.assertTrue(0<=candidate['readiness']<=100)
            self.assertTrue(all(0<=check['attainment']<=100 for check in candidate['checks']))

    def test_new_hour_threshold_is_used_by_trader(self):
        self.config['min_recent_return']='.05'
        self.config['required_conditions']=3
        report=evaluate(self.state,self.snapshots,self.config,NOW)
        self.assertIsNone(report['chosen'])
        self.assertEqual(step(self.state,self.snapshots,self.config,NOW)[0]['kind'],'skip')

class AccountControlsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'paper.db'
        self.db=connect(self.path)
        self.addCleanup(self.db.close)
        self.config=copy.deepcopy(DEFAULTS)
        load(self.db,self.config)
        self.snapshots=demo_snapshots(NOW)

    def order(self,side='buy',amount='2',execute=True):
        return manual_order(self.path,self.config,'BTC/USD',side,amount,execute=execute,snapshots=self.snapshots,now=NOW)

    def test_manual_preview_does_not_change_account_or_journal(self):
        before=load(self.db,self.config)
        result=self.order(execute=False)
        self.assertFalse(result['executed'])
        self.assertEqual(load(self.db,self.config),before)
        self.assertEqual(self.db.execute('SELECT count(*) FROM events').fetchone()[0],0)

    def test_manual_buy_and_sell_share_journal_and_accounting(self):
        buy=self.order()['event']
        state=load(self.db,self.config)
        self.assertEqual(D(state['cash']),D(20)-D(buy['notional'])-D(buy['fee']))
        self.assertEqual(buy['origin'],'manual')
        sell=self.order(side='sell',amount='1')['event']
        after=load(self.db,self.config)
        self.assertLess(D(after['positions']['BTC/USD']['quantity']),D(state['positions']['BTC/USD']['quantity']))
        self.assertEqual(D(after['realized_pnl']),D(sell['realized_pnl']))
        self.assertEqual(self.db.execute('SELECT count(*) FROM events').fetchone()[0],2)

    def test_rejected_manual_order_never_debits_account(self):
        before=load(self.db,self.config)
        with self.assertRaisesRegex(ValueError,'dollar limit'):
            self.order(amount='9')
        self.assertEqual(load(self.db,self.config),before)

    def test_pause_blocks_manual_and_automatic_commit(self):
        with self.db:
            self.db.execute('UPDATE flags SET paused=1')
        with self.assertRaisesRegex(ValueError,'paused'):
            self.order()
        self.assertEqual(load(self.db,self.config)['cash'],'20')

    def test_no_unheld_coin_sell(self):
        with self.assertRaisesRegex(ValueError,'does not hold'):
            self.order(side='sell')

    def test_manual_orders_work_with_runner_process_lock_held(self):
        with open(str(self.path)+'.lock','a') as runner:
            fcntl.flock(runner,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result=self.order()
        self.assertTrue(result['executed'])
        # A manual fill also restarts the automatic cooldown.
        state=load(self.db,self.config)
        event=step(state,self.snapshots,self.config,NOW)[0]
        self.assertIn('cooldown',event['reason'])

    def test_thresholds_persist_and_control_the_same_engine(self):
        values={key:self.config[key] for key in THRESHOLD_KEYS}
        values['entry_return']='.15'
        values['required_conditions']=3
        save_thresholds(self.db,self.config,values)
        actual=effective_config(self.db,self.config)
        state=load(self.db,actual)
        self.assertEqual(D(actual['entry_return']),D('.15'))
        self.assertEqual(step(state,self.snapshots,actual,NOW)[0]['kind'],'skip')
        self.assertEqual(self.db.execute('SELECT count(*) FROM settings').fetchone()[0],1)

    def test_invalid_thresholds_leave_saved_settings_intact(self):
        values={key:self.config[key] for key in THRESHOLD_KEYS}
        values['volatility_ratio']='2'
        with self.assertRaises(ValueError):
            save_thresholds(self.db,self.config,values)
        self.assertEqual(self.db.execute('SELECT count(*) FROM settings').fetchone()[0],0)

    def test_invalid_manual_amount(self):
        for amount in ('NaN','Infinity','-1','abc'):
            with self.assertRaises(ValueError):
                self.order(amount=amount)
