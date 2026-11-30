"""One shared explanation and execution plan for every automatic decision."""
import copy
from decimal import ROUND_UP
from datetime import datetime, timezone
from .core import D, check_snapshot, equity, fill, signal, adaptive_signal, minimum_order


def pct(value):
    return f'{value*100:+.3f}%'


def check(label, actual, required, passed, progress=None):
    return dict(label=label, actual=actual, required=required, passed=bool(passed),
                attainment=round(max(0,min(100,float(progress if progress is not None else (100 if passed else 0)))),1))


def minimum(label,value,threshold,strict=False):
    passed = value>threshold if strict else value>=threshold
    progress = value/threshold*100 if threshold>0 and not passed else (100 if passed else 0)
    return check(label,pct(value),('> ' if strict else '≥ ')+pct(threshold),passed,progress)


def align_market_data(snapshots,config,now):
    """Use the latest shared completed bar, with all original freshness checks."""
    from dataclasses import replace
    if set(snapshots)!=set(config['symbols']):
        raise ValueError('Incomplete watchlist; holding valuation must never be guessed')
    for snapshot in snapshots.values():
        check_snapshot(snapshot,now)
    if len({s.bar_seconds for s in snapshots.values()})!=1:
        raise ValueError('Markets have different candle durations; strategy inputs must use the same duration')
    latest=min(s.candles[-1][0] for s in snapshots.values())
    # Validate contiguous recent bars first, so a common cutoff cannot hide gaps.
    if any(not any(t==latest for t,_ in snap.candles) for snap in snapshots.values()):
        raise ValueError('No shared recent completed candle across all markets')
    aligned={symbol:replace(snap,candles=tuple((t,p) for t,p in snap.candles if t<=latest)) for symbol,snap in snapshots.items()}
    for snapshot in aligned.values():
        check_snapshot(snapshot,now)
    info=dict(common_bar_open=latest,bar_seconds=next(iter(aligned.values())).bar_seconds,
        original_last_bars={symbol:snap.candles[-1][0] for symbol,snap in snapshots.items()},
        trimmed_bars={symbol:len(snap.candles)-len(aligned[symbol].candles) for symbol,snap in snapshots.items()},
        method='Latest shared completed bar; fresh quotes unchanged; stale data/gaps still fail closed')
    return aligned,info


def validate_market_data(snapshots,config,now):
    return align_market_data(snapshots,config,now)[1]['common_bar_open']


def risk_state(state,snapshots,config,now):
    updated=copy.deepcopy(state)
    total=equity(updated,snapshots)
    updated['equity'],updated['valued_at']=str(total),now
    updated.setdefault('signal_started_at',now)
    day=datetime.fromtimestamp(now,timezone.utc).date().isoformat()
    if day!=updated['day']:
        updated.update(day=day,day_open=str(total),daily_halted=False)
    updated['high_water']=str(max(total,D(updated['high_water'])))
    if D(updated['day_open'])-total>=D(config['daily_loss_usd']):
        updated['daily_halted']=True
    if total<=D(updated['high_water'])*(1-D(config['max_drawdown_fraction'])):
        updated['halted']=True
    return updated


def common_checks(state,updated,candle,config,now,paused,running):
    elapsed=now-state['last_trade'] if state['last_trade'] else config['cooldown_seconds']
    return [
        check('Automatic trader','Running' if running else 'Stopped','Running',running),
        check('Pause state','Paused' if paused else 'Resumed','Resumed',not paused),
        check('Market data','Fresh, aligned completed bars','Valid full watchlist',True),
        check('Loss limits','Halted' if updated['halted'] or updated['daily_halted'] else 'Within limits',
              'Within daily / drawdown limits',not updated['halted'] and not updated['daily_halted']),
        check('Evaluation interval',f'{now-state.get("last_evaluation",0):.0f}s since check',
              f'≥ {config["poll_seconds"]} seconds',now>=state.get('last_evaluation',0)+config['poll_seconds']),
        check('Cooldown',f'{max(0,elapsed):.0f} seconds elapsed',f'≥ {config["cooldown_seconds"]} seconds',
              elapsed>=config['cooldown_seconds'],elapsed/config['cooldown_seconds']*100),
    ]


def history_diagnostics(snapshot,config,window):
    """Optional diagnostics must never decide eligibility or block on failure."""
    from .evidence import history_evidence
    try:
        details=history_evidence(snapshot,config,window)
    except Exception as exc:
        details=dict(status='diagnostic_error',reason=str(exc),samples=0)
    details.update(entry_basis='current_signals_unvalidated',diagnostic_only=True)
    return details


def evaluate(state,snapshots,config,now,paused=False,running=True,diagnostics=True):
    """Independent exits precede signal-based entries; history is diagnostic only. No atomic rotation."""
    if now<state.get('last_evaluation',0):raise ValueError('Clock moved backward relative to last evaluation; waiting for wall clock recovery')
    from .policy import required_count,entry_conditions,round_trip_cost,reentry_status,buy_budget
    def evidence(snap,cfg,seconds):
        return history_diagnostics(snap,cfg,seconds) if diagnostics else dict(status='omitted_in_forward_shadow',diagnostic_only=True,entry_basis='current_signals_unvalidated')
    snapshots,alignment=align_market_data(snapshots,config,now)
    candle=alignment['common_bar_open']
    updated=risk_state(state,snapshots,config,now)
    common=common_checks(state,updated,candle,config,now,paused,running)
    prepared={symbol:adaptive_signal(snap,state,now) for symbol,snap in snapshots.items()}
    windows={symbol:value[1] for symbol,value in prepared.items()}
    candidates=[]
    def finish(label,checks,trial,events,error,details=None,kind='entry',requirements=None,ranking=None):
        checks.append(check('Order / balance limits',error or 'Simulation passed','Executable order with valid account constraints',error is None))
        for event in events:
            event.update(origin='automatic',decision_context=dict(evaluated_at=now,route=label,settings=config,
                signal_windows=windows,checks=copy.deepcopy(checks),evidence=details,
                equity_before=str(equity(state,snapshots)),equity_after=str(equity(trial,snapshots)) if trial else None))
        candidates.append(dict(label=label,checks=checks,ready=all(c['passed'] for c in checks),
            readiness=round(sum(c['passed'] for c in checks)/len(checks)*100),state=trial,events=events,
            profit_scenario=details,route_type=kind,order_requirements=requirements,ranking=ranking))
    for symbol,holding in sorted(state['positions'].items()):
        snap=snapshots[symbol];held=D(holding['quantity']);cost=D(holding['cost'])
        net=held*snap.bid*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))-cost
        opened=holding.get('opened_at');age=now-opened if opened is not None else None
        trigger=('risk_halt' if updated['halted'] or updated['daily_halted'] else
                 'stop_loss' if net<=-cost*D(config['stop_loss_fraction']) else
                 'holding_deadline' if config['time_exit_enabled'] and age is not None and age>=config['profit_horizon_seconds'] else
                 'profit_target' if net>=D(config['target_profit_usd']) else None)
        checks=[copy.deepcopy(item) for item in common if item['label'] not in ('Loss limits','Cooldown')]
        checks.append(check('Exit condition',trigger or f'Net ${net:.4f}; age {age if age is not None else "unknown"}s',
            'Profit target, stop, holding deadline or account risk halt',trigger is not None))
        trial=copy.deepcopy(updated);events=[];error=None;requirements=None
        try:
            requirements=minimum_order(snap,'sell',config,held)
            checks.append(check('Market minimums',f"{requirements['requested_quantity']} coins / ${D(requirements['requested_notional']):.6f}",f">= {requirements['required_quantity']} coins / ${requirements['exchange_minimum_cost']} floor",requirements['passed']))
            if not requirements['passed']:raise ValueError(requirements['reason'])
            event=fill(trial,snap,'sell',held,{**config,'_snapshots':snapshots,'_exit':True,'_now':now})
            event.update(reason='Sell to USD: '+str(trigger),exit_reason=trigger,holding_seconds=age)
            trial['last_trade']=now;trial['equity']=str(equity(trial,snapshots));events=[event]
        except ValueError as exc: error=str(exc);trial=None
        finish(f'Sell {symbol} → USD',checks,trial,events,error,kind='exit',requirements=requirements)
    for symbol in sorted(s for s in config['symbols'] if s not in state['positions']):
        snap=snapshots[symbol];sig=prepared[symbol][0]
        conditions,efficiency=entry_conditions(snap,sig,windows[symbol],config)
        count=sum(c['passed'] for c in conditions)
        qualifies=count>=required_count(config)
        allowed,reentry_reason=reentry_status(updated,symbol,candle,now,qualifies,config)
        for previous_candidate in candidates:
            if previous_candidate['state'] is not None:
                merged=copy.deepcopy(updated.get('reentry',{}))
                if previous_candidate['route_type']=='exit' and previous_candidate['events']:
                    exited=previous_candidate['events'][0]['symbol']
                    if exited in previous_candidate['state'].get('reentry',{}):
                        merged[exited]=previous_candidate['state']['reentry'][exited]
                previous_candidate['state']['reentry']=merged
        cost=round_trip_cost(snap,config)
        ranking=dict(conditions_passed=count,required_conditions=required_count(config),
            recent_move_over_cost=str(sig.recent/cost) if cost else '0',efficiency=str(efficiency),spread=str(snap.spread),
            break_even_rise=str(cost),method='Eligible entries: conditions descending, observed recent move / round-trip cost descending, directional efficiency descending, spread ascending, symbol tie-break. Not a profit forecast.')
        checks=copy.deepcopy(common)+[check('Required entry conditions',f'{count}/3',f'>= {required_count(config)} conditions',qualifies),
            check('Same-coin re-entry',reentry_reason,'Delay AND fresh reset-to-qualifying signal',allowed)]
        details=evidence(snap,config,windows[symbol]['trend_seconds'])
        details['signal_checks']=conditions
        trial=copy.deepcopy(updated);events=[];error=None;requirements=None
        try:
            price=snap.ask*(1+D(config['slippage_rate']))
            budget=buy_budget(trial,snapshots,config)
            requirements=minimum_order(snap,'buy',config,budget/price)
            checks.append(check('Market minimums',f"{requirements['requested_quantity']} coins / ${D(requirements['requested_notional']):.6f}",f">= {requirements['required_quantity']} coins / ${requirements['exchange_minimum_cost']} floor",requirements['passed']))
            if not requirements['passed']:raise ValueError(requirements['reason'])
            event=fill(trial,snap,'buy',budget/price,{**config,'_snapshots':snapshots,'_now':now})
            details=evidence(snap,{**config,'max_order_usd':event['notional']},windows[symbol]['trend_seconds'])
            details['signal_checks']=conditions
            details['order_notional']=event['notional']
            details['ranking']=ranking
            cost_usd=D(event['notional'])+D(event['fee'])-D(event['quantity'])*snap.bid*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))
            checks.append(check('Round-trip costs',f'${cost_usd:.4f} modeled friction; price rise {cost*100:.3f}% to break even','Informational, not a future-gain estimate',True))
            event['entry_basis']=details['entry_basis']
            event['reason']=f"Paper entry: {count}/3 conditions; recent move / cost {sig.recent/cost if cost else 0:.3f}; history is diagnostic only, profitability unvalidated"
            trial['last_trade']=now;trial['equity']=str(equity(trial,snapshots));events=[event]
        except ValueError as exc:error=str(exc);trial=None
        finish(f'Buy {symbol}',checks,trial,events,error,details,requirements=requirements,ranking=ranking)
    priority={'risk_halt':0,'stop_loss':1,'holding_deadline':2,'profit_target':3,None:4}
    def order(candidate):
        if candidate['route_type']=='exit':
            trigger=candidate['events'][0].get('exit_reason') if candidate['events'] else None
            return (priority.get(trigger,4),0,0,0,0,candidate['label'])
        rank=candidate['ranking']
        return (5,-rank['conditions_passed'],-D(rank['recent_move_over_cost']),-D(rank['efficiency']),D(rank['spread']),candidate['label'])
    candidates.sort(key=order)
    chosen=next((i for i,c in enumerate(candidates) if c['ready']),None)
    best=candidates[chosen] if chosen is not None else max(candidates,key=lambda c:c['readiness'])
    return dict(generated_at=now,candle=candle,alignment=alignment,signal_windows=windows,candidates=candidates,chosen=chosen,best=best,risk_state=updated)


def public_report(report):
    """Only explanation fields cross into the UI; discard executable trial states."""
    return dict(generated_at=report['generated_at'],candle=report['candle'],alignment=report['alignment'],
                signal_windows=report['signal_windows'],chosen=report['chosen'],best_label=report['best']['label'],
                candidates=[{k:value[k] for k in ('label','checks','ready','readiness','profit_scenario','route_type','order_requirements','ranking')} for value in report['candidates']])
