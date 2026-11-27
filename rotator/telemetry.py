"""Lossless reference-based evaluation journal and streaming split exports."""
import gzip
import hashlib
import json
from dataclasses import replace,asdict
from pathlib import Path
import time


def encode(value):
    return json.dumps(value,separators=(',',':'),sort_keys=True,default=str)


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY,value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS evaluations(id INTEGER PRIMARY KEY,time REAL NOT NULL,value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS bar_revisions(id INTEGER PRIMARY KEY,symbol TEXT,seconds INTEGER,time INTEGER,price TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS bars(symbol TEXT,seconds INTEGER,time INTEGER,price TEXT,PRIMARY KEY(symbol,seconds,time))')


def intern(db,value):
    raw=encode(value);key=hashlib.sha256(raw.encode()).hexdigest()
    db.execute('INSERT OR IGNORE INTO objects VALUES (?,?)',(key,raw))
    return {'$ref':key}


def remember_bars(db,snapshots,config=None):
    with db:
        for symbol,snap in snapshots.items():
            for t,p in snap.candles:
                old=db.execute('SELECT price FROM bars WHERE symbol=? AND seconds=? AND time=?',(symbol,snap.bar_seconds,t)).fetchone()
                if old is None or old[0]!=str(p):
                    db.execute('INSERT OR REPLACE INTO bars VALUES (?,?,?,?)',(symbol,snap.bar_seconds,t,str(p)))
                    db.execute('INSERT INTO bar_revisions(symbol,seconds,time,price) VALUES (?,?,?,?)',(symbol,snap.bar_seconds,t,str(p)))
    import math
    limits={symbol:max(10080,math.ceil((config or {}).get('profit_horizon_seconds',3600)/snap.bar_seconds)*60) for symbol,snap in snapshots.items()}
    cutoff=db.execute('SELECT coalesce(max(id),0) FROM bar_revisions').fetchone()[0]
    return {symbol:replace(snap,history_revision=cutoff,history_limit=limits[symbol],candles=tuple((t,__import__('decimal').Decimal(p)) for t,p in reversed(db.execute('SELECT time,price FROM bars WHERE symbol=? AND seconds=? AND time<=? ORDER BY time DESC LIMIT ?',(symbol,snap.bar_seconds,snap.candles[-1][0],limits[symbol])).fetchall()))) for symbol,snap in snapshots.items()}



def record(db,payload):
    """Caller owns transaction. Keep repeated settings, states and evidence by reference."""
    data=dict(payload)
    for key in ('settings','before','after','market','result'):
        if key in data:
            value=data[key]
            if key=='result' and isinstance(value,dict):
                value=json.loads(encode(value))
                for candidate in value.get('candidates',[]):
                    if candidate.get('profit_scenario'):
                        candidate['profit_scenario']=intern(db,candidate['profit_scenario'])
            data[key]=intern(db,value)
    cursor=db.execute('INSERT INTO evaluations(time,value) VALUES (?,?)',(payload.get('time',time.time()),encode(data)))
    return cursor.lastrowid


def market_record(snapshots):
    return {symbol:dict(market=asdict(snap.market),bid=str(snap.bid),ask=str(snap.ask),bid_quantity=str(snap.bid_quantity),ask_quantity=str(snap.ask_quantity),observed_at=snap.observed_at,bar_seconds=snap.bar_seconds,bar_end=snap.candles[-1][0],history_revision=snap.history_revision,history_limit=snap.history_limit) for symbol,snap in snapshots.items()}


def export_bundle(db,directory,report_text,chunk_records=10000):
    """Consistent streaming snapshot; no history truncation, manifests and hashes."""
    root=Path(directory);root.mkdir(parents=True,exist_ok=False)
    manifest=dict(app_version=__import__('rotator').__version__,schema_version=1,format='JSONL',encoding='UTF-8',compression='gzip copies alongside plaintext',
        references='Resolve {$ref: SHA256} using objects records. Bars are identified by symbol,seconds,time; Reconstruct historical candles from bar_revisions with id <= history_revision, latest revision per symbol/seconds/time, limited to newest history_limit bars <= bar_end. bars contains the latest values only.',
        limitations='Earlier releases did not capture every evaluation. Gaps are not reconstructed. Automatic cycles target 10 seconds plus fetch/processing time; read time/source/status.',
        units=dict(time='UTC Unix seconds; bar time is interval open; prices and cash USD; quantity base coin units; fractions unitless returns, not percentages; rates per side',references='objects keyed by SHA256 of canonical JSON; evaluation value holds $ref to shared settings/state/market/result',sources='runner executes; gui_preview and manual_preview are read-only evaluations; manual_order bypasses signals; session_* and paused/error rows are not completed trading evaluations',execution='committed false for pause races/previews. Events reference evaluation_id when recorded. Exits never include an atomic replacement buy. Full exits may exceed the entry dollar cap but cannot exceed held quantity. All fills simulated all-or-none at configured slippage; liquidity failures remain explicit.',model='profit_scenario is a legacy field name now carrying historical evidence, not future-profit extrapolation. Read status, samples, training, validation, episodes and limitations.',retention='All locally stored records exported; history_limit caps strategy input only, not export retention. Power loss/process kill can leave a session without session_stop; event times reveal gaps.'),
        record_types=dict(bar_revisions=['id','symbol','seconds','time','price'],schema='this schema',object=['id','value'],bar=['symbol','seconds','time','price'],evaluation=['id','time','value'],event=['id','time','value']),files=[])
    def write(name,lines):
        index=0;count=0;stream=None;path=None
        def close():
            if stream is None:return
            stream.close()
            with path.open('rb') as src,gzip.open(str(path)+'.gz','wb') as dst:
                for chunk in iter(lambda:src.read(1024*1024),b''):dst.write(chunk)
            manifest['files'].append(dict(name=path.name,records=count,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        for line in lines:
            if stream is None or count>=chunk_records:
                close();index+=1;count=0;path=root/f'{name}-{index:04d}.jsonl';stream=path.open('w',encoding='utf-8')
            stream.write(encode(line)+'\n');count+=1
        close()
    try:
        db.execute('BEGIN')
        manifest['exported_at']=time.time()
        manifest['last_evaluation_id']=db.execute('SELECT max(id) FROM evaluations').fetchone()[0]
        manifest['last_event_id']=db.execute('SELECT max(id) FROM events').fetchone()[0]
        (root/'analysis.txt').write_text(report_text,encoding='utf-8')
        for table,columns in [('objects','id,value'),('bars','symbol,seconds,time,price'),('bar_revisions','id,symbol,seconds,time,price'),('evaluations','id,time,value'),('events','id,time,value')]:
            def rows(table=table,columns=columns):
                for row in db.execute(f'SELECT {columns} FROM {table} ORDER BY '+('symbol,seconds,time' if table=='bars' else 'id')):
                    result=dict(zip(columns.split(','),row))
                    if 'value' in result:result['value']=json.loads(result['value'])
                    yield {'type':table,**result}
            write(table,rows())
        db.commit()
        (root/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        return root
    except Exception:
        db.rollback();raise
