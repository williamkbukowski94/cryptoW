# cryptoW

A native Ubuntu desktop app for watching cryptocurrency markets and testing an
automatic portfolio rotation strategy on Kraken. The exchange connection is
replaceable; Kraken is the first implemented adapter.

**Paper trading only. This release cannot access private Kraken accounts, place
real orders, or withdraw money.** No API keys or deposits are needed.

![cryptoW desktop dashboard](docs/screenshot.png)

## Install without a terminal

1. Open [Releases](https://github.com/williamkbukowski94/cryptoW/releases/latest).
2. Download **cryptow_0.3.0_all.deb**.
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
- Start paper trader and Pause/Resume controls; saved state survives restarts.

The display refreshes every second. One batched Kraken ticker request covers all
five coins roughly every 1.1 seconds plus network latency. Historical chart points
are 15-minute closes, extended with observed live ticks; they are not a historical
one-second archive. Chart-history refreshes can delay an individual ticker update.
Stale quotes are identified, and stale held-coin valuations become unavailable.

## Initial trading rules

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
rotator/desktop.py      Per-user configuration/data paths for installed apps
rotator/__main__.py     CLI, journal, runner and single-writer lock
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
