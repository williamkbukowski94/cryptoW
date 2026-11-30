# cryptoW 0.14.0

Complete the external-AI slider workflow. Export AI slider-tuning prompt now includes
an exact JSON response template, current experiment/settings identifiers, UI units,
values, ranges/steps and instructions for a downloadable settings file with reasons,
evidence limitations and a forward paper-test plan. Existing report/market data and
complete log export remain included.

Add Import slider settings (.json): choose a local file, review a scrollable table
of current/proposed values and explanations, then Apply or Cancel. Validate exact
format, keys, account/settings snapshot, finite numeric types, units, bounds/steps
and cross-setting constraints. Never silently round values or execute file content.
Apply atomically under the account lock, journal changes and disable local tuning
until re-enabled. No-change proposals leave settings/tuner alone.

No upload or AI API connection is added. Holdings, cash, history, pause/run state
and risk halts are preserved. The file must match an export from this version; old
handwritten/previous-format responses require a fresh export. Stop the old runner
and close cryptoW before installing. Still paper trading only; AI proposals are
unverified experiments, not assured profitable settings.
