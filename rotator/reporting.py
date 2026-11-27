"""Portable, factual paper-account report. No API keys or account identifiers."""
import json
from datetime import datetime, timezone
from .core import D, equity, signal, adaptive_signal
from .evaluation import evaluate, public_report
from .storage import effective_config, load


def build_report(db, base, snapshots, now, *, running=None, pending_settings=None, selected_route=None):
    # One database read transaction keeps history and balances consistent.
    with db:
        db.execute('BEGIN')
        config=effective_config(db,base)
        state=load(db,config)
        paused=bool(db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0])
        rows=db.execute('SELECT time,value FROM events ORDER BY id').fetchall()
    diagnostics=dict(status='unavailable', evaluated_at=now, candidates=[])
    try:
        evaluated=evaluate(state,snapshots,config,now,paused=paused,running=running is True)
        diagnostics=public_report(evaluated)
        diagnostics['status']='evaluated'
        diagnostics['selected_automatic_route']=evaluated['candidates'][evaluated['chosen']]['label'] if evaluated['chosen'] is not None else None
        for candidate in diagnostics['candidates']:
            candidate['route_type']='new_entry' if candidate['label'].startswith('Buy ') else 'rotation'
            candidate['profit_meaning']=('Hypothetical new-position round-trip net gain under the selected time-horizon scenario; not current holding profit.'
                if candidate['route_type']=='new_entry' else 'Actual simulated sold-portion gain after allocated entry cost, exit costs and destination purchase fee.')
            candidate['failed_checks']=[item for item in candidate['checks'] if not item['passed']]
            candidate['has_execution_priority']=candidate['label']==diagnostics['selected_automatic_route']
    except (ValueError, ArithmeticError) as exc:
        diagnostics['error']=str(exc)
        diagnostics['failed_checks']=[dict(label='Market data / evaluation',actual=str(exc),passed=False)]
    fresh=diagnostics['status']=='evaluated'
    total=equity(state,snapshots)
    market_data={}
    for symbol,snap in snapshots.items():
        sig=adaptive_signal(snap,state,now)[0] if len(snap.candles)>=(13 if snap.bar_seconds==60 else 49) else None
        market_data[symbol]=dict(bid=str(snap.bid),ask=str(snap.ask),spread=str(snap.spread),
            bid_quantity=str(snap.bid_quantity),ask_quantity=str(snap.ask_quantity),
            quote_observed_at=snap.observed_at,quote_age_seconds=now-snap.observed_at,
            last_completed_bar_open=snap.candles[-1][0] if snap.candles else None,
            candle_count=len(snap.candles),bar_seconds=snap.bar_seconds,
            minimum_quantity=str(snap.market.minimum_quantity),minimum_cost=str(snap.market.minimum_cost),
            quantity_decimals=snap.market.quantity_decimals,
            signals={key:str(getattr(sig,key)) for key in ('change','recent','previous','volatility')} if sig else None)
    recent=[]
    for stamp,value in rows:
        event=json.loads(value)
        if event['kind'] in ('skip','error','decision'):
            recent.append(dict(timestamp_utc=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),**event))
    positions={s:dict(**p, bid=str(snapshots[s].bid),
        market_value=str(D(p['quantity'])*snapshots[s].bid),
        unrealized_pnl=str(D(p['quantity'])*snapshots[s].bid-D(p['cost'])),
        estimated_full_exit_net_pnl=str(D(p['quantity'])*snapshots[s].bid*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))-D(p['cost']))) for s,p in state['positions'].items()}
    events=[]
    for stamp,value in rows:
        event=json.loads(value)
        if event['kind'] not in ('paper_fill','settings'):
            continue
        if event['kind']=='paper_fill' and 'decision_context' not in event:
            event['decision_context']='Unavailable: not recorded by earlier release.'
        events.append(dict(timestamp_utc=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),**event))
    document=dict(report_version=2,mode='PAPER SIMULATION',
        as_of_utc=datetime.fromtimestamp(now,timezone.utc).isoformat(),
        guidance='Analyze net results, costs, drawdown and sample size. Suggest slider changes with reasons and out-of-sample paper tests. Do not treat past momentum as a profit prediction. No automatic application of suggestions.',
        definitions=dict(equity='Cash plus holdings at current bid; excludes future exit costs.',
            realized_pnl='Sold portions only, after allocated entry cost and exit fee.',
            unrealized_pnl='Current bid value less remaining fee-inclusive cost basis; excludes future exit fee/slippage.',
            evaluation='Current evaluation is a read-only reproduction at export time, not a committed decision. Runner events describe prior actual cycles. Unknown runner status blocks readiness conservatively.',
            target='Minimum net USD gain on each sold portion. Entry scenario scales nonnegative recent-window return linearly by profit_horizon_seconds / momentum_window_seconds; not a forecast. Horizon does not change execution cadence or force an exit.',
            attribution='Current equity is account-wide. Historical fills cannot each be assigned the total subsequent account change.'),
        runtime=dict(runner_status='running' if running is True else ('stopped' if running is False else 'unknown; export caller did not supply runner state'),
            paused=paused,last_trade=state['last_trade'],last_evaluation=state.get('last_evaluation'),
            cooldown_seconds=config['cooldown_seconds'],poll_seconds=config['poll_seconds'],
            cooldown_remaining_seconds=max(0,config['cooldown_seconds']-(now-state['last_trade'])) if state['last_trade'] else 0,
            daily_halted=state['daily_halted'],drawdown_halted=state['halted'],
            daily_open_value=state['day_open'],high_water_value=state['high_water'],
            ui_selected_route=selected_route,unsaved_slider_preview=pending_settings,
            evaluation_uses='Applied settings only; unsaved slider previews do not drive trading.',
            status_observed_at=now),
        current_evaluation=diagnostics,market_data=market_data,recent_runner_events=recent[-100:],
        valuation_status='fresh' if fresh else 'cached prices; do not treat as current account valuation',
        cost_model=dict(fee_source='User-configured simulation assumption; account fee tier is not verified',
            fee_per_side=config['fee_rate'],slippage_per_side=config['slippage_rate'],
            round_trip_price_rise_to_break_even_excluding_spread=str(
                (1+D(config['fee_rate']))*(1+D(config['slippage_rate']))/
                ((1-D(config['fee_rate']))*(1-D(config['slippage_rate'])))-1),
            note='Profit target and observed spread increase the required rise. Previously paid fees remain in cost basis.'),
        settings=config,account=dict(cash=state['cash'],equity=str(total),
            change_since_start=str(total-D(config['initial_usd'])),fees_paid=state['fees'],
            realized_pnl=state['realized_pnl'],positions=positions),history=events)
    return 'cryptoW — trading analysis report\n\n'+json.dumps(document,indent=2,ensure_ascii=False)+'\n'
