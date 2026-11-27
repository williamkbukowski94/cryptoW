# Install cryptoW on Ubuntu 26.04

## Install with the mouse

1. Open [GitHub Releases](https://github.com/williamkbukowski94/cryptoW/releases/latest).
2. Download `cryptow_0.4.0_all.deb` from Assets (not the source archive).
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
sudo apt install ./cryptow_0.4.0_all.deb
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
