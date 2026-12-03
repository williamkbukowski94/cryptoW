"""Writable per-user paths for desktop packages; no sudo or installer code."""
import json
import os
from pathlib import Path
import sys
from .core import DEFAULTS, upgrade_settings


def user_paths():
    if os.environ.get('SNAP_USER_COMMON'):
        root = Path(os.environ['SNAP_USER_COMMON'])
        return root/'config', root/'data'
    def xdg(variable, fallback):
        value = os.environ.get(variable)
        return Path(value) if value and Path(value).is_absolute() else Path.home()/fallback
    return xdg('XDG_CONFIG_HOME','.config')/'cryptow', xdg('XDG_DATA_HOME','.local/share')/'cryptow'


def prepare():
    config_dir, data_dir = user_paths()
    for path in (config_dir,data_dir):
        path.mkdir(parents=True,exist_ok=True,mode=0o700)
    config = config_dir/'config.json'
    try:
        with config.open('x') as stream:
            json.dump(DEFAULTS,stream,indent=2)
            stream.write('\n')
        config.chmod(0o600)
    except FileExistsError:
        original = json.loads(config.read_text())
        upgraded = upgrade_settings(original)
        if upgraded != original:
            backup = config.with_name('config.pre-0.6.0.json')
            try:
                with backup.open('x') as stream:
                    json.dump(original, stream, indent=2)
                backup.chmod(0o600)
            except FileExistsError:
                pass
            import tempfile
            descriptor, name = tempfile.mkstemp(dir=config_dir, prefix='.config-')
            try:
                with os.fdopen(descriptor, 'w') as stream:
                    json.dump(upgraded, stream, indent=2)
                    stream.write('\n')
                os.replace(name, config)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
    from .experiments import active_paths
    return active_paths(data_dir,config,data_dir/'paper.sqlite3')


def main():
    autostart='--autostart' in sys.argv
    if autostart:
        sys.argv.remove('--autostart')
        from .network_control import is_offline
        if is_offline():return 0
    os.umask(0o077)
    if os.geteuid() == 0:
        raise SystemExit('Open cryptoW from your desktop user account; the GUI does not need root.')
    config,database = prepare()
    sys.argv = [sys.argv[0],'gui','--config',str(config),'--db',str(database),*sys.argv[1:]]
    from .__main__ import main as cli_main
    return cli_main()
