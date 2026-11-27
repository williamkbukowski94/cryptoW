"""Evaluation sliders and manual paper-order controls for the desktop dashboard."""
import copy
from decimal import Decimal
import threading
import time
import tkinter as tk
from tkinter import ttk
from .evaluation import evaluate, check
from .operations import fetch_snapshots, manual_order, trade_lock
from .storage import effective_config, save_thresholds
from .dashboard import money, quantity

PANEL='#121d2b'
TEXT='#e7edf5'
MUTED='#8d9db1'
BORDER='#243448'
GREEN='#51d6a0'
RED='#ff8796'
BLUE='#7ba9ff'

SLIDERS=(
    ('entry_return','Destination 4h gain',.1,15,.1),
    ('min_recent_return','Destination 1h gain',-5,5,.1),
    ('take_profit_return','Source 4h gain',.1,20,.1),
    ('slowdown_margin','Momentum slowdown',0,5,.1),
    ('volatility_ratio','Max volatility ratio',10,99,1),
    ('max_spread','Max spread',.05,2,.05),
    ('rotation_fraction','Holding slice to rotate',5,95,1),
    ('cooldown_seconds','Cooldown (minutes)',5,240,5),
)

class Controls:
    def __init__(self,owner,parent,manual_parent):
        self.owner=owner
        self.snapshots=None
        self.dirty=False
        self.initializing=True
        self.evaluation_busy=False
        self.manual_busy=False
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
        owner.label(parent,'THRESHOLDS (% unless marked) — apply to trader',fg=MUTED,size=8,bold=True).pack(anchor='w',padx=12)
        for key,title,low,high,resolution in SLIDERS:
            row=tk.Frame(parent,bg=PANEL)
            row.pack(fill='x',padx=12,pady=3)
            owner.label(row,title,size=8,width=23,anchor='w').pack(side='left')
            variable=tk.DoubleVar(value=float(owner.config[key])/60 if key=='cooldown_seconds' else float(owner.config[key])*100)
            self.slider_vars[key]=variable
            scale=tk.Scale(row,from_=min(low,variable.get()),to=max(high,variable.get()),resolution=resolution,
                           variable=variable,orient='horizontal',showvalue=False,length=150,
                           bg=PANEL,fg=TEXT,troughcolor=BORDER,highlightthickness=0,bd=0,
                           command=lambda value,k=key:self.changed(k))
            scale.pack(side='left',fill='x',expand=True)
            label=owner.label(row,(f'{variable.get():g} min' if key=='cooldown_seconds' else f'{variable.get():.2f}%'),size=8,width=8,anchor='e')
            label.pack(side='right')
            self.slider_labels[key]=label
            badge=owner.label(row,'—',fg=MUTED,size=8,width=5)
            badge.pack(side='right',padx=(0,4))
            self.slider_status[key]=badge
        bottom=tk.Frame(parent,bg=PANEL)
        bottom.pack(fill='x',padx=12,pady=7)
        self.apply_button=owner.button(bottom,'Apply thresholds',self.apply)
        self.apply_button.pack(side='left')
        self.settings_status=owner.label(bottom,'Saved settings active',fg=MUTED,size=8,wraplength=280,justify='left')
        self.settings_status.pack(side='left',padx=10)
        self.initializing=False
        self.build_manual(manual_parent)

    def build_manual(self,parent):
        owner=self.owner
        owner.label(parent,'MANUAL PAPER TRADE',size=10,bold=True).pack(anchor='w',padx=12,pady=(12,5))
        owner.label(parent,'Uses simulated funds. Trend and cooldown checks are bypassed; account limits still apply.',fg=MUTED,size=8,wraplength=650,justify='left').pack(anchor='w',padx=12,pady=(0,8))
        form=tk.Frame(parent,bg=PANEL)
        form.pack(fill='x',padx=12)
        self.manual_coin=tk.StringVar(value=owner.config['symbols'][0])
        self.manual_side=tk.StringVar(value='buy')
        self.manual_amount=tk.StringVar(value='2.00')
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
        self.manual_status=owner.label(parent,'Preview or place an order using the applied settings.',fg=MUTED,size=9,anchor='w',wraplength=650,justify='left')
        self.manual_status.pack(fill='x',padx=12,pady=(2,12))

    def pending(self):
        return {key:(int(variable.get()*60) if key=='cooldown_seconds' else str(Decimal(str(variable.get()))/100)) for key,variable in self.slider_vars.items()}

    def changed(self,key):
        if self.initializing:
            return
        self.slider_labels[key].config(text=f'{self.slider_vars[key].get():g} min' if key=='cooldown_seconds' else f'{self.slider_vars[key].get():.2f}%')
        self.dirty=any(Decimal(self.pending()[key])!=Decimal(self.owner.config[key]) for key in self.slider_vars)
        self.settings_status.config(text='Unsaved preview — Apply to activate' if self.dirty else 'Saved settings active',fg=BLUE if self.dirty else MUTED)

    def apply(self):
        try:
            with trade_lock(self.owner.db_path,blocking=False):
                self.owner.config=save_thresholds(self.owner.db,self.owner.base_config,self.pending())
            self.dirty=False
            self.settings_status.config(text='Applied; next 5m evaluation uses these settings',fg=GREEN)
            if self.snapshots is None or time.time()-min(s.observed_at for s in self.snapshots.values())>50:
                self.evaluate_now()
        except Exception as exc:
            self.settings_status.config(text=str(exc),fg=RED)

    def evaluate_now(self):
        if self.evaluation_busy:
            return
        self.evaluation_busy=True
        self.evaluate_button.config(state='disabled',text='Evaluating…')
        self.summary.config(text='Fetching fresh candles and order books…',fg=MUTED)
        def work():
            try:
                value=dict(snapshots=fetch_snapshots(self.owner.base_config))
            except Exception as exc:
                value=dict(error=str(exc))
            self.owner.messages.put(('evaluation_result',value))
        threading.Thread(target=work,daemon=True).start()

    def manual(self,execute):
        if self.manual_busy:
            return
        self.manual_busy=True
        self.preview_button.config(state='disabled')
        self.place_button.config(state='disabled')
        self.manual_status.config(text='Checking fresh prices and account limits…',fg=MUTED)
        symbol,side,amount=self.manual_coin.get(),self.manual_side.get(),self.manual_amount.get()
        def work():
            try:
                value=manual_order(self.owner.db_path,self.owner.base_config,symbol,side,amount,execute=execute)
            except Exception as exc:
                value=dict(error=str(exc))
            self.owner.messages.put(('manual_result',value))
        threading.Thread(target=work,daemon=True).start()

    def result(self,kind,value):
        if kind=='evaluation_result':
            self.evaluation_busy=False
            self.evaluate_button.config(state='normal',text='Evaluate now')
            if 'error' in value:
                self.snapshots=None
                self.summary.config(text='Evaluation unavailable: '+value['error'],fg=RED)
                self.table.delete(*self.table.get_children())
                for badge in self.slider_status.values():
                    badge.config(text='—',fg=MUTED)
            else:
                self.snapshots=value['snapshots']
        else:
            self.manual_busy=False
            self.preview_button.config(state='normal')
            self.place_button.config(state='normal')
            if 'error' in value:
                self.manual_status.config(text='Order blocked: '+value['error'],fg=RED)
            else:
                event=value['event']
                action='FILLED (paper)' if value['executed'] else 'PREVIEW — not placed'
                self.manual_status.config(text=f'{action}: {event["side"].upper()} {quantity(event["quantity"])} {event["symbol"]}\nValue {money(event["notional"])} · fee {money(event["fee"])} · USD after {money(event["cash_after"])}',fg=GREEN)

    def refresh(self,state,paused,running):
        if self.snapshots is None:
            return
        now=time.time()
        config={**self.owner.config,**self.pending()} if self.dirty else self.owner.config
        try:
            report=evaluate(state,self.snapshots,config,now,paused=paused,running=running)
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
            labels=dict(entry_return='Destination 4h gain',min_recent_return='Destination 1h gain',take_profit_return='Source 4h gain',slowdown_margin='Momentum slowdown',volatility_ratio='Destination / source volatility',max_spread='Destination spread',cooldown_seconds='Cooldown')
            for key,badge in self.slider_status.items():
                item=next((item for item in checks if item['label']==labels.get(key)),None)
                badge.config(text=('PASS' if item['passed'] else 'FAIL') if item else ('SIZE' if key=='rotation_fraction' else 'N/A'),fg=(GREEN if item['passed'] else RED) if item else MUTED)
            self.draw_checks(checks)
            passed=sum(item['passed'] for item in checks)
            score=round(passed/len(checks)*100)
            ready=passed==len(checks)
            age=int(now-min(s.observed_at for s in self.snapshots.values()))
            self.summary.config(text=f'{candidate["label"]} · {score}% checks passed ({passed}/{len(checks)})\n'+
                                ('All green → eligible at next automatic evaluation' if ready else 'Blocked until every required check is green')+f' · data {age}s old',fg=GREEN if ready else MUTED)
        except Exception as exc:
            checks=copy.deepcopy(self.last_checks)
            for item in checks:
                if item['label']=='Market data':
                    item.update(actual=str(exc),passed=False,attainment=0)
            self.draw_checks(checks)
            for badge in self.slider_status.values():
                badge.config(text='OLD',fg=MUTED)
            self.summary.config(text='Refresh required: '+str(exc),fg=RED)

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
            self.check_detail.config(text=f'{item["label"]}: {item["actual"]}. Required: {item["required"]}. Attainment {item["attainment"]:g}%. Readiness is not a probability.')
