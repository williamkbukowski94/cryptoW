"""Local JSON chooser, readable review, explicit application; no uploads or AI calls."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from .ai_tuning import controls_spec
from .settings_json import read_file,validate_proposal,apply_proposal
from .performance import meta
from .storage import effective_config
from .operations import trade_lock


def open_import(controls):
    owner=controls.owner
    if controls.manual_busy or controls.export_busy or getattr(owner,'reset_busy',False) or getattr(controls,'import_busy',False):
        messagebox.showinfo('Operation in progress','Wait for the current operation before importing.',parent=owner.root);return
    path=filedialog.askopenfilename(parent=owner.root,title='Import cryptoW slider JSON',filetypes=[('JSON settings','*.json')])
    if not path:return
    try:
        data,digest=read_file(path)
        from .control_panel import SLIDERS,HELP
        contract=lambda c:controls_spec(c,SLIDERS,HELP)
        current=effective_config(owner.db,owner.base_config)
        experiment=meta(owner.db,'experiment',{})
        _,changes=validate_proposal(data,current,experiment.get('id'),contract(current))
    except Exception as exc:
        messagebox.showerror('Cannot import settings',str(exc),parent=owner.root);return
    if not changes:
        messagebox.showinfo('No changes','This proposal keeps every applied setting unchanged. Nothing was modified.',parent=owner.root);return
    controls.import_busy=True
    window=tk.Toplevel(owner.root);window.title('Review imported slider settings');window.geometry('990x650')
    window.configure(bg='#121d2b');window.transient(owner.root);window.grab_set()
    owner.label(window,f"REVIEW SLIDER SETTINGS · {len(changes)} proposed · {experiment.get('name','Paper account')}",bold=True,size=12).pack(anchor='w',padx=16,pady=12)
    owner.label(window,'Values below use the same units as the sliders. AI suggestions are unverified paper-test proposals.\nApply replaces unsaved slider previews and disables local auto-tuning. Running/paused state and holdings remain unchanged.',size=9,wraplength=940,justify='left').pack(anchor='w',padx=16,pady=(0,10))
    frame=tk.Frame(window,bg='#121d2b');frame.pack(fill='both',expand=True,padx=16)
    table=ttk.Treeview(frame,columns=('label','old','new','unit','reason'),show='headings',height=10,style='Check.Treeview')
    for key,label,width in [('label','Setting',220),('old','Current',90),('new','Proposed',90),('unit','Unit',80),('reason','AI reason (select row for full text)',410)]:
        table.heading(key,text=label);table.column(key,width=width,minwidth=60,stretch=key=='reason')
    scroll=ttk.Scrollbar(frame,orient='vertical',command=table.yview);table.configure(yscrollcommand=scroll.set)
    table.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
    for i,row in enumerate(changes):table.insert('','end',iid=str(i),values=(row['label'],row['before'],row['after'],row['unit'],row['reason']))
    detail=tk.Text(window,height=8,wrap='word',bg='#0f1825',fg='#e7edf5',font=('DejaVu Sans',9))
    detail.pack(fill='x',padx=16,pady=8)
    summary='Evidence limits:\n'+'\n'.join(data['evidence_limits'])+'\n\nForward paper-test plan:\n'+data['forward_test_plan']
    def show(text):
        detail.config(state='normal');detail.delete('1.0','end');detail.insert('1.0',text);detail.config(state='disabled')
    show(summary)
    table.bind('<<TreeviewSelect>>',lambda event:show(changes[int(table.selection()[0])]['reason']+'\n\n'+summary) if table.selection() else None)
    status=owner.label(window,'No settings change until you press Apply imported settings.',size=9,wraplength=940,justify='left');status.pack(anchor='w',padx=16,pady=4)
    def close():controls.import_busy=False;window.destroy()
    def apply():
        try:
            with trade_lock(owner.db_path,blocking=False):
                config,actual=apply_proposal(owner.db,owner.base_config,data,contract,digest,path)
        except Exception as exc:
            status.config(text='Import not applied: '+str(exc),fg='#ff8796');return
        owner.config=config;controls.dirty=False;controls.initializing=True
        from .control_panel import slider_value,slider_text
        try:
            for key,var in controls.slider_vars.items():
                value=slider_value(key,config[key]);var.set(value)
                controls.slider_labels[key].config(text=slider_text(key,value))
            controls.time_exit.set(config['time_exit_enabled'])
            controls.auto_tuning.set(False)
        finally:controls.initializing=False
        controls.settings_status.config(text=f'Imported {len(actual)} settings; local tuning off',fg='#51d6a0')
        controls.manual_status.config(text=f'Applied {len(actual)} imported slider settings. Local auto-tuning is off; account state is preserved.',fg='#51d6a0')
        close()
    buttons=tk.Frame(window,bg='#121d2b');buttons.pack(fill='x',padx=16,pady=12)
    owner.button(buttons,'Apply imported settings',apply,True).pack(side='left')
    owner.button(buttons,'Cancel',close).pack(side='left',padx=10)
    window.protocol('WM_DELETE_WINDOW',close)
