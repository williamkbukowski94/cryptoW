"""Versioned, unit-explicit slider exchange; JSON is data, never executable code."""
import hashlib
import json
from decimal import Decimal as D,InvalidOperation
from pathlib import Path
from .storage import THRESHOLD_KEYS,effective_config,write_thresholds
from .core import validate
from .performance import meta,set_meta

FORMAT='cryptow.slider-settings'
MAX_BYTES=256*1024


def settings_hash(config):
    values={key:config[key] for key in THRESHOLD_KEYS}
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def response_template(config,experiment_id,contract):
    return dict(format=FORMAT,schema_version=1,experiment_id=experiment_id,
                base_settings_sha256=settings_hash(config),decision='no_change',
                proposed_ui_values={row['key']:row['ui_current'] for row in contract},
                reasons={row['key']:'Keep current setting unless evidence supports a paper test.' for row in contract},
                evidence_limits=['State missing data and uncertainty here.'],
                forward_test_plan='Describe a subsequent paper test here.')


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate JSON key: '+key)
        result[key]=value
    return result


def decode(raw):
    if len(raw)>MAX_BYTES:raise ValueError('Settings JSON must be at most 256 KiB')
    def constant(value):raise ValueError('Non-finite JSON number: '+value)
    try:return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_unique,parse_float=D,parse_constant=constant)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as exc:raise ValueError('Choose a UTF-8 JSON file, without Markdown fences: '+str(exc)) from None


def read_file(path):
    with Path(path).open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    return decode(raw),hashlib.sha256(raw).hexdigest()


def validate_proposal(data,config,experiment_id,contract):
    expected={'format','schema_version','experiment_id','base_settings_sha256','decision','proposed_ui_values','reasons','evidence_limits','forward_test_plan'}
    if not isinstance(data,dict) or set(data)!=expected:raise ValueError('JSON must contain exactly the fields from the exported response template')
    if data['format']!=FORMAT or type(data['schema_version']) is not int or data['schema_version']!=1:raise ValueError('Unsupported settings format/version')
    if not experiment_id or data['experiment_id']!=experiment_id:raise ValueError('This file belongs to a different experiment. Export a new prompt from this account.')
    if data['base_settings_sha256']!=settings_hash(config):raise ValueError('Applied settings changed since export. Export a new prompt before importing.')
    if data['decision'] not in ('paper_test','no_change'):raise ValueError('decision must be paper_test or no_change')
    rows={row['key']:row for row in contract};proposed=data['proposed_ui_values']
    if not isinstance(proposed,dict) or set(proposed)!=set(rows):raise ValueError('proposed_ui_values must contain every supported slider and time_exit_enabled, with no extra keys')
    reasons=data['reasons']
    if not isinstance(reasons,dict) or set(reasons)!=set(rows) or any(not isinstance(v,str) or len(v)>4000 for v in reasons.values()):raise ValueError('Supply a short text reason for every setting')
    if not isinstance(data['evidence_limits'],list) or len(data['evidence_limits'])>100 or any(not isinstance(v,str) or len(v)>4000 for v in data['evidence_limits']):raise ValueError('evidence_limits must be a list of short strings')
    if not isinstance(data['forward_test_plan'],str) or len(data['forward_test_plan'])>16000:raise ValueError('forward_test_plan must be text (at most 16000 characters)')
    values={key:config[key] for key in THRESHOLD_KEYS};changes=[]
    for key,row in rows.items():
        value=proposed[key];current=row['ui_current']
        if row['ui_unit']=='boolean':
            if type(value) is not bool:raise ValueError(key+' must be true or false')
            changed=value!=current;internal=value
        else:
            if type(value) not in (str,int,float,D):raise ValueError(key+' must be a finite number, not a boolean or object')
            try:number=D(str(value))
            except InvalidOperation:raise ValueError(key+' is not numeric') from None
            if not number.is_finite():raise ValueError(key+' must be finite')
            changed=number!=D(str(current))
            if changed:
                low,high,step=(D(row[k]) for k in ('ui_min','ui_max','ui_step'))
                if not low<=number<=high:raise ValueError(f'{key}: {number} {row["ui_unit"]} is outside {low}–{high}')
                if (number-low)%step!=0:raise ValueError(f'{key} must use UI steps of {step} {row["ui_unit"]}; values are never silently rounded')
            internal=(int(number) if row['ui_unit'] in ('seconds','count') else str(number/100 if row['ui_unit']=='percent' else number))
            if row['ui_unit'] in ('seconds','count') and number!=number.to_integral_value():raise ValueError(key+' must be a whole number')
        # Exact legacy values may be retained, even if outside current UI steps/ranges.
        if changed:
            values[key]=internal
            changes.append(dict(key=key,label=row['label'],before=str(current),after=str(value),unit=row['ui_unit'],reason=reasons[key]))
    if changes and data['decision']=='no_change':raise ValueError('no_change cannot contain changed values')
    merged={**config,**values};validate(merged)
    return merged,changes


def apply_proposal(db,base,data,contract_factory,file_sha256,filename):
    """Caller holds account trade lock. Recheck snapshot after review; commit all or none."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        current=effective_config(db,base)
        experiment=meta(db,'experiment',{})
        merged,changes=validate_proposal(data,current,experiment.get('id'),contract_factory(current))
        if not changes:return current,[]
        values={key:merged[key] for key in THRESHOLD_KEYS}
        write_thresholds(db,merged,values,dict(source='json_import',reason='Reviewed slider JSON imported',
            filename=Path(filename).name,file_sha256=file_sha256,changes=changes,
            evidence_limits=data['evidence_limits'],forward_test_plan=data['forward_test_plan'],
            experiment_id=experiment.get('id'),app_version=__import__('rotator').__version__,auto_tuning_disabled=True))
        set_meta(db,'tuning_enabled',False);set_meta(db,'tuning_epoch',None)
        set_meta(db,'tuning_status',dict(reason='Local tuning disabled after reviewed JSON import; re-enable to begin a new forward comparison.'))
    return merged,changes
