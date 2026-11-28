# cryptoW 0.11.2

Add **Reset paper account…** in the account panel. Choose new starting USD/reserve,
confirm Are you sure, then authenticate through Ubuntu's system dialog. cryptoW
never collects or stores the password. The shipped polkit action requires fresh
session-owner authentication without a cached grant. Cancellation/denial prevents
reset before stopping the runner.

After authentication, stop/wait for the runner, verify a database backup and open
a fresh paper account stopped. Holdings, trades, fees, P/L, risk/high-water and
re-entry memory start clean; applied settings and market candles are retained.
The previous account/archives remain recoverable through Experiments; this is not
secure deletion. Existing exported documents remain untouched.

Requires the installed .deb, polkit and an active desktop authentication agent.
Source-only and strict Snap launches fail closed without this OS integration.
No elevated account-file operations or real-money trades are added. Stop the old
runner, close cryptoW, install the .deb and reopen.
