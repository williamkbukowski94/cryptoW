import copy
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from rotator.core import DEFAULTS,D
from rotator.storage import connect,load
from rotator.__main__ import demo_snapshots

class AccountChartTests(unittest.TestCase):
    def test_dashboard_account_charts_and_new_controls(self):
        import tkinter as tk
        try:root=tk.Tk()
        except tk.TclError:self.skipTest('No display')
        from rotator.gui import Dashboard
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'p.db';db=connect(path);load(db,DEFAULTS)
            now=time.time();snapshots=demo_snapshots(now)
            with patch('rotator.gui.market_worker',return_value=None),patch('rotator.control_panel.fetch_snapshots',return_value=snapshots):
                app=Dashboard(root,db,path,copy.deepcopy(DEFAULTS));root.update()
                for symbol,snap in snapshots.items():
                    app.quotes[symbol]=dict(last=snap.mid,bid=snap.bid,ask=snap.ask,observed_at=now)
                    app.history[symbol]=[(int(now//300)*300-300,D(100)),(int(now//300)*300,D(101))]
                app.refresh_account();root.update()
                self.assertIn('since start',app.net_label['text'])
                self.assertEqual(len(app.holding_charts),5)
                mini=app.holding_charts['BTC/USD'];self.assertEqual(len(mini.points),2)
                stamp=mini.last_stamp
                # Live ticker updates do not add points to the five-minute mini chart.
                app.ticks['BTC/USD'].append((now+1,D(999)))
                app.refresh_account();self.assertEqual(mini.last_stamp,stamp)
                self.assertEqual(mini.points[-1][1],D(101))
                self.assertIn('required_conditions',app.controls.slider_vars)
                self.assertNotIn('entry_score_min',app.controls.slider_vars)
                app.controls.slider_vars['required_conditions'].set(3);app.controls.changed('required_conditions');app.controls.apply()
                self.assertEqual(app.config['required_conditions'],3)
                app.performance_range.set('All');app.refresh_performance(True)
                self.assertTrue(app.performance_chart.rows)
                app.close()
            db.close()
