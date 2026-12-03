"""One on-demand public-data collector shared by all local cryptoW processes.

The process holding the flock is the collector. Other clients reuse its persisted
result; no daemon, account database, credentials or TCP listening port is needed.
"""
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import time


def cache_path():
    if os.environ.get('SNAP_USER_COMMON'):
        root=Path(os.environ['SNAP_USER_COMMON'])/'cache'
    else:
        value=os.environ.get('XDG_CACHE_HOME','')
        root=(Path(value) if value and Path(value).is_absolute() else Path.home()/'.cache')/'cryptow'
    return root/'market-data.sqlite3'


class Collector:
    def __init__(self,path=None):self.path=Path(path) if path is not None else cache_path()

    def get(self,method,params,fetch):
        from .network_control import require_online
        require_online()
        params=dict(params)
        if method=='OHLC':params.pop('since',None) # one rolling history per market/interval
        key=json.dumps([method,params],sort_keys=True,separators=(',',':'))
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with open(str(self.path)+'.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            require_online()
            db=sqlite3.connect(self.path,timeout=30)
            try:
                db.execute('CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,stamp REAL,payload TEXT,full_stamp REAL)')
                db.execute('CREATE TABLE IF NOT EXISTS errors(key TEXT PRIMARY KEY,stamp REAL,message TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS counters(method TEXT PRIMARY KEY,requests INTEGER,bytes INTEGER,hits INTEGER)')
                db.execute('CREATE TABLE IF NOT EXISTS pacing(id INTEGER PRIMARY KEY,stamp REAL)')
                row=db.execute('SELECT stamp,payload,full_stamp FROM cache WHERE key=?',(key,)).fetchone()
                now=time.time()
                interval=int(params.get('interval',1))*60
                ttl={'AssetPairs':3600,'SystemStatus':60,'OHLC':interval}.get(method,10)
                if row and 0<=now-row[0]<ttl and (method!='OHLC' or int(now//interval)==int(row[0]//interval)):
                    with db:
                        db.execute('INSERT INTO counters VALUES (?,0,0,1) ON CONFLICT(method) DO UPDATE SET hits=hits+1',(method,))
                    return json.loads(row[1]),row[0]
                error=db.execute('SELECT stamp,message FROM errors WHERE key=?',(key,)).fetchone()
                if error and 0<=now-error[0]<10:raise RuntimeError('Collector retry delay: '+error[1])
                request=dict(params)
                # Refetch a small overlap for recent corrections, retaining local history.
                full=True
                if method=='OHLC' and row and 0<=now-row[2]<(3600 if interval==60 else 21600):
                    previous=json.loads(row[1]);candles=next(v for k,v in previous.items() if k!='last')
                    if candles:
                        request['since']=max(0,int(candles[-1][0])-2*interval);full=False
                last=db.execute('SELECT stamp FROM pacing WHERE id=1').fetchone()
                if last and 0<=now-last[0]<1.1:time.sleep(1.1-(now-last[0]))
                with db:db.execute('INSERT OR REPLACE INTO pacing VALUES (1,?)',(time.time(),))
                require_online()
                try:payload,size=fetch(method,request)
                except Exception as exc:
                    with db:db.execute('INSERT OR REPLACE INTO errors VALUES (?,?,?)',(key,time.time(),str(exc)))
                    raise
                stamp=time.time()
                if method=='OHLC' and not full:
                    old=json.loads(row[1]);old_key=next(k for k in old if k!='last');new_key=next(k for k in payload if k!='last')
                    merged={int(r[0]):r for r in old[old_key]}
                    merged.update({int(r[0]):r for r in payload[new_key]})
                    payload={new_key:[merged[t] for t in sorted(merged)[-720:]],'last':payload['last']}
                with db:
                    db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?,?)',(key,stamp,json.dumps(payload),stamp if full else row[2]))
                    db.execute('DELETE FROM errors WHERE key=?',(key,))
                    db.execute('INSERT INTO counters VALUES (?,1,?,0) ON CONFLICT(method) DO UPDATE SET requests=requests+1,bytes=bytes+excluded.bytes',(method,size))
                return payload,stamp
            finally:db.close()

    def stats(self):
        if not self.path.exists():return {}
        with sqlite3.connect(self.path) as db:
            return {method:dict(requests=n,response_body_bytes=b,cache_hits=h) for method,n,b,h in db.execute('SELECT method,requests,bytes,hits FROM counters')}
