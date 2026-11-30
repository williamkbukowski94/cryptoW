import copy
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch
from rotator.core import DEFAULTS,D,MAX_HOLD_SECONDS,validate,initial_state,step
from rotator.__main__ import demo_snapshots
from rotator.storage import connect,load,effective_config
from rotator.performance import meta,set_meta
from rotator.tuning import candidates,new_epoch,assessment,tick,set_enabled,TUNABLE,DAY
from rotator.evaluation import evaluate
from rotator.telemetry import remember_bars

NOW=1800000000.

class TuningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=connect(Path(self.tmp.name)/'paper.db');self.addCleanup(self.db.close)
        self.c=copy.deepcopy(DEFAULTS);self.state=load(self.db,self.c)
        self.snaps=demo_snapshots(NOW)

    def test_candidate_changes_only_bounded_entry_thresholds(self):
        for name,c in candidates(self.c).items():
            validate(c)
            changed={k for k in c if c[k]!=self.c[k]}
            self.assertLessEqual(changed,set(TUNABLE))
        self.assertEqual(len(candidates(self.c)),3)
        self.assertEqual(list(candidates({**self.c,'entry_return':'.5'})),['baseline'])

    def test_disabled_no_evaluations_and_enabled_never_trades_actual_account(self):
        tick(self.db,self.c,self.state,self.snaps,NOW)
        self.assertEqual(self.db.execute('SELECT count(*) FROM evaluations').fetchone()[0],0)
        set_enabled(self.db,True)
        tick(self.db,self.c,self.state,self.snaps,NOW)
        first=meta(self.db,'tuning_epoch');self.assertEqual(first['start'],NOW)
        tick(self.db,self.c,self.state,self.snaps,NOW+10)
        self.assertEqual(load(self.db,self.c),self.state)
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE json_extract(value,'$.kind')='paper_fill'").fetchone()[0],0)
        self.assertEqual(meta(self.db,'tuning_epoch')['start'],NOW)
        self.assertEqual(meta(self.db,'tuning_status')['decision']['chosen'],None)
        self.assertEqual(self.db.execute('SELECT count(*) FROM evaluations').fetchone()[0],2)

    def test_pause_stop_and_disable_prevent_tuning_changes(self):
        set_enabled(self.db,True)
        for flag in ('paused','stop_requested'):
            with self.db:self.db.execute(f'UPDATE flags SET {flag}=1')
            tick(self.db,self.c,self.state,self.snaps,NOW)
            self.assertIsNone(meta(self.db,'tuning_epoch'))
            with self.db:self.db.execute(f'UPDATE flags SET {flag}=0')
        set_enabled(self.db,False);tick(self.db,self.c,self.state,self.snaps,NOW)
        self.assertIsNone(meta(self.db,'tuning_epoch'))

    def winning_epoch(self):
        epoch=new_epoch(self.state,self.c,self.snaps,NOW-3*DAY,'test fixture')
        epoch['last']=NOW-10;epoch['block']=3
        base=epoch['portfolios']['baseline'];base.update(sales=12,max_drawdown='.02',closed_blocks=['-.1']*3)
        strict=epoch['portfolios']['stricter'];strict.update(sales=12,closed_blocks=['.1']*3,value='21',peak='21')
        strict['state']['cash']='21' # Constructed counterfactual, not claimed market performance.
        return epoch

    def test_promotion_requires_duration_sales_absolute_gain_control_daily_consistency_and_drawdown(self):
        epoch=self.winning_epoch();self.assertEqual(assessment(epoch,NOW)['chosen'],'stricter')
        changes=[('sales',2),('value','19'),('closed_blocks',['-.2']*3),('max_drawdown','.2')]
        for key,value in changes:
            bad=copy.deepcopy(epoch);bad['portfolios']['stricter'][key]=value
            self.assertIsNone(assessment(bad,NOW)['chosen'],key)
        short=copy.deepcopy(epoch);short['start']=NOW-2*DAY
        self.assertIsNone(assessment(short,NOW)['chosen'])
        weeks=copy.deepcopy(epoch);weeks['portfolios']['baseline']['config']['profit_horizon_seconds']=MAX_HOLD_SECONDS
        result=assessment(weeks,NOW)
        self.assertEqual(result['minimum_elapsed_seconds'],56*DAY)
        self.assertIsNone(result['chosen'])

    def test_valid_promotion_updates_only_entry_settings_atomically_and_journals_evidence(self):
        set_enabled(self.db,True);epoch=self.winning_epoch()
        with self.db:set_meta(self.db,'tuning_epoch',epoch)
        tick(self.db,self.c,self.state,self.snaps,NOW)
        after=effective_config(self.db,self.c)
        self.assertEqual(after['entry_return'],epoch['portfolios']['stricter']['config']['entry_return'])
        self.assertLessEqual({k for k in self.c if after[k]!=self.c[k]},set(TUNABLE))
        self.assertEqual(load(self.db,self.c),self.state)
        self.assertIsNone(meta(self.db,'tuning_epoch'))
        event=json.loads(self.db.execute('SELECT value FROM events ORDER BY id DESC LIMIT 1').fetchone()[0])
        self.assertEqual(event['source'],'auto_tuner');self.assertIn('evidence',event)

    def test_account_risk_halt_blocks_an_otherwise_eligible_promotion(self):
        set_enabled(self.db,True)
        with self.db:set_meta(self.db,'tuning_epoch',self.winning_epoch())
        blocked={**self.state,'halted':True}
        tick(self.db,self.c,blocked,self.snaps,NOW)
        self.assertEqual(effective_config(self.db,self.c),self.c)
        self.assertTrue(meta(self.db,'tuning_status')['decision']['promotion_blocked_by_account_halt'])
        self.assertIsNone(meta(self.db,'tuning_status')['decision']['chosen'])

    def test_gap_clock_or_manual_settings_restart_comparison(self):
        set_enabled(self.db,True);tick(self.db,self.c,self.state,self.snaps,NOW)
        tick(self.db,self.c,self.state,demo_snapshots(NOW+400),NOW+400)
        self.assertEqual(meta(self.db,'tuning_epoch')['start'],NOW+400)
        tick(self.db,self.c,self.state,self.snaps,NOW)
        self.assertEqual(meta(self.db,'tuning_epoch')['start'],NOW)
        with self.db:self.db.execute('INSERT INTO settings VALUES (1,?)',(json.dumps({'entry_return':'.02'}),))
        tick(self.db,self.c,self.state,self.snaps,NOW+10)
        self.assertIn('settings changed',meta(self.db,'tuning_status')['reason'])

    def test_shadow_without_diagnostics_keeps_same_execution_policy(self):
        a=copy.deepcopy(self.state);b=copy.deepcopy(self.state)
        one=evaluate(a,self.snaps,self.c,NOW)
        two=evaluate(b,self.snaps,self.c,NOW,diagnostics=False)
        self.assertEqual(one['best']['label'],two['best']['label'])
        step(a,self.snaps,self.c,NOW,one);step(b,self.snaps,self.c,NOW,two)
        self.assertEqual(a,b)

    def test_four_week_holding_and_bounded_inputs_keep_stored_bars(self):
        c={**self.c,'profit_horizon_seconds':MAX_HOLD_SECONDS};validate(c)
        with self.assertRaises(ValueError):validate({**c,'profit_horizon_seconds':MAX_HOLD_SECONDS+1})
        data=remember_bars(self.db,self.snaps,c)
        self.assertEqual(data['BTC/USD'].history_limit,43200)
        self.assertEqual(self.db.execute('SELECT count(*) FROM bars').fetchone()[0],sum(len(s.candles) for s in self.snaps.values()))
