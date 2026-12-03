# cryptoW 0.15.0

Native Ubuntu paper-trading research app with public Kraken data and a replaceable
exchange adapter. **This version simulates trades; it does not access your Kraken
account or place real orders.** Software checks do not establish a profitable strategy.

Download [the Ubuntu installer](https://github.com/williamkbukowski94/cryptoW/releases/latest).
Stop the old runner, close the app, install `cryptow_0.15.0_all.deb` through your
package installer, then reopen cryptoW. Existing accounts and recorded losses remain.
A searchable Snap Store listing still requires publisher setup.

## Account charts and fresh experiments

The account panel shows net USD and percentage gain/loss since the experiment began,
realized/unrealized P/L, and a day/week/month/all chart. The selected-period readout
shows its net change and fees, marking incomplete coverage. Each coin has a tiny
price chart beside its balance, using five-minute closes; live quote changes do not
redraw that chart. Stale mini charts turn gray. Missing account observations leave
gaps instead of invented returns. Old committed audit marks are recovered when
available; unrecorded historical account values cannot be reconstructed.

Use **Experiments** to review a new starting USD amount and reserve, create a separate
paper account, or reopen a preserved account. Creation stops the current runner and
waits for its lock before switching. New accounts start stopped with zero trades,
fees and holdings. Current settings and market candles can carry over, while account
results stay separate. A small balance can still be below exchange order minimums.

## Trading policy

Entries count three conditions: overall trend rise, recent rise, and directional
efficiency (absolute net movement divided by total path movement). Choose one, two
or three required conditions. These are criteria counts, never profit probabilities;
a smooth decline can pass efficiency alone. Legacy percentage thresholds migrate
by rounding the corresponding count upward. The signal window starts with 12 minutes
of completed one-minute data and expands to 60 minutes. Historical evidence remains
informational and never blocks entries, including insufficient or rejected diagnostics.

After a sale, automatic re-entry for that coin requires the configured waiting time
(default five minutes), a later completed bar that fails the entry conditions, then
a still later bar that passes again. Persistent trends therefore cannot immediately
recycle the same holding after a deadline sale. Manual buys bypass this signal rule.
Eligible buys rank by conditions passed, observed recent move divided by modeled
round-trip cost, efficiency, then spread. This comparison is descriptive, not a forecast.

Independent exits sell to USD for net profit target, percentage stop, optional
maximum holding duration, or account risk halt. Holding deadlines can be disabled;
stop/risk exits remain active. An exit may lose money. Invalid/stale data, exchange
minimums, spread or liquidity can prevent execution. The target is an exit trigger,
not a promised profit or trade frequency. Evaluations target ten seconds plus work
and network latency. A completed candle and all applicable hard checks are required.

Buy size is bounded by USD cap, optional equity percentage, reserve, allocation and
market requirements. There is no position-count cap. Partial sales leaving an
unsellable remainder are blocked; **Preview full sale** and **Sell full holding** use
the exact held quantity. Full exits may exceed the buy cap, while minimums, balances,
precision, fees and liquidity still apply. Existing dust is not erased automatically.

## Longer runs and complete reports

Optional background mode keeps a supervised runner alive after closing the window,
with worker restart/backoff and persisted intent. Explicit Stop prevents restart.
Optional desktop-login startup is separate and opt-in. The computer must stay awake;
this is not an operating-system service or a guarantee against all process failures.
Health, last success, retries, errors and maintenance warnings appear in the app.

Daily verified SQLite backups retain seven snapshots. Larger evaluation/object logs
move to checksummed gzip archives; full history remains exportable. Preserve the
entire account folder, including archives, when moving/restoring an account. Disk
space below 64 MiB blocks new paper orders so accounting can be preserved.

**Export analysis + complete AI log** runs in the background and produces a text
report plus compact JSONL/gzip data with hashes and a schema manifest. Choose all
history or a UTC date range. It includes evaluations, criteria, costs, settings,
account states, trades, bars/revisions, valuations, benchmarks and health, including
archived records. Linked evaluations accompany selected trades across date boundaries.
Compressed files must be decompressed for text-only AI ingestion. Compact storage
is not a guarantee of faster AI processing. Opt-in local forward tuning is described below; AI suggestions are never automatically applied.

See [technical policy](docs/STRATEGY.md), [installation and recovery](docs/INSTALL.md),
and [release notes](docs/RELEASE_NOTES.md). Test with
`python3 -m unittest discover -s tests -v` (Tk requires a display; CI uses Xvfb).
Build with `python3 scripts/build_deb.py`.

## AI slider-tuning prompt (0.11.1)

Under the manual-trade/report area, edit the short strategy description and choose
**Export AI slider-tuning prompt**. This fetches fresh public quotes and candles in
the background, validates freshness, then saves a `.txt` prompt and a sibling complete
log bundle. The strategy text is remembered per experiment. The selected export
range controls history; current market/account diagnostics remain timestamped as-of
export. If fresh data cannot be fetched, the export reports an error instead of
silently reusing stale prices.

Attach the text and relevant decompressed logs/manifest to your chosen AI model.
The prompt asks for a table of every exact slider value with UI units, bounds,
steps and reasons, plus matching JSON and a forward paper-test plan. Fees and
slippage are cost assumptions, not parameters to lower to manufacture profitability.
It requests no-change when evidence is weak and discloses unread/missing attachments.
There is no model connection, API key or subscription dependency. Use the reviewed
JSON import below to apply external suggestions; local automatic tuning is separate. Results
are candidate experiments; the app cannot identify guaranteed or objectively best
settings from a report and a current market snapshot.

## Authenticated paper reset (0.11.2)

Use **Reset paper account…** in the account panel, choose a starting USD balance and
reserve, then accept **Are you sure?** Ubuntu's system authentication dialog asks
you to authenticate as your desktop user through polkit (`auth_self`, without
cached authorization in the shipped policy). cryptoW never reads, stores or logs
your password. Authentication cancellation/denial/unavailability prevents reset;
the existing runner is not stopped until authentication succeeds.

The app then stops the runner, waits for its lock, verifies a database backup and
creates a fresh active account. Holdings, trades, fees, P/L, account risk/high-water,
re-entry and evaluation memory all start clean. Applied settings and market candles
carry over. The fresh trader starts stopped. The old account and its archives remain
recoverable through Experiments; this is a reset of the active experiment, not a
secure deletion of disk files. Prior exported reports are untouched.

System authentication requires the installed Debian package, polkit and a desktop
authentication agent. Source-only and strict Snap launches cannot use this reset
without the installed OS integration; there is no password-free fallback. Local
administrator polkit/PAM rules control the authentication methods and may override
system policy. No privileged file operations or real funds are involved.

## Shared collector and lower bandwidth (0.12.0)

All public Kraken requests now pass through one on-demand collector shared by the
GUI, automatic runner, manual previews and AI exports, across processes and paper
experiments for the same OS user. A file lock elects the fetching process; other
clients read the same persisted response. There is no extra daemon or open network
port. Close every old cryptoW process before upgrading so an old runner cannot
continue its independent downloading.

Order books and batched tickers are reused for up to 10 seconds, online status for
60 seconds, and market definitions/minimums for one hour. One-minute strategy candles
refresh at minute boundaries; five-minute chart candles at five-minute boundaries.
After startup, candles request a recent overlap, merge corrections and retain the
rolling history locally. Full minute history refreshes hourly and five-minute
history every six hours for older corrections. Unfinished candles remain excluded.
Original fetch timestamps survive cache reads. Expired quotes never become fresh
by being read again; failed refreshes block the requesting cycle rather than returning
expired data. A shared 10-second failure delay limits duplicate retries.

The disposable public-data cache is `~/.cache/cryptow/market-data.sqlite3`, with its
`.lock` file. Absolute XDG_CACHE_HOME overrides the root; Snap uses its common cache.
It contains no account trades, passwords or balances. Account reset leaves this market
cache intact. To clear it, stop all cryptoW processes first; the next launch downloads
initial history again. Cache damage is reported as an error, not silently bypassed
with duplicate network traffic.

Analysis reports include per-endpoint successful downloads, response-body bytes and
cache hits since cache creation. These exclude request/TLS overhead and failed
responses, so they are not an ISP bandwidth meter. Actual savings depend on runtime,
open windows and markets; no measured percentage reduction is promised. Polling and
trading conditions remain the same. Preview/export prices can be shared observations
up to 10 seconds old, with their original timestamps disclosed.

## Automatic entry tuning and weeks-long holding (0.13.0)

Enable **Automatically tune entry sliders** in the evaluation panel, then Start the
paper trader. This opt-in local feature needs no AI connection or API subscription.
It compares current settings with two nearby settings in separate forward shadow
wallets, using the same newly observed markets and execution/risk policy. No past
candles are replayed to choose a winner. Shadow fills never change your account.

Only trend rise, recent rise and directional efficiency can change, by one UI step
per successful promotion. Fees/slippage, reserve, buy size/allocation, required
conditions, stops, loss/drawdown limits, re-entry/cooldown, target and holding-time
settings remain user-controlled. Both candidates move all three entry thresholds
one step stricter or looser; this is a small local comparison, not a global optimizer.
Current values outside those supported ranges produce only a baseline, not silent
normalization. Turning tuning off preserves current settings and stops comparisons.

A candidate must observe at least three days and twice the chosen holding duration
(whichever is longer), close at least ten sales in both candidate and control, have
positive net account change including modeled liquidation costs on open holdings,
beat control by at least max($0.01, profit target, 0.1% starting shadow equity), show
no worse drawdown, and beat control with nonnegative net change in each of the latest
three daily observation blocks. These are conservative experimental rules, not a
statistical confidence guarantee. A qualifying winner updates the three entry
sliders automatically, journals reasons/results and starts a fresh forward trial.
No acceptable winner means no change. Account trading continues independently while
tuning waits. Account risk halts also block promotions.

Trials persist through restarts. Manual applied-setting changes, clock rollback,
more than five minutes without valid observations, or toggling tuning restart the
trial. Pause/Stop prevent tuner updates; a prolonged pause consequently restarts it.
The GUI shows progress, applied sliders refresh automatically unless you have an
unsaved preview, and exports preserve status, shadow observations/states, market
references and automatic setting changes. New/reset experiments start with tuning
off and do not inherit shadow wallets. This feature uses existing collector data;
it adds no market downloads. It does increase local processing/log volume.

Maximum holding time now supports **1 second to 28 days (4 weeks)**, with hour/day/
week presets and a seconds box. The slider shows days/weeks for long values. This is
a maximum when deadline exits are enabled, not a minimum: profit/stop/risk exits
can occur earlier and execution can still be blocked. Four-week tuning trials need
at least eight weeks of subsequent observations; longer holding periods do not
manufacture evidence from short-term price moves.

Long horizons previously implied enormous repeated historical input loads. Strategy/
diagnostic input is now capped at 43,200 bars (30 days for minute data); raw stored
bars/revisions are retained for export. Long-horizon historical episode diagnostics
may remain insufficient, which never blocks normal trades or the independent forward
tuner. Frequent trading, automatic tuning and long holding deadlines do not guarantee
positive returns. Keep paper results separate from any claim about live execution.

## AI settings JSON round trip (0.14.0)

1. Edit your strategy explanation and use **Export AI slider-tuning prompt**.
   The text contains your report, current market excerpt, exact slider contract and
   a response template with the current experiment ID and settings snapshot hash.
   The sibling complete log bundle remains available for deeper analysis.
2. Attach the text and readable logs to ChatGPT or another model. Ask it to return
   `cryptoW-settings.json` as specified. It should return one plain UTF-8 JSON object
   with reasons, evidence limits and a forward paper-test plan, not executable code.
3. Click **Import slider settings (.json)…**, select the local file, review the
   current/proposed values, units and reasons, then **Apply imported settings** or
   Cancel. Nothing is sent anywhere by the file chooser. Importing does not place
   an order; the running trader uses applied settings at its next cycle.

The format is `cryptow.slider-settings`, schema version 1. Required fields are
format, schema_version, experiment_id, base_settings_sha256, decision,
proposed_ui_values, reasons, evidence_limits and forward_test_plan. The export
supplies exact IDs, hash and all supported keys; copy them rather than inventing
values. UI percentages are literal percentages: 0.8 is 0.8%, converted to the
internal fraction 0.008. USD/seconds/count are literal; the deadline checkbox uses
true/false. Every slider must appear, with no extra keys. Mode, exchange, account
balance, credentials and arbitrary application settings cannot be imported.

Changed values must satisfy UI range/step and combined account-setting validation.
Decimals are validated without silent rounding. Exact unchanged legacy values may
be retained. Files with duplicate keys, nonfinite values, booleans in numeric fields,
wrong experiment, unsupported schema, missing/extra keys, or outdated applied-settings
hashes are rejected. Files are limited to 256 KiB. The snapshot hash prevents accidental
stale imports, not malicious modification or proof that AI advice is trustworthy.
If settings changed since export (including local tuning), export a new prompt.

A changed import replaces unsaved previews, saves settings with an audit record,
disables local tuning and clears its shadow trial. Re-enable the local tuner when
you want it to start comparing the imported configuration. Existing holdings, cash,
trade history, risk-halt flags and running/paused state are preserved. A no-change
proposal does nothing, including leaving tuner state alone. The review revalidates
settings under the account lock before a single transaction; failures roll back the
import. Prior applied values, reasons, file hash and proposed changes are journaled
for analysis. JSON format validity is not evidence that a trading proposal will profit.

## Full shutdown / persistent offline mode (0.15.0)

The **Full shutdown / offline** button beside Start/Pause blocks network access,
stops the trader/supervisor and other registered cryptoW instances in this user
profile, removes cryptoW's desktop-login startup entry, and closes the process.
It overrides the Keep running/background preference. Workers get a brief graceful
stop, then any still-running registered workers are terminated. Pending exports
may be incomplete; account transactions and preserved history remain intact.

Reopening cryptoW shows **Go online** and stays offline. Opening the window,
pressing Start/Evaluate or restarting the computer cannot clear the offline latch.
No market worker or automatic evaluation starts while offline. CLI runners and
supervisors also refuse network operation. Explicitly press **Go online** to allow
market downloads again; the trader stays stopped until you press Start. Login
startup stays off until you opt in again. Pause/normal Stop/normal window close
retain their existing meanings; use this new button for a complete shutdown.

The latch is stored separately from accounts and cache in
`~/.config/cryptow/network-state.json` (XDG/Snap profile overrides apply). It survives
account switches, paper resets and cache clearing. Unreadable/corrupt state blocks
network access. Requests are blocked at both collector and network transport; order
commit rechecks offline mode. Process registration uses PID plus Linux process
start identity to avoid terminating reused or unrelated process IDs. No other apps
or system networking are affected; this is an app shutdown, not an OS firewall.

**Stop and close all older cryptoW versions before upgrading.** Versions before
0.15.0 do not implement this gate/registration and must not be left running. Custom
external launchers/service managers or copies using a different XDG/Snap profile
are outside this profile's shutdown control. The standard installed app and its
background workers all participate. Offline views keep recorded history available;
held-coin valuations require fresh prices and may be unavailable while offline.
