# cryptoW 0.10.4

Add a live exchange-minimum table showing required buy/sell quantities, modeled
minimum USD notionals, buy cash including fees, and size eligibility under current
cash/reserve/order/allocation/position limits. Values are fetched, not hardcoded.

Preflight each automatic buy/sell against both quantity and notional minimums at
exchange quantity precision. Undersized candidates cannot execute; the engine can
choose another ready candidate. Never force a minimum-sized trade beyond available
cash or user limits. Shared manual/automatic fill validation provides exact requested
versus required values. Record structured requirements in reports, fills and logs.

Historical evidence remains diagnostic only. Other signal/risk/execution gates and
independent exits remain. Close cryptoW, install the .deb, reopen and Start.
