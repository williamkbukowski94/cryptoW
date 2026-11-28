"""Entry conditions, cost comparisons and persistent per-coin re-entry rules."""
from decimal import Decimal,ROUND_CEILING
D=Decimal


def required_count(config):
    return config.get('required_conditions',int((D(config['entry_score_min'])*3).to_integral_value(rounding=ROUND_CEILING)))


def entry_conditions(snapshot,sig,window,config):
    n=window['trend_seconds']//snapshot.bar_seconds
    prices=[p for _,p in snapshot.candles[-(n+1):]]
    travel=sum((abs(b-a) for a,b in zip(prices,prices[1:])),D(0))
    efficiency=abs(prices[-1]-prices[0])/travel if travel else D(0)
    rows=[dict(label='Trend rise',actual=str(sig.change),threshold=str(config['entry_return']),passed=sig.change>=D(config['entry_return'])),
          dict(label='Recent rise',actual=str(sig.recent),threshold=str(config['min_recent_return']),passed=sig.recent>=D(config['min_recent_return'])),
          dict(label='Directional efficiency',actual=str(efficiency),threshold=str(config['min_efficiency']),passed=efficiency>=D(config['min_efficiency']))]
    return rows,efficiency


def round_trip_cost(snapshot,config):
    entry=snapshot.ask*(1+D(config['slippage_rate']))*(1+D(config['fee_rate']))
    exit_value=snapshot.bid*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))
    return entry/exit_value-1


def reentry_status(updated,symbol,candle,now,qualifies,config):
    barrier=updated.setdefault('reentry',{}).get(symbol)
    if not barrier:return True,'No previous exit'
    if now<barrier['time']:
        return False,'Clock precedes recorded exit; waiting for recovery'
    if candle>barrier['bar'] and not qualifies:
        barrier.setdefault('reset_bar',candle)
    elapsed=now-barrier['time']
    reset=barrier.get('reset_bar')
    ready=elapsed>=config['reentry_seconds'] and reset is not None and candle>reset and qualifies
    return ready,(f'{elapsed:.0f}/{config["reentry_seconds"]}s since exit; reset bar {reset}; current bar {candle}. '
                  'Needs a post-exit nonqualifying bar followed by a later qualifying bar.')


def buy_budget(state,snapshots,config):
    from .core import equity
    total=equity(state,snapshots)
    cap=D(config['max_order_usd'])
    if D(config['entry_sizing_fraction'])>0:
        cap=min(cap,total*D(config['entry_sizing_fraction']))
    return max(D(0),min(cap,(D(state['cash'])-D(config['cash_reserve_usd']))/(1+D(config['fee_rate'])),
        total*D(config['max_allocation'])/(1+D(config['fee_rate']))))
