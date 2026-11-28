"""Unattended paper-runner health, backups and lossless compressed archives."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
import uuid
from .performance import meta,set_meta


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS archives(id TEXT PRIMARY KEY,path TEXT NOT NULL,evaluations INTEGER NOT NULL,objects INTEGER NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL)')


def health(db,**values):
    row=db.execute('SELECT value FROM health WHERE id=1').fetchone()
    old=json.loads(row[0]) if row else {}
    old.update(values);old['heartbeat']=time.time()
    with db:db.execute('INSERT INTO health VALUES (1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value',(json.dumps(old),))
    return old


def disk_free(path):return shutil.disk_usage(Path(path).parent).free


def ensure_space(path):
    available=disk_free(path)
    if available<64*1024*1024:raise RuntimeError('Low disk space (<64 MiB); paper orders blocked so accounting can be preserved')
    return available


def backup(db,path,now=None):
    now=time.time() if now is None else now
    root=Path(path).parent/'backups';root.mkdir(exist_ok=True)
    target=root/f'{Path(path).stem}-{time.strftime("%Y%m%d-%H%M%S",time.gmtime(now))}.sqlite3'
    temporary=target.with_suffix('.partial')
    if disk_free(path)<max(64*1024*1024,Path(path).stat().st_size*2):raise RuntimeError('Insufficient free disk space for database backup')
    dest=sqlite3.connect(temporary)
    try:
        db.backup(dest,pages=256,sleep=.01)
        if dest.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise RuntimeError('Backup verification failed')
    except Exception:
        dest.close();temporary.unlink(missing_ok=True);raise
    else:dest.close()
    os.replace(temporary,target)
    # Explicit seven-snapshot backup policy; primary history and archives never pruned.
    for old in sorted(root.glob(f'{Path(path).stem}-*.sqlite3'))[:-7]:old.unlink()
    with db:set_meta(db,'last_backup',dict(time=now,path=str(target)))
    return target


def archive(db,path,now=None):
    """Archive objects and all but newest evaluation; preserve globally increasing IDs."""
    now=time.time() if now is None else now
    root=Path(path).parent/'archives';root.mkdir(exist_ok=True)
    identity=uuid.uuid4().hex;target=root/f'{identity}.jsonl.gz';partial=target.with_suffix('.partial')
    db.execute('BEGIN IMMEDIATE')
    try:
        cutoff=db.execute('SELECT max(id) FROM evaluations').fetchone()[0]
        if cutoff is None:
            db.commit();return None
        count=db.execute('SELECT count(*) FROM evaluations WHERE id<?',(cutoff,)).fetchone()[0]
        if not count:db.commit();return None
        object_count=db.execute('SELECT count(*) FROM objects').fetchone()[0]
        with gzip.open(partial,'wt',encoding='utf-8') as out:
            for key,value in db.execute('SELECT id,value FROM objects ORDER BY id'):
                out.write(json.dumps(dict(type='objects',id=key,value=json.loads(value)),separators=(',',':'))+'\n')
            for key,stamp,value in db.execute('SELECT id,time,value FROM evaluations WHERE id<? ORDER BY id',(cutoff,)):
                out.write(json.dumps(dict(type='evaluations',id=key,time=stamp,value=json.loads(value)),separators=(',',':'))+'\n')
        os.replace(partial,target)
        digest=hashlib.sha256()
        with target.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
        db.execute('INSERT INTO archives VALUES (?,?,?,?,?,?)',(identity,str(target.resolve()),count,object_count,digest.hexdigest(),now))
        db.execute('DELETE FROM evaluations WHERE id<?',(cutoff,))
        db.execute('DELETE FROM objects')
        set_meta(db,'last_archive',now);db.commit()
        return target
    except Exception:
        db.rollback()
        if partial.exists():partial.unlink()
        # An unregistered completed archive is an orphan, never a reason to delete DB data.
        raise


def archived_rows(db,kind):
    for path,digest in db.execute('SELECT path,sha256 FROM archives ORDER BY created,id'):
        file=Path(path)
        if not file.exists():
            main_path=Path(next(row[2] for row in db.execute('PRAGMA database_list') if row[1]=='main'))
            file=main_path.parent/'archives'/file.name
        check=hashlib.sha256()
        with file.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''):check.update(chunk)
        if check.hexdigest()!=digest:raise ValueError(f'Archive checksum mismatch: {file}')
        with gzip.open(file,'rt',encoding='utf-8') as stream:
            for line in stream:
                row=json.loads(line)
                if row['type']==kind:yield row


def maintain(db,path,now=None):
    now=time.time() if now is None else now
    warnings=[]
    last=meta(db,'last_archive',0)
    if now-last>=86400 and Path(path).stat().st_size>=32*1024*1024:
        try:archive(db,path,now)
        except (OSError,RuntimeError,sqlite3.Error) as exc:warnings.append('Archive: '+str(exc))
    previous=meta(db,'last_backup',{}).get('time',0)
    if now-previous>=86400:
        try:backup(db,path,now)
        except (OSError,RuntimeError,sqlite3.Error) as exc:warnings.append('Backup: '+str(exc))
    db.execute('PRAGMA wal_checkpoint(PASSIVE)')
    return warnings
