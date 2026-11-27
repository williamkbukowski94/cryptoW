# cryptoW 0.10.2

Includes the exploratory-paper option from 0.10.1: enable "Allow exploratory entries
while evidence is insufficient", Apply thresholds, and Start. Default off. Rejected
validation and all other signal/account/execution/risk gates still block. Exploratory
entries are explicitly unvalidated in logs and reports; evidence progress is shown.

Fix minute-boundary candle mismatch errors by using the latest shared completed
bar after validating original snapshots. Fresh quotes are preserved. Export cutoff
and trim information. True stale data, gaps and source-duration mismatches still fail.

Add independent 5/15/30/60-minute candlestick selectors for speed and acceleration,
with matching geometry and labels. Chart intervals do not change strategy inputs.

Close the old app, install the new .deb, reopen and review settings. Existing paper
balances/history are preserved. Existing profit/stop/deadline exits still apply.
