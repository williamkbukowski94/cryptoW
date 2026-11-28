"""Chronological, non-overlapping historical episodes. No future-return extrapolation."""
import math
import statistics
from .core import D


def history_evidence(snapshot, config, trend_seconds=720):
    bar=snapshot.bar_seconds
    horizon=config['profit_horizon_seconds']
    rows=snapshot.candles
    result=dict(model_version='episodes-v2',status='insufficient_evidence',samples=0,
        limitations=['Historical bid/ask and depth unavailable: current spread is a proxy.',
        'Close-only replay misses intrabar target/stop touches; fills occur at subsequent closes.',
        'Chronological holdout is diagnostic, not independent proof after repeated slider tuning.',
        'Confidence interval is approximate; regimes and serial dependence can invalidate it.'],
        horizon_seconds=horizon,window_seconds=trend_seconds,bar_seconds=bar,
        data_period=[rows[0][0],rows[-1][0]],fee_rate=config['fee_rate'],slippage_rate=config['slippage_rate'])
    if horizon<bar:
        result['reason']='Horizon below historical sampling interval; cannot validate sub-bar outcomes'
        return result
    from .policy import required_count
    result['limitations'].append('Independent episode diagnostics omit the live re-entry reset and portfolio competition; disabled time exits use a horizon mark-out, not a promised sale.')
    n=max(12,trend_seconds//bar);half=n//2
    h=max(1,math.ceil(horizon/bar))
    cost=(1+D(config['fee_rate']))*(1+D(config['slippage_rate']))*(1+snapshot.spread)
    proceeds=(1-D(config['fee_rate']))*(1-D(config['slippage_rate']))
    episodes=[]
    i=n
    p=[price for _,price in rows]
    # Non-overlap includes the measured signal window and full potential holding period.
    while i+1+h<len(rows):
        trend=p[i]/p[i-n]-1; recent=p[i]/p[i-half]-1
        travel=sum((abs(b-a) for a,b in zip(p[i-n:i+1],p[i-n+1:i+1])),D(0))
        efficiency=abs(p[i]-p[i-n])/travel if travel else D(0)
        count=int(trend>=D(config['entry_return']))+int(recent>=D(config['min_recent_return']))+int(efficiency>=D(config['min_efficiency']))
        continuous=all(rows[j+1][0]-rows[j][0]==bar for j in range(i-n,i+1+h))
        if continuous and count>=required_count(config):
            entry=p[i+1];basis=entry*cost
            exit_index=i+1+h;reason='time'
            for j in range(i+2,i+2+h):
                ret=p[j]*proceeds/basis-1
                if ret<=-D(config['stop_loss_fraction']):
                    exit_index=j;reason='stop';break
                # Normalized target uses configured maximum notional, not unknown historic order size.
                if ret>=D(config['target_profit_usd'])/(D(config['max_order_usd'])*(1+D(config['fee_rate']))):
                    exit_index=j;reason='target';break
            ret=float(p[exit_index]*proceeds/basis-1)
            episodes.append(dict(signal_at=rows[i][0],entry_at=rows[i+1][0],exit_at=rows[exit_index][0],net_return=ret,exit_reason=reason))
        i+=n+h+1
    split=len(episodes)*2//3
    train=episodes[:split];validation=episodes[split:]
    def stats(items):
        values=[e['net_return'] for e in items]
        mean=statistics.mean(values) if values else None
        se=statistics.stdev(values)/math.sqrt(len(values)) if len(values)>1 else None
        wins=sum(v>0 for v in values);count=len(values)
        prob=wins/count if count else None
        z=1.96
        center=(prob+z*z/(2*count))/(1+z*z/count) if count else None
        radius=z*math.sqrt(prob*(1-prob)/count+z*z/(4*count*count))/(1+z*z/count) if count else None
        wealth=peak=1.;drawdown=0.
        for value in values:
            wealth*=1+value;peak=max(peak,wealth);drawdown=max(drawdown,1-wealth/peak)
        return dict(count=len(values),wins=wins,losses=count-wins,win_rate_95_interval=[center-radius,center+radius] if count else None,episode_compounded_return=wealth-1,episode_max_drawdown=drawdown,mean_net_return=mean,win_rate=sum(v>0 for v in values)/len(values) if values else None,
            mean_win=statistics.mean([v for v in values if v>0]) if any(v>0 for v in values) else None,
            mean_loss=statistics.mean([v for v in values if v<=0]) if any(v<=0 for v in values) else None,
            lower_mean_95=mean-1.96*se if se is not None else None,
            worst_return=min(values) if values else None)
    result.update(samples=len(episodes),training=stats(train),validation=stats(validation),episodes=episodes)
    if len(episodes)<config['evidence_min_samples'] or len(validation)<10:
        result['reason']='Need >=20 total and >=10 chronological validation episodes; collect more history'
    else:
        ok=result['training']['mean_net_return']>0 and result['validation']['lower_mean_95']>0
        result.update(status='supported' if ok else 'rejected',reason='Positive training mean and positive validation lower mean required')
    return result
