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
    db.execute('INSERT OR IGNORE INTO flags VALUES (1,0)')
    db.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)')
    from .telemetry import setup
    setup(db)
    db.commit()
    return db


def load(db, config):
    row = db.execute('SELECT value FROM state WHERE id=1').fetchone()
    identity = {k: config[k] for k in ('mode', 'exchange', 'symbols', 'initial_usd')}
    if row:
        state = json.loads(row[0])
        if state['identity'] != identity:
            raise ValueError('Account identity/budget changed. Use a separate --db file for a new experiment')
        for symbol,position in state['positions'].items():
            if not position.get('opened_at'):
                stamps=[stamp for stamp,value in db.execute('SELECT time,value FROM events ORDER BY id') if (event:=json.loads(value)).get('symbol')==symbol and event.get('side')=='buy']
                position['opened_at']=max(stamps) if stamps else None
                position['position_id']=f'legacy:{symbol}:{position["opened_at"]}'
        return state
    state = initial_state(config)
    state['identity'] = identity
    with db:
        db.execute('INSERT INTO state VALUES (1,?)', (json.dumps(state),))
    return state


def commit(db, state, events, audit=None):
    # Serialize with pause/resume. A pause issued during data fetching takes priority.
    with db:
        db.execute('BEGIN IMMEDIATE')
        paused = db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0]
        if paused:
            events = [dict(kind='skip', reason='Paused; no simulated orders committed')]
        else:
            db.execute('UPDATE state SET value=? WHERE id=1', (json.dumps(state),))
        if audit is not None:
            from .telemetry import record
            audit={**audit,'committed':not bool(paused),'after':state if not paused else audit.get('before')}
            evaluation_id=record(db,audit)
            events=[{**event,'evaluation_id':evaluation_id} for event in events]
        db.executemany('INSERT INTO events(time,value) VALUES (?,?)',
                       [(time.time(), json.dumps(e)) for e in events])
    return events



THRESHOLD_KEYS = ('entry_return', 'min_recent_return', 'take_profit_return',
                  'slowdown_margin', 'volatility_ratio', 'max_spread', 'rotation_fraction', 'cooldown_seconds', 'target_profit_usd', 'fee_rate', 'slippage_rate', 'resize_minimum_orders', 'profit_horizon_seconds', 'cash_reserve_usd', 'stop_loss_fraction', 'entry_score_min', 'exploratory_paper')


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
        config.update(values)
    validate(config)
    return config


def save_thresholds(db, base, values):
    from .core import validate
    if set(values) != set(THRESHOLD_KEYS):
        raise ValueError('Supply exactly the supported strategy thresholds')
    config = {**base, **values}
    validate(config)
    with db:
        db.execute('INSERT INTO settings VALUES (1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value',
                   (json.dumps({key: config[key] for key in THRESHOLD_KEYS}),))
        db.execute('INSERT INTO events(time,value) VALUES (?,?)',
                   (time.time(), json.dumps(dict(kind='settings', reason='Strategy thresholds updated', values=values))))
    return config
