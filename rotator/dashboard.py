"""Presentation helpers; no UI, network, or trading side effects."""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

D = Decimal
DISPLAY_ZONE = ZoneInfo('America/New_York')


def money(value, signed=False):
    if value is None:
        return '—'
    return f'{D(str(value)):+,.2f}' if signed else f'${D(str(value)):,.2f}'


def price(value):
    if value is None:
        return '—'
    return f'${D(str(value)):,.2f}' if D(str(value)) >= 1 else f'${D(str(value)):,.6f}'


def quantity(value):
    return format(D(str(value)), '.8f').rstrip('0').rstrip('.') or '0'


def timestamp(value):
    return datetime.fromtimestamp(value, DISPLAY_ZONE).strftime('%b %d  %H:%M:%S')


def visible_series(history, ticks, now):
    """Merge historical closes and observed live ticks in an actual 24-hour window."""
    points = {float(t): D(str(p)) for t,p in history if now-86400 <= t <= now}
    points.update({float(t): D(str(p)) for t,p in ticks if now-86400 <= t <= now})
    return sorted(points.items())


def portfolio_view(state, symbols, quotes, now):
    """Use current bid values only when ALL held positions have fresh quotes."""
    rows = []
    total = D(state['cash'])
    complete = True
    for symbol in symbols:
        holding = state['positions'].get(symbol, {'quantity':'0', 'cost':'0'})
        q = D(holding['quantity'])
        quote = quotes.get(symbol)
        fresh = quote is not None and 0 <= now - quote['observed_at'] <= 30
        value = q * quote['bid'] if fresh else (D(0) if q == 0 else None)
        if value is None:
            complete = False
        else:
            total += value
        rows.append(dict(symbol=symbol, quantity=q, value=value,
                         unrealized=value-D(holding['cost']) if value is not None else None))
    return dict(rows=rows, equity=total if complete else None,
                cash=D(state['cash']), fees=D(state['fees']), realized=D(state['realized_pnl']))
