# cryptoW 0.13.0

Add opt-in automatic entry-slider tuning using local forward shadow paper accounts.
Compare current settings with two one-step neighbors using subsequently observed
markets. Promote trend/recent/efficiency thresholds only after minimum duration,
sale-count, net-after-cost, drawdown and paired-day comparisons pass. Other sliders,
fees, reserve, sizing, stops, risk limits and holding deadline stay user-controlled.

Enable Automatically tune entry sliders and Start the trader. Waiting is at least
three days or twice the holding horizon, plus outcome requirements; no winner means
no change. Normal account trading does not wait for tuning. Persist trial progress,
log automatic changes and export shadow evidence. The GUI shows progress and updates
applied sliders. Disable at any time; new/reset experiments start disabled.

Extend maximum holding duration to 28 days with hour/day/week presets and readable
units. Profit/stop/risk exits can act sooner. Four-week deadlines require at least
eight weeks of subsequent tuning observations. Bound repeated historical input loads
to 43,200 bars; retain raw bars/revisions for export. Historical diagnostics remain
non-gating. No AI API, paid service or additional market downloads are added.

Stop the old runner and close cryptoW before installing. Existing balances/settings
are preserved. Still paper only; automatic tuning does not establish profitability.
