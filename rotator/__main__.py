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


from .storage import connect, load, commit, effective_config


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
    parser.add_argument('command', choices=['scan', 'run', 'status', 'journal', 'pause', 'resume', 'demo', 'gui','supervise'])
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
    from .network_control import is_offline,register_process
    if args.command in ('run','scan','supervise') and is_offline():
        raise RuntimeError('cryptoW is OFFLINE; open the GUI and press Go online first')
    if args.command in ('gui','run','scan','supervise'):register_process(args.command,args.db)
    db = connect(args.db)
    try:
        if args.command=='supervise':
            from .supervisor import supervise
            supervise(args.db,args.config)
            return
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
            base_config = dict(config)
            state = load(db, config)
            from .maintenance import health,ensure_space,maintain
            with db:db.execute('UPDATE flags SET stop_requested=0 WHERE id=1')
            exchange = Kraken()
            stopping = False
            def stop(_signum, _frame):
                nonlocal stopping
                stopping = True
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            import uuid
            from .telemetry import record
            from . import __version__
            session_id=str(uuid.uuid4())
            with db:record(db,dict(time=time.time(),source='runner',status='session_start',session_id=session_id,app_version=__version__,settings=config))
            failures=0
            while not stopping:
                if is_offline() or db.execute('SELECT stop_requested FROM flags WHERE id=1').fetchone()[0]:break
                started = time.monotonic()
                try:
                    free=ensure_space(args.db)
                    health(db,status='maintenance',pid=os.getpid(),session_id=session_id,disk_free_bytes=free,last_attempt=time.time())
                    warnings=maintain(db,args.db)
                    health(db,maintenance_warning='; '.join(warnings) if warnings else None)
                    if db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0]:
                        from .telemetry import record
                        with db: record(db,dict(time=time.time(),session_id=session_id,source='runner',status='paused',reason='User pause blocks all orders'))
                        health(db,status='paused',pid=os.getpid())
                        print('Paused', flush=True)
                    else:
                        markets = exchange.markets(config['symbols'])
                        snapshots = {s: exchange.snapshot(m) for s, m in markets.items()}
                        from .telemetry import remember_bars,market_record
                        snapshots=remember_bars(db,snapshots,effective_config(db,base_config))
                        from .operations import trade_lock
                        with trade_lock(args.db):
                            config = effective_config(db, base_config)
                            state = load(db, config)
                            trial = copy.deepcopy(state)
                            from .evaluation import evaluate,public_report
                            now=time.time()
                            report=evaluate(trial,snapshots,config,now)
                            audit=dict(time=now,session_id=session_id,source='runner',status='evaluated',settings=config,before=state,market=market_record(snapshots),result=public_report(report),cycle_started_monotonic=started)
                            events = step(trial, snapshots, config, now,report=report)
                            events = commit(db, trial, events,audit=audit)
                            state = load(db, config)
                            from .tuning import tick
                            try:tick(db,base_config,state,snapshots,now)
                            except Exception as tuning_error:
                                from .performance import set_meta
                                with db:set_meta(db,'tuning_status',dict(reason='Tuning error; account policy unchanged: '+str(tuning_error)))
                        health(db,status='running',pid=os.getpid(),last_success=time.time(),error=None,failures=0)
                        failures=0
                        short_events=[{k:v for k,v in event.items() if k not in ('decision_context','market_requirements')} for event in events]
                        print(json.dumps(dict(events=short_events,equity=state['equity'],cash=state['cash'])),flush=True)
                except Exception as exc:
                    failures+=1
                    try:
                        with db:
                            from .telemetry import record
                            record(db,dict(time=time.time(),session_id=session_id,source='runner',status='error',error=str(exc)))
                            db.execute('INSERT INTO events(time,value) VALUES (?,?)',(time.time(),json.dumps(dict(kind='error',reason=str(exc)))))
                        health(db,status='retrying',pid=os.getpid(),error=str(exc),failures=failures,retry_seconds=min(300,2**min(failures,8)))
                    except sqlite3.Error:
                        pass  # Disk-full failures cannot safely commit paper orders or error records.
                    print(f'Cycle stopped without trading: {exc}', file=sys.stderr, flush=True)
                    if args.command == 'scan':
                        return 1
                if args.command == 'scan':
                    break
                # Space completed decisions, not request starts; fetch latency varies.
                finished = time.monotonic()
                while not stopping and time.monotonic() - finished < max(config['poll_seconds'],min(300,2**min(failures,8)) if failures else 0):
                    if is_offline() or db.execute('SELECT stop_requested FROM flags WHERE id=1').fetchone()[0]:
                        stopping=True
                        break
                    time.sleep(0.5)
    finally:
        if 'session_id' in locals():
            try:
                with db:record(db,dict(time=time.time(),source='runner',status='session_stop',session_id=session_id))
                health(db,status='stopped',pid=None)
            except sqlite3.Error:pass
        db.close()

if __name__ == '__main__':
    try:
        sys.exit(main() or 0)
    except (ValueError, RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
