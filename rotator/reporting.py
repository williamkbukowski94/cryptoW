"""Portable, factual paper-account report. No API keys or account identifiers."""
import json
from datetime import datetime, timezone
from .core import D, equity
from .evaluation import validate_market_data
from .storage import effective_config, load


def build_report(db, base, snapshots, now):
    config=effective_config(db,base)
    validate_market_data(snapshots,config,now)
    # One database read transaction keeps history and balances consistent.
    with db:
        db.execute('BEGIN')
        state=load(db,config)
        rows=db.execute('SELECT time,value FROM events ORDER BY id').fetchall()
    total=equity(state,snapshots)
    positions={s:dict(**p, bid=str(snapshots[s].bid),
        market_value=str(D(p['quantity'])*snapshots[s].bid),
        unrealized_pnl=str(D(p['quantity'])*snapshots[s].bid-D(p['cost']))) for s,p in state['positions'].items()}
    events=[]
    for stamp,value in rows:
        event=json.loads(value)
        if event['kind'] not in ('paper_fill','settings'):
            continue
        if event['kind']=='paper_fill' and 'decision_context' not in event:
            event['decision_context']='Unavailable: not recorded by earlier release.'
        events.append(dict(timestamp_utc=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),**event))
    document=dict(report_version=1,mode='PAPER SIMULATION',
        as_of_utc=datetime.fromtimestamp(now,timezone.utc).isoformat(),
        guidance='Analyze net results, costs, drawdown and sample size. Suggest slider changes with reasons and out-of-sample paper tests. Do not treat past momentum as a profit prediction. No automatic application of suggestions.',
        definitions=dict(equity='Cash plus holdings at current bid; excludes future exit costs.',
            realized_pnl='Sold portions only, after allocated entry cost and exit fee.',
            unrealized_pnl='Current bid value less remaining fee-inclusive cost basis; excludes future exit fee/slippage.',
            target='Minimum net USD gain on each sold portion. Entry scenario assumes the previous hour return repeats, not a forecast.',
            attribution='Current equity is account-wide. Historical fills cannot each be assigned the total subsequent account change.'),
        settings=config,account=dict(cash=state['cash'],equity=str(total),
            change_since_start=str(total-D(config['initial_usd'])),fees_paid=state['fees'],
            realized_pnl=state['realized_pnl'],positions=positions),history=events)
    return 'cryptoW — trading analysis report\n\n'+json.dumps(document,indent=2,ensure_ascii=False)+'\n'
