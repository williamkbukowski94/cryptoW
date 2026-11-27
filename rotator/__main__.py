"""CLI, transactional journal, and single-writer service loop."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import sys
import time
from .core import DEFAULTS, initial_state, step, validate, upgrade_settings
from .exchange import Kraken, Market, Snapshot, D


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, time REAL NOT NULL, value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS flags (id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL)')
    db.execute('INSERT OR IGNORE INTO flags VALUES (1,0)')
    db.commit()
    return db


def load(db, config):
    row = db.execute('SELECT value FROM state WHERE id=1').fetchone()
    identity = {k: config[k] for k in ('mode', 'exchange', 'symbols', 'initial_usd')}
    if row:
        state = json.loads(row[0])
        if state['identity'] != identity:
            raise ValueError('Account identity/budget changed. Use a separate --db file for a new experiment')
        return state
    state = initial_state(config)
    state['identity'] = identity
    with db:
        db.execute('INSERT INTO state VALUES (1,?)', (json.dumps(state),))
    return state


def commit(db, state, events):
    # Serialize with pause/resume. A pause issued during data fetching takes priority.
    with db:
        db.execute('BEGIN IMMEDIATE')
        paused = db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0]
        if paused:
            events = [dict(kind='skip', reason='Paused; no simulated orders committed')]
        else:
            db.execute('UPDATE state SET value=? WHERE id=1', (json.dumps(state),))
        db.executemany('INSERT INTO events(time,value) VALUES (?,?)',
                       [(time.time(), json.dumps(e)) for e in events])
    return events


def demo_snapshots(now):
    # Synthetic trend, never presented as historical performance.
    end = int(now // 300) * 300 - 300
    result = {}
    for i, symbol in enumerate(DEFAULTS['symbols']):
        prices = tuple((end - (48-j)*300, D('100') * (1 + D('0.0004')*(5-i)) ** j)
                       for j in range(49))
        mid = prices[-1][1]
        market = Market(symbol, 'demo', D('0.001'), D('0.5'), 6)
        result[symbol] = Snapshot(market, mid*D('0.9999'), mid*D('1.0001'),
                                  D('100'), D('100'), now, prices)
    return result


def main():
    parser = argparse.ArgumentParser(description='Kraken portfolio rotation — paper trading only')
    parser.add_argument('command', choices=['scan', 'run', 'status', 'journal', 'pause', 'resume', 'demo', 'gui'])
    parser.add_argument('--config', type=Path, help='JSON settings file (otherwise built-in defaults)')
    parser.add_argument('--db', type=Path, default=Path('data/paper.sqlite3'))
    args = parser.parse_args()
    os.umask(0o077)
    config = dict(DEFAULTS)
    if args.config:
        custom = upgrade_settings(json.loads(args.config.read_text()))
        unknown = set(custom) - config.keys()
        if unknown:
            parser.error('Unknown settings: ' + ', '.join(sorted(unknown)))
        config.update(custom)
    validate(config)
    if args.command == 'demo':
        state = initial_state(config)
        snapshots = demo_snapshots(time.time())
        if config['symbols'] != DEFAULTS['symbols']:
            raise ValueError('Demo requires the default watchlist')
        events = step(state, snapshots, config, time.time())
        print(json.dumps(dict(source='SYNTHETIC DEMO — no network or saved changes', events=events, portfolio=state), indent=2))
        return
    args.db = args.db.resolve()
    db = connect(args.db)
    try:
        if args.command == 'gui':
            load(db, config)
            from .gui import launch
            launch(db, args.db, config, args.config)
            return
        if args.command in ('pause', 'resume'):
            with db:
                db.execute('UPDATE flags SET paused=? WHERE id=1', (args.command == 'pause',))
            print('Paused' if args.command == 'pause' else 'Resumed (loss-limit halts still apply)')
            return
        if args.command == 'journal':
            for stamp, value in db.execute('SELECT time,value FROM events ORDER BY id DESC LIMIT 50'):
                print(json.dumps(dict(time=stamp, **json.loads(value))))
            return
        if args.command == 'status':
            row = db.execute('SELECT value FROM state WHERE id=1').fetchone()
            print(json.dumps(dict(paused=bool(db.execute('SELECT paused FROM flags').fetchone()[0]),
                                  portfolio=json.loads(row[0]) if row else None), indent=2))
            return
        # Separate process lock prevents double spending and parallel evaluations.
        with open(str(args.db) + '.lock', 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('Another runner already owns this database') from None
            state = load(db, config)
            exchange = Kraken()
            stopping = False
            def stop(_signum, _frame):
                nonlocal stopping
                stopping = True
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            while not stopping:
                started = time.monotonic()
                try:
                    if db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0]:
                        print('Paused', flush=True)
                    else:
                        markets = exchange.markets(config['symbols'])
                        snapshots = {s: exchange.snapshot(m) for s, m in markets.items()}
                        trial = copy.deepcopy(state)
                        events = step(trial, snapshots, config, time.time())
                        events = commit(db, trial, events)
                        # Read committed state; pause may have prevented this trial.
                        state = load(db, config)
                        print(json.dumps(dict(events=events, equity=state['equity'], cash=state['cash'])), flush=True)
                except Exception as exc:
                    with db:
                        db.execute('INSERT INTO events(time,value) VALUES (?,?)',
                                   (time.time(), json.dumps(dict(kind='error', reason=str(exc)))))
                    print(f'Cycle stopped without trading: {exc}', file=sys.stderr, flush=True)
                    if args.command == 'scan':
                        return 1
                if args.command == 'scan':
                    break
                while not stopping and time.monotonic() - started < config['poll_seconds']:
                    time.sleep(0.5)
    finally:
        db.close()

if __name__ == '__main__':
    try:
        sys.exit(main() or 0)
    except (ValueError, RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
