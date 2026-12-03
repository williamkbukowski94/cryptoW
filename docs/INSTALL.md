# Install and update cryptoW 0.15.0

1. Stop the current paper trader and close cryptoW.
2. Download `cryptow_0.15.0_all.deb` from [Releases](https://github.com/williamkbukowski94/cryptoW/releases/latest).
3. Open it in Ubuntu's package installer/App Center, install and authenticate.
4. Reopen cryptoW from Applications. Review settings, then Start paper trader.

If the .deb opens in Archive Manager, use Open With to select a package installer.
This local-file installer does not create a searchable online store listing; see
[STORE.md](STORE.md). An optional terminal route is
`sudo apt install ./cryptow_0.15.0_all.deb`. Launch with `cryptoW` as your normal user.
Python/Tk dependencies come from Ubuntu package sources. Ubuntu CI currently tests
on 24.04; the package targets Ubuntu 26.04 and uses architecture-independent Python.

## Existing and fresh accounts

Upgrades preserve settings, balances, losses and events. Legacy percentage entry
scores become an integer condition count. Historical evidence and position-count
limits stay disabled. New post-sale waiting/reset rules also apply to recorded old
exits, so an existing trend may need to fail then recover before automatic re-entry.
Original purchase ages remain; an enabled deadline may immediately exit an old holding.

Use Experiments to enter a new starting USD amount and reserve, review, then create.
The app waits for the current runner to stop and opens the new account stopped.
The prior account is preserved and can be reopened in Experiments. Settings and market
history carry over; holdings, trades and profit/loss do not. Creating a paper balance
does not deposit or move any real funds.

## Background operation

Enable background mode to keep the worker running after the GUI closes. Its supervisor
retries failed workers, while Stop disables restart. Keep the computer awake and
connected. Desktop-login startup is a separate opt-in control requiring the installed
launcher. It opens cryptoW at login and honors the selected account's saved run intent;
it is not a boot-time service. Fresh accounts always start stopped. Check the health
footer for last success, retries and warnings. No guarantee of uninterrupted operation.

## Data and recovery

Installed program: `/usr/share/cryptow`; launcher: `/usr/bin/cryptoW`.
Base configuration: `~/.config/cryptow/config.json`.
Original account: `~/.local/share/cryptow/paper.sqlite3`.
New accounts: `~/.local/share/cryptow/experiments/<id>/`.
The data root's `active-experiment.json` selects the account; `legacy-paths.json`
records original account locations. XDG absolute directory overrides are supported.

Daily verified database backups retain seven snapshots in each account's backups
folder. Compressed historical records live in archives. **Preserve the entire account
folder, including archives**, rather than only its SQLite file. Stop all account
processes before manual copying/restoration; include SQLite WAL/SHM files if present.
Restore a selected database backup alongside the preserved archives. If a selected
account is missing, restore its files or rename active-experiment.json to reopen the
original account. The manager can then select an existing restored account. Package
removal preserves per-user data. No automatic APT updater is installed.

If using an old source install, preserve its separate folder/data. A historical
`/usr/local/bin/cryptoW` symlink can override the packaged command in PATH; the desktop
icon uses `/usr/bin/cryptoW`. Do not remove source data before deciding to migrate.

## Controls and exports

Click/hover slider labels for definitions; select evaluation metrics for actual and
required values. Apply thresholds to save changes. Evaluate now previews only.
Manual Preview, Place paper order, Preview full sale and Sell full holding are
simulated and recheck fresh data at execution. Pause blocks manual and automatic
orders. Full sale does not bypass exchange minimums or liquidity requirements.

Export analysis + complete AI log writes a text report and a sibling data folder.
Choose all history or UTC dates; compressed copies need decompression for text-only
AI systems. Keep the manifest and all chunks together. Missing/corrupt archives
cause an export error, not silent omission. Large reports run in the background.
Account switching and closing wait until manual/export operations finish.

No trades can legitimately mean insufficient order size, reserve/allocation limits,
failed signals, a post-sale reset not yet observed, stale data or a risk halt.
Historical diagnostic sample count does not block trading. Review the candidate's
individual checks rather than interpreting a green percentage as profit probability.

## Reset with system authentication

The account panel's Reset paper account button asks for starting USD/reserve, an
Are you sure confirmation, and Ubuntu system authentication. It then stops the old
runner, verifies a backup and opens a clean paper experiment stopped. Market candles
and applied slider settings are retained; account holdings, trades, fees, P/L and
risk/re-entry memory start fresh. The previous account stays recoverable through
Experiments, along with its archives; exported files are not erased.

The .deb installs a polkit action and depends on polkitd. An active desktop session
with a system authentication agent is required. cryptoW does not collect the password.
Cancel/deny or a missing authentication agent prevents the reset. No terminal, sudo
or password-free fallback is used. Custom system administrator polkit/PAM rules may
change how authentication is presented. Source-only/strict Snap launches lack this
OS integration and must use the installed .deb for the authenticated reset.

## Bandwidth collector upgrade

Stop the trader and close **all** older cryptoW windows/runners before installing
0.15.0. The new GUI, runner and export/manual operations share one public-data cache
across processes. Books/tickers can be reused for up to 10 seconds; the original
observation time is preserved. The disposable cache lives under ~/.cache/cryptow
(or the absolute XDG_CACHE_HOME / Snap common cache). This is separate from account
and archive files. Stop all processes before clearing that cache; a cold start must
download history again. Reports show successful response-body bytes/downloads and
cache hits, which are diagnostic totals rather than total Internet traffic.

## Automatic tuning and long holding controls

Enable Automatically tune entry sliders in the evaluation panel, then start the
runner. This local, opt-in forward comparison changes only trend/recent/efficiency
entry thresholds. Initial waiting is at least three days or twice your holding
horizon, with additional sale-count, net-profit, drawdown and paired-day checks.
Trading itself continues on your applied settings while tuning waits. Turn the
checkbox off to stop automatic changes. Applied settings persist after disabling.
Trials and decision reasons are included in the export. New/reset accounts start
with tuning off. Five-minute observation gaps/manual settings changes restart trials.

Holding duration accepts seconds through 2,419,200 (28 days). Presets include one,
two and four weeks. Profit, stop and risk exits can still act sooner. A four-week
holding deadline needs at least eight weeks before the local tuner may promote a
candidate. The AI prompt exporter remains a separate, manual workflow.

## Import reviewed AI slider settings

Use Export AI slider-tuning prompt to send your report, needs, market data and the
versioned response template to an external model. Save its plain JSON response on
your computer. Use Import slider settings (.json), review the change table/reasons,
then Apply imported settings. Cancel leaves applied settings and unsaved previews
unchanged. A changed import overrides unsaved previews and disables local tuning;
re-enable it if desired. No-change imports leave everything alone.

JSON uses UI percentages (0.8 = 0.8%), literal USD/seconds/count and a true/false
deadline checkbox. The file must include the exact experiment ID/settings hash and
every supported key from the export. Old exports without this format cannot import;
generate a new prompt with this release. If current settings changed since export,
the import is rejected—export again. No upload, model connection or automatic order
is performed. Existing holdings, account history, pause/run state and risk halts
remain. Costs or risk-setting changes in a proposal require your review like all
other settings. Files are capped at 256 KiB and contain data only.

## Complete shutdown and offline reopen

Full shutdown / offline beside the trading controls persists a network block, stops
all registered current-version cryptoW instances in the same user profile, removes
login startup and closes the app even with background mode enabled. Reopen manually
and press Go online before any downloads can resume. Trading requires Start again.
A login/autostart invocation exits immediately when offline; ordinary opening shows
the offline dashboard. Accounts/history remain preserved; interrupted export files
may be incomplete. Stop/Pause alone do not provide this global offline behavior.

Close **all old-version runners/windows** before this upgrade. Copies older than
0.15.0, different XDG/Snap profiles and custom external service managers do not
participate in the current profile's process registry. App offline state lives in
~/.config/cryptow/network-state.json (profile overrides apply), independently of
market cache/account resets. Do not delete this file to clear cache. Corrupt or
unreadable state fails closed. This button does not disable other applications'
Internet access. Re-enable login startup separately if desired after going online.
