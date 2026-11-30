"""Deterministic signals, risk controls, and simulated execution."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN, ROUND_UP
import math
import statistics
from .exchange import D, Snapshot

DEFAULTS = {
    'required_conditions': 2, 'min_efficiency': '0.35', 'reentry_seconds':300,
    'entry_sizing_fraction':'0', 'time_exit_enabled':True,
    'exchange': 'kraken', 'mode': 'paper',
    'symbols': ['BTC/USD', 'XMR/USD', 'LTC/USD', 'ETH/USD', 'SOL/USD'],
    'initial_usd': '20', 'max_order_usd': '8', 'cash_reserve_usd': '4',
    'max_positions': 0, 'max_allocation': '0.50',
    'fee_rate': '0.008', 'slippage_rate': '0.001', 'max_spread': '0.005',
    'entry_return': '0.01', 'take_profit_return': '0.03',
    'min_recent_return': '0', 'slowdown_margin': '0',
    'rotation_fraction': '0.25', 'volatility_ratio': '0.80',
    'exploratory_paper': False, 'stop_loss_fraction': '0.02', 'entry_score_min': '0.66', 'evidence_min_samples': 20, 'profit_horizon_seconds': 3600, 'resize_minimum_orders': True, 'target_profit_usd': '0.01', 'cooldown_seconds': 10, 'daily_loss_usd': '1',
    'max_drawdown_fraction': '0.10', 'poll_seconds': 10, 'settings_version': 3,
}

MAX_HOLD_SECONDS = 28*86400

BAR_SECONDS = 300
LOOKBACK_BARS = 48
HOUR_BARS = 12


def upgrade_settings(settings):
    """Upgrade the previous default cadence while preserving custom settings."""
    result = dict(settings)
    if result.get('settings_version', 1) < 2:
        if result.get('poll_seconds', 900) == 900:
            result['poll_seconds'] = 300
        result['settings_version'] = 2
    if result.get('settings_version', 1) < 3:
        result['poll_seconds'] = 10
        if result.get('cooldown_seconds', 14400) == 14400:
            result['cooldown_seconds'] = 10
        result['settings_version'] = 3
    if 'entry_score_min' in result and 'required_conditions' not in result:
        from decimal import ROUND_CEILING
        result['required_conditions']=int((D(str(result['entry_score_min']))*3).to_integral_value(rounding=ROUND_CEILING))
    return result


def validate(c):
    if type(c.get('exploratory_paper',False)) is not bool:
        raise ValueError('exploratory_paper must be boolean')
    if type(c.get('resize_minimum_orders',True)) is not bool:
        raise ValueError('resize_minimum_orders must be boolean')
    if type(c['required_conditions']) is not int or not 1<=c['required_conditions']<=3:
        raise ValueError('required_conditions must be 1, 2 or 3')
    if type(c['time_exit_enabled']) is not bool:
        raise ValueError('time_exit_enabled must be boolean')
    if type(c['reentry_seconds']) is not int or not 10<=c['reentry_seconds']<=86400:
        raise ValueError('reentry_seconds must be between 10 and 86400')
    for key in ('min_efficiency','entry_sizing_fraction'):
        value=D(str(c[key]))
        if not value.is_finite() or not 0<=value<=1:raise ValueError(f'{key} must be between 0 and 1')
        c[key]=str(value)
    if c['mode'] != 'paper':
        raise ValueError('This release supports paper mode only; no real orders are implemented')
    if c['exchange'] != 'kraken':
        raise ValueError('Only the Kraken adapter is implemented')
    if not c['symbols'] or len(c['symbols']) != len(set(c['symbols'])):
        raise ValueError('Supply unique symbols')
    if any(not s.endswith('/USD') for s in c['symbols']):
        raise ValueError('Only USD-quoted spot markets are supported')
    for key in ('initial_usd', 'max_order_usd', 'cash_reserve_usd', 'daily_loss_usd', 'target_profit_usd'):
        value = D(str(c[key]))
        if not value.is_finite() or value <= 0:
            raise ValueError(f'{key} must be finite and positive')
        c[key] = str(value)
    for key in ('max_allocation', 'fee_rate', 'slippage_rate', 'max_spread',
                'entry_return', 'take_profit_return', 'rotation_fraction',
                'volatility_ratio', 'max_drawdown_fraction', 'stop_loss_fraction', 'entry_score_min'):
        value = D(str(c[key]))
        if not value.is_finite() or not 0 < value < 1:
            raise ValueError(f'{key} must be between 0 and 1')
        c[key] = str(value)
    for key in ('min_recent_return', 'slowdown_margin'):
        value = D(str(c[key]))
        if not value.is_finite() or not -1 < value < 1 or (key == 'slowdown_margin' and value < 0):
            raise ValueError(f'{key} is outside its supported range')
        c[key] = str(value)
    if D(c['cash_reserve_usd']) >= D(c['initial_usd']):
        raise ValueError('Reserve must be below initial balance')
    for key in ('cooldown_seconds', 'poll_seconds'):
        if type(c[key]) is not int or c[key] <= 0:
            raise ValueError(f'{key} must be a positive integer')
    horizon=c.get('profit_horizon_seconds',3600)
    if type(horizon) is not int or not 1 <= horizon <= MAX_HOLD_SECONDS:
        raise ValueError('profit_horizon_seconds must be an integer from 1 to 2419200 (28 days)')
    if type(c['evidence_min_samples']) is not int or c['evidence_min_samples']<20:
        raise ValueError('evidence_min_samples must be an integer >=20')
    if D(c['cash_reserve_usd'])<D('.10'):
        raise ValueError('Cash reserve must be at least $0.10')
    if c['poll_seconds'] < 10:
        raise ValueError('poll_seconds must be at least 10')


def initial_state(c):
    return dict(policy_version=1,cash=c['initial_usd'], positions={}, last_trade=0, last_candle=0,
                fees='0', realized_pnl='0', high_water=c['initial_usd'],
                day='', day_open=c['initial_usd'], daily_halted=False,
                halted=False, equity=c['initial_usd'], valued_at=None)

@dataclass(frozen=True)
class Signal:
    change: Decimal
    recent: Decimal
    previous: Decimal
    volatility: float
    momentum_seconds: int = 3600


def signal(s):
    closes = [p for _, p in s.candles[-(LOOKBACK_BARS+1):]]
    returns = [math.log(float(b / a)) for a, b in zip(closes, closes[1:])]
    return Signal(closes[-1] / closes[0] - 1,
                  closes[-1] / closes[-(HOUR_BARS+1)] - 1,
                  closes[-(HOUR_BARS+1)] / closes[-(2*HOUR_BARS+1)] - 1, statistics.pstdev(returns))


def adaptive_signal(snapshot, state, now):
    """12m history immediately, growing to 60m since first strategy evaluation.

    Compare the two halves of that window to detect momentum slowdown. Only
    completed one-minute closes count; never fabricate sub-minute observations.
    Older five-minute snapshot adapters retain their legacy signal contract.
    """
    if snapshot.bar_seconds!=60:
        return signal(snapshot),dict(mode='legacy',trend_seconds=14400,momentum_seconds=3600)
    elapsed=max(0,now-state.get('signal_started_at',now))
    desired=min(60,12+int(elapsed//60))
    available=len(snapshot.candles)-1
    bars=min(desired,available)
    bars-=bars%2
    if bars<12:
        raise ValueError('Need at least 12 minutes of completed one-minute history')
    closes=[price for _,price in snapshot.candles[-(bars+1):]]
    half=bars//2
    returns=[math.log(float(b/a)) for a,b in zip(closes,closes[1:])]
    result=Signal(closes[-1]/closes[0]-1,closes[-1]/closes[-(half+1)]-1,
                  closes[-(half+1)]/closes[0]-1,statistics.pstdev(returns),half*60)
    return result,dict(mode='adaptive',trend_seconds=bars*60,momentum_seconds=half*60,
        desired_trend_seconds=desired*60,
        note='12m minimum growing to 60m; recent half compared with previous half. Historical prices available immediately; growth limited by available complete bars.')


def check_snapshot(s, now):
    values = [s.bid, s.ask, s.bid_quantity, s.ask_quantity]
    if any(not v.is_finite() or v <= 0 for v in values) or s.bid > s.ask:
        raise ValueError(f'{s.market.symbol}: invalid book')
    if not -5 <= now - s.observed_at <= 60:
        raise ValueError(f'{s.market.symbol}: stale quote')
    required=13 if s.bar_seconds==60 else LOOKBACK_BARS+1
    if s.bar_seconds not in (60,300):
        raise ValueError('Unsupported snapshot candle interval')
    if len(s.candles) < required:
        raise ValueError(f'{s.market.symbol}: need {required} completed candles at {s.bar_seconds}s spacing')
    recent = s.candles[-(min(61,len(s.candles)) if s.bar_seconds==60 else LOOKBACK_BARS+1):]
    if any(not p.is_finite() or p <= 0 for _, p in recent):
        raise ValueError('Invalid candle close')
    if any(b[0] - a[0] != s.bar_seconds for a, b in zip(recent, recent[1:])):
        raise ValueError(f'{s.market.symbol}: candle gap')
    age = now - (recent[-1][0] + s.bar_seconds)
    if not 0 <= age <= s.bar_seconds + 60:
        raise ValueError(f'{s.market.symbol}: stale or unfinished candle')


def equity(state, snapshots):
    return D(state['cash']) + sum((D(p['quantity']) * snapshots[s].bid
                                   for s, p in state['positions'].items()), D(0))


def minimum_order(snapshot,side,config,desired_quantity=None):
    """Precision-aware quantity AND notional requirements at modeled fill price."""
    price=snapshot.ask*(1+D(config['slippage_rate'])) if side=='buy' else snapshot.bid*(1-D(config['slippage_rate']))
    unit=D(1).scaleb(-snapshot.market.quantity_decimals)
    required=max(snapshot.market.minimum_quantity,snapshot.market.minimum_cost/price).quantize(unit,rounding=ROUND_UP)
    # Decimal division may round a boundary below the exact notional minimum.
    if required*price<snapshot.market.minimum_cost:required+=unit
    result=dict(symbol=snapshot.market.symbol,side=side,price=str(price),
        exchange_minimum_quantity=str(snapshot.market.minimum_quantity),exchange_minimum_cost=str(snapshot.market.minimum_cost),
        required_quantity=str(required),minimum_notional=str(required*price),
        minimum_cash=str(required*price*(1+D(config['fee_rate']))) if side=='buy' else None)
    if desired_quantity is not None:
        q=max(D(0),desired_quantity).quantize(unit,rounding=ROUND_DOWN)
        ok=q>=required and q*price>=snapshot.market.minimum_cost
        result.update(requested_quantity=str(q),requested_notional=str(q*price),passed=ok,
            reason=(f"{snapshot.market.symbol}: requested {q} coins (${q*price:.6f}); needs >= {required} coins and >= ${snapshot.market.minimum_cost} order value (minimum sized order ${required*price:.6f}, fees extra)"))
    return result


def fill(state, s, side, desired_quantity, c):
    """A conservative paper fill. Returns a journal record or raises; no partial mutation."""
    requirements=minimum_order(s,side,c,desired_quantity)
    if not requirements['passed']:
        raise ValueError(requirements['reason'])
    q=D(requirements['requested_quantity'])
    price=D(requirements['price'])
    cost=q*price
    fee=cost*D(c['fee_rate'])
    if cost > D(c['max_order_usd']) and not (side=='sell' and c.get('_exit')):
        raise ValueError('Order exceeds configured dollar limit')
    if q > (s.ask_quantity if side == 'buy' else s.bid_quantity):
        raise ValueError('Insufficient displayed top-of-book liquidity')
    if s.spread > D(c['max_spread']):
        raise ValueError('Spread exceeds limit')
    realized = None
    positions = state['positions']
    if side == 'buy':
        if D(state['cash']) - cost - fee < D(c['cash_reserve_usd']):
            raise ValueError('Cash reserve would be breached')
        old = positions.get(s.market.symbol, {'quantity': '0', 'cost': '0'})
        after = D(old['quantity']) + q
        if after * s.ask > equity(state, c['_snapshots']) * D(c['max_allocation']):
            raise ValueError('Coin allocation limit would be breached')
        positions[s.market.symbol] = dict(quantity=str(after), cost=str(D(old['cost']) + cost + fee),opened_at=old.get('opened_at',c.get('_now')),position_id=old.get('position_id',f'{s.market.symbol}:{c.get("_now")}'))
        state['cash'] = str(D(state['cash']) - cost - fee)
    else:
        old = positions[s.market.symbol]
        held = D(old['quantity'])
        if q > held:
            raise ValueError('Cannot sell more than bot holds')
        remaining=held-q
        if remaining>0 and not minimum_order(s,'sell',c,remaining)['passed']:
            raise ValueError(f'Partial sale would leave unsellable dust ({remaining} {s.market.symbol}); preview a full sale instead')
        basis = D(old['cost']) * q / held
        state['cash'] = str(D(state['cash']) + cost - fee)
        realized = cost - fee - basis
        state['realized_pnl'] = str(D(state['realized_pnl']) + realized)
        if held == q:
            del positions[s.market.symbol]
        else:
            positions[s.market.symbol] = {**old,'quantity':str(held-q),'cost':str(D(old['cost'])-basis)}
    if side=='sell' and c.get('_now') is not None:
        state.setdefault('reentry',{})[s.market.symbol]=dict(time=c['_now'],bar=s.candles[-1][0])
    state['fees'] = str(D(state['fees']) + fee)
    return dict(kind='paper_fill', symbol=s.market.symbol, side=side,
                quantity=str(q), price=str(price), fee=str(fee), notional=str(cost),
                realized_pnl=str(realized) if realized is not None else None,
                cash_after=state['cash'],market_requirements=requirements,position_id=positions.get(s.market.symbol,old if side=='sell' else {}).get('position_id'),allocated_cost=str(basis) if side=='sell' else None)


def step(state, snapshots, config, now, report=None):
    """Execute exactly the plan exposed by the evaluation panel."""
    from .evaluation import evaluate
    report = report or evaluate(state, snapshots, config, now)
    updated = report['risk_state']
    if report['chosen'] is not None:
        plan = report['candidates'][report['chosen']]
        updated = plan['state']
        events = plan['events']
    else:
        best = report['best']
        failures = [check['label'] + ': ' + check['actual'] for check in best['checks'] if not check['passed']]
        reason = '; '.join(failures) or 'No qualifying rotation or initial entry'
        if updated['halted'] or updated['daily_halted']:
            reason = 'Loss limit reached; new orders halted (holdings remain exposed)'
        elif now < state.get('last_evaluation', 0) + config['poll_seconds']:
            reason = 'This evaluation interval was already evaluated'
        elif state['last_trade'] and now-state['last_trade'] < config['cooldown_seconds']:
            reason = 'Trade cooldown active'
        events = [dict(kind='skip',reason=reason)]
    updated['last_evaluation'] = now if now >= state.get('last_evaluation', 0)+config['poll_seconds'] else state.get('last_evaluation', 0)
    updated['last_candle'] = max(state['last_candle'], report['candle'])
    state.clear()
    state.update(updated)
    return events
