"""Confirmation, OS authentication and stopped-runner reset workflow."""
import threading
import time
import tkinter as tk
from tkinter import ttk,messagebox


def open_reset(owner):
    if getattr(owner,'reset_busy',False) or owner.controls.manual_busy or owner.controls.export_busy or getattr(owner.controls,'import_busy',False):
        messagebox.showinfo('Operation in progress','Wait for the current operation before resetting.',parent=owner.root);return
    window=tk.Toplevel(owner.root);window.title('Reset paper account');window.transient(owner.root);window.grab_set()
    window.configure(bg='#121d2b');window.geometry('570x350')
    owner.reset_window=window
    owner.label(window,'RESET PAPER ACCOUNT',size=13,bold=True).pack(anchor='w',padx=18,pady=15)
    owner.label(window,'Start with no holdings, trades, fees, P/L or risk/re-entry memory.\nMarket candles and applied slider settings are retained.\nThe previous account stays preserved as a recoverable backup.',size=9,justify='left',wraplength=530).pack(anchor='w',padx=18)
    amount=tk.StringVar(value=owner.config['initial_usd']);reserve=tk.StringVar(value=owner.config['cash_reserve_usd'])
    for label,variable in [('New starting USD',amount),('USD reserve',reserve)]:
        row=tk.Frame(window,bg='#121d2b');row.pack(fill='x',padx=18,pady=8)
        owner.label(row,label,width=22,anchor='w').pack(side='left');ttk.Entry(row,textvariable=variable,width=20).pack(side='left')
    status=owner.label(window,'Ubuntu will request your system authentication. No password is stored by cryptoW.',fg='#8d9db1',size=8,wraplength=530,justify='left');status.pack(anchor='w',padx=18,pady=8)
    def close():
        if not getattr(owner,'reset_busy',False):window.destroy()
    window.protocol('WM_DELETE_WINDOW',close)
    def confirm():
        from .core import validate
        base=dict(owner.config)
        config=dict(base)
        config.update(initial_usd=amount.get(),cash_reserve_usd=reserve.get())
        try:validate(config)
        except Exception as exc:status.config(text=str(exc),fg='#ff8796');return
        if not messagebox.askyesno('Are you sure?',f"Reset the active paper trader to ${config['initial_usd']} cash with ${config['cash_reserve_usd']} reserved?\n\nAll active holdings, trades, fees, gains/losses and trading memory will start fresh. Applied settings and market data remain. The old account is preserved. The new trader starts stopped.\n\nContinue to system authentication?",parent=window):return
        owner.reset_busy=True;button.config(state='disabled')
        status.config(text='Waiting for Ubuntu system authentication…')
        value=dict(config=base,amount=config['initial_usd'],reserve=config['cash_reserve_usd'])
        def work():
            try:
                from .reset_account import authorize_reset
                authorize_reset();owner.messages.put(('reset_authorized',value))
            except Exception as exc:owner.messages.put(('reset_error',str(exc)))
        threading.Thread(target=work,daemon=True).start()
    button=owner.button(window,'Review and reset…',confirm);button.pack(anchor='w',padx=18,pady=8)


def authorized(owner,value):
    owner.stop_runner();started=time.monotonic()
    def wait_stop():
        if owner.runner_active():
            if time.monotonic()-started>60:
                failed(owner,'Runner did not stop; reset was not performed. The account remains stopped.');return
            owner.root.after(250,wait_stop);return
        def work():
            try:
                from .reset_account import prepare_reset
                result=prepare_reset(owner.db_path,value['config'],value['amount'],value['reserve'],owner.config_path)
                owner.messages.put(('reset_ready',result))
            except Exception as exc:owner.messages.put(('reset_error',str(exc)+' The previous account remains preserved; review runner status before resuming.'))
        threading.Thread(target=work,daemon=True).start()
    wait_stop()


def failed(owner,error):
    owner.reset_busy=False
    window=getattr(owner,'reset_window',None)
    if window is not None and window.winfo_exists():window.destroy()
    messagebox.showerror('Paper reset not completed',error,parent=owner.root)
