"""Evaluation sliders and manual paper-order controls for the desktop dashboard."""
import copy
from decimal import Decimal
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog
from .evaluation import evaluate, check
from .exchange import Kraken
from .core import D,minimum_order,equity,MAX_HOLD_SECONDS
from .reporting import build_report
from .operations import fetch_snapshots, manual_order, trade_lock
from .storage import effective_config, save_thresholds
from .dashboard import money, quantity
from .network_control import is_offline

PANEL='#121d2b'
TEXT='#e7edf5'
MUTED='#8d9db1'
BORDER='#243448'
GREEN='#51d6a0'
RED='#ff8796'
BLUE='#7ba9ff'

SLIDERS=(
 ('cash_reserve_usd','Minimum USD cash reserve',.10,19,.10),
 ('fee_rate','Assumed fee per side',.01,1,.01),
 ('slippage_rate','Assumed slippage per side',.01,1,.01),
 ('profit_horizon_seconds','Maximum holding time (seconds)',1,MAX_HOLD_SECONDS,1),
 ('target_profit_usd','Net profit exit target (USD)',.01,1,.01),
 ('stop_loss_fraction','Maximum position net loss',.1,10,.1),
 ('required_conditions','Required conditions (of 3)',1,3,1),
 ('min_efficiency','Minimum directional efficiency',0,100,1),
 ('reentry_seconds','Same-coin re-entry delay (s)',10,86400,10),
 ('entry_sizing_fraction','Account % per buy (0 = fixed cap)',0,50,1),
 ('max_order_usd','Maximum buy value (USD)',1,1000,1),
 ('max_allocation','Maximum allocation per coin',1,99,1),
 ('daily_loss_usd','Daily loss entry halt (USD)',.1,100,.1),
 ('max_drawdown_fraction','Peak drawdown entry halt',1,50,1),
 ('entry_return','Buy: minimum trend rise',.1,15,.1),
 ('min_recent_return','Buy: minimum recent rise',-5,5,.1),
 ('max_spread','Maximum bid–ask gap',.05,2,.05),
 ('cooldown_seconds','Minimum time between buys (s)',10,14400,10),
)

HELP={
 'required_conditions':'Require exactly 1, 2 or 3 conditions: adaptive trend rise, recent rise, and directional efficiency (net price movement divided by total price travel). This is not a win probability.',
 'min_efficiency':'Absolute net price change divided by all absolute minute-to-minute changes in the adaptive window. Higher requires a smoother directional path, not necessarily an upward path; the other two conditions describe direction.',
 'reentry_seconds':'Minimum seconds after selling this coin before an automatic repurchase. Also requires a post-sale nonqualifying completed bar, then a later qualifying bar. Manual buys explicitly bypass automatic signals/re-entry.',
 'entry_sizing_fraction':'Optional percentage of current account value used as a buy budget, still capped by maximum buy USD, cash reserve and coin allocation. Zero uses the fixed USD cap. This permits controlled compounding without guaranteed growth.',
 'max_order_usd':'Absolute buy-notional ceiling. Full position exits can exceed this to avoid trapping appreciated holdings.',
 'max_allocation':'Maximum proportion of current account value in one coin after a purchase.',
 'daily_loss_usd':'Stop new buys after this UTC-day account loss; exits remain permitted. Resets on the next UTC day, unlike the persistent drawdown halt.',
 'max_drawdown_fraction':'Stop new buys at this decline from recorded peak account value. Persistent across days/restarts; exits remain permitted.',
 'cash_reserve_usd':'Cash automatic purchases must leave untouched. Minimum $0.10. Fees are included before checking the reserve.',
 'stop_loss_fraction':'Exit to USD when estimated proceeds after selling costs are below fee-inclusive purchase cost by this percentage. Execution may be delayed or blocked by market constraints; not a guaranteed loss cap.',
 'entry_score_min':'Fraction of three signals passing: trend threshold, recent threshold and strictly positive recent momentum. Historical statistics are informational and never block entries.',
 'profit_horizon_seconds':'Maximum time held before attempting to sell to USD, from 1 second to 28 days (4 weeks). Stops, risk exits and profit targets can sell sooner. Also the historical replay holding deadline. Available prices are one-minute: sub-minute horizons cannot support historical entry evidence. Exits run on the next valid evaluation; this is not a guaranteed execution deadline.',
 'fee_rate':'Simulation fee charged on each buy and sell, in percent. Enter your verified Kraken spot/API taker fee tier; this app cannot read your account fees. Do not lower it merely to make trades pass.',
 'slippage_rate':'Extra adverse price movement assumed on each buy and sell, in percent, in addition to the observed spread and exchange fee. This is an estimate, not a measured fill.',
 'target_profit_usd':'Sell the entire holding to USD when estimated net proceeds exceed remaining fee-inclusive cost by this USD amount. Entry evidence replays this same exit rule with normalized order size; no future price extrapolation is used.',
 'entry_return':'New coin price change over the adaptive 12–60 minute window (see evaluation summary). Raising this requires a stronger sustained rise before buying.',
 'min_recent_return':'New coin price change over the recent half of the adaptive window (6–30 minutes). Raising this requires stronger recent momentum. Negative values allow a recent decline.',
 'take_profit_return':'Held coin price change over the adaptive 12–60 minute window, not your personal profit. Raising this delays rotation until a larger market rise.',
 'slowdown_margin':'Previous-half gain minus recent-half gain, in percentage points. Raising this requires a larger slowdown before rotating. Zero still requires some slowdown.',
 'volatility_ratio':'New coin return volatility divided by held coin volatility over the adaptive 12–60 minute window. 80% requires the new coin to be less than 80% as volatile. Lower is stricter; it does not guarantee safety.',
 'max_spread':'Ask minus bid divided by midpoint. A lower maximum rejects expensive trading gaps more often. Applies to both legs.',
 'rotation_fraction':'Preferred fraction of your held quantity sold in a rotation. 25% sells one quarter. When minimum-size adjustment is enabled, the app may sell a larger portion to meet both markets’ minimums. Dollar limits, holdings and profit checks still apply.',
 'cooldown_seconds':'Minimum seconds after any fill before another automatic trade. 10 seconds permits frequent checks, but other filters and network delays can prevent a trade.',
}
METRIC_HELP={
 'Market minimums':'Both exchange minimum coin quantity and minimum USD notional must pass after rounding down to allowed precision. Buy cash must also cover the fee without breaching reserve. Smaller affordable budgets are skipped, never increased beyond your limits.',
 'Historical evidence':'Chronological non-overlapping historical episodes, including losses and modeled costs. Optional paper exploration bypasses insufficient samples only, not failed validation. At least 20 total and 10 held-out episodes; positive training mean and positive approximate validation lower mean required. Repeated tuning compromises holdout independence.',
 'Exit condition':'Independent sell to USD for profit target, net loss, holding deadline or risk halt. Exits bypass entry cooldown and entry loss halt, but still require fresh data and executable orders.',
 'Required entry conditions':HELP['required_conditions'],
 'Same-coin re-entry':HELP['reentry_seconds'],
 'Round-trip costs':'Known modeled friction from buying and immediately selling at the quoted spread, configured fees and slippage. Required break-even price rise is a cost hurdle, not a forecast.',
 'profit_horizon_seconds':HELP['profit_horizon_seconds'],
 'fee_rate':'Simulation fee charged on each buy and sell, in percent. Enter your verified Kraken spot/API taker fee tier; this app cannot read your account fees. Do not lower it merely to make trades pass.',
 'slippage_rate':'Extra adverse price movement assumed on each buy and sell, in percent, in addition to the observed spread and exchange fee. This is an estimate, not a measured fill.',
 'Destination trend gain':HELP['entry_return'],'Destination recent gain':HELP['min_recent_return'],'Source trend gain':HELP['take_profit_return'],
 'Destination 4h gain':HELP['entry_return'],'Destination 1h gain':HELP['min_recent_return'],
 'Source 4h gain':HELP['take_profit_return'],'Momentum slowdown':HELP['slowdown_margin'],
 'Destination / source volatility':HELP['volatility_ratio'],'Destination spread':HELP['max_spread'],
 'Cooldown':HELP['cooldown_seconds'],'Net profit on sold portion':HELP['target_profit_usd'],
 'Entry profit scenario':HELP['profit_horizon_seconds']+' '+HELP['target_profit_usd'],
 'Source net profit':'Estimated net gain on the whole held position after entry and exit costs; the portion sold must separately meet the dollar target.',
 'Evaluation interval':'At least 10 seconds between automatic decisions. Completed one-minute bars supply adaptive trend context; fresh order books determine execution costs.',
 'Market data':'Every watched coin needs fresh quotes and aligned completed one-minute bars.',
 'Loss limits':'Blocks trades at the daily loss or peak-to-current account drawdown limit. Existing holdings remain exposed.',
 'Order / balance limits':'Checks exchange minimums, maximum order size, liquidity, USD reserve and portfolio allocation.',
 'Automatic trader':'Use Start to run automatic paper decisions.', 'Pause state':'Resume to permit paper trades.',
 'Threshold settings':'Apply slider changes before the engine uses them.',
 'Automatic route priority':'Only the first eligible route in the engine priority order trades in this cycle.',
}

def slider_value(key,value):
    return float(value) if key in ('cooldown_seconds','reentry_seconds','required_conditions','target_profit_usd','profit_horizon_seconds','cash_reserve_usd','max_order_usd','daily_loss_usd') else float(value)*100

def slider_text(key,value):
    if key=='required_conditions':return f'{value:g} of 3'
    if key=='reentry_seconds':return f'{value:g} s'
    if key=='profit_horizon_seconds':
        return (f'{value/604800:.2f} wk' if value>=604800 else f'{value/86400:.2f} d' if value>=86400 else f'{value/3600:.2f} h' if value>=3600 else f'{value/60:.1f} min' if value>=60 else f'{value:g} s')
    return f'{value:g} s' if key=='cooldown_seconds' else (f'${value:.2f}' if key in ('target_profit_usd','cash_reserve_usd','max_order_usd','daily_loss_usd') else f'{value:.2f}%')

class Controls:
    def __init__(self,owner,parent,manual_parent):
        self.owner=owner
        self.snapshots=None
        self.exchange=Kraken()
        self.last_request=0
        self.dirty=False
        self.initializing=True
        self.evaluation_busy=False
        self.manual_busy=False
        self.export_busy=False
        self.import_busy=False
        self.last_checks=[]
        self.slider_vars={}
        self.slider_labels={}
        self.slider_status={}
        self.route=tk.StringVar(value='Best available')
        header=tk.Frame(parent,bg=PANEL)
        header.pack(fill='x',padx=12,pady=(10,5))
        owner.label(header,'DECISION EVALUATION',size=10,bold=True).pack(side='left')
        self.evaluate_button=owner.button(header,'Evaluate now',self.evaluate_now,True)
        self.evaluate_button.pack(side='right')
        self.summary=owner.label(parent,'Click Evaluate now for fresh decision checks',fg=MUTED,size=9,anchor='w',wraplength=500,justify='left')
        self.summary.pack(fill='x',padx=12,pady=(0,5))
        self.route_selector=ttk.Combobox(parent,textvariable=self.route,state='readonly',values=['Best available'])
        self.route_selector.pack(fill='x',padx=12,pady=(0,5))
        table_frame=tk.Frame(parent,bg=PANEL)
        table_frame.pack(fill='x',padx=8)
        self.table=ttk.Treeview(table_frame,columns=('metric','actual','required','percent'),show='headings',height=6,style='Check.Treeview')
        for key,title,width in [('metric','Metric',155),('actual','Actual',110),('required','Required',105),('percent','Met',60)]:
            self.table.heading(key,text=title)
            self.table.column(key,width=width,minwidth=45,anchor='w')
        self.table.tag_configure('pass',foreground=GREEN)
        self.table.tag_configure('fail',foreground=RED)
        scroll=ttk.Scrollbar(table_frame,orient='vertical',command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side='left',fill='x',expand=True)
        scroll.pack(side='right',fill='y')
        self.table.bind('<<TreeviewSelect>>',self.show_check)
        self.check_detail=owner.label(parent,'Readiness = checks passed, not a probability.',fg=MUTED,size=8,anchor='w',wraplength=500,justify='left')
        self.check_detail.pack(fill='x',padx=12,pady=5)
        self.signal_detail=owner.label(parent,'',fg=MUTED,size=8,wraplength=500,justify='left',anchor='w')
        self.signal_detail.pack(fill='x',padx=12,pady=(0,4))
        self.history_detail=owner.label(parent,'Historical diagnostics are informational only.',fg=MUTED,size=8,wraplength=500,justify='left',anchor='w')
        self.history_detail.pack(fill='x',padx=12,pady=(0,4))
        owner.label(parent,'SLIDERS — hover/click a label for explanation',fg=MUTED,size=8,bold=True).pack(anchor='w',padx=12)
        for key,title,low,high,resolution in SLIDERS:
            row=tk.Frame(parent,bg=PANEL)
            row.pack(fill='x',padx=12,pady=3)
            title_label=owner.label(row,title,size=8,width=29,anchor='w')
            title_label.pack(side='left')
            title_label.bind('<Enter>',lambda event,k=key:self.show_slider_help(k))
            title_label.bind('<Button-1>',lambda event,k=key:self.show_slider_help(k))
            variable=tk.DoubleVar(value=slider_value(key,owner.config[key]))
            self.slider_vars[key]=variable
            scale=tk.Scale(row,from_=min(low,variable.get()),to=max(high,variable.get()),resolution=resolution,
                           variable=variable,orient='horizontal',showvalue=False,length=150,
                           bg=PANEL,fg=TEXT,troughcolor=BORDER,highlightthickness=0,bd=0,
                           command=lambda value,k=key:self.changed(k))
            scale.pack(side='left',fill='x',expand=True)
            if key=='profit_horizon_seconds':
                tk.Spinbox(row,from_=1,to=MAX_HOLD_SECONDS,textvariable=variable,width=8,bg=PANEL,fg=TEXT,insertbackground=TEXT,command=lambda:self.changed('profit_horizon_seconds')).pack(side='left',padx=4)
            label=owner.label(row,slider_text(key,variable.get()),size=8,width=8,anchor='e')
            label.pack(side='right')
            self.slider_labels[key]=label
            badge=owner.label(row,'—',fg=MUTED,size=8,width=5)
            badge.pack(side='right',padx=(0,4))
            self.slider_status[key]=badge
        self.time_exit=tk.BooleanVar(value=owner.config['time_exit_enabled'])
        tk.Checkbutton(parent,text='Attempt sale at maximum holding time',variable=self.time_exit,command=lambda:self.changed('profit_horizon_seconds'),bg=PANEL,fg=TEXT,selectcolor=PANEL,activebackground=PANEL,activeforeground=TEXT).pack(anchor='w',padx=12)
        presets=tk.Frame(parent,bg=PANEL);presets.pack(fill='x',padx=12,pady=3)
        owner.label(presets,'Holding-time presets',fg=MUTED,size=8).pack(side='left')
        holding_choice=ttk.Combobox(presets,values=['1 hour','1 day','1 week','2 weeks','4 weeks'],state='readonly',width=12)
        holding_choice.pack(side='left',padx=8)
        holding_choice.bind('<<ComboboxSelected>>',lambda event:self.slider_vars['profit_horizon_seconds'].set({'1 hour':3600,'1 day':86400,'1 week':604800,'2 weeks':1209600,'4 weeks':2419200}[holding_choice.get()]))
        from .performance import meta
        self.auto_tuning=tk.BooleanVar(value=meta(owner.db,'tuning_enabled',False))
        tk.Checkbutton(parent,text='Automatically tune entry sliders (local forward paper tests)',variable=self.auto_tuning,command=self.tuning_changed,bg=PANEL,fg=TEXT,selectcolor=PANEL,activebackground=PANEL,activeforeground=TEXT).pack(anchor='w',padx=12)
        self.tuning_status=owner.label(parent,'',fg=MUTED,size=8,wraplength=500,justify='left')
        self.tuning_status.pack(fill='x',padx=12,pady=4)
        self.resize_minimum=tk.BooleanVar(value=owner.config.get('resize_minimum_orders',True))
        owner.label(parent,'History is diagnostic only · trades use current signals and account checks',fg=MUTED,size=8).pack(anchor='w',padx=12)
        bottom=tk.Frame(parent,bg=PANEL)
        bottom.pack(fill='x',padx=12,pady=7)
        self.apply_button=owner.button(bottom,'Apply thresholds',self.apply)
        self.apply_button.pack(side='left')
        self.settings_status=owner.label(bottom,'Saved settings active',fg=MUTED,size=8,wraplength=280,justify='left')
        self.settings_status.pack(side='left',padx=10)
        self.initializing=False
        self.slider_vars['profit_horizon_seconds'].trace_add('write',self.horizon_changed)
        self.build_manual(manual_parent)
        self.export_range=tk.StringVar(value='All')
        ttk.Combobox(manual_parent,textvariable=self.export_range,values=['All','Day','Week','Month','Custom UTC'],state='readonly',width=16).pack(anchor='w',padx=12,pady=4)
        owner.button(manual_parent,'Export analysis + complete AI log',self.export_report).pack(anchor='w',padx=12,pady=8)
        from .ai_tuning import DEFAULT_STRATEGY
        owner.label(manual_parent,'AI TUNING — describe your paper-test strategy',fg=MUTED,size=8,bold=True).pack(anchor='w',padx=12,pady=(8,3))
        self.ai_strategy=tk.Text(manual_parent,height=4,wrap='word',bg='#0f1825',fg=TEXT,insertbackground=TEXT,font=('DejaVu Sans',9))
        from .performance import meta
        self.ai_strategy.insert('1.0',meta(owner.db,'ai_strategy',DEFAULT_STRATEGY))
        self.ai_strategy.pack(fill='x',padx=12)
        owner.button(manual_parent,'Export AI slider-tuning prompt',lambda:self.export_report(ai=True)).pack(anchor='w',padx=12,pady=8)
        owner.button(manual_parent,'Import slider settings (.json)…',self.import_settings).pack(anchor='w',padx=12,pady=(0,8))
        owner.label(manual_parent,'Fetches fresh public market data. Attach the prompt + logs to your AI.\nAsk your AI for a settings JSON file, then Import to review and apply it. No AI API connection.',fg=MUTED,size=8,justify='left',wraplength=600).pack(anchor='w',padx=12,pady=(0,8))
        owner.label(manual_parent,'Includes all fills, recorded decision metrics and current account outcome. No credentials.',fg=MUTED,size=8,wraplength=600).pack(anchor='w',padx=12,pady=(0,12))

    def build_manual(self,parent):
        owner=self.owner
        owner.label(parent,'MANUAL PAPER TRADE',size=10,bold=True).pack(anchor='w',padx=12,pady=(12,5))
        owner.label(parent,'Uses simulated funds. Trend and cooldown checks are bypassed; account limits still apply.',fg=MUTED,size=8,wraplength=650,justify='left').pack(anchor='w',padx=12,pady=(0,8))
        form=tk.Frame(parent,bg=PANEL)
        form.pack(fill='x',padx=12)
        self.manual_coin=tk.StringVar(value=owner.config['symbols'][0])
        self.manual_side=tk.StringVar(value='buy')
        self.manual_amount=tk.StringVar(value=f'{min(Decimal(owner.config["max_order_usd"]),Decimal(8)):.2f}')
        ttk.Combobox(form,textvariable=self.manual_coin,values=owner.config['symbols'],state='readonly',width=12).pack(side='left',padx=(0,8))
        ttk.Combobox(form,textvariable=self.manual_side,values=['buy','sell'],state='readonly',width=7).pack(side='left',padx=(0,8))
        owner.label(form,'USD value:',size=9).pack(side='left')
        tk.Entry(form,textvariable=self.manual_amount,width=9,bg='#0f1825',fg=TEXT,insertbackground=TEXT,relief='flat').pack(side='left',padx=6,ipady=6)
        owner.label(form,'fees extra',fg=MUTED,size=8).pack(side='left')
        buttons=tk.Frame(parent,bg=PANEL)
        buttons.pack(fill='x',padx=12,pady=8)
        self.preview_button=owner.button(buttons,'Preview',lambda:self.manual(False))
        self.preview_button.pack(side='left')
        self.place_button=owner.button(buttons,'Place paper order',lambda:self.manual(True),True)
        self.place_button.pack(side='left',padx=8)
        full_buttons=tk.Frame(parent,bg=PANEL);full_buttons.pack(fill='x',padx=12,pady=4)
        owner.button(full_buttons,'Preview full sale',lambda:self.manual(False,True)).pack(side='left')
        owner.button(full_buttons,'Sell full holding',lambda:self.manual(True,True)).pack(side='left',padx=8)
        self.manual_status=owner.label(parent,'To seed an initial paper holding, choose a coin and USD value, then Preview and Place paper order. Exchange minimums and available funds apply.',fg=MUTED,size=9,anchor='w',wraplength=650,justify='left')
        self.manual_status.pack(fill='x',padx=12,pady=(2,12))
        owner.label(parent,'LIVE ORDER MINIMUMS · modeled prices; cash includes buy fee',fg=MUTED,size=8,bold=True).pack(anchor='w',padx=12)
        self.minimum_table=ttk.Treeview(parent,columns=('coin','qty','sellqty','buy','cash','sell','status'),show='headings',height=5,style='Check.Treeview')
        for key,title,width in [('coin','Coin',65),('qty','Min buy qty',90),('sellqty','Min sell qty',90),('buy','Buy USD',80),('cash','Cash needed',90),('sell','Sell USD',80),('status','Buy size status',120)]:
            self.minimum_table.heading(key,text=title);self.minimum_table.column(key,width=width,minwidth=50)
        self.minimum_table.pack(fill='x',padx=12,pady=(5,10))
        self.minimum_table.tag_configure('ok',foreground=GREEN)
        self.minimum_table.tag_configure('blocked',foreground=RED)

    def horizon_changed(self,*_args):
        try:
            self.changed('profit_horizon_seconds')
        except (ValueError,tk.TclError,ArithmeticError):
            self.dirty=True
            self.settings_status.config(text='Enter a whole horizon from 1 to 2419200 seconds (28 days)',fg=RED)

    def pending(self):
        horizon=self.slider_vars['profit_horizon_seconds'].get()
        if not horizon.is_integer() or not 1<=horizon<=MAX_HOLD_SECONDS:
            raise ValueError('Horizon must be a whole number from 1 to 2419200 seconds (28 days)')
        return {**{key:self.owner.config[key] for key in __import__('rotator.storage',fromlist=['THRESHOLD_KEYS']).THRESHOLD_KEYS},'time_exit_enabled':self.time_exit.get(),**{key:(int(v.get()) if key in ('cooldown_seconds','reentry_seconds','required_conditions','profit_horizon_seconds') else str(Decimal(str(v.get()))/(1 if key in ('target_profit_usd','cash_reserve_usd','max_order_usd','daily_loss_usd') else 100))) for key,v in self.slider_vars.items()}}

    def show_slider_help(self,key):
        if self.table.selection():self.table.selection_remove(self.table.selection())
        self.check_detail.config(text=HELP[key])

    def changed(self,key):
        if self.initializing:
            return
        self.slider_labels[key].config(text=slider_text(key,self.slider_vars[key].get()))
        self.show_slider_help(key)
        self.dirty=any(Decimal(self.pending()[key])!=Decimal(self.owner.config[key]) for key in self.pending())
        self.settings_status.config(text='Unsaved preview — Apply to activate' if self.dirty else 'Saved settings active',fg=BLUE if self.dirty else MUTED)

    def apply(self):
        try:
            with trade_lock(self.owner.db_path,blocking=False):
                self.owner.config=save_thresholds(self.owner.db,self.owner.base_config,self.pending())
            self.dirty=False
            self.settings_status.config(text='Applied; next 10s evaluation uses these settings',fg=GREEN)
            if self.snapshots is None or time.time()-min(s.observed_at for s in self.snapshots.values())>50:
                self.evaluate_now()
        except Exception as exc:
            self.settings_status.config(text=str(exc),fg=RED)

    def evaluate_now(self):
        if is_offline():
            self.summary.config(text='OFFLINE — press Go online before fetching market data.',fg=MUTED);return
        if self.evaluation_busy:
            return
        self.last_request=time.time()
        self.evaluation_busy=True
        self.evaluate_button.config(state='disabled',text='Evaluating…')
        self.summary.config(text='Fetching fresh candles and order books…',fg=MUTED)
        def work():
            try:
                value=dict(snapshots=fetch_snapshots(self.owner.base_config,self.exchange))
            except Exception as exc:
                value=dict(error=str(exc))
            self.owner.messages.put(('evaluation_result',value))
        threading.Thread(target=work,daemon=True).start()

    def manual(self,execute,full=False):
        if is_offline():
            self.manual_status.config(text='OFFLINE — press Go online before manual orders or previews.',fg=RED);return
        if self.manual_busy:
            return
        self.manual_busy=True
        self.preview_button.config(state='disabled')
        self.place_button.config(state='disabled')
        self.manual_status.config(text='Checking fresh prices and account limits…',fg=MUTED)
        symbol,side,amount=self.manual_coin.get(),('sell' if full else self.manual_side.get()),self.manual_amount.get()
        def work():
            try:
                value=manual_order(self.owner.db_path,self.owner.base_config,symbol,side,amount,execute=execute,sell_all=full)
            except Exception as exc:
                value=dict(error=str(exc))
            self.owner.messages.put(('manual_result',value))
        threading.Thread(target=work,daemon=True).start()

    def result(self,kind,value):
        if kind=='export_result':
            self.export_busy=False
            self.manual_status.config(text=value.get('error','Report and complete log bundle saved: '+value.get('path','')),fg=RED if 'error' in value else GREEN)
            return
        if kind=='evaluation_result':
            self.evaluation_busy=False
            self.evaluate_button.config(state='normal',text='Evaluate now')
            if 'error' in value:
                from .telemetry import record
                with self.owner.db:record(self.owner.db,dict(time=time.time(),source='gui_preview',status='error',error=value['error']))
                self.snapshots=None
                self.summary.config(text='Evaluation unavailable: '+value['error'],fg=RED)
                self.table.delete(*self.table.get_children())
                for badge in self.slider_status.values():
                    badge.config(text='—',fg=MUTED)
            else:
                from .telemetry import remember_bars
                self.snapshots=remember_bars(self.owner.db,value['snapshots'],self.owner.config)
        else:
            self.manual_busy=False
            self.preview_button.config(state='normal')
            self.place_button.config(state='normal')
            if 'error' in value:
                from .telemetry import record
                with self.owner.db:record(self.owner.db,dict(time=time.time(),source='manual_order_attempt',status='error',error=value['error']))
                self.manual_status.config(text='Order blocked: '+value['error'],fg=RED)
            else:
                event=value['event']
                action='FILLED (paper)' if value['executed'] else 'PREVIEW — not placed'
                self.manual_status.config(text=f'{action}: {event["side"].upper()} {quantity(event["quantity"])} {event["symbol"]}\nValue {money(event["notional"])} · fee {money(event["fee"])} · USD after {money(event["cash_after"])}',fg=GREEN)

    def tuning_changed(self):
        try:
            from .tuning import set_enabled
            with trade_lock(self.owner.db_path,blocking=False):set_enabled(self.owner.db,self.auto_tuning.get())
        except Exception as exc:
            from .performance import meta
            self.auto_tuning.set(meta(self.owner.db,'tuning_enabled',False))
            self.tuning_status.config(text=str(exc),fg=RED)

    def refresh(self,state,paused,running):
        from .performance import meta
        self.auto_tuning.set(meta(self.owner.db,'tuning_enabled',False))
        status=meta(self.owner.db,'tuning_status',{})
        decision=status.get('decision',{})
        self.tuning_status.config(text=status.get('reason','Tuning is off. Enable to compare nearby entry settings with new data.')+(' · %.1f / %.1f days; >=10 sales per comparison; 3 winning daily comparisons required.'%(decision['elapsed_seconds']/86400,decision['minimum_elapsed_seconds']/86400) if decision else ''))
        if not self.dirty:
            self.initializing=True
            for key,var in self.slider_vars.items():
                value=slider_value(key,self.owner.config[key])
                if var.get()!=value:var.set(value)
                self.slider_labels[key].config(text=slider_text(key,value))
            self.time_exit.set(self.owner.config['time_exit_enabled'])
            self.initializing=False
        if not is_offline() and time.time()-self.last_request>=10 and not self.evaluation_busy:
            self.evaluate_now()
        if self.snapshots is None:
            return
        now=time.time()
        config={**self.owner.config,**self.pending()} if self.dirty else self.owner.config
        try:
            report=evaluate(state,self.snapshots,config,now,paused=paused,running=running)
            self.render_minimums(state,config)
            stamp=max(s.observed_at for s in self.snapshots.values())
            if getattr(self,'logged_stamp',None)!=stamp:
                from .telemetry import record,market_record
                from .evaluation import public_report
                with self.owner.db:
                    record(self.owner.db,dict(time=now,source='gui_preview',status='evaluated',committed=False,settings=config,before=state,market=market_record(self.snapshots),result=public_report(report),unsaved=self.dirty))
                self.logged_stamp=stamp
            options=['Best available']+[value['label'] for value in report['candidates']]
            self.route_selector.configure(values=options)
            choice=self.route.get()
            candidate=next((value for value in report['candidates'] if value['label']==choice),report['best'])
            checks=copy.deepcopy(candidate['checks'])
            checks.append(check('Threshold settings','Unsaved slider preview' if self.dirty else 'Applied','Applied to trader',not self.dirty))
            if report['chosen'] is not None and candidate is not report['candidates'][report['chosen']]:
                chosen_label=report['candidates'][report['chosen']]['label']
                checks.append(check('Automatic route priority','Another route has priority',chosen_label,False))
            self.last_checks=checks
            labels=dict(profit_horizon_seconds='Entry profit scenario',target_profit_usd='Net profit on sold portion' if '→' in candidate['label'] else 'Entry profit scenario',entry_return='Destination trend gain',min_recent_return='Destination recent gain',take_profit_return='Source trend gain',slowdown_margin='Momentum slowdown',volatility_ratio='Destination / source volatility',max_spread='Destination spread',cooldown_seconds='Cooldown')
            for key,badge in self.slider_status.items():
                item=next((item for item in checks if item['label']==labels.get(key)),None)
                badge.config(text=('PASS' if item['passed'] else 'FAIL') if item else ('SIZE' if key=='rotation_fraction' else 'N/A'),fg=(GREEN if item['passed'] else RED) if item else MUTED)
            self.draw_checks(checks)
            diagnostic=candidate.get('profit_scenario')
            if diagnostic:
                self.history_detail.config(text=f"History (informational only): {diagnostic['status']} · {diagnostic.get('samples',0)} episodes. No historical evidence requirement.")
                self.signal_detail.config(text='Signals: '+'; '.join(f"{item['label']} {D(item['actual'])*100:+.2f}% {'✓' if item['passed'] else '✕'} ≥ {D(item['threshold'])*100:.2f}%" for item in diagnostic.get('signal_checks',[])))
            else:
                self.history_detail.config(text='Independent USD exit; no entry-history requirement.')
                self.signal_detail.config(text='')
            passed=sum(item['passed'] for item in checks)
            score=round(passed/len(checks)*100)
            ready=passed==len(checks)
            age=int(now-min(s.observed_at for s in self.snapshots.values()))
            blockers='; '.join(item['label']+': '+item['actual'] for item in checks if not item['passed'])
            window=next(iter(report['signal_windows'].values()))
            window_text=f"Trend {window['trend_seconds']//60}m · momentum halves {window['momentum_seconds']//60}m · "
            if candidate.get('ranking'):
                rank=candidate['ranking']
                window_text+=f"Rank: {rank['conditions_passed']}/3; recent move / cost {D(rank['recent_move_over_cost']):.2f} · "
            self.summary.config(text=window_text+f'{candidate["label"]} · {score}% checks passed ({passed}/{len(checks)})\n'+
                                ('All green → eligible at next automatic evaluation' if ready else 'BLOCKED: '+blockers)+f' · data {age}s old',fg=GREEN if ready else MUTED)
        except Exception as exc:
            checks=copy.deepcopy(self.last_checks)
            for item in checks:
                if item['label']=='Market data':
                    item.update(actual=str(exc),passed=False,attainment=0)
            self.draw_checks(checks)
            for badge in self.slider_status.values():
                badge.config(text='OLD',fg=MUTED)
            self.summary.config(text='Refresh required: '+str(exc),fg=RED)
            self.minimum_table.delete(*self.minimum_table.get_children())

    def draw_checks(self,checks):
        selected=self.table.selection()
        scroll=self.table.yview()[0]
        self.table.delete(*self.table.get_children())
        for i,item in enumerate(checks):
            self.table.insert('','end',iid=str(i),tags=('pass' if item['passed'] else 'fail',),
                              values=(('✓ ' if item['passed'] else '● ')+item['label'],item['actual'],item['required'],f'{item["attainment"]:.0f}%'))
        if selected and int(selected[0])<len(checks):
            self.table.selection_set(selected[0])
        self.table.yview_moveto(scroll)

    def show_check(self,_event=None):
        selected=self.table.selection()
        if selected and int(selected[0])<len(self.last_checks):
            item=self.last_checks[int(selected[0])]
            self.check_detail.config(text=METRIC_HELP.get(item['label'],'')+'\n'+f'{item["label"]}: {item["actual"]}. Required: {item["required"]}. Attainment {item["attainment"]:g}%. Readiness is not a probability.')

    def import_settings(self):
        from .import_ui import open_import
        open_import(self)

    def export_report(self,ai=False):
        if ai and is_offline():
            self.manual_status.config(text='OFFLINE — AI market export requires Go online.',fg=RED);return
        if self.export_busy:return
        if not self.snapshots and not ai:
            self.manual_status.config(text='Evaluate first for prices. Recorded history is retained.',fg=RED);self.evaluate_now();return
        try:
            now=time.time();period=self.export_range.get();start=end=None
            if period in ('Day','Week','Month'):start=now-{'Day':86400,'Week':604800,'Month':2592000}[period]
            if period=='Custom UTC':
                from .exporting import parse_bound
                text=simpledialog.askstring('Export start','UTC start date/time (ISO 8601); blank = beginning:',parent=self.owner.root)
                if text is None:return
                start=parse_bound(text)
                text=simpledialog.askstring('Export end','UTC end date/time; date-only includes that whole day; blank = latest:',parent=self.owner.root)
                if text is None:return
                end=parse_bound(text,True)
                if start is not None and end is not None and start>end:raise ValueError('Start must precede end')
            path=filedialog.asksaveasfilename(parent=self.owner.root,defaultextension='.txt',initialfile='cryptoW-ai-tuning.txt' if ai else 'cryptoW-analysis.txt',filetypes=[('Text document','*.txt')])
            if not path:return
            self.export_busy=True
            snapshots=dict(self.snapshots or {});base=dict(self.owner.base_config);db_path=self.owner.db_path
            strategy=self.ai_strategy.get('1.0','end').strip()
            if ai:
                from .performance import set_meta
                with self.owner.db:set_meta(self.owner.db,'ai_strategy',strategy)
            pending=self.pending() if self.dirty else None;route=self.route.get();running=self.owner.runner_active()
            self.manual_status.config(text='Exporting in background; runner continues. Keep this window open until finished.',fg=MUTED)
            def work():
                from .storage import connect
                from .telemetry import export_bundle
                from pathlib import Path
                db=connect(db_path)
                try:
                    if ai:
                        from .telemetry import remember_bars
                        from .evaluation import validate_market_data
                        config=effective_config(db,base)
                        current=fetch_snapshots(config)
                        stamp=time.time()
                        validate_market_data(current,config,stamp)
                        current=remember_bars(db,current,config)
                    else:current=snapshots;stamp=now
                    report=build_report(db,base,current,stamp,running=running,pending_settings=pending,selected_route=route,start=start,end=end)
                    bundle=Path(path).with_name(Path(path).stem+'-logs-'+str(time.time_ns()))
                    export_bundle(db,bundle,report,start=start,end=end)
                    if ai:
                        from .ai_tuning import build_prompt
                        # Use the exact settings snapshot in the report for matching values.
                        import json
                        reported=json.loads(report.split('\n\n',1)[1])
                        text=build_prompt(reported,reported['settings'],current,SLIDERS,HELP,strategy,bundle.name)
                    else:text=report
                    Path(path).write_text(text,encoding='utf-8')
                    result=dict(path=path)
                except Exception as exc:result=dict(error='Export failed: '+str(exc))
                finally:db.close()
                self.owner.messages.put(('export_result',result))
            threading.Thread(target=work,daemon=True).start()
        except Exception as exc:
            self.export_busy=False;self.manual_status.config(text=str(exc),fg=RED)

    def render_minimums(self,state,config):
        from decimal import ROUND_UP
        def dollars_up(value):
            return '$'+str(D(value).quantize(D('.01'),rounding=ROUND_UP))
        self.minimum_table.delete(*self.minimum_table.get_children())
        total=equity(state,self.snapshots)
        for symbol,snap in self.snapshots.items():
            buy=minimum_order(snap,'buy',config);sell=minimum_order(snap,'sell',config)
            from .policy import buy_budget
            budget=buy_budget(state,self.snapshots,config)
            status=('Already held' if symbol in state['positions'] else 'Order cap too low' if D(buy['minimum_notional'])>D(config['max_order_usd']) else 'Cash/allocation too low' if not minimum_order(snap,'buy',config,budget/D(buy['price']))['passed'] else 'Size eligible')
            self.minimum_table.insert('','end',values=(symbol.split('/')[0],buy['required_quantity'],sell['required_quantity'],dollars_up(buy['minimum_notional']),dollars_up(buy['minimum_cash']),dollars_up(sell['minimum_notional']),status),tags=('ok' if status=='Size eligible' else 'blocked',))
