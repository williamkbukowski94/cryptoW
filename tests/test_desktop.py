import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from rotator.desktop import user_paths,prepare
from rotator.core import DEFAULTS

class DesktopPathsTests(unittest.TestCase):
    def test_xdg_paths_are_writable_user_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={'XDG_CONFIG_HOME':str(Path(tmp)/'config'),'XDG_DATA_HOME':str(Path(tmp)/'data')}
            with patch.dict(os.environ,env,clear=True):
                config,db=prepare()
                self.assertEqual(config,Path(tmp)/'config/cryptow/config.json')
                self.assertEqual(db,Path(tmp)/'data/cryptow/paper.sqlite3')
                self.assertEqual(json.loads(config.read_text()),DEFAULTS)
                self.assertEqual(config.stat().st_mode & 0o777,0o600)
                self.assertFalse(db.exists())

    def test_existing_settings_survive_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ,{'SNAP_USER_COMMON':tmp},clear=True):
                path,_=prepare()
                custom={**DEFAULTS,'max_order_usd':'5'}
                path.write_text(json.dumps(custom))
                prepare()
                self.assertEqual(json.loads(path.read_text()),custom)

    def test_snap_common_paths_survive_revision_changes(self):
        with patch.dict(os.environ,{'SNAP_USER_COMMON':'/tmp/example-common','SNAP_USER_DATA':'/tmp/revision-42'},clear=True):
            self.assertEqual(user_paths(),(Path('/tmp/example-common/config'),Path('/tmp/example-common/data')))

    def test_old_standard_cadence_migrates_without_resetting_other_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ,{'SNAP_USER_COMMON':tmp},clear=True):
                path,_=prepare()
                old={**DEFAULTS,'poll_seconds':900,'max_order_usd':'6'}
                del old['settings_version']
                path.write_text(json.dumps(old))
                prepare()
                upgraded=json.loads(path.read_text())
                self.assertEqual(upgraded['poll_seconds'],300)
                self.assertEqual(upgraded['max_order_usd'],'6')
                self.assertEqual(json.loads((path.parent/'config.pre-0.4.0.json').read_text()),old)

    def test_relative_xdg_values_ignored(self):
        with patch.dict(os.environ,{'XDG_DATA_HOME':'relative-data','XDG_CONFIG_HOME':'relative-config'},clear=True):
            config,data=user_paths()
            self.assertEqual(config,Path.home()/'.config/cryptow')
            self.assertEqual(data,Path.home()/'.local/share/cryptow')

if __name__=='__main__':
    unittest.main()
