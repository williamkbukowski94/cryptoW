"""Native Tk dashboard. Network work stays off the Tk event loop."""
from collections import deque
from decimal import Decimal
import fcntl
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

from .core import initial_state
from .exchange import Kraken
from .derivatives import derivatives, candles
from .candle_chart import DerivativeChart
from .control_panel import Controls
from .storage import effective_config,load
from .network_control import is_offline
from .performance import meta,set_meta,record_valuation,series,period_results
from .account_charts import MiniChart,PerformanceChart
from .dashboard import money, price, quantity, timestamp, visible_series, portfolio_view

BG = '#0b111b'
PANEL = '#121d2b'
INSET = '#0f1825'
TEXT = '#e7edf5'
MUTED = '#8d9db1'
GREEN = '#51d6a0'
RED = '#ff8796'
BLUE = '#7ba9ff'
BORDER = '#243448'


def market_worker(symbols, messages, stop):
    """Batch live tickers; refresh every coin's history after each five-minute close."""
    exchange = Kraken()
    markets = None
    pending_history = deque(symbols)
    history_bucket = int(time.time()//300)
    backoff = 2
    while not stop.is_set() and not is_offline():
        started=time.monotonic()
        try:
            if markets is None:
                markets = exchange.markets(symbols)
            quotes = exchange.quotes(markets)
            messages.put(('quotes', quotes))
            bucket = int(time.time()//300)
            if bucket != history_bucket:
                pending_history.extend(s for s in symbols if s not in pending_history)
                history_bucket = bucket
            if pending_history:
                symbol = pending_history[0]
                points = exchange.history(markets[symbol], int(time.time()-86400-600))
                messages.put(('history', (symbol, points)))
                pending_history.popleft()
            backoff = 2
        except Exception as exc:
            messages.put(('error', str(exc)))
            stop.wait(backoff)
            backoff = min(30, backoff * 2)
        stop.wait(max(0,10-(time.monotonic()-started)))


class CoinChart(tk.Canvas):
    def __init__(self, parent, symbol):
        super().__init__(parent, bg=PANEL, highlightthickness=0, height=64)
        self.symbol = symbol
        self.series = []
        self.quote = None
        self.now = time.time()
        self.bounds = None
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<Motion>', self.hover)
        self.bind('<Leave>', lambda e: self.delete('hover'))

    def render(self, history, ticks, quote, now):
        self.series = visible_series(history, ticks, now)
        self.quote = quote
        self.now = now
        self.draw()

    def draw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        self.create_line(12,h-1,w-12,h-1, fill=BORDER)
        self.create_text(16,24,text=self.symbol.split('/')[0],fill=TEXT,anchor='w',font=('DejaVu Sans',12,'bold'))
        self.create_text(16,47,text='USD',fill=MUTED,anchor='w',font=('DejaVu Sans',8))
        fresh = self.quote and self.now-self.quote['observed_at'] <= 30
        last = self.quote['last'] if fresh else None
        self.create_text(w-16,24,text=price(last),fill=TEXT if fresh else MUTED,anchor='e',font=('DejaVu Sans',12,'bold'))
        if self.series:
            change = (self.series[-1][1]/self.series[0][1]-1)*100
            # Do not call incomplete initial coverage a full 24h return.
            covered = self.series[0][0] <= self.now-85500
            label = f'{change:+.2f}%  ' + ('24h' if covered else 'shown')
            self.create_text(w-16,48,text=label,fill=GREEN if change>=0 else RED,anchor='e',font=('DejaVu Sans',9))
        left, right, top, bottom = 90, w-177, 14, h-16
        self.bounds = (left,right,top,bottom)
        if len(self.series) < 2 or right <= left:
            self.create_text(max(100,w/2),h/2,text='Loading 24-hour history…',fill=MUTED,font=('DejaVu Sans',9))
            return
        self.create_line(left,(top+bottom)/2,right,(top+bottom)/2,fill=BORDER,dash=(2,4))
        values = [float(p) for _,p in self.series]
        low, high = min(values), max(values)
        padding = max((high-low)*.12, high*.0001)
        low, high = low-padding, high+padding
        # Limit points to pixel columns, preserving min/max peaks within each bucket.
        buckets = {}
        for stamp, p in self.series:
            x = left+(stamp-(self.now-86400))/86400*(right-left)
            buckets.setdefault(int(x), []).append((stamp,float(p)))
        points = []
        for bucket in buckets.values():
            chosen = sorted(set([bucket[0], bucket[-1], min(bucket,key=lambda p:p[1]), max(bucket,key=lambda p:p[1])]))
            for stamp,p in chosen:
                points.extend([left+(stamp-(self.now-86400))/86400*(right-left), bottom-(p-low)/(high-low)*(bottom-top)])
        color = GREEN if values[-1]>=values[0] else RED
        if len(points)>=4:
            self.create_line(*points,fill=color,width=2)
            self.create_oval(points[-2]-3,points[-1]-3,points[-2]+3,points[-1]+3,fill=color,outline='')
        self.create_text(left,bottom+10,text='−24h',fill=MUTED,anchor='w',font=('DejaVu Sans',7))
        self.create_text(right,bottom+10,text='now',fill=MUTED,anchor='e',font=('DejaVu Sans',7))
        if not fresh:
            self.create_text((left+right)/2,top+2,text='Waiting for fresh ticker',fill=MUTED,anchor='n',font=('DejaVu Sans',8))

    def hover(self,event):
        self.delete('hover')
        if not self.bounds or not self.series:
            return
        left,right,top,bottom = self.bounds
        if right<=left or not left<=event.x<=right:
            return
        stamp = self.now-86400+(event.x-left)/(right-left)*86400
        point = min(self.series,key=lambda p:abs(p[0]-stamp))
        self.create_line(event.x,top,event.x,bottom,fill=MUTED,dash=(2,2),tags='hover')
        label = f'{timestamp(point[0])} ET   {price(point[1])}'
        self.create_rectangle(left,top,left+300,top+20,fill=INSET,outline=BORDER,tags='hover')
        self.create_text(left+7,top+10,text=label,fill=TEXT,anchor='w',font=('DejaVu Sans',8),tags='hover')


class Dashboard:
    def __init__(self, root, db, db_path, config, config_path=None):
        self.root, self.db, self.db_path = root, db, db_path
        db.execute('PRAGMA busy_timeout=250')
        self.base_config = dict(config)
        self.config, self.config_path = effective_config(db,config), config_path
        self.stop = threading.Event()
        self.messages = queue.Queue()
        self.history = {s: [] for s in config['symbols']}
        self.ticks = {s: deque(maxlen=90000) for s in config['symbols']}
        self.quotes = {}
        self.child = None
        self.reset_busy=False
        self.shutting_down=False
        self.shutdown_failed=False
        self.hard_shutdown=False
        self.network_was_online=not is_offline()
        self.last_error = ''
        self.last_feed = None
        self.refresh_token=None
        self.last_performance_refresh=0
        self.last_valuation_signature=None
        self.restart_after=0
        self.restart_attempts=0
        self.background=tk.BooleanVar(value=meta(db,'background_runner',False))
        self.requested_runner=meta(db,'desired_run',False) if self.network_was_online else False
        if not self.network_was_online:
            with db:set_meta(db,'desired_run',False)
        import os
        from .desktop import user_paths
        self.login_path=user_paths()[0].parent/'autostart'/'cryptow.desktop'
        self.autostart=tk.BooleanVar(value=self.login_path.exists())
        root.title('cryptoW · Kraken Paper Trading')
        root.geometry('1480x1040')
        root.minsize(1200,900)
        root.configure(bg=BG)
        self.styles()
        self.page = tk.Canvas(root,bg=BG,highlightthickness=0)
        page_scroll = ttk.Scrollbar(root,orient='vertical',command=self.page.yview)
        self.page.configure(yscrollcommand=page_scroll.set)
        page_scroll.pack(side='right',fill='y')
        self.page.pack(side='left',fill='both',expand=True)
        self.content = tk.Frame(self.page,bg=BG)
        self.page_window = self.page.create_window((0,0),window=self.content,anchor='nw')
        self.content.bind('<Configure>',lambda event:self.page.configure(scrollregion=self.page.bbox('all')))
        self.page.bind('<Configure>',lambda event:self.page.itemconfigure(self.page_window,width=event.width))
        def wheel(event):
            if isinstance(event.widget,(ttk.Treeview,tk.Scale)):
                return
            delta = -1 if getattr(event,'num',None)==4 else 1 if getattr(event,'num',None)==5 else (-1 if event.delta>0 else 1)
            self.page.yview_scroll(delta*2,'units')
        root.bind('<MouseWheel>',wheel)
        root.bind('<Button-4>',wheel)
        root.bind('<Button-5>',wheel)
        self.build()
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.worker=None
        if self.network_was_online:self.start_market_worker()
        self.refresh()

    def styles(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('Trade.Treeview',background=INSET,foreground=TEXT,fieldbackground=INSET,
                        borderwidth=0,rowheight=34,font=('DejaVu Sans',9))
        style.configure('Trade.Treeview.Heading',background=PANEL,foreground=MUTED,
                        borderwidth=0,font=('DejaVu Sans',9,'bold'),padding=(8,10))
        style.map('Trade.Treeview',background=[('selected','#243e5a')],foreground=[('selected',TEXT)])
        style.configure('Check.Treeview',background=INSET,foreground=TEXT,fieldbackground=INSET,borderwidth=0,rowheight=25,font=('DejaVu Sans',8))
        style.configure('Check.Treeview.Heading',background=PANEL,foreground=MUTED,borderwidth=0,font=('DejaVu Sans',8,'bold'),padding=(5,7))
        style.map('Check.Treeview',background=[('selected','#243e5a')],foreground=[('selected',TEXT)])
        style.configure('Vertical.TScrollbar',background=BORDER,troughcolor=INSET,borderwidth=0,arrowcolor=MUTED)

    def label(self,parent,text,fg=TEXT,size=10,bold=False,**kw):
        return tk.Label(parent,text=text,bg=parent['bg'],fg=fg,font=('DejaVu Sans',size,'bold' if bold else 'normal'),**kw)

    def button(self,parent,text,command,primary=False):
        return tk.Button(parent,text=text,command=command,bg=BLUE if primary else BORDER,
                         fg=BG if primary else TEXT,activebackground='#9abfff',activeforeground=BG,
                         disabledforeground=BG,relief='flat',bd=0,padx=15,pady=9,font=('DejaVu Sans',9,'bold'),cursor='hand2')

    def panel(self,parent):
        return tk.Frame(parent,bg=PANEL,highlightbackground=BORDER,highlightthickness=1)

    def build(self):
        header = tk.Frame(self.content,bg=BG)
        header.pack(fill='x',padx=24,pady=(20,16))
        title = tk.Frame(header,bg=BG)
        title.pack(side='left')
        self.label(title,'CRYPTOW / KRAKEN',size=19,bold=True).pack(anchor='w')
        from . import __version__
        self.subtitle=self.label(title,f'Paper experiments v{__version__} · simulated funds',fg=GREEN,size=9,wraplength=430,justify='left')
        self.subtitle.pack(anchor='w',pady=(5,0))
        self.pause_button = self.button(header,'Pause trading',self.toggle_pause)
        self.pause_button.pack(side='right',padx=(10,0))
        self.network_button=self.button(header,'Go online' if is_offline() else 'Full shutdown / offline',self.toggle_network)
        self.network_button.pack(side='right',padx=8)
        self.start_button = self.button(header,'Start paper trader',self.start_runner,True)
        self.start_button.pack(side='right')
        self.button(header,'Stop runner',self.stop_runner).pack(side='right',padx=8)
        self.button(header,'Experiments',self.open_experiments).pack(side='right',padx=8)
        top = tk.Frame(self.content,bg=BG)
        top.pack(fill='x',padx=24)
        top.columnconfigure(0,weight=3)
        top.columnconfigure(1,weight=1,minsize=380)
        market = self.panel(top)
        market.grid(row=0,column=0,sticky='nsew',padx=(0,16))
        self.label(market,'MARKETS / LAST 24 HOURS',size=10,bold=True).pack(anchor='w',padx=16,pady=(14,3))
        self.label(market,'5-minute history + live ticker   •   each chart has its own price scale',fg=MUTED,size=8).pack(anchor='w',padx=16,pady=(0,5))
        self.charts = {}
        for symbol in self.config['symbols']:
            chart = CoinChart(market,symbol)
            chart.pack(fill='both',expand=True)
            self.charts[symbol] = chart
        self.market_status = self.label(market,'Connecting to Kraken…',fg=MUTED,size=8,anchor='w')
        self.market_status.pack(fill='x',padx=16,pady=10)
        account = self.panel(top)
        account.grid(row=0,column=1,sticky='nsew')
        self.label(account,'PAPER PORTFOLIO',size=10,bold=True).pack(anchor='w',padx=18,pady=(14,12))
        self.label(account,'USD ON HAND',fg=MUTED,size=8).pack(anchor='w',padx=18)
        self.cash_label = self.label(account,'$20.00',size=28,bold=True)
        self.cash_label.pack(anchor='w',padx=18,pady=(0,2))
        self.available_label = self.label(account,'',fg=MUTED,size=9)
        self.available_label.pack(anchor='w',padx=18,pady=(0,16))
        self.holdings = {}
        self.holding_charts={}
        for symbol in self.config['symbols']:
            row = tk.Frame(account,bg=PANEL)
            row.pack(fill='x',padx=18,pady=6)
            self.label(row,symbol.split('/')[0],bold=True).pack(side='left')
            mini=MiniChart(row);mini.pack(side='right',padx=(8,0));self.holding_charts[symbol]=mini
            value = self.label(row,'0  ·  $0.00',size=9)
            value.pack(side='right')
            self.holdings[symbol] = value
        tk.Frame(account,bg=BORDER,height=1).pack(fill='x',padx=18,pady=14)
        self.metrics = {}
        for key,title in [('equity','Total account value'),('realized','Realized P/L'),('unrealized','Unrealized P/L'),('fees','Fees paid')]:
            row = tk.Frame(account,bg=PANEL)
            row.pack(fill='x',padx=18,pady=4)
            self.label(row,title,fg=MUTED,size=9).pack(side='left')
            value = self.label(row,'—',size=10,bold=True)
            value.pack(side='right')
            self.metrics[key] = value
        self.net_label=self.label(account,'Net since start: —',size=14,bold=True)
        self.net_label.pack(anchor='w',padx=18,pady=(12,4))
        performance_header=tk.Frame(account,bg=PANEL);performance_header.pack(fill='x',padx=18)
        self.performance_range=tk.StringVar(value='Day')
        selector=ttk.Combobox(performance_header,textvariable=self.performance_range,values=['Day','Week','Month','All'],state='readonly',width=8)
        selector.pack(side='left');selector.bind('<<ComboboxSelected>>',lambda _:self.refresh_performance(True))
        self.label(performance_header,'P/L since experiment start',fg=MUTED,size=8).pack(side='right')
        self.performance_chart=PerformanceChart(account);self.performance_chart.pack(fill='x',padx=6)
        self.range_return_label=self.label(account,'',fg=MUTED,size=8,wraplength=340,justify='left')
        self.range_return_label.pack(anchor='w',padx=18,pady=(0,5))
        self.label(account,'Small coin charts: last 24h price · 5m closes only',fg=MUTED,size=7).pack(anchor='w',padx=18,pady=(0,6))
        tk.Checkbutton(account,text='Keep running / restart runner if it exits',variable=self.background,command=self.background_changed,bg=PANEL,fg=TEXT,selectcolor=PANEL,activebackground=PANEL,activeforeground=TEXT).pack(anchor='w',padx=12)
        tk.Checkbutton(account,text='Open cryptoW on desktop login',variable=self.autostart,command=self.login_changed,bg=PANEL,fg=TEXT,selectcolor=PANEL,activebackground=PANEL,activeforeground=TEXT).pack(anchor='w',padx=12)
        self.label(account,'Background supervisor restarts failed workers while awake. Login option reopens the active experiment.',fg=MUTED,size=7,wraplength=340,justify='left').pack(anchor='w',padx=18,pady=(0,8))
        self.button(account,'Reset paper account…',self.reset_account).pack(anchor='w',padx=18,pady=(0,10))
        middle = tk.Frame(self.content,bg=BG)
        middle.pack(fill='x',padx=24,pady=(14,0))
        middle.columnconfigure(0,weight=3)
        middle.columnconfigure(1,weight=2,minsize=550)
        left = tk.Frame(middle,bg=BG)
        left.grid(row=0,column=0,sticky='nsew',padx=(0,14))
        derivative_panel = self.panel(left)
        derivative_panel.pack(fill='x')
        heading = tk.Frame(derivative_panel,bg=PANEL)
        heading.pack(fill='x',padx=16,pady=(10,4))
        self.label(heading,'SELECTED COIN · PAST 24 HOURS',size=10,bold=True).pack(side='left')
        self.selected_coin = tk.StringVar(value=self.config['symbols'][0])
        selector = ttk.Combobox(heading,textvariable=self.selected_coin,
                                values=self.config['symbols'],state='readonly',width=12)
        selector.pack(side='left',padx=14)
        selector.bind('<<ComboboxSelected>>',lambda event:self.render_derivatives())
        self.derivative_status = self.label(heading,'Completed 5m samples',fg=MUTED,size=8)
        self.derivative_status.pack(side='right')
        charts = tk.Frame(derivative_panel,bg=PANEL)
        charts.pack(fill='x')
        charts.columnconfigure(0,weight=1)
        self.selected_price = CoinChart(charts,self.config['symbols'][0])
        self.selected_price.grid(row=0,column=0,sticky='ew',padx=8)
        self.label(charts,'Price above; speed and acceleration below. Derivatives use 5m samples, choose each candle interval below.',fg=MUTED,size=8,wraplength=650).grid(row=1,column=0,sticky='w',padx=16)
        self.derivative_charts = []
        self.derivative_intervals = []
        for column,(title,units) in enumerate([('PRICE SPEED · positive = rising','USD/min'),('SPEED CHANGE · positive = accelerating','USD/min²')]):
            frame = tk.Frame(charts,bg=PANEL)
            frame.grid(row=column+2,column=0,sticky='nsew',padx=(8,8))
            chart_heading=tk.Frame(frame,bg=PANEL)
            chart_heading.pack(fill='x',padx=8)
            self.label(chart_heading,title,fg=MUTED,size=9,bold=True).pack(side='left')
            interval=tk.StringVar(value='15 min')
            self.derivative_intervals.append(interval)
            interval_selector=ttk.Combobox(chart_heading,textvariable=interval,values=['5 min','15 min','30 min','60 min'],state='readonly',width=8)
            interval_selector.pack(side='right')
            interval_selector.bind('<<ComboboxSelected>>',lambda event:self.render_derivatives())
            chart = DerivativeChart(frame,units)
            chart.pack(fill='x',pady=(0,5))
            self.derivative_charts.append(chart)
        manual_panel = self.panel(left)
        manual_panel.pack(fill='x',pady=(14,0))
        control_panel = self.panel(middle)
        control_panel.grid(row=0,column=1,sticky='nsew')
        self.controls = Controls(self,control_panel,manual_panel)
        feed = self.panel(self.content)
        feed.pack(fill='both',expand=True,padx=24,pady=(16,0))
        feed_header = tk.Frame(feed,bg=PANEL)
        feed_header.pack(fill='x',padx=16,pady=12)
        self.label(feed_header,'TRADE FEED',size=10,bold=True).pack(side='left')
        self.feed_count = self.label(feed_header,'Newest first · latest 200 fills',fg=MUTED,size=8)
        self.feed_count.pack(side='right')
        body = tk.Frame(feed,bg=INSET)
        body.pack(fill='both',expand=True)
        columns = ('time','side','coin','quantity','price','notional','fee','realized','cash','origin')
        self.tree = ttk.Treeview(body,columns=columns,show='headings',style='Trade.Treeview',selectmode='browse',height=4)
        labels = ('Time (ET)','Trade','Coin','Quantity','Fill price','Trade value','Fee','Realized P/L','USD after','Source')
        for name,label in zip(columns,labels):
            self.tree.heading(name,text=label)
            self.tree.column(name,width=145 if name=='time' else 95,minwidth=65,anchor='e' if name not in ('time','side','coin') else 'w')
        self.tree.tag_configure('buy',foreground=GREEN)
        self.tree.tag_configure('sell',foreground=BLUE)
        self.tree.bind('<<TreeviewSelect>>',self.select_trade)
        self.trade_records = {}
        scrollbar = ttk.Scrollbar(body,orient='vertical',command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side='left',fill='both',expand=True)
        scrollbar.pack(side='right',fill='y')
        self.detail = self.label(feed,'No trades yet. Start the paper trader; qualifying fills will appear here.',fg=MUTED,size=9,anchor='w',wraplength=1100,justify='left')
        self.detail.pack(fill='x',padx=16,pady=12,side='bottom',before=body)
        footer = tk.Frame(self.content,bg=BG)
        footer.pack(fill='x',padx=24,pady=12,side='bottom',before=feed)
        self.runner_status = self.label(footer,'Paper trader stopped',fg=MUTED,size=8)
        self.runner_status.pack(side='left')
        self.label(footer,'1s display refresh   •   No real-money orders',fg=MUTED,size=8).pack(side='right')

    def runner_active(self):
        with open(str(self.db_path)+'.lock','a') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False

    def start_runner(self):
        if is_offline() or self.shutting_down:
            messagebox.showinfo('Offline','Press Go online before starting the trader.',parent=self.root);return
        self.requested_runner=True
        with self.db:set_meta(self.db,'desired_run',True)
        if self.runner_active() and not self.background.get():
            return
        with self.db:self.db.execute('UPDATE flags SET stop_requested=0 WHERE id=1')
        command = [sys.executable,'-m','rotator','supervise' if self.background.get() else 'run','--db',str(self.db_path)]
        if self.config_path:
            command.extend(['--config',str(self.config_path.resolve())])
        try:
            # Module remains discoverable even if the GUI was started from another cwd.
            with open(self.db_path.parent/'runner.log','a') as log:
                self.child = subprocess.Popen(command,cwd=Path(__file__).resolve().parent.parent,start_new_session=True,
                                              stdout=log,stderr=log)
        except OSError as exc:
            messagebox.showerror('Could not start paper trader',str(exc))

    def toggle_pause(self):
        with self.db:
            self.db.execute('UPDATE flags SET paused=1-paused WHERE id=1')
        self.refresh_account()

    def select_trade(self,_event=None):
        selected = self.tree.selection()
        if selected:
            event = self.trade_records[selected[0]]
            self.detail.config(text=event.get('reason','Earlier journal entry: no decision explanation recorded.'))

    def refresh_account(self):
        self.config = effective_config(self.db,self.base_config)
        state=load(self.db,self.config)
        paused = bool(self.db.execute('SELECT paused FROM flags WHERE id=1').fetchone()[0])
        view = portfolio_view(state,self.config['symbols'],self.quotes,time.time())
        self.cash_label.config(text=money(view['cash']))
        if view['equity'] is not None:
            net=view['equity']-Decimal(self.config['initial_usd'])
            self.net_label.config(text=f'${net:+.2f} · {net/Decimal(self.config["initial_usd"])*100:+.2f}% since start',fg=GREEN if net>=0 else RED)
            signature=(tuple((s,q['observed_at']) for s,q in self.quotes.items()),state['cash'],state['fees'])
            if signature!=self.last_valuation_signature:
                copy_state={**state,'equity':str(view['equity'])}
                prices={s:str(q['bid']) for s,q in self.quotes.items() if 0<=time.time()-q['observed_at']<=30}
                with self.db:record_valuation(self.db,copy_state,time.time(),'gui',prices,{s:q['observed_at'] for s,q in self.quotes.items() if s in prices})
                self.last_valuation_signature=signature
        else:self.net_label.config(text='Net P/L unavailable · stale held prices',fg=MUTED)
        self.refresh_performance()
        for symbol,mini in self.holding_charts.items():mini.render(self.history.get(symbol,[]))
        reserve = self.config['cash_reserve_usd']
        self.available_label.config(text=f"{money(max(Decimal(0),view['cash']-Decimal(reserve)))} above {money(reserve)} reserve")
        for row in view['rows']:
            dust=False
            snap=self.controls.snapshots.get(row['symbol']) if self.controls.snapshots else None
            if snap and row['quantity']>0:
                from .core import minimum_order
                dust=not minimum_order(snap,'sell',self.config,row['quantity'])['passed']
            self.holdings[row['symbol']].config(text=f"{quantity(row['quantity'])} · {money(row['value'])}"+(' DUST' if dust else ''),fg=RED if dust else TEXT)
        unrealized = sum((r['unrealized'] for r in view['rows']),Decimal(0)) if all(r['unrealized'] is not None for r in view['rows']) else None
        for key,value in [('equity',view['equity']),('realized',view['realized']),('unrealized',unrealized),('fees',view['fees'])]:
            self.metrics[key].config(text=money(value),fg=(GREEN if value>=0 else RED) if value is not None and key in ('realized','unrealized') else TEXT)
        self.pause_button.config(text='Resume trading' if paused else 'Pause trading')
        active = self.runner_active()
        if active:self.restart_attempts=0
        elif not is_offline() and not self.shutting_down and self.background.get() and self.requested_runner and not (self.child and self.child.poll() is None) and time.monotonic()>=self.restart_after:
            self.restart_attempts+=1
            self.restart_after=time.monotonic()+min(300,5*2**min(self.restart_attempts,6))
            self.start_runner()
            active=self.runner_active()
        self.start_button.config(text='Paper trader running' if active else 'Start paper trader',state='disabled' if active or is_offline() or self.shutting_down else 'normal')
        halted = state.get('halted') or state.get('daily_halted')
        status = 'LOSS LIMIT — new orders halted' if halted else ('PAUSED' if paused else ('Paper trader running' if active else 'Paper trader stopped'))
        if active and self.db.execute('SELECT stop_requested FROM flags WHERE id=1').fetchone()[0]:status='STOP REQUESTED — waiting for runner to finish'
        recent = self.db.execute('SELECT value FROM events ORDER BY id DESC LIMIT 1').fetchone()
        if recent:
            last = json.loads(recent[0])
            reason = last.get('reason','')
            if reason:
                status += '   ·   '+reason[:125]
        heartbeat=self.db.execute('SELECT value FROM health WHERE id=1').fetchone()
        if heartbeat:
            health=json.loads(heartbeat[0]);age=max(0,time.time()-health.get('heartbeat',0))
            status+=f" · health {health.get('status')} {age:.0f}s ago"
            if health.get('error'):status+=' · '+health['error'][:90]
            if health.get('maintenance_warning'):status+=' · '+health['maintenance_warning'][:100]
            if active and age>120:status+=' · heartbeat delayed'
        experiment=meta(self.db,'experiment',{})
        from . import __version__
        self.root.title(f"cryptoW {__version__} · {experiment.get('name','Paper account')} · {experiment.get('id','')[:8]}")
        self.subtitle.config(text=f"{experiment.get('name','Paper account')} · {experiment.get('id','')[:8]} · PAPER v{__version__}")
        if is_offline():status='OFFLINE — network disabled; press Go online to enable it.'
        self.runner_status.config(text=status,fg=RED if halted or not active else MUTED)
        self.controls.refresh(state,paused,active)
        records = self.db.execute("SELECT id,time,value FROM events WHERE json_extract(value,'$.kind')='paper_fill' ORDER BY id DESC LIMIT 200").fetchall()
        signature = tuple(r[0] for r in records)
        if signature != self.last_feed:
            prior = self.tree.selection()
            prior_id = prior[0] if prior else None
            scroll = self.tree.yview()[0]
            self.tree.delete(*self.tree.get_children())
            self.trade_records = {}
            for identity,stamp,raw in records:
                event = json.loads(raw)
                identity = str(identity)
                self.trade_records[identity] = event
                self.tree.insert('', 'end',iid=identity,tags=(event['side'],),values=(
                    timestamp(stamp),event['side'].upper(),event['symbol'].split('/')[0],quantity(event['quantity']),
                    price(event['price']),money(event['notional']),money(event['fee']),
                    money(event.get('realized_pnl')),money(event.get('cash_after')),event.get('origin','earlier')))
            if prior_id in self.trade_records:
                self.tree.selection_set(prior_id)
            # Follow newest trades when at top; preserve scroll while inspecting older fills.
            self.tree.yview_moveto(0 if scroll<.01 else scroll)
            if records and not prior_id:
                self.tree.selection_set(str(records[0][0]))
                self.select_trade()
            self.last_feed = signature
            self.feed_count.config(text=f'{len(records)} shown · newest first · latest 200 fills')

    def refresh(self):
        try:
            now = time.time()
            if is_offline() and self.network_was_online and not self.shutting_down:
                self.stop.set();self.hard_shutdown=True;self.root.destroy();return
            while True:
                try:
                    kind,value = self.messages.get_nowait()
                except queue.Empty:
                    break
                if kind=='shutdown_ready':
                    self.hard_shutdown=True;self.root.destroy();return
                if kind=='shutdown_error':
                    self.shutting_down=False;self.shutdown_failed=True;self.network_was_online=False
                    self.network_button.config(state='normal',text='Retry full shutdown')
                    messagebox.showerror('Shutdown incomplete',value+' Network access remains disabled.',parent=self.root);continue
                if self.shutting_down:continue
                if kind == 'history':
                    symbol,points = value
                    self.history[symbol] = points
                elif kind=='reset_authorized':
                    from .reset_ui import authorized
                    authorized(self,value)
                elif kind=='reset_error':
                    from .reset_ui import failed
                    failed(self,value)
                elif kind=='reset_ready':
                    self.reset_busy=False
                    from .experiment_ui import finish_switch
                    finish_switch(self,value)
                    return
                elif kind=='experiment_ready':
                    from .experiment_ui import finish_switch
                    finish_switch(self,value)
                    return
                elif kind=='experiment_error':
                    messagebox.showerror('Experiment error',value,parent=self.root)
                elif kind in ('evaluation_result','manual_result','export_result'):
                    self.controls.result(kind,value)
                elif kind == 'quotes':
                    self.quotes.update(value)
                    for symbol,quote in value.items():
                        self.ticks[symbol].append((quote['observed_at'],quote['last']))
                    self.last_error = ''
                else:
                    self.last_error = value
            for symbol,chart in self.charts.items():
                chart.render(self.history[symbol],self.ticks[symbol],self.quotes.get(symbol),now)
            latest = max((v['observed_at'] for v in self.quotes.values()),default=0)
            if is_offline():
                status='OFFLINE — no market downloads. Press Go online when ready.'
            elif self.last_error:
                status = 'Market connection issue — retrying: '+self.last_error[:100]
            elif latest:
                age = max(0,int(now-latest))
                status = f'Kraken tickers · last received {age}s ago · '+('LIVE' if age<=30 else 'STALE')
            else:
                status = 'Loading Kraken markets and 24-hour history…'
            self.render_derivatives(now)
            self.market_status.config(text=status,fg=GREEN if latest and now-latest<=30 and not self.last_error else MUTED)
            try:
                self.refresh_account()
            except Exception as exc:
                self.runner_status.config(text='Portfolio refresh issue: '+str(exc)[:140],fg=RED)
        except Exception as exc:
            self.runner_status.config(text='UI update delayed; retrying: '+str(exc)[:160],fg=RED)
        finally:
            try:
                if self.root.winfo_exists():self.refresh_token=self.root.after(1000,self.refresh)
            except tk.TclError:pass

    def render_derivatives(self,now=None):
        now = time.time() if now is None else now
        symbol = self.selected_coin.get()
        series = self.history.get(symbol,[])
        self.selected_price.symbol=symbol
        self.selected_price.render(self.history.get(symbol,[]),[],self.quotes.get(symbol),now)
        velocity,acceleration = derivatives(series)
        for chart,points,selection in zip(self.derivative_charts,(velocity,acceleration),self.derivative_intervals):
            interval=int(selection.get().split()[0])*60
            chart.render(candles(points,now,interval_seconds=interval),now,interval_seconds=interval)
        if velocity:
            stamp = velocity[-1][0]
            stale = now-stamp > 420
            self.derivative_status.config(
                text=f'{symbol} · sample {timestamp(stamp)} ET' + (' · STALE' if stale else ' · completed 5m'),
                fg=RED if stale else MUTED)
        else:
            self.derivative_status.config(text=f'{symbol} · waiting for completed 5m samples',fg=MUTED)

    def refresh_performance(self,force=False):
        if not force and time.monotonic()-self.last_performance_refresh<10:return
        self.last_performance_refresh=time.monotonic()
        seconds={'Day':86400,'Week':604800,'Month':2592000,'All':None}[self.performance_range.get()]
        self.performance_chart.render(series(self.db,time.time()-seconds if seconds else 0),self.config['initial_usd'])
        result=period_results(self.db,self.config['initial_usd']).get(self.performance_range.get().lower())
        if result:
            net=Decimal(result['net_usd'])
            self.range_return_label.config(text=f"{self.performance_range.get()} change ${net:+.2f} · fees ${Decimal(result['fees_usd']):.2f}"+(' · partial coverage' if result['partial_coverage'] else ''),fg=GREEN if net>=0 else RED)

    def background_changed(self):
        with self.db:set_meta(self.db,'background_runner',self.background.get())
        if self.background.get() and self.requested_runner:self.start_runner()

    def login_changed(self):
        if self.autostart.get() and is_offline():
            self.autostart.set(False)
            messagebox.showinfo('Offline','Go online before enabling login startup.',parent=self.root);return
        if self.autostart.get():
            if not Path('/usr/bin/cryptoW').is_file():
                self.autostart.set(False)
                messagebox.showinfo('Installed launcher required','Install the .deb before enabling desktop login startup.',parent=self.root);return
            self.login_path.parent.mkdir(parents=True,exist_ok=True)
            self.login_path.write_text('[Desktop Entry]\nType=Application\nName=cryptoW\nExec=/usr/bin/cryptoW --autostart\nTerminal=false\nX-GNOME-Autostart-enabled=true\n')
        elif self.login_path.exists():self.login_path.unlink()

    def stop_runner(self):
        self.requested_runner=False
        with self.db:
            set_meta(self.db,'desired_run',False)
            self.db.execute('UPDATE flags SET stop_requested=1 WHERE id=1')
        if self.child and self.child.poll() is None:self.child.terminate()

    def start_market_worker(self):
        if self.worker is not None and self.worker.is_alive():return
        self.stop.clear()
        self.worker=threading.Thread(target=market_worker,args=(self.config['symbols'],self.messages,self.stop),daemon=True)
        self.worker.start()

    def toggle_network(self):
        from .network_control import begin_shutdown,complete_shutdown,go_online
        if self.shutting_down:return
        if is_offline() and not self.shutdown_failed:
            try:go_online()
            except Exception as exc:
                messagebox.showerror('Cannot enable network',str(exc),parent=self.root);return
            self.network_was_online=True;self.requested_runner=False
            with self.db:
                set_meta(self.db,'desired_run',False)
                self.db.execute('UPDATE flags SET stop_requested=0 WHERE id=1')
            self.network_button.config(text='Full shutdown / offline')
            self.start_market_worker();self.controls.evaluate_now()
            return
        try:handle=begin_shutdown()
        except Exception as exc:
            messagebox.showerror('Cannot save offline mode',str(exc),parent=self.root);return
        self.shutting_down=True;self.requested_runner=False;self.stop.set()
        self.network_button.config(state='disabled',text='Shutting down…')
        self.runner_status.config(text='Network blocked. Stopping all cryptoW workers and closing…',fg=RED)
        def work():
            try:
                complete_shutdown(handle,self.db_path)
                self.messages.put(('shutdown_ready',None))
            except Exception as exc:self.messages.put(('shutdown_error',str(exc)))
        threading.Thread(target=work,daemon=True).start()

    def reset_account(self):
        from .reset_ui import open_reset
        open_reset(self)

    def open_experiments(self):
        from .experiment_ui import open_manager
        open_manager(self)

    def close(self):
        if self.shutting_down:return # wait for registered workers to exit before ending coordinator
        if getattr(self.controls,'import_busy',False):
            messagebox.showinfo('Settings review open','Apply or cancel the imported settings review before closing.',parent=self.root);return
        if self.reset_busy:
            messagebox.showinfo('Reset in progress','Complete or cancel the system authentication and wait for reset to finish.',parent=self.root);return
        if self.controls.manual_busy:
            messagebox.showinfo('Order in progress','Wait for the manual order or preview to finish before closing.',parent=self.root);return
        if getattr(self.controls,'export_busy',False):
            messagebox.showinfo('Export in progress','Wait for the complete export before closing this window.',parent=self.root);return
        self.stop.set()
        if self.refresh_token:
            try:self.root.after_cancel(self.refresh_token)
            except tk.TclError:pass
        if not self.background.get():self.stop_runner()
        self.root.destroy()



def launch(db,db_path,config,config_path=None):
    root = tk.Tk()
    app=Dashboard(root,db,db_path,config,config_path)
    root.mainloop()
    if app.hard_shutdown:
        # SQLite state is transactional. Terminate remaining daemon sockets/threads,
        # including pending export/preview downloads, instead of leaving them alive.
        import os
        from .network_control import unregister_current
        db.close();unregister_current();os._exit(0)
