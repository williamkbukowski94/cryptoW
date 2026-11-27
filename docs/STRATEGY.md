# Position policy in 0.10.5

Remove the holding-count cap from shared fill validation, so automatic and manual
orders can hold every configured symbol. Ignore legacy max_positions, report the
active count limit as null and retire the old field. Existing data is preserved.
Keep available funds/reserve, order size, per-coin allocation, quantity precision,
exchange minimums, spread/liquidity and risk checks. Watchlist validation remains.
The old two-position policy in earlier notes below is superseded.

# Current policy in 0.10.3

Historical evidence never gates entries. Current signal scores, data quality,
account and execution checks determine eligibility. Insufficient or rejected
historical diagnostics and diagnostic errors remain in reports but cannot affect
readiness. All fills use entry_basis=current_signals_unvalidated. The historical
model is retained for analysis and accumulates data; no automatic tuning or learned
profit prediction is claimed. Legacy exploratory_paper is ignored. Optional initial
manual orders use the existing preview/place controls, with exchange/account checks.

Earlier design notes below describe prior versions; any historical-gate requirement
is superseded by this policy. All independent exits and recording remain active.

# cryptoW 0.10 technical design

## Objective and boundaries

Research small, frequent, fee-aware paper trades. Neither frequency nor profitability
is guaranteed. No real-order adapter exists. A minimum realized profit target is an
exit trigger, not a forecast. Stop/time/risk exits can realize losses. The application
must preserve accounting and expose insufficient evidence rather than invent it.

## State and execution

Use Decimal for cash, quantity, prices, cost and fees. Each holding has fee-inclusive
cost, quantity, opened_at and position_id. New buys preserve a holding's original
opening time when adding; partial sells allocate average cost proportionally.
Legacy open times are inferred from stored purchase events where available; unknown
remains unknown. All fills and account mutations commit atomically under a short
trade flock plus SQLite BEGIN IMMEDIATE. Runner process lock prevents duplicate
runners. Pause is rechecked inside commit; rejected commits are explicitly logged.
Evaluation/market fetching occurs before the short account lock, followed by a
reload of current settings/state. Evaluation records link resulting events by ID.

Each automatic action is a single buy or sell. There is no cross-market atomic
rotation. A sale remains a sale; a later buy needs a fresh evaluation and valid
cash, allocation, position count and other conditions. A held asset can close when
the portfolio is at its position cap. Full liquidation bypasses the entry notional
cap only; it cannot exceed holdings. Top-of-book quantity, minimum cost/quantity,
price precision and spread remain enforced. Fill assumptions are explicit:
all-or-none, adverse configurable slippage, and configured per-side fee. Partial
fills, exchange rejection, queue position, latency impact and hidden liquidity are
not realistically simulated. This is unsuitable evidence for enabling real orders.

## Exits and priority

Estimate net sale proceeds = quantity * bid * (1-slippage) * (1-fee).
Net gain = proceeds - remaining fee-inclusive cost. Test account halt first,
position stop second, holding deadline third, and profit target fourth for dispatch
priority. (If multiple conditions coincide, the recorded trigger follows the
implementation's explicit trigger precedence.) Full quantity is offered for sale.
Entry cooldown and entry risk halt do not block exits. Explicit user pause and the
minimum evaluation interval do. Invalid quotes or incomplete/misaligned watchlist
history block evaluation; an executable exit is not guaranteed during outages.
Stops/deadlines are evaluated on the next valid cycle, not exact intrasecond timers.

## Entries and evidence

Signals use completed one-minute bars. The full adaptive window starts at 12 minutes
and grows to 60 minutes; compare its two halves for momentum. The three score
components are trend threshold, recent threshold and strictly positive recent
momentum. Default .66 requires two components. This score is criteria completion,
not probability. The score deliberately allows a failed individual soft signal;
all account, data, cost and historical-evidence gates remain mandatory.

Replay eligible historical signals with the same score thresholds and current
window. Signal inputs end at index i; entry is the subsequent completed close i+1.
Exit at later completed closes when the USD target normalized by actual proposed
notional, percentage loss, or holding horizon triggers. Historical spread is unknown:
apply current spread conservatively to entry, fee/slippage to both sides. Only
contiguous episodes count. Candidate episodes advance by signal-window plus full
holding horizon plus one bar, even if the earlier trade exits sooner, to avoid
shared episode price windows. This reduces sample count substantially.

Split episodes chronologically: first two-thirds development, final third validation.
Require >=20 episodes total and >=10 validation (in practice >=30 total), positive
development mean net return and positive approximate normal 95% lower bound for
validation mean. Include losses; never clip negative observed outcomes. Report
win/loss counts, Wilson win-rate interval, average wins/losses, compounded episode
returns and maximum episode drawdown. These are single-position episode statistics,
not a complete portfolio backtest. Capital competition, multiple-testing from
slider searches, nonstationarity, serial dependence and historical spread/depth
uncertainty remain. A normal interval does not establish true confidence under
these violations. Repeatedly changing sliders against the same holdout overfits it.
Freeze settings/version, then collect a genuinely subsequent forward paper period
before drawing performance conclusions. No automatic model or slider optimization.

There is no linear price projection and no entry probability claim. A long horizon
requires sufficient observed historical duration; unavailable history produces
insufficient_evidence. Sub-bar horizons cannot support empirical entry validation.
Current public candles are accumulated into SQLite across runs. Input history cap
is max(seven days, 60 holding horizons), while stored/exported history is not pruned.
An insufficient or failed model must not be bypassed to increase trading frequency.

## Telemetry and AI export

Record actual timestamps/source/status rather than assuming every nominal ten-second
slot completed. Polling waits the configured interval after work; network/processing
adds latency. Record session start/stop, pauses, fetch/evaluation errors, full runner
evaluations, fresh GUI previews and manual evaluations. Previews are not executed
trades. An unclean kill can leave a session without session_stop. Earlier missing
history cannot be reconstructed. Every successful evaluation contains candidate
routes, checks, actual/required values, signal/evidence inputs, settings, before/after
account references, chosen action and commit status. Events link evaluation_id.

Tables: objects stores SHA256-keyed canonical JSON; evaluations references shared
settings, state, markets, result and per-route evidence; events records fills,
settings and journal; bars stores latest observed closes; bar_revisions preserves
all observed corrections. A snapshot's history_revision cutoff, bar_end and
history_limit allow exact reconstruction of the available stored input sequence.
All future bars are excluded. Decimal values serialize as strings, returns as
fractions and times as Unix UTC seconds. Object references are {$ref: sha256}.

The .txt report supplies definitions, current settings/runtime/blockers, account
and realized-sale summary, original history and model diagnostics. A sibling bundle
streams every table in a consistent read transaction into numbered JSONL files of
at most 10,000 records, with gzip copies, per-file hashes and schema manifest.
The summary's as-of time and bundle snapshot cutoffs distinguish their observation
moments. All locally recorded data exports; the strategy input cap is not export
truncation. No credentials are exported. Gzip reduces storage size; dictionary
references reduce repeated text. Neither guarantees reduced AI processing time.
Large exports are synchronous and can temporarily occupy the GUI; do not interpret
a paused display during export as evidence that the separate runner stopped.

## Validation and deployment

Unit/integration cases cover entry evidence sufficiency and chronology, costs
turning support into rejection, profit/stop/deadline/risk exits, pause races, full
portfolio exit, illiquid exit rejection, cash-reserve floor/persistence, ledger
accounting, report definitions, immutable revisions and lossless split/gzip export.
An isolated live public-data scan verifies fetching and insufficient-evidence output
without accessing a real account. Ubuntu CI runs Tk tests under Xvfb, validates
desktop metadata, builds/installs .deb and smoke-tests the installed launcher.
These checks establish software behavior, not trading performance. Future real
execution requires an independently designed and tested order state machine,
reconciliation, partial-fill handling and explicit authorization.

## 0.10.1 exploration exception

Saved boolean exploratory_paper defaults false. When true in paper mode only,
status insufficient_evidence may pass the evidence gate. Supported evidence passes
normally; rejected evidence never passes through this exception. This does not
relax other signal/account/execution/risk checks or exit rules. Both evaluation
paths use the same helper and record entry_basis=unvalidated_exploration in the
fill and evidence. Exports preserve the true historical status and active flag.
Use Apply thresholds to activate; no automatic switch or threshold optimization.

## 0.10.2 candle alignment

Before computing signals, validate each original snapshot, require identical source
bar duration, and choose the minimum of latest completed bar timestamps. Every
market must contain that shared timestamp. Trim only newer closes, then repeat
freshness/history checks on the aligned snapshots. Never mutate input snapshots or
replace quotes. Gaps and excessive lag still fail closed. Export alignment metadata
and signal cutoff so original market references reconstruct the exact decision.
Chart candles independently aggregate five-minute derivative samples into 5/15/30/
60-minute buckets; plotting centers, widths and labels use the selected duration.
Chart aggregation does not change the one-minute strategy.
