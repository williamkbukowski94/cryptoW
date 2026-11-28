import copy
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch,Mock
import xml.etree.ElementTree as ET
from rotator.core import DEFAULTS
from rotator.storage import connect,load
from rotator.performance import set_meta,meta
from rotator.reset_account import authorize_reset,prepare_reset,ACTION
from rotator.__main__ import demo_snapshots
from rotator.telemetry import remember_bars

class ResetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'paper.sqlite3'
        self.db=connect(self.path);self.addCleanup(self.db.close)
        self.config=copy.deepcopy(DEFAULTS);self.state=load(self.db,self.config)

    def stop(self):
        with self.db:self.db.execute('UPDATE flags SET stop_requested=1 WHERE id=1')

    def test_reset_clean_account_and_preserves_original_and_market_data(self):
        old=copy.deepcopy(self.state)
        old.update(cash='11.9',fees='.1',realized_pnl='-.2',halted=True,
                   reentry={'BTC/USD':{'time':1800000000,'bar':1799999940}})
        old['positions']={'BTC/USD':{'quantity':'.08','cost':'8.1','opened_at':1800000000}}
        with self.db:
            self.db.execute('UPDATE state SET value=?',(json.dumps(old),))
            self.db.execute('INSERT INTO events(time,value) VALUES (?,?)',(1800000000,json.dumps({'kind':'paper_fill'})))
            set_meta(self.db,'desired_run',False)
            set_meta(self.db,'background_runner',True)
            set_meta(self.db,'observed_high_water','99')
        remember_bars(self.db,demo_snapshots(1800000000),self.config)
        self.stop();result=prepare_reset(self.path,self.config,'30','.1')
        self.assertTrue(Path(result['backup']).is_file())
        self.assertEqual(json.loads(self.db.execute('SELECT value FROM state').fetchone()[0]),old)
        fresh=connect(Path(result['target']['db']))
        try:
            state=load(fresh,{**self.config,'initial_usd':'30','cash_reserve_usd':'.1'})
            self.assertEqual(state['cash'],'30');self.assertEqual(state['fees'],'0')
            self.assertEqual(state['positions'],{});self.assertFalse(state['halted'])
            self.assertFalse(state.get('reentry'))
            self.assertEqual(fresh.execute('SELECT count(*) FROM events').fetchone()[0],0)
            self.assertEqual(fresh.execute('SELECT count(*) FROM evaluations').fetchone()[0],0)
            self.assertGreater(fresh.execute('SELECT count(*) FROM bars').fetchone()[0],0)
            self.assertFalse(meta(fresh,'desired_run',False))
            self.assertNotEqual(state['experiment_id'],old['experiment_id'])
        finally:fresh.close()

    def test_running_or_unstopped_account_is_not_reset(self):
        with self.assertRaisesRegex(RuntimeError,'Stop the runner'):prepare_reset(self.path,self.config,'20','.1')
        self.stop()
        with open(str(self.path)+'.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeError,'still active'):prepare_reset(self.path,self.config,'20','.1')
        self.assertFalse((self.path.parent/'experiments').exists())

    def test_invalid_balance_does_not_create_account(self):
        self.stop()
        with self.assertRaises(ValueError):prepare_reset(self.path,self.config,'0','.1')
        self.assertFalse((self.path.parent/'backups').exists())

    def test_authentication_uses_system_process_identity_no_password_input(self):
        with patch('rotator.reset_account.os.geteuid',return_value=1000),patch.dict(os.environ,{},clear=True),patch('rotator.reset_account.Path.is_file',return_value=True),patch('rotator.reset_account.subprocess.run',return_value=Mock(returncode=0)) as run:
            authorize_reset()
        args=run.call_args.args[0]
        self.assertEqual(args[0],'/usr/bin/pkcheck')
        self.assertEqual(args[args.index('--action-id')+1],ACTION)
        identity=args[args.index('--process')+1].split(',')
        self.assertEqual(len(identity),3);self.assertEqual(identity[0],str(os.getpid()))
        self.assertIn('--allow-user-interaction',args)
        self.assertEqual(run.call_args.kwargs['stdin'],subprocess.DEVNULL)
        self.assertNotIn('input',run.call_args.kwargs)

    def test_denied_missing_or_timeout_authentication_fails_closed(self):
        with patch('rotator.reset_account.os.geteuid',return_value=1000),patch.dict(os.environ,{},clear=True):
            with patch('rotator.reset_account.Path.is_file',return_value=False):
                with self.assertRaisesRegex(RuntimeError,'requires the installed'):authorize_reset()
            with patch('rotator.reset_account.Path.is_file',return_value=True):
                with patch('rotator.reset_account.subprocess.run',return_value=Mock(returncode=3)):
                    with self.assertRaisesRegex(RuntimeError,'cancelled'):authorize_reset()
                with patch('rotator.reset_account.subprocess.run',side_effect=subprocess.TimeoutExpired('pkcheck',180)):
                    with self.assertRaisesRegex(RuntimeError,'timed out'):authorize_reset()

    def test_policy_authenticates_self_every_time_and_never_authorizes_inactive(self):
        policy=ET.parse(Path(__file__).resolve().parent.parent/'packaging/linux'/f'{ACTION}.policy')
        action=policy.getroot().find('action')
        self.assertEqual(action.attrib['id'],ACTION)
        defaults=action.find('defaults')
        self.assertEqual(defaults.findtext('allow_active'),'auth_self')
        self.assertEqual(defaults.findtext('allow_inactive'),'no')
        self.assertEqual(defaults.findtext('allow_any'),'no')
