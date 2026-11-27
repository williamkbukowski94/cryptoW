# cryptoW

A native Ubuntu desktop app for watching cryptocurrency markets and testing an
automatic portfolio rotation strategy on Kraken. The exchange connection is
replaceable; Kraken is the first implemented adapter.

**Paper trading only. This release cannot access private Kraken accounts, place
real orders, or withdraw money.** No API keys or deposits are needed.

## Current strategy: quick-start adaptive signals

Version 0.9.0 combines the profit-horizon slider (1 second–24 hours) with an
adaptive strategy window. Kraken strategy snapshots use **completed one-minute
closes**. With 13 closes (12 minutes of history), evaluation can begin immediately;
those historical prices are fetched from Kraken, so no hour-long startup wait is
needed. The window starts at 12 minutes and grows by two minutes every two minutes
until 60 minutes, capped by available completed history. Its start time survives
restarts in the paper database.

Trend and volatility use the full selected window. Recent momentum uses its last
half (6–30 minutes), compared with the previous half for slowdown. The evaluation
summary and report show the actual window lengths. Buy/source trend sliders refer
to that window; recent gain and slowdown refer to its halves. **Existing percentage
thresholds are preserved** and may remain restrictive on a shorter window.

Entry scenarios scale the recent-half return by your chosen horizon divided by
the actual recent-half duration. They deduct both assumed fees, spread and slippage.
This is a simple sensitivity calculation, not evidence that repeating or extending
a short move will generate profit. A longer horizon can make the scenario pass
more easily without making a trade safer. Existing rotations require actual net
profit on the sold portion and all other risk/order checks.

Trading checks remain approximately every 10 seconds plus network latency; chart
history and derivatives remain based on five-minute prices. A one-second scenario
selection cannot resolve or execute a one-second opportunity. Horizon does not
force an exit. For multi-day paper trials, the exported history and current route
blockers allow assessment of fees, net results and drawdown before changing rules.

Earlier version notes below describe the former fixed four-hour/one-hour signals;
the adaptive strategy above supersedes those signal periods for Kraken snapshots.

![cryptoW desktop dashboard](docs/screenshot.png)

## Install without a terminal

1. Open [Releases](https://github.com/williamkbukowski94/cryptoW/releases/latest).
2. Download **cryptow_0.9.0_all.deb**.
3. Open the downloaded file with **App Center**, click **Install**, and authenticate.
4. Search for **cryptoW** in Ubuntu's Applications overview and click its icon.

See [installation, updates and migration](docs/INSTALL.md) for details. Intended for
Ubuntu 26.04 desktop. App Center installs the package's Python/Tk dependencies.

This is a downloadable installer, not a searchable online store listing yet.
The [Snap Store publication guide](docs/STORE.md) covers the included recipe,
candidate build workflow, and publisher-account setup still required for a listing.

## What it shows

- Upper left: BTC, XMR, LTC, ETH and SOL with rolling 24-hour price charts.
- Upper right: paper coin holdings, USD on hand, reserve, fees, realized and
  unrealized profit/loss, and total account value.
- Bottom: newest-first scrolling trade feed showing quantities, prices, trade
  values, fees, realized P/L, and cash after each fill. Select a row for its reason.
- Under the market charts: selectable-coin velocity and acceleration candlestick
  charts, with signed USD/min and USD/min² axes and hoverable OHLC values.
- Start paper trader and Pause/Resume controls; saved state survives restarts.

The UI stays responsive each second; market tickers and decision evaluations refresh
on a 10-second target cadence, plus network latency. One batched ticker request covers all five coins. Historical chart points
are five-minute closes, extended with observed live ticks; they are not a historical
one-second archive. Chart-history refreshes can delay an individual ticker update.
Stale quotes are identified, and stale held-coin valuations become unavailable.

## Evaluate decisions, tune thresholds, and trade manually

The new panel to the right of the derivative charts provides **Evaluate now**, a
route selector, actual/required metric values, capped threshold-attainment percentages,
and red/green checks. Overall readiness is the fraction of checks passing, **not a
probability of a trade or profit**. Expired data, a stopped/paused trader, cooldown,
an evaluation less than 10 seconds ago, and account limits all prevent an all-green route.

Sliders control destination four-hour and one-hour gains, source gain, momentum
slowdown, the volatility ratio, maximum spread, rotation slice, minimum net profit in USD, and cooldown in
seconds. Adjusting sliders previews the checks; **Apply thresholds** saves them to
the account database. The running trader uses the same evaluator and saved settings
on its next 10-second cycle. It selects the first fully eligible route; changing
sliders or clicking Evaluate does not force an extra trade between scheduled cycles.

Manual Paper Trade supports buy/sell orders by USD value, a no-change preview, and
an explicit Place paper order button. Fees are additional to the entered value.
Manual fills share the balances and journal with automatic fills and are identified
in the Source column. Trend filters and cooldown are bypassed for manual orders;
execution and account limits, pause and loss halts remain enforced. Concurrent GUI
and automatic writes are serialized to prevent stale balances or duplicate spending.

See [the control details and percentage definitions](docs/INSTALL.md#evaluation-and-manual-controls-050).

## Derivative charts

Choose a coin in the selected-coin dropdown. Both charts cover the last day.
From completed five-minute price closes, velocity is `(P(t)-P(t-5min))/5`, in
USD/minute. Acceleration is `(v(t)-v(t-5min))/5`, in USD/minute². These are backward
finite-difference estimates with sampling lag, not exact instantaneous derivatives.
Each 15-minute candlestick summarizes the open, high, low and close of up to three
five-minute derivative estimates. Wicks are extrema of those estimates, not extrema
of every intraperiod exchange trade. Edge candles may contain fewer samples.
Missing intervals break the calculation rather than inventing acceleration.

Zero separates rising/falling prices in velocity, and increasing/decreasing velocity
in acceleration. Candle color describes close versus open within that candle; it
is not a buy/sell recommendation. Both charts refresh their source history after
each five-minute close, show the sample timestamp, and identify stale data. The
10-second live ticker is displayed separately. Derivatives are display-only and do
not introduce new trading conditions.

## Initial trading rules

Decisions target **every 10 seconds**, including within the same five-minute bar.
Trend context still uses completed five-minute closes over four hours and one hour;
this is not a validated short-term price predictor. Fresh order books update cost
and gain checks. The default post-trade cooldown is 10 seconds; custom longer
cooldowns are preserved on upgrade. Slow responses delay checks; cycles never overlap.

The USD profit slider defaults to **$0.01**, ranging from $0.01 to $1.00. A rotation
must realize that gain on the actual rounded portion sold, after its allocated
entry cost, exit fee/slippage and the new destination purchase fee. A new entry
requires a hypothetical repeat of the last hour's rise to cover its round-trip
costs plus the target. This scenario is a cost screen, **not expected profit or a
forecast**. No setting guarantees frequent profitable trades. Small slices and
minimum orders can block trades. Manual orders intentionally bypass profit signals.

Click or hover a slider label for its units, period, meaning and direction; select
an evaluation row for its explanation. The selected coin's price sits above its
speed and acceleration charts, all covering the past day.

**Export analysis report (.txt)** saves the complete fill and settings history,
recorded decision-time checks/signals/quotes/settings for new fills, and a fresh
account-wide valuation with realized and unrealized results. Older missing metrics
are explicitly unavailable. The report distinguishes current account outcomes from
individual trade attribution and includes guidance for ChatGPT to suggest testable
settings changes. Suggestions are never applied automatically. Reports include current route evaluations, every failed check, runner/pause status,
cooldown remaining, unsaved slider previews, market data and the latest 100 runner
skip/error/decision events. Stale data is explicitly labeled and its validation
error is exported; cached valuations must not be treated as current. Click Evaluate
now to refresh prices before export.

Start with $20 simulated USD, keep a $4 reserve, and hold at most two coins. Initial
entries require a positive four-hour trend and nonnegative last-hour return.
Rotations take a configured 25% slice of a profitable holding when momentum slows
and a quieter eligible destination exists. Minimum-order checks can prevent small
rotations, which is expected at this account size.

Maximum order notional is $8; the default fee model is 0.8% per leg plus 0.1%
slippage and the observed spread. Cooldowns, position limits, a daily loss halt and
an overall drawdown halt limit new orders. Halts do not sell holdings or guarantee
a maximum loss. Strategy performance and profitability have not been established.

Read [the complete rules and architecture](docs/ARCHITECTURE.md) before interpreting
paper results. This release has no historical backtesting or live execution adapter.

## Run from source

Requires Python 3.11+ and Tkinter. No third-party Python packages are required.
On Ubuntu, install `python3-tk` if it is missing. From this folder:

```bash
python3 -m rotator gui --config config.json
```

Or use `./launch-gui.sh`. Source mode uses `data/paper.sqlite3` in this project.
The installed desktop app uses `~/.config/cryptow/config.json` and
`~/.local/share/cryptow/paper.sqlite3`, so installation and updates do not need a
writable program directory. No portfolio or log files are included in this repo.

Terminal commands remain available:

```bash
python3 -m rotator demo       # synthetic demo; no saved changes
python3 -m rotator scan       # one live-data paper evaluation
python3 -m rotator run        # continuous paper trading
python3 -m rotator status
python3 -m rotator journal
python3 -m rotator pause
python3 -m rotator resume
```

An optional source launcher can be installed with `sudo bash ./install-cryptoW.sh`.
Afterward `cryptoW` or `sudo cryptoW` opens the source GUI. The Debian package also
installs `/usr/bin/cryptoW`; the desktop icon always uses that absolute path.
See the installation guide if an older `/usr/local/bin/cryptoW` symlink is present.

## Build and test

```bash
python3 -m unittest discover -s tests -v
python3 scripts/build_deb.py
```

The installer is written to `dist/`. GitHub Actions tests the engine and Tk window,
validates desktop metadata, and builds the `.deb`. A `v*` tag publishes the tested
installer and checksum as a GitHub release. The separate manually triggered Snap
workflow builds a candidate and does not publish it to the store.

## Project layout

```text
rotator/exchange.py     Exchange contract and Kraken public data adapter
rotator/core.py         Signals, risk controls and simulated execution
rotator/gui.py          Native desktop dashboard
rotator/dashboard.py    Chart window and portfolio presentation helpers
rotator/derivatives.py  Sampled derivatives and their OHLC aggregation
rotator/candle_chart.py Signed derivative candlestick rendering
rotator/desktop.py      Per-user configuration/data paths for installed apps
rotator/__main__.py     CLI and automatic runner
rotator/evaluation.py   Shared candidate plans and metric explanations
rotator/control_panel.py Evaluation, threshold sliders and manual order UI
rotator/operations.py   Serialized manual paper orders and trade locks
rotator/storage.py      SQLite account, journal and saved settings
packaging/linux/       Desktop entry, icon, AppStream metadata and launcher
scripts/build_deb.py    Debian installer builder (no root required)
snap/                  Snap Store candidate recipe and desktop assets
tests/                 Engine, dashboard and packaging-path tests
```

No open-source license has been selected for the application code. AppStream
metadata is provided under CC0-1.0. Publishing the repository does not assign an
application-code license.

API references: [Kraken developer documentation](https://docs.kraken.com/),
[Kraken fee schedule](https://www.kraken.com/pro/fees).

## Version 0.9.0 execution fixes

The runner waits 10 seconds after each completed cycle, plus fetch latency, avoiding
premature duplicate checks. The evaluation summary lists blockers directly.
Rotation percentage is now a preferred slice: the visible minimum-size adjustment
checkbox allows larger slices to meet both markets' exchange minimums. Disable it
to require the exact percentage. Holdings, $8 order cap and all risk/profit checks
still apply; infeasible routes remain blocked.

Fee and slippage sliders are saved per-side simulation assumptions. Enter your
verified Kraken spot/API taker fee, not a lower number chosen to create a profit.
The app cannot verify your account fee tier. Reports include these assumptions and
a round-trip break-even price-rise estimate excluding spread and profit target.
Historical paid fees remain in your holdings' cost basis. Start the paper trader
after reopening the app; evaluation alone does not start trading.

## Profit-scenario time horizon

Use **Profit scenario horizon (seconds)** to choose 1 second through 24 hours.
Type an exact number in the adjacent box (60 = minute, 3600 = hour, 86400 = day),
then Apply thresholds. The one-hour default preserves the previous scenario.

New-entry scenarios scale nonnegative last-hour return linearly by the selected
seconds divided by 3600, then deduct modeled round-trip costs. This changes entry
eligibility, not the profit target. Reports include assumed movement, required
price rise and resulting profit. Longer horizons can make more entries eligible,
but linear extrapolation is not a forecast and becomes less credible farther out.
Existing rotations still require actual sold-portion profit. Horizon is not a
holding deadline or forced-exit timer. Checks remain about every 10 seconds using
five-minute trend samples, so a one-second selection cannot capture one-second
opportunities.
