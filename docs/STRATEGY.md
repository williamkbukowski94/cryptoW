# cryptoW 0.11.0 technical policy

This document supersedes prior rotation, evidence-gate and percentage-score designs.
The application executes paper fills only. Its objective is accountable forward
experimentation over days/months, not enforced trade frequency or guaranteed returns.

## Signals, selection and exits

Use completed, contiguous one-minute closes and an adaptive 12–60 minute window.
Align watched markets to their latest common completed bar; preserve original
freshness and source-duration checks. Derivative display candles independently use
5/15/30/60 minute buckets and never change the strategy sampling interval.

Count trend rise >= entry_return, recent rise >= min_recent_return, and directional
efficiency >= min_efficiency. Efficiency = abs(last-first)/sum(abs successive changes),
zero for a flat path. It measures path consistency, not upward direction. Thresholds
are explicit and the integer required_conditions selects 1–3. Legacy fractional
entry_score_min migrates with ceil(3*fraction); it is retired after migration.
Historical replay status is diagnostic only, including errors and insufficient data.

Require fresh data, new completed candle, elapsed evaluation/cooldown time, unpaused
state, cash/reserve, sizing/allocation, precision, market minimums, spread, liquidity
and account risk checks. Do not raise orders above configured limits to satisfy a
minimum. No position-count cap exists. Rank executable entries by condition count
(descending), observed recent return / round-trip friction (descending), efficiency
(descending), spread (ascending), then symbol. This is not expected net return or a
win probability. Fees can overwhelm small favorable price moves.

After every manual or automatic sale, persist exit timestamp and completed candle.
Automatic re-entry requires elapsed reentry_seconds (default 300), a post-exit
nonqualifying candle and a later qualifying candle. Persist the reset across restarts.
A continuing qualifying trend can remain blocked indefinitely until it resets.
Manual buys bypass this policy but retain execution/account checks.

Prioritize executable risk-halt, stop, enabled holding-deadline, then target exits.
Entry cooldowns do not prevent independent exits. Explicit pause blocks all orders.
Net sale = quantity*bid*(1-slippage)*(1-fee); profit subtracts fee-inclusive remaining
cost. Time/stop/risk exits can realize losses; deadlines do not predict profitability.
Disabling the deadline retains stop/risk controls. Block partial sales leaving a
nonzero remainder below the current sell minimum. Full sales use the exact holding
quantity and bypass only the buy notional cap. Existing dust may remain unsellable.

## Accounting and concurrency

Use Decimal for financial calculations; chart coordinates use floats only for drawing.
Buy at ask with adverse slippage, add configured fee to cost; sell at bid with adverse
slippage and deduct fee. Allocate average cost on partial sales. Mark equity at bid,
so unrealized P/L does not include a hypothetical future exit fee/slippage. Realized
P/L includes recorded execution costs. Round-trip break-even return is
ask*(1+slippage)*(1+fee)/(bid*(1-slippage)*(1-fee))-1, not a forecast.

Buy budgets honor the absolute cap, optional fraction of current equity, cash reserve
including fee and per-coin allocation. Actual fills recheck existing coin exposure.
Daily loss/drawdown limits persist; paused GUI valuations preserve observed high water.
Clock rollback before last evaluation fails closed. No account state is invented to
make an order eligible. All-or-none book-level fills omit real exchange partial fills,
queueing, latency and rejection behavior; this simulator cannot validate live execution.

The process flock allows one runner per database. Short trade locks and SQLite
BEGIN IMMEDIATE serialize fills. Commit rechecks pause and stop_requested so an
in-flight evaluation cannot execute after Stop. Settings, evaluation linkage, events
and account mutations remain journaled. Experiments stop/wait for the old lock,
create isolated UUID directories and atomically select the next account. Only market
bars/revisions are reusable; cash, positions, fees, risk state and outcomes are not.

## Persistence, observations and reports

Persist actual equity observations with time, source, cash, realized/unrealized P/L,
fees and available quote timestamps. Recover old committed after-state marks where
recorded; never backfill a price-based imaginary equity curve. Chart queries select
actual endpoints/extrema per bucket and gap boundaries. Missing periods >120 seconds
break the line. Day/week/30-day summaries indicate partial coverage. All-time net
uses configured experiment initial equity. Price-only equal-weight basket and cash
references disclose their baseline and lack of executable costs; compare over matching
reference intervals. They are diagnostics, not suggested allocations.

Run optional detached supervisor with per-database lock, worker ownership, restart
backoff and explicit desired_run state. Stop disables restart. GUI close can leave
background work running; foreground close stops it. Optional login entry launches
the GUI through the installed desktop command. The supervisor itself has no external
service manager; OS reboot/login, suspension and complete process failure remain
operational limits. Retry public-data failures; display heartbeat/error/maintenance
status. Refuse paper orders below 64 MiB free storage.

Daily SQLite online backups are verified with quick_check and retain seven snapshots.
Once daily above 32 MiB, losslessly archive old evaluations and shared objects to
checksummed gzip before transactional pruning. Retain latest evaluation to preserve
increasing IDs. Raw bars/revisions and valuations remain stored. Archives are essential
account files; backups alone do not contain old archive payloads. Preserve the whole
account directory for recovery. A failed archive does not delete primary records.

Export text summary plus chunked compact JSONL and gzip copies with hashes, counts,
schema, snapshot cutoffs and object references. Stream archives and database rows,
deduplicate shared objects, verify archive hashes and fail visibly on missing/corrupt
archives. Date ranges filter evaluations/events/valuations; include linked evaluations
for selected events and all shared reconstruction inputs. Include experiment identity,
app version, settings, health, cost requirements, rankings, account marks and benchmark
limits. Earlier missing evaluations cannot be reconstructed. Gzip saves bytes; it does
not make arbitrary AI systems consume compressed binary directly. Exports run off
the Tk thread using their own snapshot connection.

## Interpretation and validation

Historical episodes use chronological nonoverlapping entry/exit diagnostics, current
spread proxies and explicit sample uncertainty. They omit portfolio competition and
live re-entry coupling. With time exits disabled, the configured horizon remains a
historical markout horizon. These results never gate trades. Repeated slider fitting
contaminates holdout independence. Freeze settings and collect subsequent forward
paper results; inspect net returns after all costs and compare matching-period
baselines. Reduced fee churn in a synthetic replay is a software property, not
proof of trading advantage.

Tests cover monetary accounting, exit/entry policy, clock/data issues, market minimums,
dust, commit races, supervisor recovery, experiment isolation, archive completeness,
backup checks, export links/ranges, performance gaps and native Tk controls. Ubuntu
CI validates metadata, builds/installs the Debian package and opens its launcher.

## 0.13 forward tuning and horizon extension

Holding deadlines now allow 1–2,419,200 seconds. Diagnostic input caps at 43,200
stored bars, while raw history remains retained. Insufficient retrospective samples
never gate trading. New opt-in local tuning uses subsequent observations, not the
historical episode screen. It clones the current wallet into a control and up to
two entry-threshold neighbors; all three use the same live engine (excluding only
non-gating retrospective diagnostics), quotes, minimums, fees and risk controls.

Each neighbor changes entry_return/min_recent_return by 0.001 fractions and
min_efficiency by 0.01 within UI bounds. No risk, cost, sizing or exit setting is
optimized. Mark shadow equity after hypothetical liquidation costs; compare changes
from a common initial value, including open losses. At promotion require >=3 days
and >=2 holding horizons; >=10 closed sales for control and candidate; positive
candidate net change; advantage >=max($0.01, user profit target, 0.1% starting shadow
equity); no worse observed maximum drawdown; and candidate daily change nonnegative
and strictly greater than control for all latest three completed observation blocks.
The daily boundaries use actual first observations after the boundary, not invented
prices. Select the qualifying advantage leader; otherwise keep applied settings.
These thresholds are experimental rules, not confidence estimates or proof of edge.

Runner holds the account trade lock; tuner rechecks Pause/Stop and effective settings
inside BEGIN IMMEDIATE before observation/promotion. Actual account state is untouched
by shadow fills. A promotion changes only the allowlisted entry keys and journals
its evidence atomically. Risk halts forbid promotion. Settings fingerprint changes,
clock rollback, gaps >300 seconds and opt-in toggles restart trials. Persist wallets
and counters in experiment metadata; record shadow sources separately with market
references and after-state snapshots for AI export. Actual runner committed marks
remain distinct. Reset/new experiments inherit neither opt-in nor shadow performance.
No AI API or extra collector downloads are used. The former absence of any automatic
parameter changes is superseded only by this explicit local opt-in feature.

## 0.14 external JSON settings exchange

Prompt exports embed a schema-v1 response template and current settings hash/experiment
ID. JSON input is capped at 256 KiB, UTF-8, duplicate-key/nonfinite rejecting and
Decimal parsed. Allowlist only displayed sliders plus time_exit_enabled; enforce
UI percentages (convert /100), literal USD/seconds/count, boolean type and changed
value bounds/grid. Preserve unchanged legacy off-grid values. Core validation still
checks combined constraints such as reserve < initial balance. Unknown/missing keys,
wrong experiments and changed applied snapshots fail closed. The hash is a snapshot
identifier, not an authenticity signature or an assessment of model quality.

Local review shows all changed fields with units/reasons and a forward plan. Cancel
is read-only. Recheck the original proposal against current applied settings inside
BEGIN IMMEDIATE while holding the trade lock. Settings, journal and local-tuner
disablement commit together or roll back. Source is json_import; retain filename
basename, file SHA256, before/after fields and evidence text. No account state or
pause/run flags are modified. Replacing unsaved slider previews and disabling the
local tuner are disclosed before Apply. No-change proposals write nothing. Imported
text is untrusted data, never evaluated or used as commands. AI output remains a
user-reviewed paper experiment; the app does not claim to validate profitability.

## 0.15 full shutdown and offline control

Use a user-profile network-state.json offline latch independent of wallet/cache.
Atomic latch writes precede shutdown work; a separate lock prevents concurrent
re-enabling before shutdown completes. Missing state permits initial normal use;
unreadable/invalid state fails closed. Check before collector cache hits, after
acquiring collector lock, immediately before transport, and inside order commit.
No offline cache read may authorize a simulated fill. Already-started sockets are
closed by process termination when full shutdown completes.

Register current-version gui/run/scan/supervise processes with PID/start-time/UID
identity and database path. On full shutdown persist Stop/desired_run false for
registered accounts, remove login startup, send SIGTERM to identity-matched other
processes, wait briefly then SIGKILL survivors and verify exit. Never signal a reused
PID or an unregistered program. The GUI coordinator stays alive until complete;
then close its SQLite handle and exit the process to terminate any daemon network
threads. Incomplete exports are possible, while SQLite account transactions remain
atomic. Existing registry records from unclean exits are pruned by identity checks.

Reopened GUI stays offline with no market worker/auto evaluation/restart. Explicit
Go online unlocks data only, not automatic trading. Login startup requires an online
opt-in and uses --autostart, which exits without opening GUI when offline. Older
versions and separate profiles/custom service managers are outside this registry;
all old versions must be closed at upgrade. This is app-level gating, not a firewall
or a mechanism for denying Internet to unrelated applications.
