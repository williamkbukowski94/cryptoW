## Version 0.10.0 redesign

Independent exits to USD can execute immediately for existing holdings if a profit,
stop, original purchase-age deadline or account risk condition applies. Review the
new controls before starting. User pause blocks all orders. Reserve minimum is
$0.10. Horizon now means maximum holding duration; old rotation controls are retired.
New buys require chronological evidence; initial history is often insufficient.
Export writes both a .txt report and a sibling complete JSONL/gzip log bundle.
See README and STRATEGY.md for current rules; older version notes below are historical.

## Version 0.6.0 controls

Market and decision updates target 10 seconds, subject to network latency. Trend bars remain five minutes. Apply the USD net-profit slider and cooldown (seconds) to change the running trader. Select a metric row or click/hover a slider label for its explanation. Export analysis report saves a .txt file via the file picker; fetch fresh evaluation data first. See the README for cost assumptions and reporting definitions. Prior version instructions below describe historical UI versions.

# Install cryptoW on Ubuntu 26.04

## Install with the mouse

1. Open [GitHub Releases](https://github.com/williamkbukowski94/cryptoW/releases/latest).
2. Download `cryptow_0.5.0_all.deb` from Assets (not the source archive).
3. In Files, double-click the downloaded `.deb`. If it opens in Archive Manager,
   right-click it, select **Open With**, then **App Center**.
4. Click **Install** and authenticate when Ubuntu requests it.
5. Open the Applications overview, search for **cryptoW**, and click its icon.

Ubuntu installs the package dependencies, including Python and Tk, through the
package manager. The application itself runs as your desktop user. An internet
connection is needed to install dependencies and fetch live market data. The package
is architecture-independent Python and is intended for Ubuntu 26.04 desktop systems.

This local-file installation route does not mean cryptoW is searchable in App
Center's online catalog. See [STORE.md](STORE.md) for the separate store listing.

## Updates and removal

To update, close cryptoW, download the newer `.deb` release and open it in App
Center. Reopen cryptoW from Applications after installation. Version 0.4.0 migrates
the old standard 900-second cadence to 300 seconds, retaining custom settings and
saving the prior configuration as `config.pre-0.4.0.json`. Custom nonstandard cadence
values are preserved. Trade history and balances remain in the same database. This package
does not add an APT repository, background updater or unattended startup service.
Use App Center's installed application view or Ubuntu's package manager to remove
`cryptow`; removal preserves your per-user portfolio and configuration.

## Files and existing source installs

Installed program: `/usr/share/cryptow`, desktop command: `/usr/bin/cryptoW`.
Configuration: `~/.config/cryptow/config.json`.
Paper portfolio, journal, and runner log: `~/.local/share/cryptow/`.
XDG_CONFIG_HOME and XDG_DATA_HOME override those directories when absolute.
Neither upgrades nor first launch overwrite an existing user configuration.

The old source-folder launcher stores data inside that folder. The packaged desktop
app uses the user directories above. To migrate, stop the old runner, then copy its
SQLite database and any `-wal` / `-shm` files together into the packaged app's data
folder using Files. Do not copy a database while a runner is using it. You can also
start a fresh paper experiment; there are no real funds in either database.

If you previously installed a source symlink at `/usr/local/bin/cryptoW`, the desktop
icon still launches the packaged application through `/usr/bin/cryptoW`. The old
terminal command can take priority in PATH until you remove that old symlink. Do not
remove its source folder before deciding whether to migrate its journal.

## Optional terminal route

```bash
sudo apt install ./cryptow_0.5.0_all.deb
cryptoW
```

The desktop icon does not require a terminal or sudo. `sudo cryptoW` remains supported
by the Debian launcher for compatibility and switches back to your desktop account.

## Troubleshooting

- **Missing live prices:** check the connection status and internet connection. The
  GUI retries automatically and marks stale holdings valuations unavailable.
- **No trades:** click Start paper trader. Trend rules, cooldowns, cash reserve and
  exchange minimums can legitimately prevent a trade.
- **Permission denied in your user-data folder:** check whether an older manually
  run copy created root-owned files. The packaged launcher does not run the GUI as root.
- **Installer refuses dependencies:** use Ubuntu 26.04, enable its normal package
  sources and install available system updates before trying again.

## Evaluation and manual controls (0.5.0)

Decision Evaluation is to the right of the derivative charts, above the trade feed.
Click **Evaluate now** to fetch fresh five-minute bars and order books. Choose Best
available or a specific buy/rotation route. Scroll its metric table for every required
check, including cooldown, a new candle, pause/running status and account limits.
Data expires after 60 seconds; the panel then requires a fresh evaluation.

Readiness is the percentage of required checks that pass, not a probability of a
trade or profit. The Met column is capped threshold attainment: for example a
0.5% gain toward a 1% minimum is 50% attained and stays red. Signed/zero-threshold
and nonnumeric checks use pass/fail attainment. N/A sliders do not apply to the
currently selected route; SIZE changes the proposed slice rather than a trigger.

Move the sliders, then click **Apply thresholds**. Unsaved slider values preview
the checks but cannot turn the applied-settings gate green. Applied values are saved
in the portfolio's SQLite settings table and loaded by the running automatic trader
at its next evaluation, without a restart. The default cooldown is 240 minutes;
the GUI allows 5–240 minutes. Exchange minimums and risk limits remain enforced.

When every required check passes, the route can execute at the next scheduled
five-minute evaluation, after fresh data and balances are checked again. Evaluation
itself never places a trade. A higher-priority eligible route is identified if you
select another route. A stopped or paused automatic trader is shown as blocked.

Manual Paper Trade offers a coin, buy/sell side, USD order value, Preview, and
Place paper order. The entered USD value excludes fees; the preview shows the
rounded coin quantity, fee and resulting cash. Placing an order fetches and checks
fresh data again, so it may differ from the preview. Manual orders bypass trend
rules and cooldown but respect pause, loss limits, balances, reserve, allocation,
position count, max order size, spread, liquidity, quantity precision and minimums.
A manual fill restarts the automatic cooldown and appears with Source = manual in
the same feed. No part of this release can place a real exchange order.

The entire dashboard has a scrollbar for smaller screens. Individual trade and
metric tables have their own scrollbars. Saved thresholds and trades survive an
update; the original JSON file remains the base configuration beneath saved sliders.
