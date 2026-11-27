# cryptoW 0.8.0

Add a saved profit-scenario horizon slider from 1 to 86400 seconds (24 hours), plus an exact-seconds input. Default 3600 seconds preserves the previous one-hour entry scenario. Apply thresholds to activate.

New-entry eligibility uses the last-hour nonnegative return scaled linearly by horizon / 3600, then subtracts both modeled fees, slippage and spread. Reports and new trade records include the horizon, assumed movement, required price rise and resulting scenario profit. This is a sensitivity scenario, not a validated forecast. Longer horizons extrapolate farther and may overstate opportunities.

Completed five-minute trend data and approximately 10-second checks cannot resolve or execute a one-second opportunity. Horizon does not alter cadence, force an exit, or guarantee profit by a deadline. Rotations still require actual sold-portion profit and all existing checks.

Close cryptoW and install the new .deb. Existing balances, settings and history are preserved.
