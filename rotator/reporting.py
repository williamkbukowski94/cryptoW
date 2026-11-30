"""Portable, factual paper-account report. No API keys or account identifiers."""
import json
from datetime import datetime, timezone
from .core import D, equity, signal, adaptive_signal
from .evaluation import evaluate, public_report
from .storage import effective_config, load


def build_report(db, base, snapshots, now, *, running=None, pending_settings=None, selected_route=None,start=None,end=None):
    # One database read transaction keeps history and balances consistent.
    with db:
        db.execute('BEGIN')
        config=effective_config(db,base)
        state=load(db,config)
        paused=bool(db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0])
        rows=db.execute('SELECT time,value FROM events WHERE (? IS NULL OR time>=?) AND (? IS NULL OR time<=?) ORDER BY id',(start,start,end,end)).fetchall()
    diagnostics=dict(status='unavailable', evaluated_at=now, candidates=[])
    try:
        evaluated=evaluate(state,snapshots,config,now,paused=paused,running=running is True)
        diagnostics=public_report(evaluated)
        diagnostics['status']='evaluated'
        diagnostics['selected_automatic_route']=evaluated['candidates'][evaluated['chosen']]['label'] if evaluated['chosen'] is not None else None
        for candidate in diagnostics['candidates']:
            candidate['route_type']='new_entry' if candidate['label'].startswith('Buy ') else 'exit'
            candidate['profit_meaning']=('Historical chronological replay statistics after modeled costs; no extrapolated future return.'
                if candidate['route_type']=='new_entry' else 'Estimated holding exit to USD after entry and exit costs.')
            candidate['failed_checks']=[item for item in candidate['checks'] if not item['passed']]
            candidate['has_execution_priority']=candidate['label']==diagnostics['selected_automatic_route']
    except (ValueError, ArithmeticError) as exc:
        diagnostics['error']=str(exc)
        diagnostics['failed_checks']=[dict(label='Market data / evaluation',actual=str(exc),passed=False)]
    fresh=diagnostics['status']=='evaluated'
    total=equity(state,snapshots)
    market_data={}
    for symbol,snap in snapshots.items():
        from dataclasses import replace
        cutoff=diagnostics.get('alignment',{}).get('common_bar_open',snap.candles[-1][0])
        signal_snap=replace(snap,candles=tuple((t,p) for t,p in snap.candles if t<=cutoff))
        sig=adaptive_signal(signal_snap,state,now)[0] if len(signal_snap.candles)>=(13 if snap.bar_seconds==60 else 49) else None
        market_data[symbol]=dict(bid=str(snap.bid),ask=str(snap.ask),spread=str(snap.spread),
            bid_quantity=str(snap.bid_quantity),ask_quantity=str(snap.ask_quantity),
            quote_observed_at=snap.observed_at,quote_age_seconds=now-snap.observed_at,
            last_completed_bar_open=snap.candles[-1][0] if snap.candles else None,
            candle_count=len(snap.candles),bar_seconds=snap.bar_seconds,signal_bar_cutoff=cutoff,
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
    sells=[event for event in events if event.get('kind')=='paper_fill' and event.get('side')=='sell' and event.get('realized_pnl') is not None]
    wins=[D(event['realized_pnl']) for event in sells if D(event['realized_pnl'])>0]
    losses=[D(event['realized_pnl']) for event in sells if D(event['realized_pnl'])<=0]
    from . import __version__
    from .performance import meta,period_results,benchmarks
    history_count=db.execute('SELECT count(*) FROM evaluations').fetchone()[0]+db.execute('SELECT coalesce(sum(evaluations),0) FROM archives').fetchone()[0]
    health_row=db.execute('SELECT value FROM health WHERE id=1').fetchone()
    symbol_results={}
    for event in sells:
        stats=symbol_results.setdefault(event['symbol'],dict(sales=0,net_realized_usd='0',fees_on_sales_usd='0',winning_sales=0))
        stats['sales']+=1;stats['winning_sales']+=D(event['realized_pnl'])>0
        stats['net_realized_usd']=str(D(stats['net_realized_usd'])+D(event['realized_pnl']))
        stats['fees_on_sales_usd']=str(D(stats['fees_on_sales_usd'])+D(event['fee']))
    from .collector import Collector
    try:network_stats=dict(scope='Shared public-data collector for this OS user, since cache creation; successful response-body bytes only, not total network traffic.',methods=Collector().stats())
    except Exception as exc:network_stats=dict(status='unavailable',error=str(exc))
    document=dict(automatic_tuning=dict(enabled=meta(db,'tuning_enabled',False),status=meta(db,'tuning_status'),last_change=meta(db,'tuning_last_change')),collector=network_stats,experiment=meta(db,'experiment'),health=json.loads(health_row[0]) if health_row else None,period_results=period_results(db,config['initial_usd'],now),benchmarks=benchmarks(db,config['initial_usd']),
        report_range=dict(start=start,end=end,note='History and trade statistics use selected dates; account and current diagnostics are as-of report time. Full stored market/reference data remains in the log bundle.'),per_coin_results=symbol_results,app_version=__version__,report_version=3,mode='PAPER SIMULATION',
        as_of_utc=datetime.fromtimestamp(now,timezone.utc).isoformat(),
        guidance='Analyze net results, costs, drawdown and sample size. Suggest slider changes with reasons and out-of-sample paper tests. Do not treat past momentum as a profit prediction. AI suggestions are not automatically applied; opt-in local forward shadow tuning is separate.',
        definitions=dict(equity='Cash plus holdings at current bid; excludes future exit costs.',
            realized_pnl='Sold portions only, after allocated entry cost and exit fee.',
            unrealized_pnl='Current bid value less remaining fee-inclusive cost basis; excludes future exit fee/slippage.',
            evaluation='Current evaluation is a read-only reproduction at export time, not a committed decision. Runner events describe prior actual cycles. Unknown runner status blocks readiness conservatively.',
            target='USD net-profit trigger on a holding. Independent stop and holding-deadline exits can realize losses. profit_horizon_seconds is the maximum holding duration and historical replay duration; no guaranteed profit or execution deadline.',
            attribution='Current equity is account-wide. Historical fills cannot each be assigned the total subsequent account change.'),
        runtime=dict(runner_status='running' if running is True else ('stopped' if running is False else 'unknown; export caller did not supply runner state'),
            paused=paused,last_trade=state['last_trade'],last_evaluation=state.get('last_evaluation'),
            cooldown_seconds=config['cooldown_seconds'],poll_seconds=config['poll_seconds'],
            cooldown_remaining_seconds=max(0,config['cooldown_seconds']-(now-state['last_trade'])) if state['last_trade'] else 0,
            daily_halted=state['daily_halted'],drawdown_halted=state['halted'],
            daily_open_value=state['day_open'],high_water_value=state['high_water'],
            ui_selected_route=selected_route,unsaved_slider_preview=pending_settings,
            evaluation_uses='Applied settings only; unsaved slider previews do not drive trading.',
            status_observed_at=now,reentry_state=state.get('reentry',{}),time_exit_enabled=config['time_exit_enabled']),
        current_evaluation=diagnostics,market_data=market_data,recent_runner_events=recent[-100:],
        valuation_status='fresh' if fresh else 'cached prices; do not treat as current account valuation',
        cost_model=dict(fee_source='User-configured simulation assumption; account fee tier is not verified',
            fee_per_side=config['fee_rate'],slippage_per_side=config['slippage_rate'],
            round_trip_price_rise_to_break_even_excluding_spread=str(
                (1+D(config['fee_rate']))*(1+D(config['slippage_rate']))/
                ((1-D(config['fee_rate']))*(1-D(config['slippage_rate'])))-1),
            note='Profit target and observed spread increase the required rise. Previously paid fees remain in cost basis.'),
        telemetry=dict(evaluation_records=history_count,archived_evaluations=db.execute('SELECT coalesce(sum(evaluations),0) FROM archives').fetchone()[0],first_record=db.execute('SELECT min(time) FROM evaluations').fetchone()[0],note='Complete recorded evaluation history, candle revisions and objects are in sibling log bundle. Older missing evaluations cannot be reconstructed.'),
        trade_statistics=dict(realized_sale_count=len(sells),winning_sales=len(wins),losing_or_flat_sales=len(losses),win_rate=len(wins)/len(sells) if sells else None,mean_win=str(sum(wins,D(0))/len(wins)) if wins else None,mean_loss=str(sum(losses,D(0))/len(losses)) if losses else None,net_realized=str(sum(wins+losses,D(0))),note='Sale records may be partial exits, not independent complete experiments. Open holdings remain exposed; do not infer profitability from win rate alone.'),
        strategy=dict(position_count_limit=None,configured_watchlist=config['symbols'],historical_evidence_required=False,entry_basis='current_signals_unvalidated',version='persistent-reentry-ranked-signals-v3',retired_settings=['entry_score_min','max_positions','exploratory_paper','evidence_min_samples (diagnostic threshold only)','take_profit_return','slowdown_margin','volatility_ratio','rotation_fraction','resize_minimum_orders'],note='Retired rotation settings preserved only for migration. No atomic rotation or extrapolation. Historical statistics are diagnostic only and cannot block entries, regardless of status. Data and realized results accumulate. Opt-in local forward shadow tuning may update entry thresholds only; AI suggestions are never automatically applied. Exits bypass entry cooldown and risk halt. User pause blocks all orders.'),
        settings=config,account=dict(cash=state['cash'],equity=str(total),
            change_since_start=str(total-D(config['initial_usd'])),fees_paid=state['fees'],
            realized_pnl=state['realized_pnl'],positions=positions),history=events)
    return 'cryptoW — trading analysis report\n\n'+json.dumps(document,indent=2,ensure_ascii=False)+'\n'
