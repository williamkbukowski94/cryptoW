"""Exchange-neutral data contract and read-only Kraken implementation."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

D = Decimal

@dataclass(frozen=True)
class Market:
    symbol: str
    exchange_id: str
    minimum_quantity: Decimal
    minimum_cost: Decimal
    quantity_decimals: int

@dataclass(frozen=True)
class Snapshot:
    market: Market
    bid: Decimal
    ask: Decimal
    bid_quantity: Decimal
    ask_quantity: Decimal
    observed_at: float
    candles: tuple[tuple[int, Decimal], ...]
    bar_seconds: int = 300
    history_revision: int = 0
    history_limit: int = 10080

    @property
    def mid(self):
        return (self.bid + self.ask) / 2

    @property
    def spread(self):
        return (self.ask - self.bid) / self.mid

class Exchange(Protocol):
    """Implement these methods to replace Kraken; strategy knows no API names."""
    name: str
    def markets(self, symbols: list[str]) -> dict[str, Market]: ...
    def snapshot(self, market: Market) -> Snapshot: ...
    def history(self, market: Market, since: int) -> list[tuple[int, Decimal]]: ...
    def quotes(self, markets: dict[str, Market]) -> dict[str, dict]: ...

class Kraken:
    name = 'kraken'
    base_url = 'https://api.kraken.com/0/public/'

    def __init__(self):
        self.last_request = 0.0
        self.cache = {}

    def _get(self, method, **params):
        ttl = 60 if method in ('AssetPairs','SystemStatus') else (int(params.get('interval',5))*60 if method=='OHLC' else 0)
        key=(method,tuple(sorted(params.items())),int(time.time()//(int(params.get('interval',5))*60)) if method=='OHLC' else 0)
        cached=self.cache.get(key)
        if cached and time.monotonic()-cached[0]<ttl:
            return cached[1]
        # Sequential requests, spaced conservatively. GETs only: no account access.
        time.sleep(max(0, 1.1 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        request = Request(self.base_url + method + '?' + urlencode(params),
                          headers={'User-Agent': 'kraken-rotator-paper/0.1'})
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
        if payload.get('error'):
            raise RuntimeError('Kraken: ' + ', '.join(payload['error']))
        if len(self.cache)>100:
            self.cache.clear()
        self.cache[key]=(time.monotonic(),payload['result'])
        return payload['result']

    def markets(self, symbols):
        if self._get('SystemStatus')['status'] != 'online':
            raise RuntimeError('Kraken is not online; no simulation orders allowed')
        pairs = self._get('AssetPairs')
        found = {}
        for key, item in pairs.items():
            symbol = item.get('wsname', '').replace('XBT/', 'BTC/')
            if symbol not in symbols or item.get('status') != 'online':
                continue
            if not item.get('ordermin') or not item.get('costmin'):
                continue  # Fail closed when minimums are unavailable.
            found[symbol] = Market(symbol, key, D(item['ordermin']),
                                   D(item['costmin']), int(item['lot_decimals']))
        missing = set(symbols) - found.keys()
        if missing:
            raise RuntimeError('Unavailable markets or missing minimums: ' + ', '.join(sorted(missing)))
        return found

    def snapshot(self, market):
        result = self._get('OHLC', pair=market.exchange_id, interval=1)
        rows = next(value for key, value in result.items() if key != 'last')
        # Kraken always includes the unfinished candle as its last row.
        candles = tuple((int(row[0]), D(row[4])) for row in rows[:-1])
        book = next(iter(self._get('Depth', pair=market.exchange_id, count=1).values()))
        bid, ask = book['bids'][0], book['asks'][0]
        return Snapshot(market, D(bid[0]), D(ask[0]), D(bid[1]), D(ask[1]),
                        time.time(), candles, 60)

    def history(self, market: Market, since: int) -> list[tuple[int, Decimal]]:
        """Completed five-minute closes; timestamp each close at interval end."""
        result = self._get('OHLC', pair=market.exchange_id, interval=5, since=since-300)
        rows = next(value for key, value in result.items() if key != 'last')
        return [(int(row[0])+300, D(row[4])) for row in rows[:-1]
                if int(row[0])+300 >= since]

    def quotes(self, markets: dict[str, Market]) -> dict[str, dict]:
        """Fetch all watched tickers in one public request."""
        result = self._get('Ticker', pair=','.join(m.exchange_id for m in markets.values()))
        observed = time.time()
        quotes = {}
        for symbol, market in markets.items():
            value = result[market.exchange_id]
            last, bid, ask = D(value['c'][0]), D(value['b'][0]), D(value['a'][0])
            if any(not v.is_finite() or v <= 0 for v in (last, bid, ask)) or bid > ask:
                raise ValueError(f'{symbol}: invalid ticker')
            quotes[symbol] = dict(last=last, bid=bid, ask=ask, observed_at=observed)
        return quotes
