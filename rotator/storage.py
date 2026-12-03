"""SQLite state, journal and live strategy settings."""
import json
import sqlite3
import time
from .core import initial_state

def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, time REAL NOT NULL, value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS flags (id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL)')
    db.execute('INSERT OR IGNORE INTO flags(id,paused) VALUES (1,0)')
    db.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)')
    from .telemetry import setup
    setup(db)
    from .performance import setup as performance_setup
    performance_setup(db)
    from .maintenance import setup as maintenance_setup
    maintenance_setup(db)
    if 'stop_requested' not in {row[1] for row in db.execute('PRAGMA table_info(flags)')}:
        db.execute('ALTER TABLE flags ADD COLUMN stop_requested INTEGER NOT NULL DEFAULT 0')
    db.commit()
    return db


def load(db, config):
    row = db.execute('SELECT value FROM state WHERE id=1').fetchone()
    identity = {k: config[k] for k in ('mode', 'exchange', 'symbols', 'initial_usd')}
    if row:
        state = json.loads(row[0])
        if state['identity'] != identity:
            raise ValueError('Account identity/budget changed. Use a separate --db file for a new experiment')
        from .performance import meta,set_meta,record_valuation
        experiment=meta(db,'experiment')
        if experiment is None:
            import uuid
            first=db.execute('SELECT min(time) FROM events').fetchone()[0]
            experiment=dict(id=state.get('experiment_id',uuid.uuid4().hex),name='Original paper account',created_at=first or time.time(),registered_at=time.time(),legacy=True,creation_time_inferred=first is not None)
            with db:set_meta(db,'experiment',experiment)
        state.setdefault('experiment_id',experiment['id'])
        from .core import D
        state['high_water']=str(max(D(state['high_water']),D(meta(db,'observed_high_water',state['high_water']))))
        for symbol,position in state['positions'].items():
            if not position.get('opened_at'):
                stamps=[stamp for stamp,value in db.execute('SELECT time,value FROM events ORDER BY id') if (event:=json.loads(value)).get('symbol')==symbol and event.get('side')=='buy']
                position['opened_at']=max(stamps) if stamps else None
                position['position_id']=f'legacy:{symbol}:{position["opened_at"]}'
        if state.get('policy_version',0)<1:
            barriers=state.setdefault('reentry',{})
            for stamp,symbol in db.execute("SELECT time,json_extract(value,'$.symbol') FROM events WHERE json_extract(value,'$.kind')='paper_fill' AND json_extract(value,'$.side')='sell' ORDER BY id"):
                barriers[symbol]=dict(time=stamp,bar=int(stamp//60)*60)
            state['policy_version']=1
        if meta(db,'performance_initialized') is None:
            from .performance import recover_valuations
            with db:
                recovered=recover_valuations(db,identity) if db.execute('SELECT count(*) FROM valuations').fetchone()[0]==0 else 0
                set_meta(db,'performance_initialized',dict(recovered_records=recovered))
        if json.dumps(state)!=row[0]:
            with db:db.execute('UPDATE state SET value=? WHERE id=1',(json.dumps(state),))
        return state
    state = initial_state(config)
    from .performance import meta,set_meta
    import uuid
    experiment=meta(db,'experiment')
    if experiment is None:
        experiment=dict(id=uuid.uuid4().hex,name='Original paper account',created_at=time.time(),legacy=False)
        with db:set_meta(db,'experiment',experiment)
    state['experiment_id']=experiment['id']
    state['identity'] = identity
    with db:
        db.execute('INSERT INTO state VALUES (1,?)', (json.dumps(state),))
        from .performance import record_valuation
        record_valuation(db,state,time.time(),'experiment_start')
        set_meta(db,'performance_initialized',dict(recovered_records=0))
    return state


def commit(db, state, events, audit=None):
    # Serialize with pause/resume. A pause issued during data fetching takes priority.
    with db:
        db.execute('BEGIN IMMEDIATE')
        paused,stop_requested = db.execute('SELECT paused,stop_requested FROM flags WHERE id=1').fetchone()
        from .network_control import is_offline
        offline=is_offline()
        if offline:
            events=[dict(kind='skip',reason='Full shutdown / offline mode; no simulated orders committed')]
        elif stop_requested:
            events=[dict(kind='skip',reason='Stop requested; no simulated orders committed')]
        elif paused:
            events = [dict(kind='skip', reason='Paused; no simulated orders committed')]
        else:
            db.execute('UPDATE state SET value=? WHERE id=1', (json.dumps(state),))
        from .performance import record_valuation
        if not paused and not stop_requested and not offline and state.get('valued_at') is not None:
            prices={symbol:market['bid'] for symbol,market in (audit or {}).get('market',{}).items()}
            record_valuation(db,state,state['valued_at'],'commit',prices,{symbol:market['observed_at'] for symbol,market in (audit or {}).get('market',{}).items()})
        if audit is not None:
            from .telemetry import record
            audit={**audit,'committed':not bool(paused or stop_requested or offline),'after':state if not (paused or stop_requested or offline) else audit.get('before')}
            evaluation_id=record(db,audit)
            events=[{**event,'evaluation_id':evaluation_id} for event in events]
        events=[{**event,'experiment_id':state.get('experiment_id'),'app_version':__import__('rotator').__version__} for event in events]
        db.executemany('INSERT INTO events(time,value) VALUES (?,?)',
                       [(time.time(), json.dumps(e)) for e in events])
    return events



THRESHOLD_KEYS = ('entry_return', 'min_recent_return', 'take_profit_return',
                  'slowdown_margin', 'volatility_ratio', 'max_spread', 'rotation_fraction', 'cooldown_seconds', 'target_profit_usd', 'fee_rate', 'slippage_rate', 'resize_minimum_orders', 'profit_horizon_seconds', 'cash_reserve_usd', 'stop_loss_fraction', 'entry_score_min', 'exploratory_paper','required_conditions','min_efficiency','reentry_seconds','entry_sizing_fraction','time_exit_enabled','max_order_usd','max_allocation','daily_loss_usd','max_drawdown_fraction')


def effective_config(db, base):
    from .core import validate
    config = dict(base)
    row = db.execute('SELECT value FROM settings WHERE id=1').fetchone()
    if row:
        values = json.loads(row[0])
        if set(values) - set(THRESHOLD_KEYS):
            raise ValueError('Unknown saved threshold settings')
        if 'target_profit_usd' not in values and values.get('cooldown_seconds')==14400:
            values['cooldown_seconds']=10
        if 'entry_score_min' in values and 'required_conditions' not in values:
            from .policy import required_count
            values['required_conditions']=required_count({'entry_score_min':values['entry_score_min']})
        config.update(values)
    validate(config)
    return config


def save_thresholds(db, base, values):
    from .core import validate
    if set(values) != set(THRESHOLD_KEYS):
        raise ValueError('Supply exactly the supported strategy thresholds')
    config = {**base, **values}
    validate(config)
    with db:write_thresholds(db,config,values)
    return config


def write_thresholds(db,config,values,details=None):
    """Caller owns transaction; config must have passed validate."""
    db.execute('INSERT INTO settings VALUES (1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value',
               (json.dumps({key:config[key] for key in THRESHOLD_KEYS}),))
    event=dict(kind='settings',reason='Strategy thresholds updated',values=values)
    event.update(details or {})
    db.execute('INSERT INTO events(time,value) VALUES (?,?)',(time.time(),json.dumps(event)))
