cryptoW 0.5.0 adds decision evaluation, persistent threshold sliders, and manual paper trading.

- Evaluate fresh data for every buy/rotation route, with actual/required values,
  capped threshold-attainment percentages, red/green checks and overall readiness.
  Readiness is checks passed, not a forecast probability.
- Tune gains, slowdown, volatility, spread, rotation size and cooldown; Apply saves
  settings used by the running automatic trader. The GUI and trader share one
  evaluator, including all execution and risk gates.
- Preview or explicitly place manual paper buy/sell orders. Account balances,
  fees, cost basis and trade journal update atomically; the feed identifies manual
  fills. Manual fills bypass signals/cooldown and restart the automatic cooldown.
- Add a scrolling dashboard so every panel remains accessible on smaller screens.

Close cryptoW, download the `.deb` asset, open it in App Center and choose Install.
Then reopen cryptoW from Applications. Existing balances and journals are preserved.
No terminal is required. This release still cannot place real-money orders.
