# cryptoW

Native Ubuntu desktop paper-trading research app with a replaceable exchange adapter
and public Kraken market data. **No private API access or real orders.**

Download [cryptow_0.10.5_all.deb](https://github.com/williamkbukowski94/cryptoW/releases/latest),
close the old app, install in App Center, reopen and Start paper trader. Existing
balances, fee-inclusive costs, settings and history survive. Existing holdings may
exit immediately if their original purchase age exceeds the holding deadline or
another exit condition applies. Legacy timestamps are inferred from recorded buys;
missing timestamps remain unknown. An upgrade does not reset past losses.

## No historical-evidence requirement

Version 0.10.5 trades from current signal scores and account/execution checks.
History is informational only. Insufficient samples, rejected historical results,
and diagnostic errors do not block entries. The former exploration checkbox is
removed; its saved value is ignored. Trades are labeled current_signals_unvalidated.
Past data and realized outcomes continue accumulating across evaluations/trades and
restarts. The app does not automatically retune sliders or claim learned profits.

To seed a holding manually, choose a coin and USD value in Manual Paper Trade,
Preview, then Place paper order. The default notional is up to $8 to accommodate
common market minimums; availability and exchange minimums are still checked.
There is no automatic seed purchase. A manual fill restarts the automatic cooldown.

## Strategy redesign

Automatic sells go independently to USD for a net USD profit target, net percentage
stop, maximum holding time, or account risk halt. A sell needs no destination and
can free a position slot. Entry cooldown and entry loss halts do not block exits.
User pause blocks all orders. Exits still require fresh aligned watchlist data,
exchange minimums, acceptable spread and enough displayed liquidity. A full
liquidation can exceed the **buy** dollar cap but never the held quantity. Simulated
fills are all-or-none; blocked exits remain exposed. Stops are not guaranteed caps.

Entries require hard account/execution checks and a signal score. Historical
validation is diagnostic only. The old linear extrapolation is removed. The score counts trend rise,
recent rise and strictly positive recent momentum. Default 66% requires two of
three; percentages are not profit probabilities. Signals start with 12 minutes of
completed one-minute prices and expand to 60 minutes. Historical bars are fetched
immediately and accumulated locally; changing the window does not require an hour
of startup waiting.

Historical replay uses non-overlapping episodes, signal-only past inputs, a
subsequent-close entry, and close-based target/stop/time exits after modeled costs.
First two-thirds are development diagnostics, final third chronological validation.
At least 20 total and 10 validation episodes are required (typically >=30 total).
Positive training mean and approximate 95% validation lower mean classify the
diagnostic as supported; insufficient/rejected classifications never gate trades. This is a research screen,
not a verified trading advantage; repeated slider tuning contaminates holdout
independence. Historical spreads/depth are unavailable; current spread is a proxy.
Intrabar movements and actual fill behavior are unknown. Reports expose these limits.

The market API supplies roughly 12 hours of minute history initially, often too
little for historical diagnostics. Let recording run for days; longer holding horizons
may require weeks. Strategy inputs retain at least seven days, or 60 holding
horizons for long-duration replay. All stored history is retained for export.
Horizon now means **maximum holding duration**, not an assumed future profit.
Values below one-minute historical sampling cannot produce meaningful replay diagnostics; they do not block entry. Evaluations
target 10 seconds plus network/processing latency and never overlap.

## Controls and reporting

Minimum USD reserve is saved and adjustable down to **$0.10**. Fee and slippage
sliders are per-side assumptions; enter your verified spot/API fee tier. Existing
paid fees remain in cost basis. Apply settings before the runner uses them.
The USD profit target, percentage stop, maximum holding time and entry score are
separate controls with explanations. Old rotation sliders are retired; their saved
values are retained for compatibility and listed as inactive in exports.

The dashboard includes five rolling price charts, balances, a selected price/speed/
acceleration panel, route evaluation, manual paper previews/orders and newest-first
trade history. Derivative charts keep five-minute samples. Manual trades bypass
entry signals; manual buys still respect risk halts. Pause blocks manual orders.

**Export analysis + complete AI log** writes a `.txt` account/diagnostic report and
a sibling folder with schema manifest, complete compact JSONL files, and matching
gzip copies. It exports every stored evaluation, error, pause/session record, event,
shared object, bar and bar revision, with no silent history truncation. Files split
after 10,000 records. References reduce repeated settings, states and model evidence;
bar revision cutoffs reconstruct historical inputs. Gzip must be decompressed for
text-only AI ingestion. Earlier unrecorded evaluations cannot be reconstructed.

See [technical design and limitations](docs/STRATEGY.md),
[installation](docs/INSTALL.md), and [store publishing status](docs/STORE.md).
The downloadable package is available; a searchable Snap Store listing is pending
publisher setup. Run tests with `python3 -m unittest discover -s tests -v` and build
with `python3 scripts/build_deb.py`.

## Candle alignment and chart intervals (0.10.5)

Sequential market requests can cross a minute boundary. The evaluator now uses the
latest completed candle shared by all watched markets, trimming newer bars for
that decision only. Original quote/candle freshness and gap checks still apply;
truly stale data or mismatched source durations still block evaluation. Reports
record the common cutoff, original latest bars and trim counts for reconstruction.

Each derivative chart independently offers 5, 15, 30 or 60 minute candles. Underlying
samples remain five-minute differences; chart selection does not alter trading
signals or evidence. The selected interval is displayed on its axis.

## Live market minimums (0.10.5)

The manual-trade panel now shows each coin's minimum buy/sell quantity, modeled
minimum USD values, minimum buy cash including fees, and whether current cash,
reserve, order cap, allocation and position constraints permit that size. Values
come from Kraken market metadata and fresh books, not a hardcoded dollar table.
Dollar values round upward for display. Size eligible does not imply signal ready.

Each candidate has a separate Market minimums check before simulation. Both coin
quantity and dollar notional must pass at permitted quantity precision. Invalid
candidates remain visible for diagnosis but cannot execute; another ready candidate
can be chosen. Requests are never increased beyond available funds or your limits.
Failures show requested quantity/value and required minimums. Reports/logs preserve
structured order_requirements; fills include market_requirements. Fees, spread,
liquidity, account and signal checks still apply. If nothing qualifies, no trade.

## No position-count cap (0.10.5)

The strategy and manual paper orders can hold any number of configured watchlist
coins; all five default coins can be held simultaneously. Old max_positions values
are ignored and reported as retired. No reset or config-file editing is required.
Cash/reserve, per-order size, per-coin allocation, exchange minimums, liquidity and
risk conditions still apply. This changes number of holdings, not the supported
watchlist or unlimited dollar exposure. The live minimum table no longer shows a
position-cap blocker.
