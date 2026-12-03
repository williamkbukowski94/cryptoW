import copy
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
from rotator.network_control import is_offline,begin_shutdown,complete_shutdown,go_online,require_online,control_dir,registered,register_process,identity
from rotator.collector import Collector
from rotator.exchange import Kraken
from rotator.storage import connect,load,commit
from rotator.performance import meta,set_meta
from rotator.core import DEFAULTS

class NetworkControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        env={'XDG_CONFIG_HOME':str(self.root/'config'),'XDG_DATA_HOME':str(self.root/'data'),'XDG_CACHE_HOME':str(self.root/'cache'),'SNAP_USER_COMMON':''}
        self.env=patch.dict(os.environ,env);self.env.start();self.addCleanup(self.env.stop)
        self.path=self.root/'paper.db';self.db=connect(self.path);self.addCleanup(self.db.close)
        self.state=load(self.db,DEFAULTS)

    def offline(self):handle=begin_shutdown();handle.close()

    def test_persistent_latch_blocks_cached_and_transport_requests_until_explicit_enable(self):
        c=Collector(self.root/'cache.db');fetch=Mock(return_value=({'ok':True},12))
        c.get('Ticker',{},fetch)
        self.offline();self.assertTrue(is_offline())
        for client in (c,Collector(self.root/'cache.db')):
            with self.assertRaisesRegex(RuntimeError,'OFFLINE'):client.get('Ticker',{},fetch)
        with patch('rotator.exchange.urlopen') as url:
            with self.assertRaisesRegex(RuntimeError,'OFFLINE'):Kraken()._download('SystemStatus',{})
            url.assert_not_called()
        self.assertEqual(fetch.call_count,1)
        go_online();self.assertFalse(is_offline());c.get('Ticker',{},fetch)
        self.assertEqual(fetch.call_count,1)

    def test_waiting_collector_rechecks_latch_after_acquiring_lock(self):
        c=Collector(self.root/'cache.db');fetch=Mock();errors=[]
        with open(str(c.path)+'.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            started=threading.Event()
            def work():
                started.set()
                try:c.get('Depth',{},fetch)
                except Exception as exc:errors.append(str(exc))
            worker=threading.Thread(target=work);worker.start();started.wait(1);time.sleep(.05)
            self.offline();fcntl.flock(lock,fcntl.LOCK_UN)
            worker.join(3)
        self.assertFalse(worker.is_alive());fetch.assert_not_called();self.assertIn('OFFLINE',errors[0])

    def test_invalid_state_fails_closed_and_shutdown_cannot_be_reenabled_midflight(self):
        handle=begin_shutdown()
        try:
            with self.assertRaisesRegex(RuntimeError,'progress'):go_online()
        finally:handle.close()
        (control_dir()/'network-state.json').write_text('broken')
        self.assertTrue(is_offline())
        with self.assertRaises(RuntimeError):require_online()
        go_online();self.assertFalse(is_offline())

    def test_offline_blocks_inflight_commit_without_debiting_cash(self):
        changed=copy.deepcopy(self.state);changed['cash']='0'
        self.offline()
        events=commit(self.db,changed,[{'kind':'paper_fill'}],audit={'time':time.time(),'before':self.state})
        self.assertEqual(load(self.db,DEFAULTS),self.state)
        self.assertIn('offline',events[0]['reason'])
        row=json.loads(self.db.execute('SELECT value FROM evaluations ORDER BY id DESC LIMIT 1').fetchone()[0])
        self.assertFalse(row['committed'])

    def test_shutdown_stops_registered_workers_only_and_removes_login_startup(self):
        code="""import signal,time
from pathlib import Path
from rotator.network_control import register_process
register_process('run',%r)
signal.signal(signal.SIGTERM,signal.SIG_IGN)
Path(%r).write_text('ready')
while True:time.sleep(.1)
"""%(str(self.path),str(self.root/'ready'))
        def reap(process):
            if process.poll() is None:process.kill()
            process.wait(timeout=5)
        child=subprocess.Popen([sys.executable,'-c',code]);self.addCleanup(reap,child)
        other=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);self.addCleanup(reap,other)
        deadline=time.monotonic()+5
        while not (self.root/'ready').exists() and time.monotonic()<deadline:time.sleep(.02)
        self.assertTrue((self.root/'ready').exists())
        cleanup=register_process('gui',self.path);self.addCleanup(cleanup)
        login=control_dir().parent/'autostart'/'cryptow.desktop';login.parent.mkdir(parents=True);login.write_text('Exec=/usr/bin/cryptoW --autostart')
        with self.db:set_meta(self.db,'desired_run',True)
        complete_shutdown(begin_shutdown(),self.path)
        child.wait(timeout=5);self.assertEqual(child.returncode,-9)
        self.assertIsNone(other.poll());self.assertFalse(login.exists())
        self.assertEqual(self.db.execute('SELECT stop_requested FROM flags').fetchone()[0],1)
        self.assertFalse(meta(self.db,'desired_run'));self.assertTrue(is_offline())
        self.assertEqual(registered()[0][1]['pid'],os.getpid())
        other.terminate();other.wait(timeout=5)

    def test_stale_pid_identity_is_ignored_and_cli_or_login_cannot_restart_network(self):
        root=control_dir()/'processes';root.mkdir(parents=True)
        file=root/f'{os.getpid()}.json';file.write_text(json.dumps(dict(pid=os.getpid(),start='wrong',role='run',db=str(self.path))))
        self.assertEqual(registered(),[]);self.assertFalse(file.exists())
        self.offline()
        result=subprocess.run([sys.executable,'-m','rotator','run','--db',str(self.path)],capture_output=True,text=True,timeout=5)
        self.assertNotEqual(result.returncode,0);self.assertIn('OFFLINE',result.stderr)
        with patch('sys.argv',['cryptoW','--autostart']),patch('rotator.desktop.prepare') as prepare:
            from rotator.desktop import main
            self.assertEqual(main(),0);prepare.assert_not_called()

    def test_gui_reopen_stays_offline_and_toggle_reenables_only_on_request(self):
        import tkinter as tk
        try:root=tk.Tk()
        except tk.TclError:self.skipTest('No display')
        self.offline()
        from rotator.gui import Dashboard
        with patch('rotator.gui.market_worker') as worker,patch('rotator.control_panel.fetch_snapshots',side_effect=RuntimeError('synthetic fetch')) as fetch:
            app=Dashboard(root,self.db,self.path,copy.deepcopy(DEFAULTS));root.update()
            worker.assert_not_called();fetch.assert_not_called()
            self.assertEqual(app.network_button['text'],'Go online')
            app.controls.evaluate_now();fetch.assert_not_called()
            app.toggle_network();root.update()
            self.assertFalse(is_offline());self.assertFalse(app.requested_runner)
            deadline=time.monotonic()+2
            while not fetch.called and time.monotonic()<deadline:root.update();time.sleep(.01)
            self.assertTrue(fetch.called)
            app.close()

    def test_actual_gui_shutdown_exits_process_and_reopen_is_offline(self):
        import tkinter as tk
        try:root=tk.Tk();root.destroy()
        except tk.TclError:self.skipTest('No display')
        code="""import sys
from unittest.mock import patch
import rotator.gui as gui
from rotator.__main__ import main
Original=gui.Dashboard
class AutoShutdown(Original):
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  self.root.after(100,self.toggle_network)
  self.root.after(150,self.close) # window close must not interrupt shutdown coordination
with patch.object(gui,'Dashboard',AutoShutdown),patch('rotator.gui.market_worker'),patch('rotator.control_panel.fetch_snapshots',side_effect=RuntimeError('synthetic')),patch('rotator.exchange.urlopen',side_effect=AssertionError('unexpected network')):
 sys.argv=['cryptoW','gui','--db',%r]
 main()
raise RuntimeError('full shutdown did not exit')
"""%str(self.path)
        result=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,timeout=12)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue(is_offline())
        self.assertEqual(registered(),[])
