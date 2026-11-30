import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from rotator.core import DEFAULTS
from rotator.control_panel import SLIDERS,HELP
from rotator.ai_tuning import controls_spec,build_prompt
from rotator.settings_json import response_template,validate_proposal,decode,read_file,apply_proposal,MAX_BYTES
from rotator.storage import connect,load,effective_config
from rotator.performance import meta,set_meta
from rotator.__main__ import demo_snapshots

class SettingsJSONTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=connect(Path(self.tmp.name)/'paper.db');self.addCleanup(self.db.close)
        self.c=copy.deepcopy(DEFAULTS);self.state=load(self.db,self.c)
        self.id=meta(self.db,'experiment')['id']
        self.contract=lambda c:controls_spec(c,SLIDERS,HELP)
        self.data=response_template(self.c,self.id,self.contract(self.c))

    def test_export_prompt_template_is_directly_importable(self):
        prompt=build_prompt({'experiment':{'id':self.id}},self.c,demo_snapshots(1800000000),SLIDERS,HELP)
        body=prompt.split('BEGIN INPUT_DATA JSON\n')[1].split('\nEND INPUT_DATA JSON')[0]
        template=json.loads(body)['response_template']
        validated,changes=validate_proposal(template,self.c,self.id,self.contract(self.c))
        self.assertEqual(changes,[]);self.assertEqual(validated,self.c)

    def test_numeric_units_and_checkbox_convert_without_touching_retired_or_account_fields(self):
        d=copy.deepcopy(self.data);d['decision']='paper_test'
        d['proposed_ui_values'].update(fee_rate=.4,min_efficiency=51,profit_horizon_seconds=2419200,required_conditions=3,time_exit_enabled=False)
        c,changes=validate_proposal(d,self.c,self.id,self.contract(self.c))
        self.assertEqual(c['fee_rate'],'0.004');self.assertEqual(c['min_efficiency'],'0.51')
        self.assertEqual(c['profit_horizon_seconds'],2419200);self.assertFalse(c['time_exit_enabled'])
        self.assertEqual(c['max_positions'],self.c['max_positions']);self.assertEqual(len(changes),5)

    def test_bad_keys_versions_experiments_and_stale_settings_are_rejected(self):
        for key,value in [('experiment_id','other'),('schema_version',True),('format','unknown'),('base_settings_sha256','wrong')]:
            d=copy.deepcopy(self.data);d[key]=value
            with self.assertRaises(ValueError):validate_proposal(d,self.c,self.id,self.contract(self.c))
        d=copy.deepcopy(self.data);d['proposed_ui_values']['mode']='live'
        with self.assertRaises(ValueError):validate_proposal(d,self.c,self.id,self.contract(self.c))
        d=copy.deepcopy(self.data);del d['proposed_ui_values']['max_spread']
        with self.assertRaises(ValueError):validate_proposal(d,self.c,self.id,self.contract(self.c))

    def test_nonfinite_boolean_fractional_integer_out_of_range_or_off_step_rejected(self):
        for key,value in [('fee_rate','NaN'),('fee_rate','Infinity'),('fee_rate',True),('profit_horizon_seconds',1.5),('required_conditions',4),('cash_reserve_usd',1.23),('max_spread',80),('time_exit_enabled',1)]:
            d=copy.deepcopy(self.data);d['decision']='paper_test';d['proposed_ui_values'][key]=value
            with self.assertRaises(ValueError,msg=str((key,value))):validate_proposal(d,self.c,self.id,self.contract(self.c))
        d=copy.deepcopy(self.data);d['proposed_ui_values']['required_conditions']=3
        with self.assertRaisesRegex(ValueError,'no_change'):validate_proposal(d,self.c,self.id,self.contract(self.c))

    def test_file_limit_duplicates_markdown_and_nonfinite_json(self):
        for raw in (b'{"a":1,"a":2}',b'{"value":NaN}',b'```json\n{}\n```',b' '* (MAX_BYTES+1)):
            with self.assertRaises(ValueError):decode(raw)
        path=Path(self.tmp.name)/'settings.json';path.write_text(json.dumps(self.data))
        data,digest=read_file(path);self.assertEqual(data,self.data);self.assertEqual(len(digest),64)

    def test_legacy_off_grid_unchanged_values_can_be_preserved_not_silently_rounded(self):
        legacy={**self.c,'target_profit_usd':'0.013'}
        d=response_template(legacy,self.id,self.contract(legacy))
        merged,changes=validate_proposal(d,legacy,self.id,self.contract(legacy))
        self.assertEqual(merged['target_profit_usd'],'0.013');self.assertEqual(changes,[])
        d['decision']='paper_test';d['proposed_ui_values']['target_profit_usd']='.014'
        with self.assertRaisesRegex(ValueError,'steps'):validate_proposal(d,legacy,self.id,self.contract(legacy))

    def test_apply_journals_and_disables_tuner_but_preserves_account_pause_stop_flags(self):
        with self.db:
            set_meta(self.db,'tuning_enabled',True);set_meta(self.db,'tuning_epoch',{'sentinel':1})
            self.db.execute('UPDATE flags SET paused=1,stop_requested=1')
        d=copy.deepcopy(self.data);d['decision']='paper_test';d['proposed_ui_values']['required_conditions']=3
        new,changes=apply_proposal(self.db,self.c,d,self.contract,'abc','/tmp/settings.json')
        self.assertEqual(new['required_conditions'],3);self.assertEqual(len(changes),1)
        self.assertEqual(load(self.db,self.c),self.state)
        self.assertEqual(self.db.execute('SELECT paused,stop_requested FROM flags').fetchone(),(1,1))
        self.assertFalse(meta(self.db,'tuning_enabled'));self.assertIsNone(meta(self.db,'tuning_epoch'))
        event=json.loads(self.db.execute('SELECT value FROM events ORDER BY id DESC LIMIT 1').fetchone()[0])
        self.assertEqual(event['source'],'json_import');self.assertEqual(event['filename'],'settings.json')
        with self.assertRaisesRegex(ValueError,'changed since export'):apply_proposal(self.db,self.c,d,self.contract,'abc','settings.json')

    def test_no_change_does_not_disable_tuning_or_write_settings(self):
        with self.db:set_meta(self.db,'tuning_enabled',True)
        apply_proposal(self.db,self.c,self.data,self.contract,'abc','settings.json')
        self.assertTrue(meta(self.db,'tuning_enabled'));self.assertEqual(self.db.execute('SELECT count(*) FROM settings').fetchone()[0],0)

    def test_cross_field_validation_and_atomic_rollback(self):
        d=copy.deepcopy(self.data);d['decision']='paper_test';d['proposed_ui_values']['required_conditions']=3
        with patch('rotator.settings_json.set_meta',side_effect=RuntimeError('simulated disk error')):
            with self.assertRaises(RuntimeError):apply_proposal(self.db,self.c,d,self.contract,'abc','settings.json')
        self.assertEqual(effective_config(self.db,self.c),self.c)
        self.assertEqual(self.db.execute('SELECT count(*) FROM events').fetchone()[0],0)
        small={**self.c,'initial_usd':'5'}
        d=response_template(small,self.id,self.contract(small));d['decision']='paper_test';d['proposed_ui_values']['cash_reserve_usd']='6'
        with self.assertRaisesRegex(ValueError,'Reserve'):validate_proposal(d,small,self.id,self.contract(small))
