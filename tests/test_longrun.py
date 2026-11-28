import copy
from dataclasses import replace
from decimal import Decimal as D
import gzip
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from rotator.core import DEFAULTS,initial_state,fill,step
from rotator.evaluation import evaluate,public_report
from rotator.policy import reentry_status,buy_budget
from rotator.storage import connect,load,commit,effective_config,save_thresholds,THRESHOLD_KEYS
from rotator.__main__ import demo_snapshots
from rotator.experiments import create,activate,active_paths,copy_market_history
from rotator.performance import record_valuation,series,period_results,meta,set_meta
from rotator.maintenance import archive,backup,archived_rows
from rotator.telemetry import record,remember_bars,market_record,export_bundle
from rotator.operations import manual_order
from rotator.exporting import parse_bound

NOW=1800000000.

class LongRunTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/'paper.sqlite3';self.db=connect(self.path);self.addCleanup(self.db.close)
        self.c=copy.deepcopy(DEFAULTS);self.state=load(self.db,self.c);self.snapshots=demo_snapshots(NOW)

    def test_partial_sale_that_creates_dust_is_rejected_without_mutation(self):
        snap=self.snapshots['BTC/USD'];snap=replace(snap,market=replace(snap.market,minimum_quantity=D('.08')))
        state=initial_state(self.c);state['positions']['BTC/USD']=dict(quantity='.18',cost='18')
        before=copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError,'dust'):
            fill(state,snap,'sell',D('.12'),{**self.c,'_snapshots':self.snapshots,'_exit':True,'_now':NOW})
        self.assertEqual(state,before)
        event=fill(state,snap,'sell',D('.18'),{**self.c,'_snapshots':self.snapshots,'_exit':True,'_now':NOW})
        self.assertEqual(event['quantity'],'0.180000')
        self.assertNotIn('BTC/USD',state['positions'])

    def test_manual_full_sale_preview_and_execution(self):
        manual_order(self.path,self.c,'BTC/USD','buy','3',execute=True,snapshots=self.snapshots,now=NOW)
        before=load(self.db,self.c)
        preview=manual_order(self.path,self.c,'BTC/USD','sell','0',sell_all=True,snapshots=self.snapshots,now=NOW+1)
        self.assertFalse(preview['executed']);self.assertEqual(load(self.db,self.c),before)
        result=manual_order(self.path,self.c,'BTC/USD','sell','0',sell_all=True,execute=True,snapshots=self.snapshots,now=NOW+1)
        self.assertTrue(result['executed']);self.assertNotIn('BTC/USD',load(self.db,self.c)['positions'])
        self.assertIn('BTC/USD',load(self.db,self.c)['reentry'])

    def test_reentry_requires_delay_reset_and_later_qualifying_bar(self):
        state=dict(reentry={'BTC/USD':dict(time=NOW,bar=1000)})
        self.assertFalse(reentry_status(state,'BTC/USD',1060,NOW+500,True,self.c)[0])
        self.assertFalse(reentry_status(state,'BTC/USD',1060,NOW+500,False,self.c)[0])
        self.assertFalse(reentry_status(state,'BTC/USD',1060,NOW+501,True,self.c)[0])
        self.assertTrue(reentry_status(state,'BTC/USD',1120,NOW+502,True,self.c)[0])
        self.assertFalse(reentry_status(state,'BTC/USD',1120,NOW-1,True,self.c)[0])

    def test_automatic_sell_cannot_immediately_rebuy_same_coin(self):
        state=copy.deepcopy(self.state);state['positions']['BTC/USD']=dict(quantity='.05',cost='1',opened_at=NOW-10)
        event=step(state,self.snapshots,self.c,NOW)[0];self.assertEqual(event['side'],'sell')
        s={key:replace(v,observed_at=NOW+30) for key,v in self.snapshots.items()}
        report=evaluate(state,s,self.c,NOW+30)
        btc=next(c for c in report['candidates'] if c['label']=='Buy BTC/USD')
        self.assertFalse(btc['ready'])
        self.assertTrue(any(c['label']=='Same-coin re-entry' and not c['passed'] for c in btc['checks']))
        commit(self.db,state,[event]);restored=load(self.db,self.c)
        self.assertEqual(restored['reentry'],state['reentry'])

    def test_stronger_eligible_candidate_beats_alphabetical_order(self):
        snap=self.snapshots['SOL/USD'];end=snap.candles[-1][0]
        rows=tuple((end-(48-i)*300,D(100)*D('1.005')**i) for i in range(49))
        self.snapshots['SOL/USD']=replace(snap,candles=rows,bid=rows[-1][1],ask=rows[-1][1]*D('1.0001'))
        report=evaluate(self.state,self.snapshots,self.c,NOW)
        self.assertEqual(report['best']['label'],'Buy SOL/USD')
        self.assertIn('Not a profit forecast',report['best']['ranking']['method'])

    def test_legacy_fraction_maps_to_honest_integer_and_persists(self):
        with self.db:self.db.execute('INSERT INTO settings VALUES (1,?)',(json.dumps(dict(entry_score_min='.18')),))
        self.assertEqual(effective_config(self.db,self.c)['required_conditions'],1)
        values={key:self.c[key] for key in THRESHOLD_KEYS};values['required_conditions']=3
        save_thresholds(self.db,self.c,values)
        self.assertEqual(effective_config(self.db,self.c)['required_conditions'],3)

    def test_fractional_buy_sizing_is_capped_by_absolute_limit(self):
        c={**self.c,'entry_sizing_fraction':'.1','max_order_usd':'8','cash_reserve_usd':'.1'}
        self.assertEqual(buy_budget(self.state,self.snapshots,c),D(2))
        richer={**self.state,'cash':'100'}
        self.assertEqual(buy_budget(richer,self.snapshots,c),D(8))

    def test_new_experiment_resets_only_account_and_can_reopen_old(self):
        remember_bars(self.db,self.snapshots,self.c)
        manual_order(self.path,self.c,'BTC/USD','buy','3',execute=True,snapshots=self.snapshots,now=NOW)
        old=load(self.db,self.c)
        item=create(self.root,self.c,'100','5','Larger test',self.db)
        self.assertEqual(load(self.db,self.c),old)
        new=connect(Path(item['db']))
        try:
            cfg=json.loads(Path(item['config']).read_text());state=load(new,cfg)
            self.assertEqual(D(state['cash']),D(100));self.assertEqual(state['positions'],{})
            self.assertEqual(state['fees'],'0');self.assertFalse(state['halted'])
            self.assertNotEqual(state['experiment_id'],old['experiment_id'])
            self.assertEqual(new.execute('SELECT count(*) FROM events').fetchone()[0],0)
            self.assertGreater(new.execute('SELECT count(*) FROM bars').fetchone()[0],0)
            self.assertEqual(meta(new,'experiment')['name'],'Larger test')
        finally:new.close()
        activate(self.root,item)
        self.assertEqual(active_paths(self.root,self.root/'old.json',self.path),(Path(item['config']),Path(item['db'])))
        activate(self.root,dict(id='legacy',config=str(Path(item['config'])),db=str(self.path)))
        self.assertEqual(active_paths(self.root,'ignored','ignored')[1],self.path)

    def test_bad_starting_budget_does_not_create_experiment(self):
        with self.assertRaises(ValueError):create(self.root,self.c,'1','4','Invalid',self.db)
        self.assertFalse((self.root/'experiments').exists())

    def test_stop_race_blocks_commit(self):
        trial=copy.deepcopy(self.state);events=step(trial,self.snapshots,self.c,NOW)
        with self.db:self.db.execute('UPDATE flags SET stop_requested=1')
        result=commit(self.db,trial,events,audit=dict(time=NOW,before=self.state))
        self.assertIn('Stop requested',result[0]['reason'])
        self.assertEqual(load(self.db,self.c)['cash'],self.state['cash'])

    def test_performance_arithmetic_and_bounded_extrema_queries(self):
        with self.db:self.db.execute('DELETE FROM valuations')
        for i,value in enumerate(('20','19','21','20.5')):
            state={**self.state,'equity':value,'cash':value,'realized_pnl':str(D(value)-20),'fees':'.1'}
            with self.db:record_valuation(self.db,state,NOW-200+i*60,'test')
        rows=series(self.db,0,NOW,buckets=1)
        self.assertEqual({r['equity'] for r in rows},{'20','19','21','20.5'})
        self.assertEqual(period_results(self.db,'20',NOW)['all']['net_usd'],'0.5')
        self.assertTrue(period_results(self.db,'20',NOW)['day']['partial_coverage'])

    def test_archive_retains_ids_references_and_lossless_export(self):
        for i in range(4):
            with self.db:record(self.db,dict(time=NOW+i,before=self.state,settings=self.c,result=dict(candidates=[])))
        path=archive(self.db,self.path,NOW)
        self.assertTrue(path.is_file())
        self.assertEqual(self.db.execute('SELECT count(*) FROM evaluations').fetchone()[0],1)
        self.assertEqual(len(list(archived_rows(self.db,'evaluations'))),3)
        with self.db:new=record(self.db,dict(time=NOW+4,before=self.state,settings=self.c))
        self.assertEqual(new,5)
        exported=export_bundle(self.db,self.root/'export','report')
        objects={};evaluations=[]
        for file in exported.glob('objects-*.jsonl'):
            for line in file.read_text().splitlines():
                row=json.loads(line);objects[row['id']]=row['value']
        for file in exported.glob('evaluations-*.jsonl'):evaluations.extend(json.loads(line) for line in file.read_text().splitlines())
        self.assertEqual(len(evaluations),5)
        self.assertTrue(all(row['value']['before']['$ref'] in objects for row in evaluations))
        self.assertEqual(len(objects),len([line for file in exported.glob('objects-*.jsonl') for line in file.read_text().splitlines()]))

    def test_selected_export_includes_linked_evaluation_before_boundary(self):
        with self.db:
            key=record(self.db,dict(time=NOW-1,settings=self.c))
            self.db.execute('INSERT INTO events(time,value) VALUES (?,?)',(NOW+1,json.dumps(dict(kind='skip',evaluation_id=key))))
        root=export_bundle(self.db,self.root/'range','report',start=NOW,end=NOW+2)
        rows=[json.loads(line) for file in root.glob('evaluations-*.jsonl') for line in file.read_text().splitlines()]
        self.assertEqual([r['id'] for r in rows],[key])

    def test_backup_verifies_and_preserves_account(self):
        file=backup(self.db,self.path,NOW)
        other=sqlite3.connect(file)
        try:
            self.assertEqual(other.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertEqual(json.loads(other.execute('SELECT value FROM state').fetchone()[0])['cash'],self.state['cash'])
        finally:other.close()

    def test_custom_utc_date_includes_whole_end_day(self):
        start=parse_bound('2026-11-27');end=parse_bound('2026-11-27',True)
        self.assertAlmostEqual(end-start,86400-0.000001,places=5)
        self.assertIsNone(parse_bound(''))
        with self.assertRaises(ValueError):parse_bound('not a date')

    def test_old_account_gets_persistent_reentry_migration(self):
        old=copy.deepcopy(self.state);old.pop('policy_version',None);old.pop('reentry',None)
        with self.db:
            self.db.execute('UPDATE state SET value=?',(json.dumps(old),))
            self.db.execute('INSERT INTO events(time,value) VALUES (?,?)',(NOW-100,json.dumps(dict(kind='paper_fill',symbol='BTC/USD',side='sell'))))
        migrated=load(self.db,self.c)
        self.assertEqual(migrated['reentry']['BTC/USD']['time'],NOW-100)
        self.assertEqual(json.loads(self.db.execute('SELECT value FROM state').fetchone()[0])['policy_version'],1)

    def test_archive_corruption_is_detected_without_deleting_primary_history(self):
        for i in range(3):
            with self.db:record(self.db,dict(time=NOW+i,before=self.state))
        path=archive(self.db,self.path,NOW)
        path.write_bytes(b'invalid archive')
        with self.assertRaisesRegex(ValueError,'checksum'):
            list(archived_rows(self.db,'evaluations'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM evaluations').fetchone()[0],1)

    def test_disabled_holding_deadline_does_not_force_loss_exit(self):
        snap=self.snapshots['BTC/USD'];net=D('.05')*snap.bid*(1-D(self.c['slippage_rate']))*(1-D(self.c['fee_rate']))
        state=copy.deepcopy(self.state);state['positions']['BTC/USD']=dict(quantity='.05',cost=str(net+D('.001')),opened_at=NOW-100000)
        report=evaluate(state,self.snapshots,{**self.c,'time_exit_enabled':False},NOW)
        candidate=next(c for c in report['candidates'] if c['label']=='Sell BTC/USD → USD')
        self.assertFalse(candidate['ready'])

    def test_background_supervisor_restarts_failed_worker_and_respects_stop_intent(self):
        with self.db:set_meta(self.db,'desired_run',True)
        marker=self.root/'worker-count';script=self.root/'worker.py'
        script.write_text('''import sqlite3,json
from pathlib import Path
p=Path(%r)
n=int(p.read_text())+1 if p.exists() else 1
p.write_text(str(n))
if n>=2:
 d=sqlite3.connect(%r)
 with d:d.execute("INSERT INTO metadata VALUES ('desired_run','false') ON CONFLICT(key) DO UPDATE SET value='false'")
 d.close()
raise SystemExit(2)
'''%(str(marker),str(self.path)))
        code='from rotator.supervisor import supervise; supervise(%r,worker_command=%r)'%(str(self.path),[sys.executable,str(script)])
        result=subprocess.run([sys.executable,'-c',code],cwd=Path(__file__).resolve().parent.parent,timeout=20,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(marker.read_text(),'2')

    def test_controlled_replay_reduces_deadline_repurchase_fee_churn(self):
        c={**self.c,'symbols':['BTC/USD'],'required_conditions':2,'entry_return':'.001','cash_reserve_usd':'.1','profit_horizon_seconds':600,'daily_loss_usd':'100','max_drawdown_fraction':'.99','stop_loss_fraction':'.03','target_profit_usd':'1'}
        original=self.snapshots['BTC/USD']
        def replay(ignore_reentry):
            state=initial_state(c);buys=0
            for i in range(180):
                now=NOW+i*60;end=int(now//60)*60-60
                rows=tuple((end-(120-j)*60,D(100)*(D('1.0001')**(i-120+j))) for j in range(121))
                snap=replace(original,bar_seconds=60,candles=rows,bid=rows[-1][1],ask=rows[-1][1]*D('1.0001'),observed_at=now)
                if ignore_reentry:state.pop('reentry',None)
                events=step(state,{'BTC/USD':snap},c,now)
                buys+=sum(e.get('side')=='buy' for e in events)
            return buys,D(state['fees'])
        protected=replay(False);comparison=replay(True)
        self.assertEqual(protected[0],1)
        self.assertGreater(comparison[0],protected[0])
        self.assertGreater(comparison[1],protected[1])

    def test_valuation_high_water_survives_pause_and_restart(self):
        raised={**self.state,'equity':'25','cash':'25'}
        with self.db:record_valuation(self.db,raised,NOW,'test')
        loaded=load(self.db,self.c)
        self.assertEqual(loaded['high_water'],'25')
        # The observation does not create cash/deposits or change the account identity.
        self.assertEqual(loaded['cash'],'20')

    def test_clock_rollback_blocks_orders_and_preserves_state(self):
        state=copy.deepcopy(self.state);state['last_evaluation']=NOW+100
        before=copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError,'Clock moved backward'):
            evaluate(state,self.snapshots,self.c,NOW)
        self.assertEqual(state,before)

    def test_performance_history_marks_missing_observation_gaps(self):
        with self.db:self.db.execute('DELETE FROM valuations')
        for stamp in (NOW-600,NOW-590,NOW):
            with self.db:record_valuation(self.db,self.state,stamp,'test')
        rows=series(self.db,0,NOW)
        self.assertTrue(rows[-1]['gap_before'])

    def test_old_committed_audits_recover_only_known_valuation_history(self):
        state=copy.deepcopy(self.state)
        state.update(cash='11.9',equity='19.9',valued_at=NOW,positions={'BTC/USD':dict(quantity='.08',cost='8.1',opened_at=NOW)})
        with self.db:
            record(self.db,dict(time=NOW,committed=True,after=state))
            self.db.execute('UPDATE state SET value=?',(json.dumps(state),))
            self.db.execute('DELETE FROM valuations')
            self.db.execute("DELETE FROM metadata WHERE key='performance_initialized'")
        loaded=load(self.db,self.c)
        self.assertEqual(loaded['equity'],'19.9')
        rows=self.db.execute('SELECT time,equity,source FROM valuations').fetchall()
        self.assertEqual(rows,[(NOW,'19.9','audit_recovery')])
        self.assertEqual(meta(self.db,'performance_initialized')['recovered_records'],1)
