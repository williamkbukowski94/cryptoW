"""Separate account files, atomic active selection, and market-only history reuse."""
import json
import os
from pathlib import Path
import tempfile
import time
import uuid
from .core import DEFAULTS,validate
from .storage import connect,load
from .performance import meta,set_meta


def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.cryptow-')
    try:
        with os.fdopen(fd,'w') as stream:json.dump(value,stream,indent=2);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def root_for(db_path):
    path=Path(db_path).resolve()
    return path.parent.parent.parent if path.parent.parent.name=='experiments' else path.parent


def catalog(root,legacy_config=None,legacy_db=None):
    root=Path(root);items=[]
    if legacy_config and legacy_db:
        items.append(dict(id='legacy',name='Original paper account',config=str(Path(legacy_config).resolve()),db=str(Path(legacy_db).resolve())))
    for path in sorted((root/'experiments').glob('*/experiment.json')):
        item=json.loads(path.read_text());item['config']=str(path.parent/'config.json');item['db']=str(path.parent/'paper.sqlite3');items.append(item)
    return items


def active_paths(root,default_config,default_db):
    path=Path(root)/'active-experiment.json'
    if not path.exists():return Path(default_config),Path(default_db)
    active=json.loads(path.read_text());config=Path(active['config']);db=Path(active['db'])
    if not config.is_file() or not db.is_file():raise ValueError('Selected experiment is missing; restore its files or rename active-experiment.json to reopen the original account')
    return config,db


def activate(root,item):
    atomic_json(Path(root)/'active-experiment.json',dict(config=item['config'],db=item['db'],id=item['id']))


def create(root,base,amount,reserve,name,source_db=None):
    config={**DEFAULTS,**base,'initial_usd':str(amount),'cash_reserve_usd':str(reserve)}
    validate(config)
    identity=uuid.uuid4().hex
    folder=Path(root)/'experiments'/identity;folder.mkdir(parents=True,exist_ok=False,mode=0o700)
    item=dict(id=identity,name=(name.strip() or 'Paper experiment')[:100],created_at=time.time(),initial_usd=config['initial_usd'])
    atomic_json(folder/'config.json',config)
    db=connect(folder/'paper.sqlite3')
    try:
        with db:
            set_meta(db,'experiment',item)
        load(db,config)
        if source_db is not None:
            copy_market_history(source_db,db)
        atomic_json(folder/'experiment.json',item)
    finally:db.close()
    return {**item,'config':str((folder/'config.json').resolve()),'db':str((folder/'paper.sqlite3').resolve())}


def copy_market_history(source,target):
    """No account state, trades, settings, prices after observation or performance copied."""
    with target:
        for symbol,seconds,t,price in source.execute('SELECT symbol,seconds,time,price FROM bars'):
            old=target.execute('SELECT price FROM bars WHERE symbol=? AND seconds=? AND time=?',(symbol,seconds,t)).fetchone()
            if old is None:
                target.execute('INSERT INTO bars VALUES (?,?,?,?)',(symbol,seconds,t,price))
                target.execute('INSERT INTO bar_revisions(symbol,seconds,time,price) VALUES (?,?,?,?)',(symbol,seconds,t,price))
