# cryptoW 0.9.0

Includes the 1-second to 24-hour profit-scenario slider from 0.8.0, plus adaptive shorter strategy signals:

- Fetch completed one-minute strategy bars; 12 minutes of historical data is enough to start evaluating immediately.
- Start with a 12-minute trend/volatility window and grow to 60 minutes over the next 48 minutes, capped by available bars. Persist the strategy start time across restarts.
- Compare the recent and previous halves (6–30 minutes each) for momentum and slowdown. Display/report actual windows and use neutral trend/recent slider labels.
- Scale the entry sensitivity scenario by the actual measured recent-half duration rather than an assumed hour. Export the horizon, assumed movement, required gain, window lengths and profit estimate.
- Keep ten-second target scheduling, minimum-order resizing, fee/slippage controls, actual sold-portion profit and account safeguards. Five-minute chart derivatives are unchanged.

The app already has access to historical prices; hourly data never required waiting an hour after opening. Shorter signals are more responsive but have not been demonstrated to be profitable. The horizon is hypothetical, not a profit deadline, validated forecast or forced-exit timer. Existing thresholds and paper balances/history are preserved.

Close cryptoW, install this .deb, reopen and Start paper trader. Inspect the window and blockers, apply settings deliberately and export reports after the multi-day trial.
