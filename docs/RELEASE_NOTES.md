# cryptoW 0.15.0

Add Full shutdown / offline beside the trading controls. Persistently block market
network access, stop registered GUI/trader/supervisor instances in this user profile,
remove login startup and close the app, overriding background mode. Allow graceful
worker exit briefly, then terminate remaining registered workers. Verify PID/start
identity before signaling; do not touch unrelated applications.

Reopening stays offline until Go online is explicitly pressed. Do not start market
workers/evaluation polling while offline; reject runner/supervisor restart and
network calls at collector/transport. Recheck offline state at order commit so an
in-flight evaluation cannot trade after shutdown. Go online enables market data;
Start is still required for trading. Offline state survives account resets/cache
clearing. Unreadable offline state fails closed. No account/history reset is added.

Stop and close ALL old cryptoW instances before installing: older versions do not
participate in this profile's gate/registry. Other profiles/custom external services
are not controlled. Pending exports may be incomplete after full shutdown; account
transactions remain protected. Still paper trading only.
