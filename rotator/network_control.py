"""Persistent user-profile offline latch and identity-checked app shutdown."""
import atexit
import fcntl
import json
import os
from pathlib import Path
import signal
import time
from .desktop import user_paths
from .experiments import atomic_json


def control_dir():return user_paths()[0]


def is_offline():
    try:
        state=json.loads((control_dir()/'network-state.json').read_text())
        return state.get('offline') is not False
    except FileNotFoundError:return False
    except (OSError,ValueError,AttributeError):return True # unreadable state fails closed


def require_online():
    if is_offline():raise RuntimeError('cryptoW is OFFLINE. Open the app and press Go online to enable network access.')


def _lock():
    root=control_dir();root.mkdir(parents=True,exist_ok=True,mode=0o700)
    handle=(root/'shutdown.lock').open('a')
    try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close();raise RuntimeError('Full shutdown is in progress; wait before enabling network access.') from None
    return handle


def begin_shutdown():
    handle=_lock()
    try:atomic_json(control_dir()/'network-state.json',dict(offline=True,changed_at=time.time()))
    except Exception:handle.close();raise
    return handle


def go_online():
    with _lock():atomic_json(control_dir()/'network-state.json',dict(offline=False,changed_at=time.time()))


def identity(pid):
    try:
        path=Path(f'/proc/{pid}')
        if path.stat().st_uid!=os.getuid():return None
        fields=(path/'stat').read_text().rsplit(')',1)[1].split()
        return fields[19] if fields[0]!='Z' else None
    except (OSError,IndexError):return None


def register_process(role,db_path):
    root=control_dir()/'processes';root.mkdir(parents=True,exist_ok=True,mode=0o700)
    pid=os.getpid();start=identity(pid)
    path=root/f'{pid}.json'
    atomic_json(path,dict(pid=pid,start=start,role=role,db=str(Path(db_path).resolve())))
    def cleanup():
        try:
            if json.loads(path.read_text()).get('start')==start:path.unlink(missing_ok=True)
        except (OSError,ValueError):pass
    atexit.register(cleanup)
    return cleanup


def registered():
    rows=[]
    for file in (control_dir()/'processes').glob('*.json'):
        try:
            item=json.loads(file.read_text());pid=item['pid']
            if type(pid) is not int or pid<=1 or item.get('role') not in ('gui','run','scan','supervise'):continue
            if item.get('start') is not None and identity(pid)==item['start']:rows.append((file,item))
            else:file.unlink(missing_ok=True)
        except (OSError,ValueError,KeyError,TypeError):continue
    return rows


def stop_account(path):
    """Persist Stop independently of the worker's possibly busy connection."""
    import sqlite3
    path=Path(path)
    if not path.is_file():return
    db=sqlite3.connect(path,timeout=1)
    try:
        with db:
            db.execute('UPDATE flags SET stop_requested=1 WHERE id=1')
            db.execute("INSERT INTO metadata VALUES ('desired_run','false') ON CONFLICT(key) DO UPDATE SET value='false'")
    finally:db.close()


def complete_shutdown(handle,current_db):
    """Offline already persisted. Stop every registered instance in this profile."""
    errors=[]
    try:
        rows=registered()
        paths={str(Path(current_db).resolve())}|{item['db'] for _,item in rows}
        for path in paths:
            try:stop_account(path)
            except Exception as exc:errors.append('Stop state: '+str(exc))
        # Explicit full shutdown also removes our opt-in desktop-login launch entry.
        login=control_dir().parent/'autostart'/'cryptow.desktop'
        try:login.unlink(missing_ok=True)
        except OSError as exc:errors.append('Login entry: '+str(exc))
        targets=[(file,item) for file,item in rows if item['pid']!=os.getpid()]
        for _,item in targets:
            try:
                if identity(item['pid'])==item['start']:os.kill(item['pid'],signal.SIGTERM)
            except ProcessLookupError:pass
            except OSError as exc:errors.append('Terminate: '+str(exc))
        deadline=time.monotonic()+3
        while time.monotonic()<deadline and any(identity(item['pid'])==item['start'] for _,item in targets):time.sleep(.05)
        for file,item in targets:
            if identity(item['pid'])==item['start']:
                try:os.kill(item['pid'],signal.SIGKILL)
                except ProcessLookupError:pass
                except OSError as exc:errors.append('Kill: '+str(exc))
        deadline=time.monotonic()+2
        while time.monotonic()<deadline and any(identity(item['pid'])==item['start'] for _,item in targets):time.sleep(.02)
        for file,item in targets:
            if identity(item['pid'])!=item['start']:file.unlink(missing_ok=True)
        remaining=[str(item['pid']) for _,item in targets if identity(item['pid'])==item['start']]
        if remaining:raise RuntimeError('Could not stop cryptoW processes '+', '.join(remaining))
        return errors
    finally:handle.close()


def unregister_current():
    path=control_dir()/'processes'/f'{os.getpid()}.json'
    try:
        if json.loads(path.read_text()).get('start')==identity(os.getpid()):path.unlink(missing_ok=True)
    except (OSError,ValueError):pass
