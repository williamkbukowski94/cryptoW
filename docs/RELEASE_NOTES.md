# cryptoW 0.7.0

- Fix scheduler jitter: wait a full configured interval after cycle completion so varying fetch times do not cause repeated evaluation-interval skips. Network fetching adds latency; no overlapping cycles.
- Rotation slice becomes a preferred size. The enabled, visible minimum-size adjustment checkbox permits increasing it to meet source and destination exchange minimums. Holding and dollar caps, allocation, liquidity and profit gates remain enforced. Disable the checkbox for exact slice behavior.
- Add saved per-side fee and slippage sliders with clear explanations. Defaults remain conservative assumptions; enter only your verified exchange fee tier. Previously paid fees/cost basis are preserved.
- Display current blockers directly in the evaluation summary and highlight stopped trader status.
- Export the cost assumptions and estimated round-trip break-even rise excluding spread and target profit.

Existing paper balances/history are preserved. Close the old app, install the .deb, reopen, and press Start paper trader. Save changes with Apply thresholds. These fixes do not guarantee frequent qualifying trades or profit, and no live orders are implemented.
