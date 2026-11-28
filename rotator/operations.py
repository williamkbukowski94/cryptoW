"""Serialized paper-account writes shared by GUI and automatic runner."""
from contextlib import contextmanager
import copy
import fcntl
import time
from .core import D, fill, equity
from .evaluation import risk_state, validate_market_data
from .exchange import Kraken
from .storage import connect, load, commit, effective_config


@contextmanager
def trade_lock(path, blocking=True):
    with open(str(path)+'.trade.lock','a') as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            raise RuntimeError('Account is updating; please try again') from None
        try:
            yield
        finally:
            fcntl.flock(handle,fcntl.LOCK_UN)


def fetch_snapshots(base, exchange=None):
    exchange=exchange or Kraken()
    markets=exchange.markets(base['symbols'])
    return {symbol:exchange.snapshot(market) for symbol,market in markets.items()}


def manual_order(path,base,symbol,side,notional,execute=False,snapshots=None,now=None,sell_all=False):
    """Manual paper orders bypass signals/cooldown, never execution or risk limits."""
    try:
        amount=D(1) if sell_all else D(str(notional))
    except ArithmeticError:
        raise ValueError('Enter a finite positive USD order value') from None
    if not amount.is_finite() or amount<=0:
        raise ValueError('Enter a finite positive USD order value')
    if sell_all and side!='sell':raise ValueError('Full sale requires sell side')
    if side not in ('buy','sell') or symbol not in base['symbols']:
        raise ValueError('Invalid coin or order side')
    snapshots=fetch_snapshots(base) if snapshots is None else snapshots
    db=connect(path)
    try:
        with trade_lock(path):
            now=time.time() if now is None else now
            config=effective_config(db,base)
            validate_market_data(snapshots,config,now)
            from .telemetry import remember_bars
            snapshots=remember_bars(db,snapshots,config)
            state=load(db,config)
            if db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0]:
                raise ValueError('Trading is paused; resume before a manual paper order')
            trial=risk_state(state,snapshots,config,now)
            if side=='buy' and (trial['halted'] or trial['daily_halted']):
                raise ValueError('Loss limit active; manual orders are halted too')
            if side=='sell' and symbol not in trial['positions']:
                raise ValueError('This paper account does not hold that coin')
            snapshot=snapshots[symbol]
            price=snapshot.ask*(1+D(config['slippage_rate'])) if side=='buy' else snapshot.bid*(1-D(config['slippage_rate']))
            desired=D(trial['positions'][symbol]['quantity']) if sell_all else amount/price
            event=fill(trial,snapshot,side,desired,{**config,'_snapshots':snapshots,'_now':now,'_exit':side=='sell'})
            event.update(origin='manual',reason=f'Manual paper {side}: user requested {"full holding" if sell_all else "$"+str(amount)+" order value"}; fees additional')
            from .evaluation import evaluate, public_report
            event['decision_context']=dict(settings=config, automatic_checks_bypassed=True,
                evaluation=public_report(evaluate(state,snapshots,config,now)),
                equity_before=str(equity(state,snapshots)),equity_after=str(equity(trial,snapshots)))
            trial['last_trade']=now
            trial['equity']=str(equity(trial,snapshots))
            from .telemetry import record,market_record
            audit=dict(time=now,source='manual_order' if execute else 'manual_preview',status='evaluated',settings=config,before=state,market=market_record(snapshots),result=event['decision_context']['evaluation'],manual_signal_bypass=True)
            if execute:
                events=commit(db,trial,[event],audit=audit)
                if events[0]['kind']!='paper_fill':
                    raise ValueError(events[0]['reason'])
            else:
                with db:record(db,{**audit,'committed':False,'after':state})
            return dict(executed=execute,event=event,equity=trial['equity'])
    finally:
        db.close()
