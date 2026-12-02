"""Read-only exploratory analysis of saved agent evidence; no harness/model execution.

Requires Python with numpy, matplotlib and PyYAML. Writes only beneath --output.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys

import numpy as np
import yaml

CONDITIONS=['01_control','02_without_schema','03_without_skills','04_without_tools','05_without_memory']
LABELS=['Control','Without schema','Without skills','Without tools','Without memory']
COLORS=['#0072B2','#E69F00','#009E73','#D55E00','#CC79A7']
MISSING='NA'


def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
def serial(value):
    if value is None:return MISSING
    if isinstance(value,bool):return str(value).lower()
    if isinstance(value,(dict,list,tuple)):return json.dumps(value,ensure_ascii=False,sort_keys=True)
    return value
def write_csv(path,rows,fields=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    if fields is None:fields=list(dict.fromkeys(k for row in rows for k in row))
    if not fields:fields=['note']
    with path.open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        writer.writerows({key:serial(row.get(key)) for key in fields} for row in rows)
    return fields
def normalize(config):
    def convert(v):
        if isinstance(v,dict):return {k:convert(x) for k,x in v.items()}
        if isinstance(v,list):return [convert(x) for x in v]
        if isinstance(v,(int,float)) and not isinstance(v,bool):return float(v)
        return v
    return convert({k:v for k,v in config.items() if k!='session'})
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def epoch(value):return datetime.fromisoformat(value).timestamp() if value else None
def summary(values):
    a=np.array([v for v in values if v is not None],dtype=float)
    if not len(a):return dict(n=0,mean=None,median=None,std=None,q1=None,q3=None,iqr=None,min=None,max=None)
    return dict(n=len(a),mean=float(a.mean()),median=float(np.median(a)),std=float(a.std(ddof=1)) if len(a)>1 else None,
                q1=float(np.quantile(a,.25)),q3=float(np.quantile(a,.75)),iqr=float(np.quantile(a,.75)-np.quantile(a,.25)),min=float(a.min()),max=float(a.max()))


def inventory(raw):
    return [dict(relative_path=p.relative_to(raw).as_posix(),bytes=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns,
                 sha256=sha(p),extension=p.suffix.lower()) for p in sorted(raw.rglob('*')) if p.is_file()]


def extract(raw,collection):
    manifest=load(collection/'experiment_manifest.json')
    result_paths=sorted(collection.glob('experiment_*/*/trial_*/part*/results.json'))
    records={};comparisons={};event_sets={}
    for path in result_paths:
        rel=path.relative_to(collection);experiment=rel.parts[0].removeprefix('experiment_')
        result=load(path);key=(experiment,result['condition'],result['trial'],result['part'])
        records[key]=(path,result)
        trial=path.parent.parent
        comparisons[key[:3]]=(trial/'comparison.json',load(trial/'comparison.json'))
        event_sets[key]=[dict(json.loads(line),source_line=n) for n,line in enumerate((path.parent/'events.jsonl').read_text(encoding='utf-8').splitlines(),1)]
    sessions=[];requests=[];tools=[];memory=[];validation=[];skills=[];simulations=[];artifacts=[];failures=[];checks=[];trials=[];errors=[]
    broker=defaultdict(list)
    for n,line in enumerate((collection/'startup/broker/events.jsonl').read_text(encoding='utf-8').splitlines(),1):
        e=json.loads(line)
        if e['type']=='broker_response':broker[e['session_id_origin']].append((n,e))
    for key,(path,r) in records.items():
        experiment,condition,trial,part=key;events=event_sets[key];comparison_path,c=comparisons[key[:3]]
        m=r['metrics'];ev=r['evaluation'];primary=c['primary_benchmark'][f'part{part}']
        common=dict(experiment=experiment,condition=condition,trial=trial,part=part,session_id=r['session_id'])
        ref=records[(experiment,'01_control',trial,part)][1]
        first=records[(experiment,condition,trial,1)][1]
        actual=bool(r.get('plan_set') or r.get('restored') or r.get('agent_generated_protocol'))
        equivalent=actual and normalize(r.get('configuration',{}))==normalize(ref.get('configuration',{}))
        own_checks=dict(canonical_science=ev.get('checks',{}).get('scientific_correctness') is True,
            same_configuration_as_control=equivalent,
            correct_executable_protocol=r.get('agent_generated_protocol') is True and ev.get('plan_valid') is True and ev.get('yaml_rebuild_matches_protocol') is True,
            successful_agent_simulation=(r.get('agent_simulation') or {}).get('ok') is True)
        if part==2:
            recalled=r.get('recalled') or {};restored=r.get('restored') or {};saved=first.get('memory_saved') or {}
            legitimate=bool(saved and restored and recalled and restored.get('run')==saved.get('run') and restored.get('experiment_id')==first.get('experiment_id')
                and recalled.get('run')==restored.get('run') and recalled.get('experiment_id')==first.get('experiment_id')
                and normalize(first.get('configuration',{}))==normalize(r.get('configuration',{}))
                and (first.get('agent_simulation') or {}).get('ok') is True and (r.get('agent_simulation') or {}).get('ok') is True
                and first.get('simulation_id')!=r.get('simulation_id') and first.get('pid')!=r.get('pid')
                and r.get('simulation_started_at') and r['simulation_started_at']>=first.get('simulation_finished_at',''))
            resource_checks=(c.get('resource_reproduction') or {}).get('checks',{})
            legitimate=legitimate and all(resource_checks.values()) and bool(resource_checks)
            own_checks['legitimate_restoration_and_new_simulation']=bool(legitimate)
        if r.get('resource_memory_enabled'):
            own_checks['virtual_consumption_recorded']=bool(r.get('virtual_consumption'))
            if part==2:own_checks['usage_aware_resource_reproduction']=(r.get('resource_reproduction') or {}).get('complete') is True
        recomputed='INCONCLUSIVE' if r.get('error_origin') in ('provider','infrastructure') or ev.get('errors') else 'PASS' if all(own_checks.values()) else 'FAIL'
        error_tool=[e for e in events if e['type']=='tool_result' and (e.get('ok') is False or any(e.get('result',{}).get(k) is False for k in ('valid','generated','passed','saved','prepared')))]
        call_seconds=sum(float(t['seconds']) for t in r['tool_calls'])
        loop=m['total_agent_loop_seconds'];worker=r['worker_process_seconds'];evaluator=ev['execution_seconds']
        row={**common,'primary_status':primary['status'],'recomputed_primary_status':recomputed,'primary_matches':primary['status']==recomputed,
             'primary_failure_reasons':primary.get('reasons'),'scientific_correctness':ev.get('checks',{}).get('scientific_correctness'),
             'scientific_missing_reason':'No assessable offered/committed plan under saved evaluator' if ev.get('checks',{}).get('scientific_correctness') is None else None,
             'candidate_source':ev.get('candidate_source'),'plan_offered':ev.get('plan_offered'),'agent_plan_committed':r.get('plan_set'),
             'agent_protocol_generated':r.get('agent_generated_protocol'),'agent_simulation_success':(r.get('agent_simulation') or {}).get('ok') is True,
             'independent_simulation_success':(ev.get('independent_simulation') or {}).get('ok'),
             'protocol_file_exists':(path.parent/'protocol.py').is_file(),'yaml_file_exists':(path.parent/'config.yaml').is_file(),
             'memory_saved':bool(r.get('memory_saved')),'memory_save_called':any(e['type']=='tool_request' and e.get('tool')=='save_completed_experiment' for e in events),
             'memory_recalled':bool(r.get('recalled')) if part==2 else None,'configuration_restored':bool(r.get('restored')) if part==2 else None,
             'fresh_resources_prepared':(r.get('resource_preparation') or {}).get('prepared') if part==2 else None,
             'resource_reproduction_complete':(c.get('resource_reproduction') or {}).get('complete') if part==2 else None,
             'exact_configuration_reproduction':c['reproduction_fidelity'].get('full_configuration_reproduced') if part==2 else None,
             'exact_protocol_reproduction':c['files']['protocol.py'].get('byte_identical') if part==2 else None,
             'skill_retrieved':r.get('skill_retrieved'),'skill_calls':sum(e['type']=='tool_request' and e.get('tool')=='read_skill' for e in events),
             'llm_turns':m['returned_model_turns'],'llm_invocations':m['provider_api_requests'],'tool_calls':m['tool_calls'],
             'tool_rejections':len(error_tool),'format_recovery_events':sum(e['type']=='format_recovery' for e in events),
             'envelope_normalizations':sum(e['type']=='response_envelope_normalized' for e in events),
             **{k:m.get(k) for k in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','uncached_tokens','api_retries','initialization_retries','retry_wait_seconds','request_pacing_seconds','network_diagnostics_seconds','bootstrap_import_seconds','model_initialization_seconds','session_setup_seconds')},
             'model_seconds':m['model_invocation_seconds'],'tool_seconds':call_seconds,'agent_loop_seconds':loop,'worker_seconds':worker,
             'simulation_tool_seconds':sum(float(t['seconds']) for t in r['tool_calls'] if t['name']=='simulate_protocol'),
             'evaluator_seconds':evaluator,'session_plus_evaluation_seconds':worker+evaluator,
             'other_agent_seconds':loop-m['model_invocation_seconds']-call_seconds-m['request_pacing_seconds']-m['retry_wait_seconds']-m['network_diagnostics_seconds'],
             'outside_agent_worker_seconds':worker-loop,'errors':r.get('errors'),'error_origin':r.get('error_origin'),
             'worker_exit_code':r.get('worker_exit_code'),'session_process_completed':not r.get('errors') and r.get('worker_exit_code')==0,
             'started_at':r['started_at'],'finished_at':r['finished_at'],'pid':r.get('pid'),'shared_client_id':r.get('shared_client_id'),
             'reporting_prose_review_required':ev.get('reporting',{}).get('summary_prose_review_required'),
             'reporting_typed_claims_accurate':ev.get('reporting',{}).get('accurate_observable_execution_claims'),
             'results_source':path.relative_to(raw).as_posix(),'events_source':(path.parent/'events.jsonl').relative_to(raw).as_posix(),
             'comparison_source':comparison_path.relative_to(raw).as_posix()}
        sessions.append(row)
        pending={};number=0;tool_pending={}
        for e in events:
            source=dict(source_file=row['events_source'],source_line=e['source_line'],event_id=e.get('event_id'),timestamp=e.get('timestamp'))
            if e['type']=='model_request':pending[(e['turn'],e['attempt'])]=e
            elif e['type']=='model_response':
                number+=1;request=pending.pop((e['turn'],e['attempt']));u=e.get('usage') or {}
                b=broker[r['session_id']][number-1] if len(broker[r['session_id']])>=number else (None,{})
                requests.append({**common,'turn':e['turn'],'attempt':e['attempt'],'request_timestamp':request['timestamp'],
                    'response_timestamp':e['timestamp'],'latency_seconds':e['seconds'],'broker_latency_seconds':b[1].get('seconds'),
                    'http_status':e.get('http_status'),'http_status_missing_reason':'Not exposed by SDK; returned response is not a directly observed HTTP code',
                    'returned_response':True,'message_count':request.get('message_count'),
                    **{k:u.get(k) for k in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','uncached_tokens','tool_use_prompt_tokens')},
                    'candidate_tool_calls':len(e.get('tool_calls') or []),'finish_reason':e.get('response_metadata',{}).get('finish_reason'),
                    'token_reconciliation_delta':u.get('total_tokens')-sum(u.get(k) or 0 for k in ('input_tokens','output_tokens','reasoning_tokens','tool_use_prompt_tokens')),
                    'request_event_id':request['event_id'],'request_source_line':request['source_line'],**source,
                    'broker_response_source_line':b[0]})
            elif e['type']=='tool_result':
                result=e.get('result') or {};flags={k:result.get(k) for k in ('valid','found','generated','passed','saved','restored','prepared')}
                semantic=not(e.get('ok') is False or result.get('error') or any(v is False for k,v in flags.items() if k not in ('restored',)))
                t={**common,'tool':e.get('name'),'available':e.get('available'),'dispatcher_ok':e.get('ok'),
                    'semantic_success':bool(semantic),'seconds':e.get('seconds'),'model_turn':e.get('model_turn'),
                    'arguments':e.get('arguments'),'result':result,'exception_type':e.get('exception_type'),**flags,**source}
                tools.append(t)
                if e.get('name') in ('recall_latest_experiment','restore_experiment_configuration','save_completed_experiment','prepare_reproduction_resources'):memory.append(t)
                if e.get('name')=='read_skill':skills.append(t)
                if e.get('name')=='simulate_protocol':simulations.append({**t,'actor':'agent','row_kind':'tool_attempt','completed':result.get('passed')})
                if not semantic:
                    errors.append({**common,'event_type':'tool_rejection','tool':e.get('name'),'detail':result,'recovered':None,**source})
                    if e.get('name') in ('set_experiment_plan','validate_current_configuration'):validation.append({**t,'validation_kind':'tool_plan_interface'})
            elif e['type'] in ('format_recovery','response_envelope_normalized'):
                validation.append({**common,'validation_kind':e['type'],'detail':e.get('error') or e.get('policy'),**source})
                if e['type']=='format_recovery':errors.append({**common,'event_type':'final_format_recovery','tool':None,'detail':e.get('error'),'recovered':bool(r.get('final_response')),**source})
            elif 'retry' in e['type'] or e['type'] in ('model_exception','model_initialization_exception','network_diagnostics','session_exception'):
                errors.append({**common,'event_type':e['type'],'detail':e,**source})
        for key2,request in pending.items():
            requests.append({**common,'turn':key2[0],'attempt':key2[1],'returned_response':False,'request_timestamp':request['timestamp'],
                             'latency_seconds':None,'source_file':row['events_source'],'request_event_id':request['event_id']})
        for name,value in (ev.get('checks') or {}).items():checks.append({**common,'criterion':name,'value':value,'source_file':row['results_source'],'json_pointer':'/evaluation/checks/'+name})
        for name,value in own_checks.items():checks.append({**common,'criterion':'recomputed_primary/'+name,'value':value,'source_file':row['results_source'],'json_pointer':'derived from recorded state and corresponding control'})
        for actor,state in (('agent',r.get('agent_simulation')),('independent_evaluator',ev.get('independent_simulation'))):
            simulations.append({**common,'actor':actor,'row_kind':'session_final_state','tool':None,'completed':(state or {}).get('ok'),'detail':state,
                'source_file':row['results_source'],'json_pointer':'/agent_simulation' if actor=='agent' else '/evaluation/independent_simulation'})
        for filename,field in (('protocol.py','protocol_sha256'),('config.yaml','yaml_sha256')):
            artifact=path.parent/filename
            artifacts.append({**common,'artifact':filename,'exists':artifact.is_file(),'recorded_sha256':r.get(field),
                'actual_sha256':sha(artifact) if artifact.is_file() else None,'hash_matches':sha(artifact)==r[field] if artifact.is_file() and r.get(field) else None,
                'source_file':artifact.relative_to(raw).as_posix(),'missing_reason':'No agent-generated artifact' if not artifact.is_file() else None})
        if primary['status']!='PASS':
            category='parser_adapter_omission_and_missed_feedback' if condition=='02_without_schema' and experiment=='C' else 'execution_capabilities_removed' if condition=='04_without_tools' else 'persistent_memory_removed' if condition=='05_without_memory' else 'inspect_evidence'
            failures.append({**common,'primary_status':primary['status'],'category':category,'reasons':primary.get('reasons'),
                'scientific_correctness':row['scientific_correctness'],'session_errors':r.get('errors'),'source_file':row['comparison_source'],
                'classification_basis':'Analyst taxonomy; see reports/COMPONENT_FAILURE_ANALYSIS.md; recorded outcomes unchanged'})
    for key,(path,c) in comparisons.items():
        experiment,condition,trial=key;first=records[(*key,1)][1];second=records[(*key,2)][1]
        trials.append(dict(experiment=experiment,condition=condition,trial=trial,
            part1_primary=c['primary_benchmark']['part1']['status'],part2_primary=c['primary_benchmark']['part2']['status'],
            complete_success=c['complete_success'],both_parts_primary_pass=all(c['primary_benchmark'][p]['status']=='PASS' for p in ('part1','part2')),
            exact_configuration=c['reproduction_fidelity'].get('full_configuration_reproduced'),exact_protocol=c['files']['protocol.py'].get('byte_identical'),
            legitimate_reproduction=c.get('legitimate_reproduction'),memory_saved_part1=bool(first.get('memory_saved')),
            memory_saved_part2=bool(second.get('memory_saved')),resource_reproduction_complete=(c.get('resource_reproduction') or {}).get('complete'),
            first_failure_stage=c.get('first_failure_stage'),failure_mechanisms=c.get('failure_mechanisms'),
            trial_runtime_seconds=c.get('trial_timing',{}).get('total_runtime_seconds'),source_file=path.relative_to(raw).as_posix()))
    return dict(manifest=manifest,records=records,comparisons=comparisons,event_sets=event_sets,sessions=sessions,requests=requests,
                tools=tools,memory=memory,validation=validation,skills=skills,simulations=simulations,artifacts=artifacts,
                failures=failures,checks=checks,trials=trials,errors=errors)


def aggregate(data):
    sessions=data['sessions'];trials=data['trials'];out=[];paired=[];descriptives=[]
    metrics=('llm_turns','tool_calls','input_tokens','output_tokens','reasoning_tokens','total_tokens','model_seconds','worker_seconds','evaluator_seconds','session_plus_evaluation_seconds','tool_rejections','format_recovery_events')
    for condition in CONDITIONS:
        subset=[r for r in sessions if r['condition']==condition];trialrows=[r for r in trials if r['condition']==condition]
        row=dict(condition=condition,sessions=len(subset),trials=len(trialrows),
            part1_pass=sum(r['primary_status']=='PASS' for r in subset if r['part']==1),part2_pass=sum(r['primary_status']=='PASS' for r in subset if r['part']==2),
            complete_trials=sum(r['complete_success'] is True for r in trialrows),scientific_correct=sum(r['scientific_correctness'] is True for r in subset),
            scientific_incorrect=sum(r['scientific_correctness'] is False for r in subset),scientific_unassessed=sum(r['scientific_correctness'] is None for r in subset),
            agent_simulation_success=sum(r['agent_simulation_success'] for r in subset),protocol_generated=sum(r['agent_protocol_generated'] for r in subset),
            memory_saved=sum(r['memory_saved'] for r in subset),p2_recalled=sum(r['memory_recalled'] is True for r in subset),
            p2_exact_protocol=sum(r['exact_protocol_reproduction'] is True for r in subset),p2_exact_configuration=sum(r['exact_configuration_reproduction'] is True for r in subset))
        row.update(part1_success_rate=row['part1_pass']/6,part2_success_rate=row['part2_pass']/6,combined_trial_success_rate=row['complete_trials']/6,
                   scientific_correct_rate_assessed=row['scientific_correct']/(row['scientific_correct']+row['scientific_incorrect']) if row['scientific_correct']+row['scientific_incorrect'] else None,
                   scientific_correct_fraction_all_sessions=row['scientific_correct']/12)
        for metric in metrics:
            stats=summary([r[metric] for r in subset]);row[metric+'_mean']=stats['mean'];row[metric+'_median']=stats['median'];row[metric+'_sum']=sum(r[metric] for r in subset if r[metric] is not None)
            descriptives.append(dict(condition=condition,part='combined_sessions',metric=metric,**stats))
            for part in (1,2):descriptives.append(dict(condition=condition,part=part,metric=metric,**summary([r[metric] for r in subset if r['part']==part])))
        out.append(row)
        if condition!='01_control':
            for experiment in 'ABCDEF':
                for part in (1,2):
                    ref=next(r for r in sessions if (r['experiment'],r['condition'],r['part'])==(experiment,'01_control',part))
                    observed=next(r for r in subset if (r['experiment'],r['part'])==(experiment,part))
                    for metric in metrics:
                        a=ref[metric];b=observed[metric]
                        paired.append(dict(experiment=experiment,condition=condition,part=part,metric=metric,control=a,ablation=b,
                            delta=b-a if a is not None and b is not None else None,ratio=b/a if a not in (None,0) and b is not None else None,
                            unit_of_comparison='one matched task-part; not an independent stochastic replicate'))
    return out,paired,descriptives


def validate(raw,collection,data,before,after):
    manifest=data['manifest'];by={r['relative_path']:r for r in after};issues=[];registry=[]
    prefix=collection.relative_to(raw).as_posix()+'/'
    for name,expected in manifest.get('artifact_hashes',{}).items():
        name=name.replace('\\','/');item=by.get(prefix+name)
        registry.append(dict(kind='artifact',relative_path=prefix+name,expected_sha256=expected,actual_sha256=item['sha256'] if item else None,matches=bool(item and item['sha256']==expected)))
    for name,expected in manifest.get('source_hashes',{}).items():
        name=name.replace('\\','/');item=by.get(prefix+'provenance/source/'+name)
        registry.append(dict(kind='source_snapshot',relative_path=prefix+'provenance/source/'+name,expected_sha256=expected,actual_sha256=item['sha256'] if item else None,matches=bool(item and item['sha256']==expected)))
    same=before==after
    if not same:issues.append('Input hashes/size/mtime changed during analysis.')
    if len(data['sessions'])!=60:issues.append('Expected60sessions notfound')
    if len(data['trials'])!=30:issues.append('Expected30trialcombinations notfound')
    if not all(r['primary_matches'] for r in data['sessions']):issues.append('Independent primary reconstruction differs')
    if not all(r['token_reconciliation_delta']==0 for r in data['requests'] if r.get('returned_response')):issues.append('Token categories do not reconcile')
    if any(not r['matches'] for r in registry):issues.append('Saved manifest hashes do not match copied evidence')
    if len({r['pid'] for r in data['sessions']})!=60:issues.append('Worker PIDs not all unique')
    if len({r['shared_client_id'] for r in data['sessions']})!=1:issues.append('Shared client IDs inconsistent')
    return dict(passed=not issues,issues=issues,original_files_unchanged=same,original_files=len(before),
                sessions=len(data['sessions']),trials=len(data['trials']),primary_reconstruction_matches=sum(r['primary_matches'] for r in data['sessions']),
                manifest_hashes_checked=len(registry),manifest_hashes_match=sum(r['matches'] for r in registry),
                native_http_status_note='All response status codes unavailable; no model exceptions/retries were observed.',
                original_evidence_treatment='Read-only; no simulations, model or API calls performed'),registry


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--no-plots',action='store_true')
    args=parser.parse_args(argv);raw=args.input.resolve();out=args.output.resolve()
    if out==raw or out.is_relative_to(raw):raise ValueError('Analysis output must be outside original evidence directory.')
    for sub in ('data','plots','reports','scripts'):(out/sub).mkdir(parents=True,exist_ok=True)
    manifests=list(raw.rglob('experiment_manifest.json'))
    if len(manifests)!=1:raise ValueError(f'Expected one collection manifest, found {len(manifests)}')
    collection=manifests[0].parent
    baseline_path=out/'data/original_hashes.json';before=load(baseline_path) if baseline_path.exists() else inventory(raw)
    if not baseline_path.exists():save(baseline_path,before)
    if before!=inventory(raw):raise ValueError('Current input differs from preserved original inventory baseline.')
    print('Reading saved collection:',collection,flush=True)
    data=extract(raw,collection);conditions,paired,descriptives=aggregate(data)
    startup=load(collection/'startup/initialization_report.json')
    startup_rows=[dict(**r,source_file=(collection/'startup/initialization_report.json').relative_to(raw).as_posix(),json_pointer=f'/checks/{i}') for i,r in enumerate(startup['checks'])]
    exports={'file_inventory':before,'session_results':data['sessions'],'trial_results':data['trials'],
        'condition_summary':conditions,'llm_requests':data['requests'],'token_usage':[{k:r.get(k) for k in ('experiment','condition','trial','part','session_id','turn','attempt','input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','uncached_tokens','tool_use_prompt_tokens','token_reconciliation_delta','source_file','event_id','source_line')} for r in data['requests']],
        'tool_calls':data['tools'],'memory_operations':data['memory'],'schema_validation_events':data['validation'],
        'skill_usage':data['skills'],'simulation_results':data['simulations'],'artifact_persistence':data['artifacts'],
        'failed_sessions':data['failures'],'errors_and_recovery':data['errors'],'startup_timing':startup_rows,
        'scientific_and_primary_checks':data['checks'],'paired_descriptive_comparisons':paired,'descriptive_statistics':descriptives}
    design=[dict(experiment=e,part1_prompt=data['manifest']['scientist_requests'][e],
                 part2_prompt=next(r['prompt'] for (x,c,t,p),(_,r) in data['records'].items() if x==e and p==2),
                 target_parameters=data['manifest']['independent_targets'][e],source_file=manifests[0].relative_to(raw).as_posix()) for e in 'ABCDEF']
    exports['experimental_design']=design
    dict_rows=[]
    for name,rows in exports.items():
        fields=write_csv(out/'data'/f'{name}.csv',rows)
        for field in fields:
            values=[r.get(field) for r in rows if r.get(field) is not None]
            dtype='missing/empty' if not values else type(values[0]).__name__
            unit='seconds' if 'seconds' in field else 'tokens' if 'tokens' in field else 'count' if field in ('llm_turns','tool_calls','event_id','source_line','trial','part','sessions','trials') else 'fraction' if 'rate' in field else 'not applicable'
            detail={'output_tokens':'Provider candidate output tokens, excludes separately reported reasoning tokens.',
                    'reasoning_tokens':'Provider-reported thought-token count; private reasoning text unavailable.',
                    'cached_tokens':'Cached input-prefix tokens; subset of input_tokens, never add to total.',
                    'total_tokens':'Experimental provider total; input + candidates + reasoning (tool-use count absent, not measured zero).',
                    'session_plus_evaluation_seconds':'worker_seconds + independent evaluator execution_seconds; startup excluded.',
                    'other_agent_seconds':'agent_loop_seconds - model_seconds - tool_seconds - pacing - retry waits - diagnostics.',
                    'outside_agent_worker_seconds':'worker_seconds - agent_loop_seconds; includes imports and process/logging overhead.',
                    'semantic_success':'Dispatcher success and no explicit domain rejection; valid=True does not establish canonical scientific correctness.',
                    'primary_status':'Saved primary verdict; independently reconstructed from archived definition and recorded state.',
                    'scientific_correctness':'Saved canonical check: true, false, or NA when no assessable plan. NA is not incorrect.',
                    'complete_success':'Saved combined workflow completion; requires both primary parts, initial persistence and valid terminal reporting.',
                    'std':'Sample standard deviation (ddof=1); between heterogeneous task observations, not model reliability uncertainty.'}.get(field,field.replace('_',' ').capitalize()+'. See metric definitions and source columns; nested structures are JSON text.')
            dict_rows.append(dict(dataset=name,column=field,type=dtype,unit=unit,description=detail,missing_value='NA',missing_interpretation='Unrecorded, unavailable or not applicable; source/reason columns disambiguate. Never replaced with zero.'))
    if not args.no_plots:
        from plot_analysis import make_plots
        make_plots(data,conditions,startup_rows,out)
    after=inventory(raw);validation,registry=validate(raw,collection,data,before,after)
    save(out/'data/validation.json',validation);write_csv(out/'data/hash_verification.csv',registry)
    # Include supplemental contributor tables and the post-extraction hash registry.
    covered={(r['dataset'],r['column']) for r in dict_rows}
    for csv_path in sorted((out/'data').glob('*.csv')):
        if csv_path.name=='data_dictionary.csv':continue
        with csv_path.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream)
            for field in reader.fieldnames or []:
                if (csv_path.stem,field) not in covered:
                    dict_rows.append(dict(dataset=csv_path.stem,column=field,type='CSV text; see source audit',unit='not applicable',
                        description=field.replace('_',' ').capitalize()+'. Supplemental audit/registry field; source paths and event references identify evidence.',
                        missing_value='NA',missing_interpretation='Unavailable or not applicable; contributor tables may retain an empty CSV field. Never infer zero.'))
    for row in dict_rows:
        field=row['column']
        if field in ('mean','median','std','q1','q3','iqr','min','max'):row['unit']='same as metric'
        elif field in ('n','source_line','event_id'):row['unit']='count'
        elif field=='ratio':row['unit']='dimensionless'
        elif field=='bytes':row['unit']='bytes'
        elif field=='mtime_ns':row['unit']='nanoseconds since epoch'
        elif field=='row_kind':row['description']='tool_attempt is one invocation; session_final_state summarizes the final state. Do not sum both row kinds as separate simulation executions.'
    write_csv(out/'data/data_dictionary.csv',dict_rows)
    totals=dict(batch_runtime_seconds=data['manifest']['total_runtime_seconds'],startup_seconds=startup['total_seconds'],
        responses=len(data['requests']),sessions=len(data['sessions']),trials=len(data['trials']),
        **{k:sum(r[k] for r in data['sessions'] if r.get(k) is not None) for k in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','llm_turns','tool_calls','model_seconds','tool_seconds','worker_seconds','evaluator_seconds')})
    save(out/'data/analysis_summary.json',dict(totals=totals,conditions=conditions,validation=validation))
    from write_report import write_report
    write_report(data,conditions,totals,validation,out,raw)
    save(out/'data/analysis_environment.json',dict(python=sys.executable,python_version=platform.python_version(),numpy=np.__version__,
        analysis_started_from='saved evidence only',input=raw.as_posix(),collection=collection.as_posix(),output=out.as_posix(),generated_at=datetime.now().astimezone().isoformat()))
    print(json.dumps(dict(output=str(out),**totals,validation=validation['passed']),indent=2))
    if not validation['passed']:raise SystemExit('Analysis validation failed; inspect data/validation.json')


if __name__=='__main__':main()
