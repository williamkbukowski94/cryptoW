# cryptoW 0.12.0

Native Ubuntu paper-trading research app with public Kraken data and a replaceable
exchange adapter. **This version simulates trades; it does not access your Kraken
account or place real orders.** Software checks do not establish a profitable strategy.

Download [the Ubuntu installer](https://github.com/williamkbukowski94/cryptoW/releases/latest).
Stop the old runner, close the app, install `cryptow_0.12.0_all.deb` through your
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
is not a guarantee of faster AI processing. No automatic tuning is performed.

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
There is no model connection, API key, subscription dependency, automatic import or
automatic setting change. Review suggestions and apply sliders yourself. Results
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
