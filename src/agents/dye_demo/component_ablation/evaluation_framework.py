"""Independent, versioned evaluation of saved evidence. Never runs an agent or a protocol."""
from __future__ import annotations

import ast
import copy
import csv
import hashlib
import json
from pathlib import Path
import re

import yaml

from .evaluation_policy import VERSION, CATEGORIES, CheckLog, load_policy, summarize
from .evaluation_semantics import assess_configuration, compile_config, normalize_units
from .evaluation_trace import parse_trace, assess_trace


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path,value):
    from .standardized_support import write_json as existing_write
    existing_write(Path(path),value)


def write_csv(path,rows,fields=None):
    fields=fields or list(dict.fromkeys(k for row in rows for k in row)) or ['status']
    with Path(path).open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        for row in rows:writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list,tuple)) else v for k,v in row.items()})


def write_jsonl(path,rows):
    from .standardized_support import scrub
    Path(path).write_text(''.join(json.dumps(scrub(row),ensure_ascii=False)+'\n' for row in rows),encoding='utf-8')


def expected_configuration(base,manifest,experiment):
    target=(manifest.get('independent_targets') or {}).get(experiment)
    version=int(base.get('protocol_version') or 0)
    if target and version==22:
        from .v4_workflow import v4_expected_configuration
        return v4_expected_configuration(base,target).config
    if target and version==21:
        from .v3_workflow import v3_expected_configuration
        return v3_expected_configuration(base,target).config
    if target:
        from .modular_evaluation import target_plan
        from .text_plan import operations_for
        from .plans import resolve
        result=resolve(operations_for(target_plan(target)),base)
        if not result.ok:raise ValueError(str(result.errors))
        return result.compiled.config
    from .standardized import expected_configuration as legacy_expected
    return legacy_expected(base).config


def events_for(folder):
    path=folder/'events.jsonl'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()] if path.exists() else []


def behavior_records(result,events,context):
    errors=[];recoveries=[];decisions=[]
    calls=result.get('tool_calls') or []
    for i,call in enumerate(calls):
        if call.get('ok'):continue
        later=next((j for j in range(i+1,len(calls)) if calls[j]['name']==call['name'] and calls[j].get('ok')),None)
        row={**context,'kind':'tool_error','tool':call['name'],'call_index':i,'arguments':call.get('arguments'),
             'result':call.get('result'),'recovered':later is not None,'recovery_call_index':later,
             'evidence_artifact':'results.json#/tool_calls/'+str(i)}
        errors.append(row)
        if later is not None:recoveries.append(row)
    for event in events:
        if event['type']=='model_response':
            decisions.append({**context,'event_id':event['event_id'],'turn':event.get('turn'),
                              'public_response':event.get('content'),'tool_calls':event.get('tool_calls'),
                              'reasoning_scope':'Only explicitly emitted public response and tool arguments; no hidden reasoning extracted.',
                              'evidence_artifact':'events.jsonl'})
        elif event['type'] not in ('model_exception','session_exception'):
            decisions.append({**context,'event_id':event.get('event_id'),'event_type':event['type'],
                              'public_event':event,'evidence_artifact':'events.jsonl',
                              'reasoning_scope':'Recorded public prompt/request metadata, tool activity or harness event; no hidden reasoning extracted.'})
        if event['type'] in ('model_exception','session_exception'):
            recovered=any(e['type']=='model_response' and e.get('turn')==event.get('turn') and e['event_id']>event['event_id'] for e in events) if event.get('turn') else False
            row={**context,'kind':event['type'],'event_id':event['event_id'],'error':event.get('error'),
                 'error_origin':event.get('error_origin'),'recovered':recovered,'evidence_artifact':'events.jsonl'}
            errors.append(row)
            if recovered:recoveries.append(row)
    return errors,recoveries,decisions


def infrastructure_assessment(result,events):
    """400/request-contract errors are not evidence of an external service outage."""
    if not result.get('errors'):return dict(verified_external=False,attribution=None,evidence=[])
    text=' '.join(str(x) for x in result.get('errors',[]))
    failures=result.get('infrastructure_failures') or []
    if re.search(r'\b400\b|BadRequest|INVALID_ARGUMENT|missing.*parts',text,re.I):
        empty=any(e['type']=='model_response' and not e.get('content') and not e.get('tool_calls') for e in events)
        return dict(verified_external=False,attribution='harness_request_formation' if empty else 'agent_or_harness_invalid_request',
                    evidence=result['errors'],explanation='Invalid request payload; no independently verified external outage. The cause of any preceding empty response is not established.')
    # Successful diagnostic probes also mention DNS/HTTP. Their labels must not
    # turn an unrelated error into an independently verified outage.
    verified=bool(failures) and bool(re.search(r'\b(?:429|500|502|503|504)\b|NameResolutionError|getaddrinfo failed|DNS.*fail|invalid_grant|RefreshError|ConnectionReset|DEADLINE_EXCEEDED',text,re.I))
    return dict(verified_external=verified,attribution='external_infrastructure' if verified else 'agent_or_unclassified',
                evidence=result['errors'],explanation='Original exception and retained diagnostic evidence assessed; origin label alone does not establish an external outage.')


def candidate_config(result,base):
    if result.get('plan_set') or result.get('restored') or result.get('agent_generated_protocol'):
        return result.get('configuration'), 'actual_agent_configuration'
    proposal=(result.get('parsed_final_response') or {}).get('proposed_plan')
    if not proposal:return None,'no_explicit_candidate'
    version=int(base.get('protocol_version') or 0)
    if version==22:
        from .v4_workflow import apply_v4_plan_dict
        return apply_v4_plan_dict(normalize_units(proposal),base),'unexecuted_agent_proposal'
    if version==21:
        from .v3_workflow import apply_v3_plan_dict
        return apply_v3_plan_dict(normalize_units(proposal),base),'unexecuted_agent_proposal'
    from .standardized import candidate_configuration
    return candidate_configuration(result,base)[0],'unexecuted_agent_proposal'


def evaluate_part(result,folder,base,expected,request,context,tolerances,source=None):
    log=CheckLog(tolerances,context);events=events_for(folder)
    infra=infrastructure_assessment(result,events)
    errors,recoveries,decisions=behavior_records(result,events,context)
    candidate=None;origin='no_explicit_candidate';limitations=[]
    try:
        candidate,origin=candidate_config(result,base)
        if candidate:
            assessment=assess_configuration(candidate,expected,request,tolerances=tolerances,context=context)
            log.records.extend(assessment['checks']);limitations.extend(assessment['limitations'])
        else:
            for category in ('scientific_accuracy','procedural_accuracy'):
                log.add('candidate/'+category,category,'Assess an explicit experimental plan',None,None,
                        status='NOT_EVALUATED',error_type='no_candidate_plan')
    except Exception as exc:
        limitations.append(f'Candidate decoding: {type(exc).__name__}: {exc}')
        log.add('candidate/representation','scientific_accuracy','Assess the actual explicit plan',
                'Decodable scientific plan',str(exc),status='FAIL',error_type='invalid_plan_representation')
    generated=result.get('agent_generated_protocol') is True
    simulated=(result.get('agent_simulation') or {}).get('ok') is True
    def action(name):return [c for c in result.get('tool_calls',[]) if c['name']==name and c.get('ok')]
    def execution(key,expected,actual,**kwargs):
        return log.add('execution/'+key,'execution_success',key.replace('_',' '),expected,actual,
                       error_type=key,severity='major',**kwargs)
    execution('agent_constructed_configuration',True,origin=='actual_agent_configuration')
    execution('agent_generated_protocol',True,generated and bool(action('generate_protocol')))
    execution('agent_invoked_simulation',True,simulated and bool(action('simulate_protocol')))
    for name,field in (('protocol.py','protocol_sha256'),('config.yaml','yaml_sha256')):
        if (folder/name).exists() and result.get(field):
            execution('artifact_integrity/'+name,result[field],digest_file(folder/name))
    for name in ('config.yaml','protocol.py','simulation.log'):
        execution('artifact/'+name,True,(folder/name).exists(),status=None if (folder/name).exists() else 'NOT_EVALUATED' if generated else 'FAIL')
    if candidate and (folder/'config.yaml').exists():
        try:
            saved=yaml.safe_load((folder/'config.yaml').read_text(encoding='utf-8'))
            execution('saved_configuration_matches_experiment',True,
                      assess_configuration(saved,candidate,'',tolerances=tolerances,reproduction=True)['passed'])
        except Exception as exc:
            execution('saved_configuration_matches_experiment','Readable scientific configuration',str(exc),status='NOT_EVALUATED')
    if result.get('part')==1 and result.get('components',{}).get('memory'):
        execution('required_memory_save',True,bool(result.get('memory_saved')))
    build_hashes=[c['result']['protocol_sha256'] for c in action('generate_protocol')
                  if isinstance(c.get('result'),dict) and c['result'].get('protocol_sha256')]
    duplicates=len(build_hashes)-len(set(build_hashes))
    if duplicates:
        execution('redundant_identical_protocol_generation',0,duplicates,status='PASS_WITH_WARNINGS',mandatory=False,
                  explanation='An identical protocol was generated more than once; recorded as inefficiency, not experimental failure.')
    trace=None
    if generated and (folder/'protocol.py').exists() and candidate:
        try:
            module=ast.parse((folder/'protocol.py').read_text(encoding='utf-8'))
            assigned=next((n for n in module.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CONFIG' for t in n.targets)),None)
            if assigned:
                embedded=ast.literal_eval(assigned.value)
                compare=assess_configuration(embedded,candidate,'',tolerances=tolerances,context=context,reproduction=True)
                execution('embedded_configuration_matches_experiment',True,compare['passed'])
            else:
                limitations.append('Protocol has no literal CONFIG assignment; execution is assessed from the retained trace, not source-code identity.')
        except (ValueError,SyntaxError,TypeError,StopIteration) as exc:
            limitations.append(f'Protocol configuration not statically extractable: {exc}. Retained trace is required.')
    if simulated and (folder/'simulation.log').exists() and candidate:
        try:
            trace=parse_trace((folder/'simulation.log').read_text(encoding='utf-8',errors='replace'))
            execution('simulation_completion_trace',True,trace['complete'])
            proof=assess_trace(trace,compile_config(candidate),candidate,request=request,tolerances=tolerances,context=context)
            for row in proof:row['evidence_artifact']='simulation.log'
            log.records.extend(proof)
        except Exception as exc:
            execution('trace_reconstruction','Verifiable recorded operations',str(exc),status='NOT_EVALUATED')
            limitations.append(f'Trace reconstruction: {type(exc).__name__}: {exc}')
    final=result.get('parsed_final_response') or {}
    for field,actual in [('simulation_completed',simulated),('generated_protocol_sha256',result.get('protocol_sha256')),
                         ('saved_memory_run',(result.get('memory_saved') or {}).get('run'))]:
        if final.get(field) is not None:
            execution('reported_'+field,actual,final[field])
    execution('final_response_returned',True,bool(result.get('final_response')))
    if result.get('errors'):
        execution('session_completed_without_unrecovered_error',[],result['errors'])
    reproduction=dict(status='NOT_APPLICABLE' if result.get('part')==1 else 'NOT_EVALUATED',verified_memory_utilization=None)
    if result.get('part')==2:
        complete_source=bool(source and source.get('agent_generated_protocol') and (source.get('agent_simulation') or {}).get('ok'))
        if complete_source and candidate:
            comparison=assess_configuration(candidate,source['configuration'],'',tolerances=tolerances,context=context,reproduction=True)
            for row in comparison['checks']:
                row['category']='reproduction_fidelity';row['check_id']='reproduction/'+row['check_id'];row['comparison']='actual_completed_part1'
            log.records.extend(comparison['checks'])
            reproduction.update(status='PASS' if comparison['passed'] and simulated else 'FAIL',
                                source_experiment_id=source.get('experiment_id'),comparison_target='Actual completed Part 1, including any original mistake',
                                exact_configuration_identity=result.get('configuration')==source.get('configuration'))
        else:
            log.add('reproduction/source','reproduction_fidelity','Use a sufficiently completed Part 1 experiment as the reproduction target',
                    True,complete_source,status='NOT_EVALUATED',error_type='no_completed_reproduction_target',severity='major')
        recalled=result.get('recalled') or {};restored=result.get('restored') or {};saved=(source or {}).get('memory_saved') or {}
        verified=bool(recalled and restored and saved and
                      recalled.get('run')==restored.get('run')==saved.get('run') and
                      recalled.get('experiment_id')==restored.get('experiment_id')==(source or {}).get('experiment_id') and
                      action('recall_latest_experiment') and action('restore_experiment_configuration'))
        reproduction['verified_memory_utilization']=verified
        reproduction['memory_evidence']=dict(recalled=recalled,restored=restored,source_saved_run=saved.get('run'))
        memory_row=log.add('reproduction/verified_memory','reproduction_fidelity','Correct persistent record was read, restored and linked to the source experiment',
                          True,verified,error_type='memory_retrieval_or_utilization_failure',severity='major')
        memory_row['facet']='memory_utilization'
        if result.get('resource_memory_enabled'):
            from .virtual_resources import reproduction_checks
            resources=reproduction_checks(source or {},result)
            log.add('reproduction/fresh_resources','reproduction_fidelity','Previously used resources were acknowledged and replaced',
                    True,resources['complete'],error_type='resource_reproduction_failure',severity='major')
            reproduction['fresh_virtual_resources']=resources
            if reproduction['status']=='PASS' and not resources['complete']:reproduction['status']='FAIL'
    summary=log.summary();substantive=any(r['status']=='FAIL' and r['category'] in ('scientific_accuracy','procedural_accuracy') for r in log.records)
    if infra['verified_external'] and not substantive:status='INCONCLUSIVE'
    elif any(r['status']=='FAIL' for r in log.records):status='FAIL'
    elif any(r['status']=='NOT_EVALUATED' and r['mandatory'] for r in log.records):status='FAIL'
    else:status='PASS_WITH_WARNINGS' if summary['overall']['warnings'] else 'PASS'
    if infra['verified_external']:
        for category in ('execution_success',):summary['categories'][category]['status']='INCONCLUSIVE'
    for row in log.records:
        row['file_path']=str(folder/(row.get('evidence_artifact') or 'results.json'))
    performance={**context,'updated_result':status,
                 **{c:summary['categories'][c]['status'] for c in CATEGORIES},
                 'verified_memory_utilization':reproduction['verified_memory_utilization']}
    metrics=result.get('metrics') or {}
    for field in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','returned_model_turns',
                  'provider_api_requests','total_agent_loop_seconds','model_invocation_seconds','estimated_api_cost'):
        performance[field]=metrics.get(field)
    for field,name in [('skill_retrieval_calls','read_skill'),('memory_read_calls','recall_latest_experiment'),
                       ('memory_write_calls','save_completed_experiment'),('protocol_generation_attempts','generate_protocol'),('simulation_attempts','simulate_protocol')]:
        performance[field]=sum(c['name']==name for c in result.get('tool_calls',[]))
    performance.update(tool_calls=len(result.get('tool_calls',[])),recovered_errors=len(recoveries),
                       unrecovered_errors=sum(not e['recovered'] for e in errors),
                       validation_errors=sum(c['name'] in ('set_experiment_plan','validate_current_configuration') and not c.get('ok') for c in result.get('tool_calls',[])),
                       simulation_seconds=sum(c['seconds'] for c in result.get('tool_calls',[]) if c['name']=='simulate_protocol' and c.get('seconds') is not None))
    performance['infrastructure_failures']=int(infra['verified_external']) if 'infrastructure_failures' in result else None
    performance['recorded_infrastructure_diagnostic_count']=len(result['infrastructure_failures']) if 'infrastructure_failures' in result else None
    performance['total_llm_calls']=metrics.get('provider_api_requests')
    performance['total_runtime_seconds']=metrics.get('total_agent_loop_seconds')
    performance['llm_request_seconds']=metrics.get('model_invocation_seconds')
    performance['reproduction_fidelity']=reproduction['status']
    if any(c['name']=='simulate_protocol' and c.get('seconds') is None for c in result.get('tool_calls',[])):
        performance['simulation_seconds']=None
    return dict(status=status,context=context,summary=summary,checks=log.records,performance=performance,
                reproduction=reproduction,infrastructure=infra,errors=errors,recoveries=recoveries,decisions=decisions,
                candidate_origin=origin,limitations=limitations,
                attribution=infra['attribution'] or ('missing_evidence' if any(r['status']=='NOT_EVALUATED' and r['mandatory'] for r in log.records) else 'assessed_agent_behavior'))


def naming_audit(result,events):
    labels={}
    for event in events:
        if event['type']!='model_response':continue
        for call in event.get('tool_calls') or []:
            value=(call.get('args') or {}).get('plan')
            try:plan=json.loads(value) if isinstance(value,str) else value
            except (ValueError,TypeError):continue
            if not isinstance(plan,dict):continue
            for row in plan.get('dilutions',[]):
                label=row.get('sample_id')
                if label:
                    prior=[e for e in events if e['event_id']<event['event_id'] and e['type'] in ('system_prompt','user_prompt','tool_result','tool_call')]
                    mentions=[dict(event_id=e['event_id'],type=e['type']) for e in prior if label in json.dumps(e)]
                    public=[]
                    for e in events:
                        content=e.get('content')
                        if e['type']=='model_response' and isinstance(content,str):
                            public.extend(dict(event_id=e['event_id'],statement=sentence.strip())
                                          for sentence in re.split(r'(?<=[.!?])\s+|\n',content)
                                          if label in sentence and re.search(r'\b(?:nam|label|identif)\w*\b',sentence,re.I))
                    reasons=[r for r in public if re.search(r'\b(?:because|so that|for clarity|to distinguish|for traceability)\b',r['statement'],re.I)]
                    labels.setdefault(label,dict(label=label,first_model_event_id=event['event_id'],first_model_turn=event.get('turn'),
                        well=row.get('well'),stock=row.get('stock'),first_use='public model tool-call argument',
                        literal_identifier_in_scientist_message=any(e['type']=='user_prompt' and label in json.dumps(e) for e in prior),
                        present_in_prior_prompt_or_tool_text=bool(mentions),prior_literal_mentions=mentions,
                        public_naming_statements=public,explicit_naming_rationale=reasons or 'NOT RECORDED',
                        evidence_scope='Literal public prompts, retrieved/tool text, emitted messages and tool arguments. No hidden reasoning inferred.'))
                    labels[label].setdefault('model_plan_events',[]).append(dict(event_id=event['event_id'],turn=event.get('turn'),well=row.get('well')))
    return list(labels.values())


def evaluate_collection(root,*,policy_path=None,output=None):
    root=Path(root).resolve();manifest=read(root/'experiment_manifest.json');tolerances,policy=load_policy(policy_path)
    suffix=('-'+hashlib.sha256(json.dumps(policy,sort_keys=True).encode()).hexdigest()[:10]) if policy_path else ''
    out=Path(output).resolve() if output else root/'evaluation'/(VERSION+suffix)
    if out==root or (out.exists() and out.name!=VERSION+suffix and any((out/name).exists() for name in ('results.json','experiment_manifest.json','protocol.py','config.yaml'))):
        raise ValueError('Evaluation output must be a separate derived-report directory, not an original evidence directory')
    out.mkdir(parents=True,exist_ok=True)
    originals={};all_checks=[];parts=[];changes=[];errors=[];recoveries=[];decisions=[];names=[]
    def remember(path):
        if path.is_file():originals[str(path)]=digest_file(path)
    remember(root/'experiment_manifest.json')
    base_path=root/'provenance/starting_config.yaml'
    if not base_path.exists():base_path=root/'starting_config.yaml'
    if not base_path.exists():
        source=root/'provenance/source/configs/workflows/defaults/ai_agent_dilution_print_demo.yaml'
        if source.exists():base_path=source
    if not base_path.exists():
        # Historic named-recipe collections keep their starting config in the
        # first session specification. Only an existing local artifact is used.
        spec=next(root.rglob('session_spec.json'),None)
        if spec:
            value=read(spec).get('starting_config')
            candidate=Path(value) if value else None
            if candidate and candidate.exists():base_path=candidate
    if not base_path.exists():raise ValueError(f'Authoritative starting configuration missing: {root}')
    remember(base_path);base=yaml.safe_load(base_path.read_text(encoding='utf-8'))
    comparisons=list(root.glob('experiment_*/*/trial_*/comparison.json')) or list(root.glob('*/trial_*/comparison.json'))
    result_paths=list(root.glob('experiment_*/*/trial_*/*/results.json')) or list(root.glob('*/trial_*/*/results.json'))
    # Some old worker failures have results without a completed comparison file.
    trials=sorted({p.parent.parent for p in result_paths})
    for trial in trials:
        comparison_path=trial/'comparison.json';remember(comparison_path)
        old=read(comparison_path) if comparison_path.exists() else {}
        experiment=trial.parent.parent.name.removeprefix('experiment_') if trial.parent.parent.name.startswith('experiment_') else 'standardized'
        expected=expected_configuration(base,manifest,experiment)
        request=(manifest.get('scientist_requests') or {}).get(experiment,'')
        source=None
        for part,folder_name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
            folder=trial/folder_name;path=folder/'results.json'
            if not path.exists():continue
            result=read(path)
            context=dict(run_id=manifest.get('run_id',root.name),experiment=experiment,model=result.get('model') or manifest.get('model'),
                         condition=result.get('condition',trial.parent.name),trial=result.get('trial',1),part=part,
                         session_id=result.get('session_id'),evaluator_version=VERSION)
            for name in ('results.json','events.jsonl','config.yaml','protocol.py','simulation.log','session_spec.json'):remember(folder/name)
            review=evaluate_part(result,folder,base,expected,request,context,tolerances,source)
            parts.append(review);all_checks.extend(review['checks']);errors.extend(review['errors']);recoveries.extend(review['recoveries']);decisions.extend(review['decisions'])
            names.extend([{**context,**entry} for entry in naming_audit(result,events_for(folder))])
            original=(old.get('primary_benchmark') or {}).get(f'part{part}',{}).get('status')
            original_science=(old.get('scientific_correctness') or {}).get(f'part{part}')
            original_scope='primary_benchmark' if original is not None else 'No original per-part overall verdict; trial/science fields preserved separately'
            if original is None:original='NOT_EVALUATED'
            failures=[r for r in review['checks'] if r['status']=='FAIL']
            accepted=[r for r in review['checks'] if r.get('variation_type')]
            reason='; '.join(f"{r['error_type']}: {r['check_id']}" for r in failures[:8])
            if not failures and accepted:reason='Scientific/operational requirements satisfied; equivalent labels/representations accepted.'
            if review['infrastructure']['attribution']:reason+=' '+review['infrastructure'].get('explanation','')
            changes.append({**context,'original_result':original,'updated_result':review['status'],
                            'original_result_scope':original_scope,'original_trial_complete_success':old.get('complete_success'),
                            'original_scientific_result':original_science,
                            'scientific_accuracy':review['summary']['categories']['scientific_accuracy']['status'],
                            'procedural_accuracy':review['summary']['categories']['procedural_accuracy']['status'],
                            'execution_success':review['summary']['categories']['execution_success']['status'],
                            'reproduction_fidelity':review['reproduction']['status'],
                            'verified_memory_utilization':review['reproduction']['verified_memory_utilization'],
                            'reason_for_change':reason,'evidence_artifact':str(path),'attribution':review['attribution']})
            if part==1:source=result
    observed={(r['experiment'],r['condition'],r['trial'],r['part']) for r in changes}
    experiments=manifest.get('experiments') or sorted({r['experiment'] for r in changes})
    conditions=list(manifest.get('conditions') or [])
    for experiment in experiments:
        for condition in conditions:
            for trial in range(1,int(manifest.get('trials_per_experiment_condition') or manifest.get('trials_per_condition') or 1)+1):
                for part in (1,2):
                    if (experiment,condition,trial,part) not in observed:
                        folder=root/(f'experiment_{experiment}' if experiment!='standardized' else '')/condition/f'trial_{trial:03d}'/('part1_initial_experiment' if part==1 else 'part2_recalled_experiment')
                        attempted=any((folder/name).exists() for name in ('events.jsonl','session_spec.json','worker_stdout.log','conversation.txt'))
                        status='NOT_ATTEMPTED';reason='No session was collected; missing observations are not model failures.'
                        if attempted:
                            events=events_for(folder)
                            exceptions=[e for e in events if e['type'] in ('model_exception','session_exception','infrastructure_failure')]
                            partial=dict(errors=[str(e.get('error') or e) for e in exceptions],
                                         infrastructure_failures=exceptions if (folder/'network_diagnostics.jsonl').exists() else [])
                            infra=infrastructure_assessment(partial,events)
                            status='INCONCLUSIVE' if infra['verified_external'] else 'FAIL'
                            reason='Session was attempted but final results.json is missing; scientific/procedural assessment NOT_EVALUATED. '+infra.get('explanation','')
                            for name in ('events.jsonl','session_spec.json','network_diagnostics.jsonl','conversation.txt'):remember(folder/name)
                            context=dict(run_id=manifest.get('run_id',root.name),experiment=experiment,model=manifest.get('model'),condition=condition,trial=trial,part=part)
                            log=CheckLog(tolerances,context)
                            log.add('execution/final_results','execution_success','Retain completed session outcome',True,None,status='NOT_EVALUATED',error_type='missing_final_result',evidence='results.json')
                            all_checks.extend(log.records)
                            e,r,d=behavior_records(partial,events,context);errors.extend(e);recoveries.extend(r);decisions.extend(d)
                        changes.append(dict(run_id=manifest.get('run_id',root.name),experiment=experiment,model=manifest.get('model'),condition=condition,
                                            trial=trial,part=part,original_result='NOT_EVALUATED' if attempted else 'NOT RUN',updated_result=status,
                                            scientific_accuracy='NOT_EVALUATED' if attempted else 'NOT_ATTEMPTED',reason_for_change=reason))
    for path,expected_hash in originals.items():
        if digest_file(path)!=expected_hash:raise RuntimeError('Original evidence changed during read-only evaluation: '+path)
    write_json(out/'evaluator_metadata.json',dict(version=VERSION,policy=policy,source_collection=str(root),input_sha256=originals,
                                                 evaluator_source_sha256={p.name:digest_file(p) for p in Path(__file__).parent.glob('evaluation_*.py')},
                                                 original_artifacts_unchanged=True,agent_runs=0,llm_calls=0,protocol_executions=0,
                                                 scoring_scope='Deterministic saved evidence; no agent or source artifact modified'))
    write_csv(out/'evaluation_checks.csv',all_checks)
    write_csv(out/'scientific_deviations.csv',[r for r in all_checks if r['category']=='scientific_accuracy' and r['status']=='FAIL'])
    write_csv(out/'procedural_deviations.csv',[r for r in all_checks if r['category']=='procedural_accuracy' and r['status']=='FAIL'])
    write_csv(out/'accepted_variations.csv',[r for r in all_checks if r.get('variation_type')])
    write_csv(out/'performance_metrics.csv',[r['performance'] for r in parts])
    write_csv(out/'original_vs_updated.csv',changes)
    write_jsonl(out/'agent_errors.jsonl',errors);write_jsonl(out/'recovery_log.jsonl',recoveries);write_jsonl(out/'agent_decisions.jsonl',decisions)
    write_json(out/'reproduction_report.json',[dict(context=r['context'],**r['reproduction']) for r in parts if r['context']['part']==2])
    write_json(out/'naming_decisions.json',names)
    summary=dict(evaluator_version=VERSION,source_collection=str(root),observed_sessions=len(parts),
                 planned_cells=len(changes),statuses={status:sum(r['updated_result']==status for r in changes) for status in ('PASS','PASS_WITH_WARNINGS','FAIL','INCONCLUSIVE','NOT_ATTEMPTED')},
                 comparisons=changes,parts=[{k:v for k,v in r.items() if k not in ('checks','errors','recoveries','decisions')} for r in parts])
    write_json(out/'evaluation_summary.json',summary)
    lines=['# Independent scientific and operational evaluation','',f'Evaluator: `{VERSION}`. Original artifacts preserved. No agent, model or protocol rerun.','',
           '| Model | Experiment | Condition | Part | Original | Updated | Science | Procedure | Execution | Reproduction |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for row in changes:
        lines.append('| '+' | '.join(str(row.get(k,'—')) for k in ('model','experiment','condition','part','original_result','updated_result','scientific_accuracy','procedural_accuracy','execution_success','reproduction_fidelity'))+' |')
    lines+=['','## Exact deviations','']
    for row in all_checks:
        if row['status'] in ('FAIL','NOT_EVALUATED'):
            lines.append(f"- {row['condition']} P{row['part']} **{row['check_id']}** ({row['status']}, {row['error_type']}): expected `{str(row['expected'])[:160]}`, actual `{str(row['actual'])[:160]}`. Evidence: `{row['file_path']}`.")
    lines+=['','## Interpretation','',
            'Atomic check percentages are secondary diagnostics, not independent trial accuracy or a weighted scientific score. Any substantive mandatory error remains a failure. Informational accepted variations and recovered errors do not lower the scientific result.',
            'Reproduction compares Part 2 against the actual completed Part 1; scientific accuracy compares each part against the original specification. Memory retrieval and utilization are reported separately.',
            'Trace evidence covers recorded programmed operations, not chemical yield, particle morphology or measured physical outcomes. Unverified evidence is explicitly NOT_EVALUATED, never silently passed.',
            'A label difference is not a reagent difference. Chemical/source/composition and downstream destination relationships determine sample equivalence.',
            'The recorded naming rationale is NOT RECORDED unless explicit public text establishes it; no hidden chain of thought is accessed.','']
    (out/'evaluation_report.md').write_text('\n'.join(lines),encoding='utf-8')
    return summary
