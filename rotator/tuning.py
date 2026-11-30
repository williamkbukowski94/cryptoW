"""Opt-in forward-only shadow comparisons. Never calls an AI or changes risk/costs."""
import copy
import hashlib
import json
from .core import D,equity,step,validate
from .evaluation import evaluate,align_market_data
from .storage import THRESHOLD_KEYS,effective_config
from .performance import meta,set_meta
from .telemetry import record,market_record

TUNABLE=('entry_return','min_recent_return','min_efficiency')
DAY=86400


def fingerprint(config):
    return hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()


def candidates(config):
    result={'baseline':dict(config)}
    bounds={'entry_return':(D('.001'),D('.15'),D('.001')),
            'min_recent_return':(D('-.05'),D('.05'),D('.001')),
            'min_efficiency':(D('0'),D('1'),D('.01'))}
    for label,direction in [('stricter',1),('looser',-1)]:
        proposed=dict(config)
        for key,(low,high,delta) in bounds.items():
            value=D(config[key])+direction*delta
            proposed[key]=str(max(low,min(high,value)))
        # Do not silently normalize an out-of-range legacy setup.
        if all(low<=D(config[k])<=high for k,(low,high,_) in bounds.items()) and any(proposed[k]!=config[k] and D(proposed[k])!=D(config[k]) for k in TUNABLE):
            validate(proposed);result[label]=proposed
    return result


def liquidation_value(state,snapshots,config):
    # Include modeled costs of liquidating open holdings, not just winning closed trades.
    friction=1-(1-D(config['slippage_rate']))*(1-D(config['fee_rate']))
    return equity(state,snapshots)-sum((D(p['quantity'])*snapshots[s].bid*friction for s,p in state['positions'].items()),D(0))


def new_epoch(state,config,snapshots,now,reason):
    portfolios={}
    for label,cfg in candidates(config).items():
        wallet=copy.deepcopy(state)
        value=str(liquidation_value(wallet,snapshots,cfg))
        portfolios[label]=dict(config=cfg,state=wallet,start_value=value,value=value,peak=value,max_drawdown='0',sales=0,fees_start=wallet['fees'],closed_blocks=[],block_start=value)
    return dict(version=1,start=now,last=now,block=0,fingerprint=fingerprint(config),reason=reason,portfolios=portfolios)


def assessment(epoch,now):
    baseline=epoch['portfolios']['baseline']
    # Weeks-long deadlines need genuinely subsequent weeks, not scaled minute returns.
    required=max(3*DAY,2*baseline['config']['profit_horizon_seconds'])
    minimum_gain=max(D('.01'),D(baseline['config']['target_profit_usd']),D(baseline['start_value'])*D('.001'))
    decisions={}
    for label,p in epoch['portfolios'].items():
        if label=='baseline':continue
        own=D(p['value'])-D(p['start_value']);base=D(baseline['value'])-D(baseline['start_value'])
        recent=p['closed_blocks'][-3:];control=baseline['closed_blocks'][-3:]
        paired=len(recent)==len(control)==3 and all(D(a)>D(b) and D(a)>=0 for a,b in zip(recent,control))
        checks=dict(duration=now-epoch['start']>=required,closed_sales=p['sales']>=10 and baseline['sales']>=10,
                    positive_net=own>0,improves_control=own-base>=minimum_gain,
                    no_worse_drawdown=D(p['max_drawdown'])<=D(baseline['max_drawdown']),three_daily_blocks=paired)
        decisions[label]=dict(checks=checks,eligible=all(checks.values()),net_usd=str(own),improvement_usd=str(own-base))
    eligible=[label for label,row in decisions.items() if row['eligible']]
    chosen=max(eligible,key=lambda label:D(decisions[label]['improvement_usd'])) if eligible else None
    return dict(chosen=chosen,candidates=decisions,minimum_elapsed_seconds=required,
                elapsed_seconds=now-epoch['start'],note='Forward paper comparison only; no statistical confidence or guaranteed future advantage. Insufficient tuning evidence never blocks account trading.')


def tick(db,base,state,snapshots,now):
    """Runner owns trade lock. Persist observation/promotion atomically and recheck flags."""
    if not meta(db,'tuning_enabled',False):return
    with db:
        db.execute('BEGIN IMMEDIATE')
        paused,stopped=db.execute('SELECT paused,stop_requested FROM flags WHERE id=1').fetchone()
        if paused or stopped:return
        config=effective_config(db,base)
        snapshots,_=align_market_data(snapshots,config,now)
        epoch=meta(db,'tuning_epoch')
        reason=('New forward comparison' if not epoch else 'Applied settings changed' if epoch['fingerprint']!=fingerprint(config)
                else 'Observation gap over five minutes or clock rollback' if not 0<=now-epoch['last']<=300 else None)
        if reason:
            epoch=new_epoch(state,config,snapshots,now,reason)
        elif now<=epoch['last']:
            return
        else:
            block=int((now-epoch['start'])//DAY)
            for label,p in epoch['portfolios'].items():
                wallet=p['state'];cfg=p['config']
                report=evaluate(wallet,snapshots,cfg,now,diagnostics=False)
                events=step(wallet,snapshots,cfg,now,report=report)
                p['sales']+=sum(e.get('side')=='sell' for e in events)
                value=liquidation_value(wallet,snapshots,cfg)
                p['value']=str(value);p['peak']=str(max(D(p['peak']),value))
                p['max_drawdown']=str(max(D(p['max_drawdown']),1-value/D(p['peak']))) if D(p['peak'])>0 else '0'
                if block>epoch['block']:
                    p['closed_blocks'].append(str(value-D(p['block_start'])))
                    p['closed_blocks']=p['closed_blocks'][-3:];p['block_start']=str(value)
            epoch['block']=block;epoch['last']=now
        decision=assessment(epoch,now)
        if state.get('halted') or state.get('daily_halted'):
            decision['chosen']=None
            decision['promotion_blocked_by_account_halt']=True
        status=dict(time=now,epoch_started=epoch['start'],decision=decision,reason=reason or 'Collecting forward observations',
                    portfolios={k:{a:v for a,v in p.items() if a not in ('state','config')} for k,p in epoch['portfolios'].items()})
        record(db,dict(time=now,source='auto_tuner',status='shadow_observation',settings=config,market=market_record(snapshots),after={k:p['state'] for k,p in epoch['portfolios'].items()},result=status))
        if decision['chosen']:
            chosen=epoch['portfolios'][decision['chosen']]['config']
            values={k:chosen[k] if k in TUNABLE else config[k] for k in THRESHOLD_KEYS}
            validate({**config,**values})
            db.execute('INSERT INTO settings VALUES (1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value',(json.dumps(values),))
            change={k:dict(before=config[k],after=values[k]) for k in TUNABLE if D(config[k])!=D(values[k])}
            db.execute('INSERT INTO events(time,value) VALUES (?,?)',(now,json.dumps(dict(kind='settings',source='auto_tuner',reason='Forward shadow comparison promoted entry thresholds',changes=change,evidence=status))))
            set_meta(db,'tuning_last_change',dict(time=now,changes=change,evidence=status))
            set_meta(db,'tuning_epoch',None)
            status['reason']='Applied new entry thresholds; next cycle begins a fresh comparison'
        else:set_meta(db,'tuning_epoch',epoch)
        set_meta(db,'tuning_status',status)


def set_enabled(db,enabled):
    with db:
        set_meta(db,'tuning_enabled',bool(enabled))
        set_meta(db,'tuning_epoch',None)
        set_meta(db,'tuning_status',dict(reason='Waiting for the running trader to collect forward observations' if enabled else 'Automatic tuning disabled'))
