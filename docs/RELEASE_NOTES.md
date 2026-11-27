# cryptoW 0.10.3

Remove the historical evidence requirement entirely. Current signals and account/
execution conditions determine entry eligibility. Insufficient samples, rejected
historical validation or diagnostic errors never block trades. Historical evidence
remains informational in reports and continues accumulating alongside realized
outcomes; no automatic slider tuning or profitability claim is made.

Remove the obsolete exploration checkbox; its saved setting is ignored. Mark all
new entries current_signals_unvalidated. Keep reserve, fee, order minimum, position,
cooldown and risk constraints, independent USD exits, candle alignment and interval
selectors. Initial manual paper trades use the existing Preview / Place controls,
with a default USD value up to $8 (subject to market minimums and available funds).

Close cryptoW, install the new .deb, reopen, review settings and Start paper trader.
Existing balances/history are preserved and existing exit rules remain active.
