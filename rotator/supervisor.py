"""Detached paper-runner supervision; DB/process locks remain authoritative."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from .storage import connect
from .performance import meta


def runner_active(path):
    with open(str(path)+'.lock','a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
        return False


def supervise(path,config_path=None,worker_command=None):
    from .network_control import is_offline
    path=Path(path).resolve();db=connect(path);child=None;stopping=False
    def stop(*_args):
        nonlocal stopping
        stopping=True
    previous={sig:signal.signal(sig,stop) for sig in (signal.SIGTERM,signal.SIGINT)}
    try:
        with open(str(path)+'.supervisor.lock','a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return
            # Explicit Stop is persisted; GUI Start clears it before launching supervision.
            failures=0;next_start=0.
            while not stopping and not is_offline() and meta(db,'desired_run',False) and not db.execute('SELECT stop_requested FROM flags WHERE id=1').fetchone()[0]:
                if child and child.poll() is not None:
                    child=None;failures+=1;next_start=time.monotonic()+min(300,2**min(failures,8))
                if child is None and not runner_active(path) and time.monotonic()>=next_start:
                    command=worker_command or [sys.executable,'-m','rotator','run','--db',str(path)]
                    if worker_command is None and config_path:command+=['--config',str(config_path)]
                    child=subprocess.Popen(command,cwd=Path(__file__).resolve().parent.parent)
                time.sleep(.5)
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=25)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        for sig,handler in previous.items():signal.signal(sig,handler)
        db.close()
