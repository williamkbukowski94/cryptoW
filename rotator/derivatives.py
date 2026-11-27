"""Sampled price derivatives; signed values are not prices or predictions."""
from dataclasses import dataclass
from decimal import Decimal

D = Decimal
SAMPLE_SECONDS = 300
CANDLE_SECONDS = 900

@dataclass(frozen=True)
class DerivativeCandle:
    start: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    count: int


def derivatives(points):
    """Backward differences on five-minute closes, timestamped at sample end.

    v(t) = (P(t)-P(t-5min))/5min
    a(t) = (v(t)-v(t-5min))/5min
    Missing intervals break differentiation rather than inventing values.
    """
    ordered = sorted({int(t): D(str(p)) for t,p in points}.items())
    velocity = []
    for (t0,p0),(t1,p1) in zip(ordered,ordered[1:]):
        if t1-t0 != SAMPLE_SECONDS or not all(p.is_finite() and p>0 for p in (p0,p1)):
            continue
        velocity.append((t1,(p1-p0)/D(5)))
    acceleration = []
    for (t0,v0),(t1,v1) in zip(velocity,velocity[1:]):
        if t1-t0 == SAMPLE_SECONDS:
            acceleration.append((t1,(v1-v0)/D(5)))
    return velocity,acceleration


def candles(points, now, window_seconds=86400, interval_seconds=CANDLE_SECONDS):
    """OHLC of derivative samples in 15-minute buckets (not price OHLC).

    A sample at a boundary belongs to the bucket ending there. Edge buckets
    can have fewer than three samples; count is preserved for the tooltip.
    """
    if type(interval_seconds) is not int or interval_seconds<300 or interval_seconds%300:
        raise ValueError('Derivative candle interval must be a multiple of five minutes')
    buckets = {}
    for stamp,value in sorted(points):
        if now-window_seconds <= stamp <= now:
            bucket = (int(stamp)-1)//interval_seconds*interval_seconds
            buckets.setdefault(bucket,[]).append(value)
    return [DerivativeCandle(t,values[0],max(values),min(values),values[-1],len(values))
            for t,values in sorted(buckets.items())]
