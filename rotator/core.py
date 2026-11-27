"""Deterministic signals, risk controls, and simulated execution."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import math
import statistics
from .exchange import D, Snapshot

DEFAULTS = {
    'exchange': 'kraken', 'mode': 'paper',
    'symbols': ['BTC/USD', 'XMR/USD', 'LTC/USD', 'ETH/USD', 'SOL/USD'],
    'initial_usd': '20', 'max_order_usd': '8', 'cash_reserve_usd': '4',
    'max_positions': 2, 'max_allocation': '0.50',
    'fee_rate': '0.008', 'slippage_rate': '0.001', 'max_spread': '0.005',
    'entry_return': '0.01', 'take_profit_return': '0.03',
    'rotation_fraction': '0.25', 'volatility_ratio': '0.80',
    'cooldown_seconds': 14400, 'daily_loss_usd': '1',
    'max_drawdown_fraction': '0.10', 'poll_seconds': 300, 'settings_version': 2,
}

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
    return result


def validate(c):
    if c['mode'] != 'paper':
        raise ValueError('This release supports paper mode only; no real orders are implemented')
    if c['exchange'] != 'kraken':
        raise ValueError('Only the Kraken adapter is implemented')
    if not c['symbols'] or len(c['symbols']) != len(set(c['symbols'])):
        raise ValueError('Supply unique symbols')
    if any(not s.endswith('/USD') for s in c['symbols']):
        raise ValueError('Only USD-quoted spot markets are supported')
    for key in ('initial_usd', 'max_order_usd', 'cash_reserve_usd', 'daily_loss_usd'):
        value = D(str(c[key]))
        if not value.is_finite() or value <= 0:
            raise ValueError(f'{key} must be finite and positive')
        c[key] = str(value)
    for key in ('max_allocation', 'fee_rate', 'slippage_rate', 'max_spread',
                'entry_return', 'take_profit_return', 'rotation_fraction',
                'volatility_ratio', 'max_drawdown_fraction'):
        value = D(str(c[key]))
        if not value.is_finite() or not 0 < value < 1:
            raise ValueError(f'{key} must be between 0 and 1')
        c[key] = str(value)
    if D(c['cash_reserve_usd']) >= D(c['initial_usd']):
        raise ValueError('Reserve must be below initial balance')
    for key in ('max_positions', 'cooldown_seconds', 'poll_seconds'):
        if type(c[key]) is not int or c[key] <= 0:
            raise ValueError(f'{key} must be a positive integer')
    if c['poll_seconds'] < 30:
        raise ValueError('poll_seconds must be at least 30')


def initial_state(c):
    return dict(cash=c['initial_usd'], positions={}, last_trade=0, last_candle=0,
                fees='0', realized_pnl='0', high_water=c['initial_usd'],
                day='', day_open=c['initial_usd'], daily_halted=False,
                halted=False, equity=c['initial_usd'], valued_at=None)

@dataclass(frozen=True)
class Signal:
    change: Decimal
    recent: Decimal
    previous: Decimal
    volatility: float


def signal(s):
    closes = [p for _, p in s.candles[-(LOOKBACK_BARS+1):]]
    returns = [math.log(float(b / a)) for a, b in zip(closes, closes[1:])]
    return Signal(closes[-1] / closes[0] - 1,
                  closes[-1] / closes[-(HOUR_BARS+1)] - 1,
                  closes[-(HOUR_BARS+1)] / closes[-(2*HOUR_BARS+1)] - 1, statistics.pstdev(returns))


def check_snapshot(s, now):
    values = [s.bid, s.ask, s.bid_quantity, s.ask_quantity]
    if any(not v.is_finite() or v <= 0 for v in values) or s.bid > s.ask:
        raise ValueError(f'{s.market.symbol}: invalid book')
    if not -5 <= now - s.observed_at <= 60:
        raise ValueError(f'{s.market.symbol}: stale quote')
    if len(s.candles) < LOOKBACK_BARS+1:
        raise ValueError(f'{s.market.symbol}: need 49 completed five-minute candles')
    recent = s.candles[-(LOOKBACK_BARS+1):]
    if any(not p.is_finite() or p <= 0 for _, p in recent):
        raise ValueError('Invalid candle close')
    if any(b[0] - a[0] != BAR_SECONDS for a, b in zip(recent, recent[1:])):
        raise ValueError(f'{s.market.symbol}: candle gap')
    age = now - (recent[-1][0] + BAR_SECONDS)
    if not 0 <= age <= BAR_SECONDS + 60:
        raise ValueError(f'{s.market.symbol}: stale or unfinished candle')


def equity(state, snapshots):
    return D(state['cash']) + sum((D(p['quantity']) * snapshots[s].bid
                                   for s, p in state['positions'].items()), D(0))


def fill(state, s, side, desired_quantity, c):
    """A conservative paper fill. Returns a journal record or raises; no partial mutation."""
    q = desired_quantity.quantize(D(1).scaleb(-s.market.quantity_decimals), rounding=ROUND_DOWN)
    price = s.ask * (1 + D(c['slippage_rate'])) if side == 'buy' else s.bid * (1 - D(c['slippage_rate']))
    cost = q * price
    fee = cost * D(c['fee_rate'])
    if q <= 0 or q < s.market.minimum_quantity or cost < s.market.minimum_cost:
        raise ValueError(f'{s.market.symbol}: requested slice below exchange minimum; skipped')
    if cost > D(c['max_order_usd']):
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
        if s.market.symbol not in positions and len(positions) >= c['max_positions']:
            raise ValueError('Position count limit')
        positions[s.market.symbol] = dict(quantity=str(after), cost=str(D(old['cost']) + cost + fee))
        state['cash'] = str(D(state['cash']) - cost - fee)
    else:
        old = positions[s.market.symbol]
        held = D(old['quantity'])
        if q > held:
            raise ValueError('Cannot sell more than bot holds')
        basis = D(old['cost']) * q / held
        state['cash'] = str(D(state['cash']) + cost - fee)
        realized = cost - fee - basis
        state['realized_pnl'] = str(D(state['realized_pnl']) + realized)
        if held == q:
            del positions[s.market.symbol]
        else:
            positions[s.market.symbol] = dict(quantity=str(held - q), cost=str(D(old['cost']) - basis))
    state['fees'] = str(D(state['fees']) + fee)
    return dict(kind='paper_fill', symbol=s.market.symbol, side=side,
                quantity=str(q), price=str(price), fee=str(fee), notional=str(cost),
                realized_pnl=str(realized) if realized is not None else None,
                cash_after=state['cash'])


def step(state, snapshots, config, now):
    """One evaluation; caller commits the state and journal together."""
    c = {**config, '_snapshots': snapshots}
    for s in snapshots.values():
        check_snapshot(s, now)
    if set(snapshots) != set(c['symbols']):
        raise ValueError('Incomplete watchlist; holding valuation must never be guessed')
    if len({s.candles[-1][0] for s in snapshots.values()}) != 1:
        raise ValueError('Markets are on different candle intervals; retry next cycle')
    total = equity(state, snapshots)
    state['equity'], state['valued_at'] = str(total), now
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    if day != state['day']:
        state.update(day=day, day_open=str(total), daily_halted=False)
    state['high_water'] = str(max(total, D(state['high_water'])))
    if D(state['day_open']) - total >= D(c['daily_loss_usd']):
        state['daily_halted'] = True
    if total <= D(state['high_water']) * (1 - D(c['max_drawdown_fraction'])):
        state['halted'] = True
    if state['halted'] or state['daily_halted']:
        return [dict(kind='skip', reason='Loss limit reached; new orders halted (holdings remain exposed)')]
    candle = next(iter(snapshots.values())).candles[-1][0]
    if candle <= state['last_candle']:
        return [dict(kind='skip', reason='This completed candle was already evaluated')]
    state['last_candle'] = candle
    if state['last_trade'] and now - state['last_trade'] < c['cooldown_seconds']:
        return [dict(kind='skip', reason='Trade cooldown active')]
    signals = {s: signal(v) for s, v in snapshots.items()}
    eligible = [s for s, sig in signals.items()
                if sig.change >= D(c['entry_return']) and sig.recent >= 0
                and snapshots[s].spread <= D(c['max_spread'])]
    # Take a quarter of a winner only if a quieter, non-declining destination exists.
    for source in sorted(state['positions']):
        sig = signals[source]
        holding = state['positions'][source]
        net_sale = D(holding['quantity']) * snapshots[source].bid * (1 - D(c['slippage_rate'])) * (1 - D(c['fee_rate']))
        if net_sale <= D(holding['cost']):
            continue
        if sig.change < D(c['take_profit_return']) or sig.recent >= sig.previous:
            continue
        candidates = [s for s in eligible if s != source and
                      signals[s].volatility < sig.volatility * float(c['volatility_ratio'])]
        candidates.sort(key=lambda s: signals[s].volatility)
        for target in candidates:
            import copy
            trial = copy.deepcopy(state)
            try:
                quantity = D(trial['positions'][source]['quantity']) * D(c['rotation_fraction'])
                before = D(trial['cash'])
                sold = fill(trial, snapshots[source], 'sell', quantity, c)
                proceeds = D(trial['cash']) - before
                buy_price = snapshots[target].ask * (1 + D(c['slippage_rate']))
                bought = fill(trial, snapshots[target], 'buy', proceeds / (buy_price * (1 + D(c['fee_rate']))), c)
                # Simulation commits both legs atomically; a live broker cannot assume this.
                trial['last_trade'] = now
                state.clear()
                state.update(trial)
                state['equity'] = str(equity(state, snapshots))
                reason = f'Rotate configured slice {source} → {target}: gain, slowing momentum, lower volatility'
                sold['reason'] = bought['reason'] = reason
                return [sold, bought, dict(kind='decision', reason=reason)]
            except ValueError as exc:
                return [dict(kind='skip', reason=str(exc))]
    # Seed at most two eligible positions; never add to existing holdings here.
    if len(state['positions']) < c['max_positions']:
        candidates = sorted((s for s in eligible if s not in state['positions']),
                            key=lambda s: (-signals[s].change, s))
        skips = []
        for target in candidates:
            s = snapshots[target]
            price = s.ask * (1 + D(c['slippage_rate']))
            budget = min(D(c['max_order_usd']),
                         (D(state['cash']) - D(c['cash_reserve_usd'])) / (1 + D(c['fee_rate'])),
                         total * D(c['max_allocation']) / (1 + D(c['fee_rate'])))
            try:
                event = fill(state, s, 'buy', budget / price, c)
                state['last_trade'] = now
                state['equity'] = str(equity(state, snapshots))
                event['reason'] = 'Initial entry: positive four-hour trend and nonnegative last hour'
                return [event, dict(kind='decision', reason=event['reason'])]
            except ValueError as exc:
                skips.append(str(exc))
        if skips:
            return [dict(kind='skip', reason='; '.join(skips))]
    return [dict(kind='skip', reason='No qualifying rotation or initial entry')]
