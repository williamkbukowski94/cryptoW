"""One shared explanation and execution plan for every automatic decision."""
import copy
from decimal import ROUND_UP
from datetime import datetime, timezone
from .core import D, check_snapshot, equity, fill, signal, adaptive_signal


def rotation_quantity(holding, source, target, config):
    """Preferred slice, raised only enough to satisfy both markets' minimums."""
    held=D(holding['quantity'])
    preferred=held*D(config['rotation_fraction'])
    if not config.get('resize_minimum_orders',True):
        return preferred
    fee=D(config['fee_rate'])
    sell_price=source.bid*(1-D(config['slippage_rate']))
    buy_price=target.ask*(1+D(config['slippage_rate']))
    target_min=max(target.market.minimum_cost,target.market.minimum_quantity*buy_price)*(1+fee)
    needed=max(preferred,source.market.minimum_quantity,source.market.minimum_cost/sell_price,
               target_min/(sell_price*(1-fee)))
    amount=needed.quantize(D(1).scaleb(-source.market.quantity_decimals),rounding=ROUND_UP)
    # One extra source precision unit covers destination rounding down.
    if amount>preferred:
        amount+=D(1).scaleb(-source.market.quantity_decimals)
    return min(held,amount)


def entry_scenario(snapshot, recent_return, event, config, momentum_seconds=3600):
    """Linear continuation of recent-window return, scaled to the chosen duration.

    This intentionally simple sensitivity scenario is neither a forecast nor
    evidence of second-level movement. Kraken strategy samples are completed one-minute closes.
    """
    seconds=config.get('profit_horizon_seconds',3600)
    assumed_return=max(D(0),recent_return)*D(seconds)/D(momentum_seconds)
    q=D(event['quantity'])
    hypothetical_net=q*snapshot.bid*(1+assumed_return)*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))
    profit=hypothetical_net-D(event['notional'])-D(event['fee'])
    baseline=q*snapshot.bid*(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))
    required_return=(D(event['notional'])+D(event['fee'])+D(config['target_profit_usd']))/baseline-1
    return dict(horizon_seconds=seconds,observed_momentum_return=str(recent_return),momentum_window_seconds=momentum_seconds,
                assumed_horizon_return=str(assumed_return),net_profit_usd=str(profit),
                required_price_rise=str(required_return),
                method='Linear scaling of nonnegative recent-window return by horizon / momentum_window_seconds; not a forecast.',
                data_limit='Completed trend samples and 10-second target checks cannot measure or execute a one-second opportunity.')


def pct(value):
    return f'{value*100:+.3f}%'


def check(label, actual, required, passed, progress=None):
    return dict(label=label, actual=actual, required=required, passed=bool(passed),
                attainment=round(max(0,min(100,float(progress if progress is not None else (100 if passed else 0)))),1))


def minimum(label,value,threshold,strict=False):
    passed = value>threshold if strict else value>=threshold
    progress = value/threshold*100 if threshold>0 and not passed else (100 if passed else 0)
    return check(label,pct(value),('> ' if strict else '≥ ')+pct(threshold),passed,progress)


def validate_market_data(snapshots,config,now):
    if set(snapshots)!=set(config['symbols']):
        raise ValueError('Incomplete watchlist; holding valuation must never be guessed')
    for snapshot in snapshots.values():
        check_snapshot(snapshot,now)
    times={s.candles[-1][0] for s in snapshots.values()}
    if len(times)!=1:
        raise ValueError('Markets are on different candle intervals; retry next cycle')
    if len({s.bar_seconds for s in snapshots.values()})!=1:
        raise ValueError('Markets have different candle durations')
    return next(iter(times))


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


def evaluate(state,snapshots,config,now,paused=False,running=True):
    """Never mutate inputs. Readiness is criteria completion, not a probability."""
    candle=validate_market_data(snapshots,config,now)
    updated=risk_state(state,snapshots,config,now)
    common=common_checks(state,updated,candle,config,now,paused,running)
    c={**config,'_snapshots':snapshots}
    prepared={s:adaptive_signal(value,state,now) for s,value in snapshots.items()}
    signals={s:value[0] for s,value in prepared.items()}
    windows={s:value[1] for s,value in prepared.items()}
    candidates=[]

    def target_checks(target):
        sig=signals[target]
        spread=snapshots[target].spread
        max_spread=D(c['max_spread'])
        return [minimum('Destination trend gain' if snapshots[target].bar_seconds==60 else 'Destination 4h gain',sig.change,D(c['entry_return'])),
                minimum('Destination recent gain' if snapshots[target].bar_seconds==60 else 'Destination 1h gain',sig.recent,D(c['min_recent_return'])),
                check('Destination spread',pct(spread),'≤ '+pct(max_spread),spread<=max_spread,
                      100 if spread<=max_spread else max_spread/spread*100)]

    def finish(label,checks,trial,events,error):
        checks.append(check('Order / balance limits',error or 'Order simulation passed',
                            'Minimums, size, liquidity, reserve, allocation',error is None))
        for event in events:
            if event['kind']=='paper_fill':
                event['decision_context'] = dict(evaluated_at=now, route=label, signal_windows=windows,
                    settings={k:v for k,v in config.items() if not k.startswith('_')},
                    checks=copy.deepcopy(checks),
                    signals={key:{name:str(getattr(sig,name)) for name in ('change','recent','previous','volatility')} for key,sig in signals.items()},
                    quotes={key:dict(bid=str(snap.bid),ask=str(snap.ask),observed_at=snap.observed_at) for key,snap in snapshots.items()},
                    equity_before=str(equity(state,snapshots)), equity_after=trial['equity'] if trial else None)
        scenario_details=next((event.get('profit_scenario') for event in events if event.get('profit_scenario')),None)
        ready=all(item['passed'] for item in checks)
        candidates.append(dict(label=label,checks=checks,ready=ready,
                               readiness=round(sum(item['passed'] for item in checks)/len(checks)*100),
                               state=trial,events=events,profit_scenario=scenario_details))

    # Same deterministic priority for reporting and automatic execution.
    for source in sorted(state['positions']):
        source_sig=signals[source]
        holding=state['positions'][source]
        net=D(holding['quantity'])*snapshots[source].bid*(1-D(c['slippage_rate']))*(1-D(c['fee_rate']))
        net_gain=net/D(holding['cost'])-1 if D(holding['cost'])>0 else D(0)
        slowdown=source_sig.previous-source_sig.recent
        targets=sorted((s for s in c['symbols'] if s!=source),key=lambda s:signals[s].volatility)
        for target in targets:
            threshold=float(c['volatility_ratio'])*source_sig.volatility
            ratio=D(str(signals[target].volatility/source_sig.volatility)) if source_sig.volatility>0 else None
            quiet=signals[target].volatility<threshold
            checks=[
                minimum('Source trend gain' if snapshots[source].bar_seconds==60 else 'Source 4h gain',source_sig.change,D(c['take_profit_return'])),
                minimum('Source net profit',net_gain,D(0),strict=True),
                minimum('Momentum slowdown',slowdown,D(c['slowdown_margin']),strict=D(c['slowdown_margin'])==0),
                check('Destination / source volatility',pct(ratio) if ratio is not None else 'Source volatility is zero',
                      '< '+pct(D(c['volatility_ratio'])),quiet,
                      100 if quiet else (D(c['volatility_ratio'])/ratio*100 if ratio else 0)),
            ]+target_checks(target)+copy.deepcopy(common)
            trial=copy.deepcopy(updated)
            events=[]
            error=None
            try:
                amount=rotation_quantity(holding,snapshots[source],snapshots[target],c)
                checks.append(check('Rotation size',f'{amount} {source} ({amount/D(holding["quantity"])*100:.2f}% of holding)',
                    'Preferred slice; minimum-size adjustment enabled' if c.get('resize_minimum_orders',True) else 'Exact configured slice',True))
                before=D(trial['cash'])
                sold=fill(trial,snapshots[source],'sell',amount,c)
                gain=D(sold['realized_pnl'])
                target_profit=D(c['target_profit_usd'])
                checks.append(check('Net profit on sold portion',f'${gain:.4f}',f'≥ ${target_profit:.2f} after entry/exit costs',gain>=target_profit, gain/target_profit*100))
                proceeds=D(trial['cash'])-before
                buy_price=snapshots[target].ask*(1+D(c['slippage_rate']))
                bought=fill(trial,snapshots[target],'buy',proceeds/(buy_price*(1+D(c['fee_rate']))),c)
                # Rotation also pays a new destination purchase fee.
                gain-=D(bought['fee'])
                checks[-1]=check('Net profit on sold portion',f'${gain:.4f}',f'≥ ${target_profit:.2f} including new purchase fee',gain>=target_profit,gain/target_profit*100)
                reason=f'Automatic rotation {source} → {target}: all required checks passed'
                sold['reason']=bought['reason']=reason
                sold['origin']=bought['origin']='automatic'
                events=[sold,bought,dict(kind='decision',reason=reason)]
                trial['last_trade']=now
                trial['equity']=str(equity(trial,snapshots))
            except ValueError as exc:
                error=str(exc)
                trial=None
            finish(f'{source} → {target}',checks,trial,events,error)

    for target in sorted((s for s in c['symbols'] if s not in state['positions']),key=lambda s:(-signals[s].change,s)):
        checks=target_checks(target)+copy.deepcopy(common)
        trial=copy.deepcopy(updated)
        error=None
        events=[]
        try:
            price=snapshots[target].ask*(1+D(c['slippage_rate']))
            budget=min(D(c['max_order_usd']),
                       (D(trial['cash'])-D(c['cash_reserve_usd']))/(1+D(c['fee_rate'])),
                       equity(trial,snapshots)*D(c['max_allocation'])/(1+D(c['fee_rate'])))
            event=fill(trial,snapshots[target],'buy',budget/price,c)
            # A historical scenario is a cost hurdle, never a forecast or guaranteed gain.
            scenario_details=entry_scenario(snapshots[target],signals[target].recent,event,c,signals[target].momentum_seconds)
            event['profit_scenario']=scenario_details
            scenario=D(scenario_details['net_profit_usd'])
            goal=D(c['target_profit_usd'])
            checks.append(check('Entry profit scenario',f'${scenario:.4f}',f'≥ ${goal:.2f} over {c.get("profit_horizon_seconds",3600)}s (hypothetical)',scenario>=goal,scenario/goal*100))
            event['reason']='Automatic initial entry: all required checks passed'
            event['origin']='automatic'
            trial['last_trade']=now
            trial['equity']=str(equity(trial,snapshots))
            events=[event,dict(kind='decision',reason=event['reason'])]
        except ValueError as exc:
            error=str(exc)
            trial=None
        finish(f'Buy {target}',checks,trial,events,error)
    if not candidates:
        finish('No available route',copy.deepcopy(common),None,[],'No destination coin available')
    chosen=next((i for i,value in enumerate(candidates) if value['ready']),None)
    best=candidates[chosen] if chosen is not None else max(candidates,key=lambda value:value['readiness'])
    return dict(generated_at=now,candle=candle,candidates=candidates,chosen=chosen,best=best,risk_state=updated,signal_windows=windows)


def public_report(report):
    """Only explanation fields cross into the UI; discard executable trial states."""
    return dict(generated_at=report['generated_at'],candle=report['candle'],
                signal_windows=report['signal_windows'],chosen=report['chosen'],best_label=report['best']['label'],
                candidates=[{k:value[k] for k in ('label','checks','ready','readiness','profit_scenario')} for value in report['candidates']])
