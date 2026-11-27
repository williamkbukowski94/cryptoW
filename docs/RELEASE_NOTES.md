# cryptoW 0.10.0

Strategy redesign: remove unsupported price extrapolation and atomic rotations.
Add independent sell-to-USD profit, stop, holding-deadline and account-risk exits.
Entry loss halts permit exits; explicit pause still blocks everything. Full exits
can exceed the entry dollar cap, bounded by holdings and execution constraints.

Add saved USD reserve down to $0.10, net-loss percentage and entry score controls.
Repurpose the horizon as maximum holding time. Preserve earlier settings/history;
old rotation controls are inactive. Old holdings can be due for immediate exit.

Require chronological non-overlapping historical replay evidence for new entries,
with at least 20 total and 10 validation episodes, positive training mean and
positive approximate validation lower mean. Export sample counts, episodes,
win-rate uncertainty, wins/losses and drawdown. Insufficient evidence blocks buys;
initial public history often is insufficient. This screen does not establish a
validated advantage and repeated tuning invalidates holdout independence.

Persist market history/revisions and every recorded runner or fresh GUI evaluation,
plus manual evaluations, skips, errors, pauses, session starts/stops. Export full
compact JSONL and gzip companions with shared references, schema, checksums and
numbered chunks alongside the rich .txt report. No older missing metrics invented.

Paper only. Close the old app, install the .deb, reopen, review settings, and Start.
