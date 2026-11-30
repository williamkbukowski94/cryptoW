"""Reviewable, non-destructive experiment create/switch workflow."""
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk,messagebox
from .experiments import root_for,catalog,create,activate,atomic_json,copy_market_history
from .storage import connect


def open_manager(owner):
    if owner.controls.manual_busy or getattr(owner.controls,'export_busy',False) or getattr(owner.controls,'import_busy',False):
        messagebox.showinfo('Order in progress','Wait for the manual order or export to finish before switching experiments.',parent=owner.root);return
    root=root_for(owner.db_path)
    legacy=root/'legacy-paths.json'
    if owner.db_path.parent.parent.name!='experiments' and not legacy.exists():
        cfg=owner.config_path
        if cfg is None:
            cfg=root/'legacy-config.json';atomic_json(cfg,owner.base_config)
        atomic_json(legacy,dict(config=str(Path(cfg).resolve()),db=str(owner.db_path.resolve())))
    previous=json.loads(legacy.read_text()) if legacy.exists() else {}
    items=catalog(root,previous.get('config'),previous.get('db'))
    window=tk.Toplevel(owner.root);window.title('Paper experiments');window.configure(bg='#121d2b');window.geometry('650x550');window.transient(owner.root);window.grab_set()
    owner.label(window,'NEW PAPER EXPERIMENT',bold=True,size=12).pack(anchor='w',padx=20,pady=15)
    fields={}
    for key,label,value in [('name','Name','New experiment'),('amount','Starting USD','20.00'),('reserve','USD reserve',owner.config['cash_reserve_usd'])]:
        row=tk.Frame(window,bg='#121d2b');row.pack(fill='x',padx=20,pady=5)
        owner.label(row,label,width=18,anchor='w').pack(side='left');fields[key]=tk.StringVar(value=value)
        ttk.Entry(row,textvariable=fields[key],width=30).pack(side='left')
    owner.label(window,'Old account, trades and reports are preserved. Only market history is reused.\nThe current runner must stop before switching; the new account starts stopped.',fg='#8d9db1',size=9,justify='left').pack(anchor='w',padx=20,pady=12)
    status=owner.label(window,'',fg='#8d9db1',size=9,wraplength=600,justify='left');status.pack(fill='x',padx=20)
    buttons=[]
    def switch(kind,item=None):
        if owner.controls.manual_busy:return
        values={key:variable.get() for key,variable in fields.items()}
        frozen_config=dict(owner.config)
        if kind=='new':
            from .core import validate
            config={**owner.config,'initial_usd':fields['amount'].get(),'cash_reserve_usd':fields['reserve'].get()}
            try:validate(config)
            except Exception as exc:status.config(text=str(exc),fg='#ff8796');return
            text=(f"Start with ${config['initial_usd']} cash, reserve ${config['cash_reserve_usd']}, no holdings, fees or prior P/L.\n"
                  f"Entry cap ${config['max_order_usd']}; required conditions {config['required_conditions']}/3.\n"
                  'Existing risk/fee settings are copied; review them before Start. Old experiment is preserved.')
            if owner.controls.snapshots:
                from .core import initial_state,minimum_order,D
                from .policy import buy_budget
                budget=buy_budget(initial_state(config),owner.controls.snapshots,config)
                if not any(D(minimum_order(s,'buy',config)['minimum_notional'])<=budget for s in owner.controls.snapshots.values()):
                    text+='\nNo watched minimum order currently fits this budget and its limits.'
        else:
            text=f"Stop this runner and reopen {item['name']}? Its existing cash, holdings, risk state and history resume; it is not reset."
        if not messagebox.askyesno('Review paper experiment',text,parent=window):return
        for button in buttons:button.config(state='disabled')
        owner.stop_runner();started=time.monotonic()
        def wait_stop():
            if not window.winfo_exists():return
            if owner.runner_active():
                status.config(text='Waiting for current runner to stop…')
                if time.monotonic()-started>60:
                    status.config(text='Runner has not stopped. Close the older application before switching.',fg='#ff8796')
                    for button in buttons:button.config(state='normal')
                    return
                window.after(250,wait_stop);return
            status.config(text='Preparing experiment and reusing market history…')
            def work():
                source=connect(owner.db_path)
                try:
                    if kind=='new':target=create(root,frozen_config,values['amount'],values['reserve'],values['name'],source)
                    else:
                        target=item
                        dest=connect(Path(target['db']))
                        try:copy_market_history(source,dest)
                        finally:dest.close()
                    owner.messages.put(('experiment_ready',dict(target=target,root=str(root))))
                except Exception as exc:owner.messages.put(('experiment_error',str(exc)))
                finally:source.close()
            threading.Thread(target=work,daemon=True).start()
        wait_stop()
    button=owner.button(window,'Review and create',lambda:switch('new'),True);button.pack(anchor='w',padx=20,pady=8);buttons.append(button)
    owner.label(window,'REOPEN AN EXISTING EXPERIMENT',bold=True,size=10).pack(anchor='w',padx=20,pady=(15,5))
    selected=tk.StringVar(value=items[0]['id'] if items else '')
    choices={f"{item['name']} · {item['id'][:8]}":item for item in items}
    dropdown=ttk.Combobox(window,values=list(choices),state='readonly',width=60);dropdown.pack(anchor='w',padx=20)
    if choices:dropdown.current(0)
    button=owner.button(window,'Review and reopen',lambda:switch('existing',choices[dropdown.get()]) if dropdown.get() in choices else None);button.pack(anchor='w',padx=20,pady=8);buttons.append(button)


def finish_switch(owner,value):
    target=value['target']
    command=[sys.executable,'-m','rotator','gui','--config',target['config'],'--db',target['db']]
    subprocess.Popen(command,cwd=Path(__file__).resolve().parent.parent,start_new_session=True)
    activate(value['root'],target)
    owner.close()
