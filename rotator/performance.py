"""Persistent experiment valuations and bounded chart queries; Decimal accounting."""
import json
import time
from decimal import Decimal as D


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS valuations(id INTEGER PRIMARY KEY,time REAL NOT NULL,equity TEXT NOT NULL,cash TEXT NOT NULL,realized TEXT NOT NULL,unrealized TEXT NOT NULL,fees TEXT NOT NULL,prices TEXT NOT NULL,source TEXT NOT NULL)')
    if 'price_times' not in {r[1] for r in db.execute('PRAGMA table_info(valuations)')}:
        db.execute("ALTER TABLE valuations ADD COLUMN price_times TEXT NOT NULL DEFAULT '{}'")
    db.execute('CREATE INDEX IF NOT EXISTS valuations_time ON valuations(time)')
    db.execute('CREATE TABLE IF NOT EXISTS health(id INTEGER PRIMARY KEY CHECK(id=1),value TEXT NOT NULL)')


def meta(db,key,default=None):
    row=db.execute('SELECT value FROM metadata WHERE key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_meta(db,key,value):
    db.execute('INSERT INTO metadata VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(value)))


def record_valuation(db,state,now,source,prices=None,price_times=None):
    total=D(state['equity']);cash=D(state['cash'])
    basis=sum((D(p['cost']) for p in state['positions'].values()),D(0))
    unrealized=total-cash-basis
    peak=D(meta(db,'observed_high_water',str(total)))
    if total>peak or meta(db,'observed_high_water') is None:set_meta(db,'observed_high_water',str(max(peak,total)))
    db.execute('INSERT INTO valuations(time,equity,cash,realized,unrealized,fees,prices,source,price_times) VALUES (?,?,?,?,?,?,?,?,?)',
        (now,str(total),str(cash),state['realized_pnl'],str(unrealized),state['fees'],json.dumps(prices or {},default=str),source,json.dumps(price_times or {})))
    if prices and set(prices)==set(state.get('identity',{}).get('symbols',[])) and meta(db,'benchmark_prices') is None:
        set_meta(db,'benchmark_prices',dict(time=now,prices=prices))


def series(db,start=0,end=None,buckets=200):
    end=time.time() if end is None else end
    first=db.execute('SELECT min(time) FROM valuations WHERE time>=? AND time<=?',(start,end)).fetchone()[0]
    if first is None:return []
    width=max(1,(end-first)/buckets)
    # Select actual extrema and endpoints within each bucket, not fabricated averages.
    sql="""WITH raw AS (SELECT *,lag(time) OVER (ORDER BY time,id) previous_time,
        lag(id) OVER (ORDER BY time,id) previous_id FROM valuations WHERE time>=? AND time<=?),
        points AS (SELECT *,cast((time-?)/? AS INTEGER) bucket FROM raw),
        chosen AS (SELECT id FROM (SELECT id,row_number() OVER (PARTITION BY bucket ORDER BY time,id) n FROM points) WHERE n=1
        UNION SELECT id FROM (SELECT id,row_number() OVER (PARTITION BY bucket ORDER BY time DESC,id DESC) n FROM points) WHERE n=1
        UNION SELECT id FROM (SELECT id,row_number() OVER (PARTITION BY bucket ORDER BY cast(equity AS REAL),id) n FROM points) WHERE n=1
        UNION SELECT id FROM (SELECT id,row_number() OVER (PARTITION BY bucket ORDER BY cast(equity AS REAL) DESC,id) n FROM points) WHERE n=1
        UNION SELECT id FROM points WHERE time-previous_time>120
        UNION SELECT previous_id FROM points WHERE time-previous_time>120)
        SELECT time,equity,realized,unrealized,previous_time FROM points WHERE id IN (SELECT id FROM chosen) ORDER BY time,id"""
    return [dict(time=t,equity=eq,realized=r,unrealized=u,gap_before=previous is not None and t-previous>120) for t,eq,r,u,previous in db.execute(sql,(start,end,first,width))]



def period_results(db,initial,now=None):
    now=time.time() if now is None else now
    result={}
    latest=db.execute('SELECT time,equity,fees FROM valuations ORDER BY time DESC,id DESC LIMIT 1').fetchone()
    if latest is None:return result
    for name,seconds in [('day',86400),('week',604800),('month',2592000),('all',None)]:
        cutoff=now-seconds if seconds else 0
        base=db.execute('SELECT time,equity,fees FROM valuations WHERE time<=? ORDER BY time DESC,id DESC LIMIT 1',(cutoff,)).fetchone() if seconds else None
        partial=seconds is not None and base is None
        if base is None:base=db.execute('SELECT time,equity,fees FROM valuations ORDER BY time,id LIMIT 1').fetchone()
        base_value=D(initial) if seconds is None else D(base[1])
        net=D(latest[1])-base_value
        result[name]=dict(start=base[0],end=latest[0],partial_coverage=partial,net_usd=str(net),net_fraction=str(net/base_value) if base_value else None,fees_usd=str(D(latest[2])-D(base[2]) if seconds else D(latest[2])))
    return result


def benchmarks(db,initial):
    baseline=meta(db,'benchmark_prices')
    if not baseline:return dict(status='No common fresh price baseline recorded',cash_net_since_start='0')
    recent=db.execute("SELECT time,equity,prices FROM valuations WHERE prices!='{}' ORDER BY time DESC,id DESC LIMIT 1").fetchone()
    prices=json.loads(recent[2]) if recent else {}
    symbols=set(baseline['prices'])
    if set(prices)!=symbols:return dict(status='Latest common reference prices unavailable',cash_net_since_start='0')
    gain=sum((D(prices[s])/D(baseline['prices'][s])-1 for s in symbols),D(0))/len(symbols)
    first=db.execute('SELECT equity FROM valuations WHERE time>=? ORDER BY time,id LIMIT 1',(baseline['time'],)).fetchone()
    return dict(status='price-only reference, not executable trades',start=baseline['time'],end=recent[0],cash_net_since_start='0',
        equal_weight_price_return=str(gain),equal_weight_price_net_usd=str(D(initial)*gain),
        account_net_over_same_reference_period=str(D(recent[1])-D(first[0])) if first else None,
        note='Price basket uses equal weights and bid-to-bid movement, excluding all fees/minimums. Starts at first common recorded quotes, not invented experiment-start prices.')


def recover_valuations(db,identity):
    """Recover only recorded, committed account marks from pre-chart audit records."""
    count=0
    for stamp,raw in db.execute("SELECT time,value FROM evaluations WHERE json_extract(value,'$.committed')=1 ORDER BY time,id"):
        item=json.loads(raw);ref=item.get('after',{}).get('$ref')
        row=db.execute('SELECT value FROM objects WHERE id=?',(ref,)).fetchone() if ref else None
        if row is None:continue
        state=json.loads(row[0])
        if state.get('identity')!=identity or state.get('valued_at') is None:continue
        market_ref=item.get('market',{}).get('$ref');market_row=db.execute('SELECT value FROM objects WHERE id=?',(market_ref,)).fetchone() if market_ref else None
        markets=json.loads(market_row[0]) if market_row else {}
        prices={s:m['bid'] for s,m in markets.items() if 'bid' in m}
        times={s:m['observed_at'] for s,m in markets.items() if 'observed_at' in m}
        record_valuation(db,state,state['valued_at'],'audit_recovery',prices,times);count+=1
    return count
