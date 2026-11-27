# Trading rules and architecture

- Start with $20 simulated USD, a $4 minimum cash reserve, $8 maximum order notional,
  at most two coin holdings, and a 50% maximum allocation per coin at purchase time.
  Price changes can subsequently move an allocation above that limit.
- Evaluate every five minutes, once per completed bar.
- Use 49 completed five-minute candle closes to measure a four-hour return. Never use
  Kraken's unfinished last candle. Reject missing, stale, inconsistent or gapped data.
- Initially buy the strongest eligible unheld coin: four-hour gain at least 1%,
  configurable minimum last-hour return (default 0%), and spread no more than 0.5%.
- Allow at most one entry or rotation per configured cooldown (default four hours); evaluate each completed
  candle once, including decisions to skip. Settings are in `config.json`.
- Rotate a configured 25% slice of a holding when its four-hour gain reaches 3%,
  its last-hour momentum is weaker than the preceding hour, and selling the holding
  would produce a net profit relative to its recorded fee-inclusive cost basis.
  The destination must meet the entry rules and have return volatility below 80%
  of the source's volatility. Choose the lowest-volatility eligible destination.
- Skip the entire proposed rotation when either leg breaches a minimum, reserve,
  allocation, position count, liquidity, spread or order-size limit. Never enlarge
  a requested slice to meet minimums. At $20, many partial rotations may be skipped.
- Model buys at ask plus 0.1% slippage and sells at bid minus 0.1%, with a configurable
  0.8% fee per order. Check actual account fees before using these assumptions for
  decisions. Quantities round down to Kraken's reported precision. Require displayed
  top-of-book liquidity for the full simulated quantity.
- Halt new orders after a $1 decline from the day's first observed portfolio value.
  The daily halt resets on the next UTC day. A 10% decline from observed high-water
  equity latches a persistent halt for that experiment. Resume does not clear loss
  halts. A new database starts a separate experiment; do not use it to disguise losses.

Loss limits do not liquidate holdings or guarantee a maximum loss. Holdings remain
exposed while paused, halted or offline. Intracycle losses can exceed configured limits.
There is no automatic sale simply because a holding falls. USD is used as the reserve
and intermediate asset; no blockchain transfers are simulated.

## Structure and exchange replacement

```text
rotator/exchange.py   Exchange protocol, normalized Market/Snapshot, Kraken adapter
rotator/core.py       Signals, sizing, risk checks, paper fills and rotation rules
rotator/__main__.py   CLI, SQLite transactions, journal, runner and process lock
rotator/gui.py        Native Tk dashboard and background market-data worker
rotator/dashboard.py Formatting, rolling chart window and portfolio valuation
config.json          Editable strategy and budget settings
tests/              Deterministic tests with fake market data
deploy/             Optional systemd user-service template
```

The strategy consumes the exchange-neutral `Exchange` protocol, not Kraken response
fields. A new adapter implements `markets(symbols)`, `snapshot(market)`, `history(market, since)`,
and `quotes(markets)`, returning normalized USD spot data with completed five-minute
candles, chart history, and batched tickers. Register its factory in
the CLI and extend config validation. Only Kraken is implemented today; changing
`exchange` to another name intentionally fails.

Paper execution is separate from data access. A future live execution adapter needs
its own order lifecycle and account reconciliation, rather than replacing simulated
fills with a simple API call. Two real exchange orders are not atomic. A partial fill,
crash, timeout or failure between sell and buy must persist and reconcile before
another order can be sent. API credentials must remain outside this project and logs.

## Persistent state

SQLite saves cash, coin quantities, fee-inclusive cost basis, realized P/L, estimated
equity, accumulated fees, cooldowns and risk halts. State and fill journal entries commit
in one transaction. A process lock prevents two runners sharing a database. A pause
that arrives during data collection takes priority over the pending simulated trade.
Mode, exchange, watchlist and initial capital are bound to the database to avoid
silently reusing balances with incompatible settings. Use a separate database for a
new experiment. Back up SQLite using its backup API, or stop the runner before copying
the database (and retain any WAL files).

## Shared evaluation and serialized orders

`evaluation.evaluate` builds the candidate checks and a complete simulated fill plan
without mutating its inputs. `core.step` executes exactly the first fully eligible
plan returned by that evaluator. Initial buys and rotations use the same destination
thresholds as the UI. Readiness measures gates passed, not an empirical probability.
The GUI previews unsaved thresholds but adds a red applied-settings gate until saved.

`storage.effective_config` overlays supported slider settings on the base JSON and
validates them. The engine reloads these settings and current balances under the
per-account `.trade.lock` before planning/committing. The long-lived `.lock` still
prevents duplicate runners, while a separate short trade lock allows manual orders
between automatic cycles. Pause is checked again in the SQLite commit transaction.

Manual preview simulates a full fill on a copy. Manual execution fetches fresh data,
re-reads current state/settings under the trade lock, checks risk and execution
limits, and commits the fee, position/cost basis, cash and journal in one transaction.
Manual orders do not require a trend signal or expired cooldown, but reset the
automatic cooldown on success. They cannot access Kraken's private API.
