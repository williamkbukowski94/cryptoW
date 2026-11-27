# cryptoW

Native Ubuntu desktop paper-trading research app with a replaceable exchange adapter
and public Kraken market data. **No private API access or real orders.**

Download [cryptow_0.10.2_all.deb](https://github.com/williamkbukowski94/cryptoW/releases/latest),
close the old app, install in App Center, reopen and Start paper trader. Existing
balances, fee-inclusive costs, settings and history survive. Existing holdings may
exit immediately if their original purchase age exceeds the holding deadline or
another exit condition applies. Legacy timestamps are inferred from recorded buys;
missing timestamps remain unknown. An upgrade does not reset past losses.

## Optional exploratory paper entries

To gather forward paper-trading results before historical validation is sufficient,
check **Allow exploratory entries while evidence is insufficient (paper only)**,
then Apply thresholds and Start paper trader. Default is off. This bypasses only
`insufficient_evidence`; completed validation with status `rejected` still blocks.
All signal, account, execution and risk conditions remain. Entries are explicitly
marked EXPLORATORY PAPER / unvalidated in fills, evidence and reports. This is an
experiment, not a probability or profitability claim. The evidence row shows total
sample count and validation progress. Historical recording continues normally.

## Strategy redesign

Automatic sells go independently to USD for a net USD profit target, net percentage
stop, maximum holding time, or account risk halt. A sell needs no destination and
can free a position slot. Entry cooldown and entry loss halts do not block exits.
User pause blocks all orders. Exits still require fresh aligned watchlist data,
exchange minimums, acceptable spread and enough displayed liquidity. A full
liquidation can exceed the **buy** dollar cap but never the held quantity. Simulated
fills are all-or-none; blocked exits remain exposed. Stops are not guaranteed caps.

Entries require hard account/execution checks, a signal score and historical
validation. The old linear extrapolation is removed. The score counts trend rise,
recent rise and strictly positive recent momentum. Default 66% requires two of
three; percentages are not profit probabilities. Signals start with 12 minutes of
completed one-minute prices and expand to 60 minutes. Historical bars are fetched
immediately and accumulated locally; changing the window does not require an hour
of startup waiting.

Historical replay uses non-overlapping episodes, signal-only past inputs, a
subsequent-close entry, and close-based target/stop/time exits after modeled costs.
First two-thirds are development diagnostics, final third chronological validation.
At least 20 total and 10 validation episodes are required (typically >=30 total).
Training mean and approximate 95% validation lower mean must be positive. Otherwise
buys are blocked as insufficient evidence or rejected. This is a research screen,
not a verified trading advantage; repeated slider tuning contaminates holdout
independence. Historical spreads/depth are unavailable; current spread is a proxy.
Intrabar movements and actual fill behavior are unknown. Reports expose these limits.

The market API supplies roughly 12 hours of minute history initially, often too
little for the evidence gate. Let recording run for days; longer holding horizons
may require weeks. Strategy inputs retain at least seven days, or 60 holding
horizons for long-duration replay. All stored history is retained for export.
Horizon now means **maximum holding duration**, not an assumed future profit.
Values below one-minute historical sampling cannot validate an entry. Evaluations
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

## Candle alignment and chart intervals (0.10.2)

Sequential market requests can cross a minute boundary. The evaluator now uses the
latest completed candle shared by all watched markets, trimming newer bars for
that decision only. Original quote/candle freshness and gap checks still apply;
truly stale data or mismatched source durations still block evaluation. Reports
record the common cutoff, original latest bars and trim counts for reconstruction.

Each derivative chart independently offers 5, 15, 30 or 60 minute candles. Underlying
samples remain five-minute differences; chart selection does not alter trading
signals or evidence. The selected interval is displayed on its axis.
