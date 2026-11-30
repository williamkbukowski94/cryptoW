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
                app.controls.slider_vars['profit_horizon_seconds'].set(2419200)
                app.controls.apply()
                self.assertEqual(app.config['profit_horizon_seconds'],2419200)
                self.assertIn('wk',app.controls.slider_labels['profit_horizon_seconds']['text'])
                app.controls.auto_tuning.set(True);app.controls.tuning_changed()
                from rotator.performance import meta
                self.assertTrue(meta(db,'tuning_enabled'))
                app.controls.auto_tuning.set(False);app.controls.tuning_changed()
                self.assertFalse(meta(db,'tuning_enabled'))
                app.performance_range.set('All');app.refresh_performance(True)
                self.assertTrue(app.performance_chart.rows)
                # Complete the new export through the GUI worker, with synthetic public data.
                output=Path(tmp)/'ai.txt'
                with patch('rotator.control_panel.filedialog.asksaveasfilename',return_value=str(output)):
                    app.controls.export_report(ai=True)
                    deadline=time.monotonic()+15
                    while app.controls.export_busy and time.monotonic()<deadline:
                        root.update();time.sleep(.02)
                self.assertFalse(app.controls.export_busy)
                self.assertTrue(output.exists(),app.controls.manual_status['text'])
                self.assertIn('AI SLIDER-TUNING REQUEST',output.read_text())
                bundles=list(Path(tmp).glob('ai-logs-*'))
                self.assertEqual(len(bundles),1)
                self.assertTrue((bundles[0]/'manifest.json').is_file())
                self.assertTrue((bundles[0]/'analysis.txt').is_file())
                self.assertEqual(app.config['required_conditions'],3)
                # Local AI JSON round trip: review/cancel preserves unsaved preview;
                # explicit Apply updates actual settings, slider values and tuner state.
                from rotator.settings_json import response_template
                from rotator.ai_tuning import controls_spec
                from rotator.control_panel import SLIDERS,HELP
                from rotator.performance import set_meta
                import json
                proposal=response_template(app.config,meta(db,'experiment')['id'],controls_spec(app.config,SLIDERS,HELP))
                proposal['decision']='paper_test';proposal['proposed_ui_values']['target_profit_usd']='0.02'
                settings_path=Path(tmp)/'settings.json';settings_path.write_text(json.dumps(proposal))
                def review_button(title):
                    review=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=='Review imported slider settings')
                    return next(w for row in review.winfo_children() for w in row.winfo_children() if isinstance(w,tk.Button) and w['text']==title)
                app.controls.slider_vars['target_profit_usd'].set(.03);app.controls.changed('target_profit_usd')
                with patch('rotator.import_ui.filedialog.askopenfilename',return_value=str(settings_path)):
                    app.controls.import_settings();root.update()
                    self.assertTrue(app.controls.import_busy)
                    review_button('Cancel').invoke()
                    self.assertTrue(app.controls.dirty)
                    self.assertEqual(app.controls.slider_vars['target_profit_usd'].get(),.03)
                    self.assertEqual(app.config['target_profit_usd'],'0.01')
                    with db:set_meta(db,'tuning_enabled',True)
                    app.controls.import_settings();root.update()
                    review_button('Apply imported settings').invoke();root.update()
                    self.assertFalse(app.controls.import_busy)
                    self.assertFalse(app.controls.dirty)
                    self.assertEqual(app.config['target_profit_usd'],'0.02')
                    self.assertEqual(app.controls.slider_vars['target_profit_usd'].get(),.02)
                    self.assertFalse(meta(db,'tuning_enabled'))
                self.assertEqual(load(db,app.config)['cash'],'20')
                # Cancel confirmation: no system authentication or Stop occurs.
                with patch('rotator.reset_ui.messagebox.askyesno',return_value=False),patch('rotator.reset_account.authorize_reset') as auth,patch.object(app,'stop_runner') as stop:
                    app.reset_account();root.update()
                    button=next(w for w in app.reset_window.winfo_children() if isinstance(w,tk.Button))
                    button.invoke();auth.assert_not_called();stop.assert_not_called()
                    app.reset_window.destroy()
                # Authentication cancellation leaves the old runner/account alone.
                with patch('rotator.reset_ui.messagebox.askyesno',return_value=True),patch('rotator.reset_ui.messagebox.showerror'),patch('rotator.reset_account.authorize_reset',side_effect=RuntimeError('Cancelled')),patch.object(app,'stop_runner') as stop:
                    app.reset_account();root.update()
                    button=next(w for w in app.reset_window.winfo_children() if isinstance(w,tk.Button))
                    button.invoke();deadline=time.monotonic()+5
                    while app.reset_busy and time.monotonic()<deadline:root.update();time.sleep(.02)
                    self.assertFalse(app.reset_busy);stop.assert_not_called()
                # Success path reaches clean-account preparation only after auth and Stop.
                with patch('rotator.reset_ui.messagebox.askyesno',return_value=True),patch('rotator.reset_account.authorize_reset'),patch('rotator.experiment_ui.finish_switch') as switch:
                    app.reset_account();root.update()
                    from tkinter import ttk
                    entries=[w for row in app.reset_window.winfo_children() for w in row.winfo_children() if isinstance(w,ttk.Entry)]
                    entries[0].delete(0,'end');entries[0].insert(0,'30')
                    button=next(w for w in app.reset_window.winfo_children() if isinstance(w,tk.Button))
                    button.invoke();deadline=time.monotonic()+10
                    while app.reset_busy and time.monotonic()<deadline:root.update();time.sleep(.02)
                    self.assertFalse(app.reset_busy);switch.assert_called_once()
                    value=switch.call_args.args[1]
                    self.assertTrue(Path(value['backup']).is_file())
                    fresh=connect(Path(value['target']['db']))
                    fresh_state=load(fresh,{**app.config,'initial_usd':'30'})
                    self.assertEqual(fresh_state['cash'],'30');self.assertEqual(fresh_state['positions'],{});fresh.close()
                    import json
                    legacy=json.loads((path.parent/'legacy-config.json').read_text())
                    self.assertEqual(legacy['initial_usd'],'20')
                    app.reset_window.destroy()
                app.close()
            db.close()
