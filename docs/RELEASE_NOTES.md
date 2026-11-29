# cryptoW 0.12.0

Reduce duplicate bandwidth with one shared on-demand Kraken collector. Charts,
evaluation previews, automatic runners, manual orders and AI exports reuse public
responses across processes for the same user. Serialized fetching prevents clients
from downloading the same cached resource concurrently; no extra daemon is needed.

Reuse books/tickers for up to 10 seconds, status for 60 seconds and market metadata
for one hour. Update candles incrementally after startup, with periodic full
refreshes for older corrections. Keep original observation timestamps, exclude
unfinished candles and fail closed on expired data/failed refreshes. Coordinate
request pacing and short failure backoff across clients. Analysis reports now expose
successful response-body bytes, download counts and cache hits by endpoint.

Stop the runner and close all older cryptoW processes before installing. Existing
accounts/settings remain intact. The shared cache is disposable public market data;
it is separate from paper account history and survives paper resets. No trading
rules or evaluation frequency are changed. Savings vary with usage; network meter
measurements are needed for an actual MB/hour comparison. Still paper trading only.
