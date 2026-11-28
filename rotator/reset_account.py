"""Authenticated fresh paper account; old files remain a recoverable backup."""
import fcntl
import os
from pathlib import Path
import subprocess
import time
from .experiments import atomic_json,create,root_for
from .storage import connect
from .operations import trade_lock

ACTION='io.github.williamkbukowski94.cryptoW.reset-paper'
POLICY=Path('/usr/share/polkit-1/actions/'+ACTION+'.policy')


def authorize_reset():
    """Ubuntu owns the password prompt; never collect credentials in this process."""
    if os.geteuid()==0:
        raise RuntimeError('Reset must be requested from your normal desktop account.')
    if os.environ.get('SNAP') or not POLICY.is_file() or not Path('/usr/bin/pkcheck').is_file():
        raise RuntimeError('System authentication requires the installed cryptoW .deb and Ubuntu polkit. No reset was performed.')
    pid=os.getpid()
    # /proc stat field 22; comm may contain spaces or closing parentheses.
    start=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19]
    subject=f'{pid},{start},{os.getuid()}'
    try:
        result=subprocess.run(['/usr/bin/pkcheck','--action-id',ACTION,'--process',subject,
                               '--allow-user-interaction'],stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180)
    except subprocess.TimeoutExpired:
        raise RuntimeError('System authentication timed out. No reset was performed.') from None
    if result.returncode!=0:
        raise RuntimeError('System authentication was cancelled, denied or unavailable. No reset was performed.')


def prepare_reset(path,base,amount,reserve,config_path=None):
    """Called only after authentication and explicit Stop; never deletes old data."""
    from .core import validate
    proposed={**base,'initial_usd':str(amount),'cash_reserve_usd':str(reserve)}
    validate(proposed)
    path=Path(path).resolve();root=root_for(path)
    with open(str(path)+'.lock','a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Runner is still active; reset was not performed.') from None
        with trade_lock(path,blocking=False):
            source=connect(path)
            try:
                if source.execute('SELECT stop_requested FROM flags WHERE id=1').fetchone()[0]!=1:
                    raise RuntimeError('Stop the runner before resetting the account.')
                from .maintenance import backup
                saved=backup(source,path)
                # Preserve access to an original account even on the first reset.
                if path.parent.parent.name!='experiments' and not (root/'legacy-paths.json').exists():
                    cfg=Path(config_path) if config_path else root/'legacy-config.json'
                    if config_path is None:atomic_json(cfg,base)
                    atomic_json(root/'legacy-paths.json',dict(config=str(cfg.resolve()),db=str(path)))
                target=create(root,base,amount,reserve,'Fresh paper account '+time.strftime('%Y-%m-%d %H:%M',time.localtime()),source)
                return dict(root=str(root),target=target,backup=str(saved))
            finally:source.close()
