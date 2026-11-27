import copy
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from rotator.core import DEFAULTS, D, initial_state, step, upgrade_settings, validate
from rotator.__main__ import demo_snapshots
from rotator.evaluation import evaluate
from rotator.operations import manual_order
from rotator.reporting import build_report
from rotator.storage import connect, load, effective_config
from rotator.control_panel import slider_value, slider_text

NOW=1800000000.0

class ProfitTests(unittest.TestCase):
    def setUp(self):
        self.c=copy.deepcopy(DEFAULTS)
        self.s=demo_snapshots(NOW)
        self.state=initial_state(self.c)

    def test_dollar_target_rejects_entry_without_mutating_state(self):
        self.c['target_profit_usd']='100'
        report=evaluate(self.state,self.s,self.c,NOW)
        self.assertIsNone(report['chosen'])
        self.assertTrue(any(c['label']=='Entry profit scenario' and not c['passed'] for c in report['best']['checks']))
        self.assertFalse(self.state['positions'])

    def test_same_bar_can_be_reconsidered_after_ten_seconds(self):
        self.c['fee_rate']='.001'
        first=step(self.state,self.s,self.c,NOW)
        self.assertEqual(first[0]['kind'],'paper_fill')
        self.assertEqual(step(self.state,self.s,self.c,NOW+9)[0]['kind'],'skip')
        # A premature check does not postpone the next eligible interval.
        later={s:replace(v,observed_at=NOW+10) for s,v in self.s.items()}
        second=step(self.state,later,self.c,NOW+10)
        self.assertEqual(second[0]['kind'],'paper_fill')
        self.assertEqual(second[0]['decision_context']['evaluated_at'],NOW+10)

    def test_context_records_actual_settings_and_checks(self):
        event=step(self.state,self.s,self.c,NOW)[0]
        ctx=event['decision_context']
        self.assertEqual(ctx['settings']['target_profit_usd'],'0.01')
        self.assertTrue(all(c['passed'] for c in ctx['checks']))
        self.assertEqual(len(ctx['signals']),5)
        self.assertIn('bid',ctx['quotes']['BTC/USD'])

    def test_invalid_profit_and_poll_settings(self):
        for value in ('0','-1','NaN','Infinity'):
            with self.assertRaises(ValueError):
                validate({**self.c,'target_profit_usd':value})
        with self.assertRaises(ValueError):
            validate({**self.c,'poll_seconds':9})

    def test_upgrade_preserves_custom_cooldown(self):
        self.assertEqual(upgrade_settings(dict(settings_version=2,poll_seconds=300,cooldown_seconds=600))['cooldown_seconds'],600)
        self.assertEqual(upgrade_settings(dict(settings_version=2,poll_seconds=300,cooldown_seconds=14400))['cooldown_seconds'],10)
        self.assertEqual(slider_value('target_profit_usd','.01'),.01)
        self.assertEqual(slider_text('target_profit_usd',.01),'$0.01')
        self.assertEqual(slider_value('cooldown_seconds',10),10)

    def test_export_consistent_fresh_and_legacy_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'paper.db'
            db=connect(path)
            try:
                load(db,self.c)
                manual_order(path,self.c,'BTC/USD','buy','2',execute=True,snapshots=self.s,now=NOW)
                with db:
                    db.execute('INSERT INTO events(time,value) VALUES (?,?)',(NOW,json.dumps(dict(kind='paper_fill',side='buy'))))
                text=build_report(db,self.c,self.s,NOW)
                data=json.loads(text.split('\n\n',1)[1])
                self.assertEqual(len(data['history']),2)
                self.assertTrue(data['history'][0]['decision_context']['automatic_checks_bypassed'])
                self.assertIn('Unavailable',data['history'][1]['decision_context'])
                self.assertIn('unrealized_pnl',data['account']['positions']['BTC/USD'])
                self.assertEqual(data['mode'],'PAPER SIMULATION')
                stale=json.loads(build_report(db,self.c,self.s,NOW+61).split('\n\n',1)[1])
                self.assertEqual(stale['current_evaluation']['status'],'unavailable')
                self.assertIn('stale quote',stale['current_evaluation']['error'])
            finally:
                db.close()

    def test_legacy_saved_default_cooldown_migrates(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'p.db')
            with db:
                db.execute('INSERT INTO settings VALUES (1,?)',(json.dumps(dict(cooldown_seconds=14400)),))
            self.assertEqual(effective_config(db,self.c)['cooldown_seconds'],10)
            db.close()

    def test_diagnostics_identify_entry_vs_rotation_and_real_blockers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'p.db'
            db=connect(path)
            try:
                load(db,self.c)
                manual_order(path,self.c,'BTC/USD','buy','2',execute=True,snapshots=self.s,now=NOW)
                with db:
                    db.execute('UPDATE flags SET paused=1')
                    db.execute('INSERT INTO events(time,value) VALUES (?,?)',(NOW,json.dumps(dict(kind='skip',reason='Trade cooldown active'))))
                document=json.loads(build_report(db,self.c,self.s,NOW,running=False,pending_settings={'entry_return':'.02'},selected_route='Buy ETH/USD').split('\n\n',1)[1])
                self.assertEqual(document['runtime']['runner_status'],'stopped')
                self.assertTrue(document['runtime']['paused'])
                self.assertEqual(document['runtime']['cooldown_remaining_seconds'],10)
                self.assertEqual(document['runtime']['unsaved_slider_preview'],{'entry_return':'.02'})
                candidates=document['current_evaluation']['candidates']
                self.assertEqual({c['route_type'] for c in candidates},{'rotation','new_entry'})
                self.assertTrue(all(any(check['label']=='Automatic trader' for check in c['failed_checks']) for c in candidates))
                self.assertIsNone(document['current_evaluation']['selected_automatic_route'])
                self.assertIn('Hypothetical',next(c for c in candidates if c['route_type']=='new_entry')['profit_meaning'])
                self.assertIn('estimated_full_exit_net_pnl',document['account']['positions']['BTC/USD'])
                self.assertEqual(document['recent_runner_events'][0]['reason'],'Trade cooldown active')
                self.assertIn('signals',document['market_data']['BTC/USD'])
            finally:
                db.close()

    def test_minimum_rotation_resize_and_opt_out(self):
        from rotator.evaluation import rotation_quantity
        source=self.s['LTC/USD']
        source=replace(source,market=replace(source.market,minimum_quantity=D('.08')))
        target=self.s['BTC/USD']
        holding=dict(quantity='.18',cost='8')
        amount=rotation_quantity(holding,source,target,self.c)
        self.assertGreaterEqual(amount,D('.08'))
        self.assertLessEqual(amount,D('.18'))
        self.assertEqual(rotation_quantity(holding,source,target,{**self.c,'resize_minimum_orders':False}),D('.045'))

    def test_resize_also_accounts_for_destination_minimum(self):
        from rotator.evaluation import rotation_quantity
        source=self.s['LTC/USD']
        target=self.s['BTC/USD']
        target=replace(target,market=replace(target.market,minimum_cost=D('5')))
        amount=rotation_quantity(dict(quantity='.18'),source,target,self.c)
        proceeds=amount*source.bid*(1-D(self.c['slippage_rate']))*(1-D(self.c['fee_rate']))
        self.assertGreaterEqual(proceeds,D('5')*(1+D(self.c['fee_rate'])))
        self.assertLessEqual(amount,D('.18'))

    def test_resize_never_invents_holdings(self):
        from rotator.evaluation import rotation_quantity
        target=self.s['BTC/USD']
        target=replace(target,market=replace(target.market,minimum_cost=D('100')))
        self.assertEqual(rotation_quantity(dict(quantity='.01'),self.s['LTC/USD'],target,self.c),D('.01'))

    def test_horizon_changes_entry_eligibility_and_records_scenario(self):
        short={**self.c,'profit_horizon_seconds':1}
        long={**self.c,'profit_horizon_seconds':86400}
        a=evaluate(self.state,self.s,short,NOW)
        b=evaluate(self.state,self.s,long,NOW)
        self.assertIsNone(a['chosen'])
        self.assertIsNotNone(b['chosen'])
        first=a['candidates'][0]['profit_scenario']
        self.assertEqual(first['horizon_seconds'],1)
        self.assertLess(D(first['net_profit_usd']),D(0))
        self.assertGreater(D(b['candidates'][0]['profit_scenario']['net_profit_usd']),D('.01'))
        self.assertEqual(self.state['cash'],'20')

    def test_horizon_default_preserves_previous_hour_scenario(self):
        from rotator.evaluation import entry_scenario
        event=step(self.state,self.s,self.c,NOW)[0]
        snap=self.s[event['symbol']]
        from rotator.core import signal
        sig=signal(snap)
        details=entry_scenario(snap,sig.recent,event,self.c)
        self.assertEqual(D(details['assumed_horizon_return']),sig.recent)
        for value in (0,86401,1.5,True):
            with self.assertRaises(ValueError):
                validate({**self.c,'profit_horizon_seconds':value})

    def test_horizon_persists_with_other_thresholds(self):
        from rotator.storage import save_thresholds,THRESHOLD_KEYS
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'p.db')
            try:
                values={k:self.c[k] for k in THRESHOLD_KEYS}
                values['profit_horizon_seconds']=7200
                save_thresholds(db,self.c,values)
                self.assertEqual(effective_config(db,self.c)['profit_horizon_seconds'],7200)
            finally:
                db.close()
