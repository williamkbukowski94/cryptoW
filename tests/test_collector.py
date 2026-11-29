import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
from rotator.collector import Collector
from rotator.exchange import Kraken,Market,D

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'shared.sqlite3';self.c=Collector(self.path)

    def test_cross_process_clients_share_one_download(self):
        marker=Path(self.tmp.name)/'requests'
        code='''from rotator.collector import Collector
from pathlib import Path
import time
c=Collector(%r)
def fetch(method,params):
 with Path(%r).open('a') as stream:stream.write('fetch\\n')
 time.sleep(.15)
 return {'BTC':{'b':['99'],'a':['101'],'c':['100']}},123
assert c.get('Ticker',{'pair':'BTC'},fetch)[0]['BTC']['c']==['100']
'''%(str(self.path),str(marker))
        clients=[subprocess.Popen([sys.executable,'-c',code],stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(3)]
        for client in clients:
            out,err=client.communicate(timeout=15)
            self.assertEqual(client.returncode,0,err.decode())
        self.assertEqual(marker.read_text().splitlines(),['fetch'])
        self.assertEqual(self.c.stats()['Ticker'],dict(requests=1,response_body_bytes=123,cache_hits=2))

    def test_original_quote_timestamp_survives_another_client(self):
        m=Market('BTC/USD','BTC',D('.001'),D('.5'),8)
        fetch=Mock(return_value=({'BTC':{'b':['99'],'a':['101'],'c':['100']}},100))
        first=Kraken(self.c);second=Kraken(Collector(self.path))
        with patch('rotator.collector.time.time',return_value=1000),patch.object(first,'_download',fetch):
            a=first.quotes({'BTC/USD':m})
        with patch('rotator.collector.time.time',return_value=1005),patch.object(second,'_download',side_effect=AssertionError('duplicate download')):
            b=second.quotes({'BTC/USD':m})
        self.assertEqual(a['BTC/USD']['observed_at'],1000)
        self.assertEqual(b['BTC/USD']['observed_at'],1000)

    def test_candles_incrementally_merge_correct_and_exclude_unfinished(self):
        def row(t,p):return [t,0,0,0,str(p)]
        first={'BTC':[row(900,10),row(960,11),row(1020,12)],'last':960}
        second={'BTC':[row(960,13),row(1020,14),row(1080,15)],'last':1020}
        fetch=Mock(side_effect=[(first,300),(second,150)])
        with patch('rotator.collector.time.time',return_value=1030):self.c.get('OHLC',{'pair':'BTC','interval':1},fetch)
        # Different chart 'since' inputs share one cache, not another download.
        with patch('rotator.collector.time.time',return_value=1035):self.c.get('OHLC',{'pair':'BTC','interval':1,'since':100},fetch)
        with patch('rotator.collector.time.time',return_value=1081):
            result,stamp=self.c.get('OHLC',{'pair':'BTC','interval':1},fetch)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(fetch.call_args.args[1]['since'],900)
        self.assertEqual(result['BTC'],[row(900,10),row(960,13),row(1020,14),row(1080,15)])
        adapter=Kraken(self.c);m=Market('BTC/USD','BTC',D('.001'),D('.5'),8)
        with patch.object(adapter,'_get',side_effect=[result,{'BTC':{'bids':[['14','10']],'asks':[['15','10']]}}]):
            snap=adapter.snapshot(m)
        self.assertEqual(snap.candles[-1],(1020,D(14)))

    def test_expired_data_is_not_served_on_outage_and_retries_are_shared(self):
        fetch=Mock(return_value=({'ok':True},20))
        with patch('rotator.collector.time.time',return_value=1000):self.c.get('Depth',{'pair':'BTC'},fetch)
        failing=Mock(side_effect=RuntimeError('offline'))
        with patch('rotator.collector.time.time',return_value=1011):
            with self.assertRaisesRegex(RuntimeError,'offline'):self.c.get('Depth',{'pair':'BTC'},failing)
        with patch('rotator.collector.time.time',return_value=1012):
            with self.assertRaisesRegex(RuntimeError,'retry delay'):Collector(self.path).get('Depth',{'pair':'BTC'},failing)
        self.assertEqual(failing.call_count,1)

    def test_metadata_cache_and_periodic_full_history_refresh(self):
        fetch=Mock(return_value=({'pair':[ [900,0,0,0,'10'] ],'last':900},30))
        with patch('rotator.collector.time.time',return_value=1000):
            self.c.get('AssetPairs',{},fetch);self.c.get('OHLC',{'pair':'BTC','interval':1},fetch)
        with patch('rotator.collector.time.time',return_value=4500):self.c.get('AssetPairs',{},fetch)
        self.assertEqual(fetch.call_count,2)
        with patch('rotator.collector.time.time',return_value=4700):self.c.get('OHLC',{'pair':'BTC','interval':1},fetch)
        self.assertNotIn('since',fetch.call_args.args[1])
