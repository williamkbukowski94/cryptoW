from dataclasses import replace
import copy
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from rotator.core import DEFAULTS, initial_state
from rotator.dashboard import portfolio_view, visible_series
from rotator.exchange import D, Kraken, Market
from rotator.__main__ import connect, load, commit

class PresentationTests(unittest.TestCase):
    def test_history_and_ticks_are_clipped_sorted_and_deduplicated(self):
        rows = visible_series([(0,'10'),(86410,'12'),(86420,'14')],[(86410,'13'),(86430,'15')],86420)
        self.assertEqual(rows,[(86410.0,D('13')),(86420.0,D('14'))])

    def test_fresh_bid_values_and_cash(self):
        state=initial_state(DEFAULTS)
        state['positions']['BTC/USD']={'quantity':'.1','cost':'5'}
        quotes={'BTC/USD':dict(bid=D('100'),observed_at=100)}
        view=portfolio_view(state,DEFAULTS['symbols'],quotes,105)
        self.assertEqual(view['equity'],D('30'))
        self.assertEqual(view['rows'][0]['unrealized'],D('5'))

    def test_stale_holding_not_silently_valued_at_zero(self):
        state=initial_state(DEFAULTS)
        state['positions']['BTC/USD']={'quantity':'.1','cost':'5'}
        quotes={'BTC/USD':dict(bid=D('100'),observed_at=100)}
        self.assertIsNone(portfolio_view(state,DEFAULTS['symbols'],quotes,131)['equity'])

    def test_cash_only_account_has_value_without_quotes(self):
        self.assertEqual(portfolio_view(initial_state(DEFAULTS),DEFAULTS['symbols'],{},100)['equity'],D('20'))

    def test_batched_tickers_make_one_request(self):
        adapter=Kraken()
        markets={'BTC/USD':Market('BTC/USD','XXBTZUSD',D('.0001'),D('.5'),8),
                 'ETH/USD':Market('ETH/USD','XETHZUSD',D('.001'),D('.5'),8)}
        data={k:dict(c=['100'],b=['99'],a=['101']) for k in ('XXBTZUSD','XETHZUSD')}
        with patch.object(adapter,'_get',return_value=data) as request:
            quotes=adapter.quotes(markets)
        request.assert_called_once_with('Ticker',pair='XXBTZUSD,XETHZUSD')
        self.assertEqual(set(quotes),set(markets))

    def test_history_uses_close_times_and_excludes_unfinished(self):
        market=Market('BTC/USD','XXBTZUSD',D('.0001'),D('.5'),8)
        rows=[[0,0,0,0,'10'],[300,0,0,0,'11'],[600,0,0,0,'12']]
        adapter=Kraken()
        with patch.object(adapter,'_get',return_value={'pair':rows,'last':1}):
            result=adapter.history(market,600)
        self.assertEqual(result,[(600,D('11'))])

class WindowTests(unittest.TestCase):
    def test_feed_newest_first_and_pause_control(self):
        import tkinter as tk
        try:
            root=tk.Tk()
        except tk.TclError:
            self.skipTest('No display; pure dashboard tests still run')
        from rotator.gui import Dashboard
        with tempfile.TemporaryDirectory() as tmp:
            db=connect(Path(tmp)/'paper.db')
            state=load(db,DEFAULTS)
            events=[]
            for side in ('buy','sell'):
                events.append(dict(kind='paper_fill',side=side,symbol='BTC/USD',quantity='.001',price='100',notional='.1',fee='.001',reason=side))
            commit(db,state,events)
            with patch('rotator.gui.market_worker',return_value=None):
                app=Dashboard(root,db,Path(tmp)/'paper.db',copy.deepcopy(DEFAULTS))
                root.update()
                ids=app.tree.get_children()
                self.assertEqual(app.tree.item(ids[0])['values'][1],'SELL')
                self.assertEqual(app.tree.item(ids[1])['values'][1],'BUY')
                base=int(time.time()//300)*300
                app.history['BTC/USD']=[(base-900+i*300,D(100+i)) for i in range(4)]
                app.history['ETH/USD']=[(base-900+i*300,D(100+2*i)) for i in range(4)]
                app.selected_coin.set('ETH/USD')
                app.render_derivatives()
                self.assertEqual(app.derivative_charts[0].bars[-1].close,D('.4'))
                self.assertEqual(app.derivative_charts[1].bars[-1].close,D(0))
                from rotator.__main__ import demo_snapshots
                from rotator.storage import effective_config
                from rotator.operations import manual_order
                current=time.time()
                snapshots=demo_snapshots(current)
                app.controls.snapshots=snapshots
                app.controls.slider_vars['entry_return'].set(15)
                app.controls.changed('entry_return')
                self.assertTrue(app.controls.dirty)
                app.controls.apply()
                self.assertFalse(app.controls.dirty)
                self.assertEqual(D(effective_config(db,DEFAULTS)['entry_return']),D('.15'))
                result=manual_order(Path(tmp)/'paper.db',DEFAULTS,'BTC/USD','buy','2',execute=True,snapshots=snapshots,now=current)
                app.controls.result('manual_result',result)
                app.refresh_account()
                newest=app.tree.get_children()[0]
                self.assertEqual(app.tree.item(newest)['values'][-1],'manual')
                self.assertIn('FILLED (paper)',app.controls.manual_status['text'])
                app.toggle_pause()
                self.assertEqual(db.execute('SELECT paused FROM flags').fetchone()[0],1)
                self.assertEqual(app.pause_button['text'],'Resume trading')
                app.close()
            db.close()

if __name__=='__main__':
    unittest.main()
