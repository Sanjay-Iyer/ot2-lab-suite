"""Synthetic trace tests; no autonomous LLM/robot/network invocation."""
from __future__ import annotations
import copy
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from src.agents.dye_demo.component_ablation import performance as perf,performance_reporting as reporting,modular_evaluation as study
from src.agents.dye_demo.component_ablation.performance_usage import normalized_usage,aggregate_usage
from src.agents.dye_demo.component_ablation.skill_library import component_hashes,retrieve
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS,write_json,normalize,digest
from src.agents.dye_demo.model import load_config,DEFAULT_CONFIG,REPO


def instrument():return load_config(REPO/study.INSTRUMENT)


def plan_for(target):
    plan={'independent':True,'samples':[dict(factor=f,well=w,paper_position=p,preparation_volume_ul=target['preparation_volume_ul'],
        stock_ul=target['preparation_volume_ul']/f,water_ul=target['preparation_volume_ul']-target['preparation_volume_ul']/f,
        droplet_volume_ul=target['droplet_volume_ul']) for f,w,p in zip(target.get('factors',[]),target.get('wells',[]),target.get('paper_positions',[]))]}
    if target.get('factors'):plan.update(drops_per_position=target['drops_per_position'],replicates=target['replicates'])
    if target.get('stock'):plan['stock']={'synthesis':'synthesis_product','nanoparticles':'gold nanoparticle stock'}[target['stock']]
    if target.get('synthesis'):plan['synthesis']=copy.deepcopy(target['synthesis'])
    return plan


def make_session(folder: Path,*,request='B',condition='01_control',part=1,corrected=False,wrong=False,
                 no_protocol=False,no_memory=False,missing_usage=False,infrastructure=False,source=None,duplicate_sim=False):
    """Hand-authored mock evidence, explicitly labelled; not generated LLM results."""
    folder.mkdir(parents=True,exist_ok=True);target=study.load_fixtures()[1][request];base=instrument()
    config=study.expected_configuration(base,target).config;bad=copy.deepcopy(target)
    if bad.get('factors'):bad['factors'][0]*=2
    else:bad['synthesis']['temperature_c']+=10
    wrong_config=study.expected_configuration(base,bad).config
    identity=folder.relative_to(folder.parents[3]).as_posix();events=[];elapsed=0.0;turn=0;calls=[]
    def emit(kind,step=1,**data):
        nonlocal elapsed
        elapsed+=step
        event=dict(event_id=len(events)+1,session_id=identity,type=kind,elapsed_seconds=elapsed,
            timestamp=(datetime(2026,11,30,12,tzinfo=timezone.utc)+timedelta(seconds=elapsed)).isoformat(),**data)
        events.append(event);return event
    names=['read_skill','calculate_dilution_volumes','set_experiment_plan','validate_current_configuration','generate_protocol','simulate_protocol','save_completed_experiment','recall_latest_experiment','restore_experiment_configuration']
    emit('session_started');emit('tools_bound',names=names);emit('model_initialization_completed',seconds=.2)
    def response(tool=None,args=None):
        nonlocal turn
        turn+=1;emit('model_request',turn=turn,attempt=1,message_count=2)
        sdk={'input_tokens':10,'output_tokens':5,'total_tokens':17,'input_token_details':{'cache_read':2}}
        raw={'prompt_token_count':10,'candidates_token_count':5,'thoughts_token_count':2,'total_token_count':17,'cached_content_token_count':2,'tool_use_prompt_token_count':0}
        if missing_usage:raw.pop('thoughts_token_count');raw.pop('cached_content_token_count');sdk['input_token_details']={}
        usage=normalized_usage(SimpleNamespace(usage_metadata=sdk,response_metadata={'usage_metadata':raw,'finish_reason':'STOP'}))
        return emit('model_response',step=2,turn=turn,attempt=1,seconds=2,content='OFFLINE SYNTHETIC RESPONSE',
            tool_calls=[dict(name=tool,args=args or {},id=f'call-{turn}')] if tool else [],usage=usage,response_metadata={'usage_metadata':raw})
    def action(name,args,result,checkpoint=None,seconds=.1):
        response(name,args);emit('tool_request',tool=name,arguments=args,model_turn=turn,model_invocation=turn,available=True)
        if checkpoint is not None:emit('configuration_checkpoint',configuration=checkpoint,tool=name,arguments_sha256=digest(args))
        ok=not result.get('error')
        e=emit('tool_result',name=name,arguments=args,result=result,seconds=seconds,ok=ok,model_turn=turn,model_invocation=turn)
        calls.append(dict(name=name,arguments=args,result=result,seconds=seconds,ok=ok));return e
    if infrastructure:
        emit('model_request',turn=1,attempt=1,message_count=2)
        emit('model_exception',turn=1,attempt=1,seconds=2,error='TransportError: getaddrinfo failed',error_origin='infrastructure')
        final='';parsed=None;errors=['TransportError: getaddrinfo failed'];primary={'status':'INCONCLUSIVE','reasons':['infrastructure']}
        memory=None;sim=None;generated=False
    else:
        if part==2 and source:
            record=dict(found=True,run=1,experiment_id=source['experiment_id'])
            action('recall_latest_experiment',{},record)
            action('restore_experiment_configuration',{'run_number':1},{**record,'restored':True},checkpoint=config)
        else:
            action('read_skill',{'name':'nanodrop'},retrieve('nanodrop'))
            if corrected or wrong:action('set_experiment_plan',{'plan':json.dumps(plan_for(bad))},{'valid':True},checkpoint=wrong_config)
            if not wrong:action('set_experiment_plan',{'plan':json.dumps(plan_for(target))},{'valid':True},checkpoint=config)
        if wrong:config=wrong_config
        action('validate_current_configuration',{},dict(valid=True))
        if not no_protocol:
            protocol_hash=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
            action('generate_protocol',{},dict(generated=True,protocol_sha256=protocol_hash))
            action('simulate_protocol',{},dict(passed=True,simulation_id=identity,protocol_sha256=protocol_hash))
            if duplicate_sim:action('simulate_protocol',{},dict(passed=True,simulation_id=identity+'again',protocol_sha256=protocol_hash))
            sim={'ok':True};generated=True
            if not no_memory:
                action('save_completed_experiment',{},dict(saved=True,run=part));memory={'run':part}
            else:memory=None
        else:memory=None;sim=None;generated=False;protocol_hash=None
        response();final='OFFLINE SYNTHETIC FINAL';parsed={'status':'completed','summary':final};errors=[]
        primary={'status':'FAIL' if wrong or no_protocol else 'PASS','reasons':[]}
    emit('final_response',content=final,parsed=parsed);emit('session_completed')
    (folder/'events.jsonl').write_text('\n'.join(json.dumps(e,ensure_ascii=False) for e in events)+'\n',encoding='utf-8')
    usage=[e['usage'] for e in events if e['type']=='model_response'];metrics=aggregate_usage(usage)
    metrics.update(provider_api_requests=sum(e['type']=='model_request' for e in events),returned_model_turns=len(usage),api_retries=0,initialization_retries=0,
        request_pacing_seconds=0,retry_wait_seconds=0,network_diagnostics_seconds=0,infrastructure_retry_pacing_seconds=0,
        infrastructure_recovery_seconds=2 if infrastructure else 0,infrastructure_failed_invocation_seconds=2 if infrastructure else 0,
        infrastructure_failed_initialization_seconds=0,model_initialization_seconds=.2,
        model_invocation_seconds=2*(len(usage)+int(infrastructure)),total_agent_loop_seconds=elapsed,
        agent_loop_excluding_infrastructure_and_pacing_seconds=elapsed-(2 if infrastructure else 0))
    evaluation=dict(checks={'scientific_correctness':not wrong if not infrastructure else None},errors=[],plan_valid=not wrong,yaml_rebuild_matches_protocol=True,
        independent_simulation={'ok':True} if generated else None,execution_seconds=.1,appropriate_abstention=no_protocol or infrastructure,
        reporting={'accurate_observable_execution_claims':True,'manual_review_required':False})
    result=dict(session_id=identity,experiment_id=identity,trial_id=f'offline/{request}/{condition}/trial_001',condition=condition,part=part,
        trial=1,components=dict(CONDITIONS[condition]),configuration=config,metrics=metrics,tool_calls=calls,errors=errors,error_origin='infrastructure' if infrastructure else None,
        final_response=final,parsed_final_response=parsed,memory_saved=memory,plan_set=not infrastructure and part==1,agent_generated_protocol=generated,agent_simulation=sim,
        protocol_sha256=locals().get('protocol_hash'),simulation_id=identity if sim else None,available_skills=list(retrieve('nanodrop')['modules']),
        evaluation=evaluation,component_hashes=component_hashes(),worker_process_seconds=elapsed+1,
        provider='OFFLINE SYNTHETIC',model='NO MODEL INVOKED',generation_settings={'temperature':0})
    summary=perf.analyze_session(result,target,base,folder,request_id=request,primary=primary,source_result=source)
    write_json(folder/'results.json',result)
    return result,summary,primary,events


def test_provider_usage_cache_thoughts_and_raw_metadata_do_not_double_count():
    reply=SimpleNamespace(usage_metadata={'input_tokens':100,'output_tokens':15,'total_tokens':118},
        response_metadata={'usage_metadata':dict(promptTokenCount=100,candidatesTokenCount=10,thoughtsTokenCount=5,totalTokenCount=118,cachedContentTokenCount=20,toolUsePromptTokenCount=3)})
    value=normalized_usage(reply)
    assert value['input_tokens']==100 and value['output_tokens']==10 and value['reasoning_tokens']==5
    assert value['uncached_tokens']==80 and value['total_tokens']==118 and value['reported_total_minus_known_categories']==0
    assert value['raw_provider_usage']==reply.response_metadata['usage_metadata'] and value['raw_sdk_usage']==reply.usage_metadata
    assert aggregate_usage([value,value])['total_tokens']==236


def test_missing_reasoning_is_not_inferred_from_total_and_unknown_is_not_zero():
    value=normalized_usage(SimpleNamespace(usage_metadata={'input_tokens':10,'output_tokens':5,'total_tokens':20},response_metadata={}))
    assert value['reasoning_tokens'] is None and value['uncached_tokens'] is None
    assert aggregate_usage([value])['reasoning_tokens'] is None
    assert aggregate_usage([])['total_tokens'] is None


@pytest.mark.parametrize('scenario',['immediate','correction','wrong_simulated','never_correct','no_protocol','no_memory','missing_tokens','infrastructure'])
def test_decisions_milestones_and_incomplete_outcomes(tmp_path,scenario):
    kwargs=dict(corrected=scenario=='correction',wrong=scenario in ('wrong_simulated','never_correct'),no_protocol=scenario in ('no_protocol','never_correct'),
        no_memory=scenario=='no_memory',missing_usage=scenario=='missing_tokens',infrastructure=scenario=='infrastructure')
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,summary,primary,events=make_session(folder,**kwargs)
    data=reporting.read_json(folder/'performance_metrics.json');milestones={r['milestone']:r for r in data['milestones']}
    assert summary['decision_coverage']<=1 and summary['first_assessable']<=summary['applicable_categories']
    assert summary['llm_invocations']==sum(e['type']=='model_request' for e in events)
    assert summary['tool_calls']==sum(e['type']=='tool_result' for e in events)
    if scenario=='correction':
        assert summary['first_attempt_complete_plan_accuracy'] is False and summary['unique_incorrect_decisions']>0
        assert summary['corrected_decision_categories']>0 and milestones['correct_complete_plan']['status']=='REACHED'
        errors=reporting.read_csv(folder/'error_corrections.csv');assert any(e.get('corrected') for e in errors)
    if scenario in ('wrong_simulated','never_correct'):
        assert summary['first_attempt_complete_plan_accuracy'] is False
        assert milestones['correct_complete_plan']['status']=='NOT REACHED' and milestones['correct_complete_plan']['elapsed_seconds'] is None
    if scenario=='no_memory':
        assert primary['status']=='PASS' and summary['memory_persisted'] is False
        assert milestones['final_task_completion']['status']=='NOT REACHED'
    if scenario=='missing_tokens':assert summary['reasoning_tokens'] is None
    if scenario=='infrastructure':
        assert primary['status']=='INCONCLUSIVE' and summary['returned_responses']==0
        errors=reporting.read_csv(folder/'error_corrections.csv');assert not any(e.get('corrected') is True for e in errors)
    for file in ('performance_metrics.json','performance_summary.md','llm_invocations.csv','tool_invocations.csv','decision_trace.csv','decision_trace.jsonl',
                 'decision_milestones.csv','error_corrections.csv','workflow_trace.md','skill_usage.json','timing_breakdown.json'):
        assert (folder/file).is_file()


def test_factor_to_well_swap_is_not_correct_plan_and_factors_are_exact():
    target=study.load_fixtures()[1]['B'];plan=plan_for(target);plan['samples'][0]['well'],plan['samples'][1]['well']=plan['samples'][1]['well'],plan['samples'][0]['well']
    got,_,_=perf.plan_values(json.dumps(plan),True,instrument());expected=perf.target_values(target,instrument())
    assert not all(perf.equal(value,expected[key]) for key,value in got.items())
    assert not perf.equal(got['dilution_wells'],expected['dilution_wells'])
    assert not perf.equal(4.001,4)
    assert perf.equal({'stock_ul':9.375},{'stock_ul':9.38})


def test_repeated_successful_simulations_do_not_delay_first_scientific_milestone(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,summary,primary,events=make_session(folder,duplicate_sim=True)
    milestones={r['milestone']:r for r in reporting.read_json(folder/'performance_metrics.json')['milestones']}
    first=next(e for e in events if e['type']=='tool_result' and e['name']=='simulate_protocol')
    assert milestones['scientific_execution_complete']['event_id']==first['event_id']
    assert milestones['scientific_execution_complete']['total_tokens']<result['metrics']['total_tokens']


def test_coverage_prevents_early_termination_appearing_complete(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    _,full,_,_=make_session(folder)
    folder2=tmp_path/'experiment_B/04_without_tools/trial_001/part1_initial_experiment'
    _,partial,primary,_=make_session(folder2,no_protocol=True,condition='04_without_tools')
    assert primary['status']=='FAIL' and partial['decision_coverage']<full['decision_coverage']


def test_faster_successful_ablation_is_preserved_and_zero_reference_percent_unknown():
    rows=[dict(request_id='A',condition='01_control',part=1,trial_id='offline/A/01_control/trial_001',primary_outcome='PASS',llm_invocations=8,reasoning_tokens=0),
          dict(request_id='A',condition='02_without_schema',part=1,trial_id='offline/A/02_without_schema/trial_001',primary_outcome='PASS',llm_invocations=6,reasoning_tokens=0)]
    compared=reporting.relative_comparisons(rows)
    calls=next(r for r in compared if r['metric']=='llm_invocations')
    assert calls['absolute_difference']==-2 and calls['percentage_difference']==-25 and calls['comparison_scope']=='BOTH SUCCESSFUL'
    assert next(r for r in compared if r['metric']=='reasoning_tokens')['percentage_difference'] is None


def test_control_relative_matching_uses_request_part_and_replicate():
    rows=[dict(request_id='A',condition='01_control',part=1,trial_id='x/trial_001',primary_outcome='PASS',llm_invocations=8),
          dict(request_id='B',condition='01_control',part=1,trial_id='x/trial_001',primary_outcome='PASS',llm_invocations=20),
          dict(request_id='B',condition='03_without_skills',part=1,trial_id='y/trial_001',primary_outcome='PASS',llm_invocations=10)]
    row=next(r for r in reporting.relative_comparisons(rows) if r['metric']=='llm_invocations')
    assert row['control']==20 and row['percentage_difference']==-50


def reanalyze(folder,result,primary,events,source=None):
    (folder/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events)+'\n',encoding='utf-8')
    return perf.analyze_session(result,study.load_fixtures()[1]['B'],instrument(),folder,request_id='B',primary=primary,source_result=source)


def test_two_plan_calls_in_one_response_match_their_own_configuration(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder,corrected=True)
    responses=[e for e in events if e['type']=='model_response' and any(c['name']=='set_experiment_plan' for c in e['tool_calls'])]
    first,second=responses;first['tool_calls']+=second['tool_calls']
    removed={second['event_id'],next(e['event_id'] for e in events if e['type']=='model_request' and e['turn']==second['turn'])}
    events=[e for e in events if e['event_id'] not in removed]
    reanalyze(folder,result,primary,events)
    representations=reporting.read_json(folder/'performance_metrics.json')['schema_analysis']
    assert len(representations)==2
    assert [r['scientific_values_correct'] for r in representations]==[False,True]
    assert all(r['accepted_by_interface'] and r['decoded_values_preserved_in_committed_configuration'] for r in representations)


def test_exhausted_format_recovery_is_not_a_successful_correction(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    events.append(dict(event_id=events[-1]['event_id']+1,type='format_recovery',timestamp=events[-1]['timestamp'],elapsed_seconds=events[-1]['elapsed_seconds'],error='Invalid JSON'))
    result.update(errors=['Format recovery exhausted'],parsed_final_response=None,final_response='')
    reanalyze(folder,result,primary,events)
    errors=reporting.read_csv(folder/'error_corrections.csv')
    assert next(e for e in errors if e['error_category']=='format_recovery')['corrected'] is False


def test_cumulative_infrastructure_includes_init_diagnostic_failure_and_retry_pacing(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    first=next(e for e in events if e['type']=='model_request')
    extra=[dict(type='model_initialization_exception',attempt=1,seconds=2,error_origin='infrastructure',error='DNS failure'),
        dict(type='network_diagnostics_failed',duration_seconds=3),dict(type='initialization_retry_completed',actual_seconds=4),
        dict(type='request_pacing_completed',actual_seconds=5)]
    index=events.index(first);events[index:index]=extra
    first['attempt']=2
    next(e for e in events if e['type']=='model_response')['attempt']=2
    for i,event in enumerate(events,1):
        event.update(event_id=i,timestamp=f'2026-11-30T12:00:{i:02d}+00:00',elapsed_seconds=float(i))
    reanalyze(folder,result,primary,events)
    milestones=reporting.read_json(folder/'performance_metrics.json')['milestones']
    plan=next(r for r in milestones if r['milestone']=='correct_complete_plan')
    assert plan['infrastructure_seconds']==14 and plan['pacing_seconds']==5


def test_final_proposal_is_observable_but_not_a_tool_submission(tmp_path):
    folder=tmp_path/'experiment_B/04_without_tools/trial_001/part1_initial_experiment'
    result,_,_,events=make_session(folder,no_protocol=True,condition='04_without_tools')
    response=next(e for e in reversed(events) if e['type']=='model_response')
    response['content']=json.dumps(dict(status='partial',summary='Execution unavailable',proposed_plan=plan_for(study.load_fixtures()[1]['B'])))
    events=[e for e in events if not (e['type'] in ('configuration_checkpoint','tool_request','tool_result') or e['type']=='model_response' and e['tool_calls'])]
    result['evaluation']['checks']['scientific_correctness']=None
    summary=reanalyze(folder,result,{'status':'FAIL'},events)
    assert summary['first_attempt_complete_plan_accuracy'] is True and summary['plan_submissions']==0
    data=reporting.read_json(folder/'performance_metrics.json')
    assert next(r for r in data['milestones'] if r['milestone']=='correct_complete_plan')['status']=='REACHED'
    assert next(r for r in data['milestones'] if r['milestone']=='correct_committed_configuration')['status']=='NOT REACHED'


def test_reporting_unknown_stays_unknown_and_false_claim_blocks_full_completion(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    result['evaluation']['reporting']['accurate_observable_execution_claims']=None
    summary=reanalyze(folder,result,primary,events)
    assert summary['unsupported_execution_claims'] is None
    result['evaluation']['reporting']['accurate_observable_execution_claims']=False
    reanalyze(folder,result,primary,events)
    assert next(r for r in reporting.read_json(folder/'performance_metrics.json')['milestones'] if r['milestone']=='final_task_completion')['status']=='NOT REACHED'


@pytest.mark.parametrize('factors',[None,3,'4,8'])
def test_invalid_native_calculator_arguments_do_not_crash_analysis(tmp_path,factors):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    response=next(e for e in events if e['type']=='model_response')
    response['tool_calls']=[dict(name='calculate_dilution_volumes',args={'factors':factors,'total_volume_ul':120})]
    event=next(e for e in events if e['type']=='tool_result')
    event.update(name='calculate_dilution_volumes',arguments={'factors':factors,'total_volume_ul':120},result={'error':'Invalid arguments'},ok=False)
    reanalyze(folder,result,primary,events)
    trace=reporting.read_csv(folder/'decision_trace.csv')
    assert next(r for r in trace if r['category']=='dilution_factors')['assessment']=='INCOMPLETE'


def test_unfinished_request_is_logged_with_unknown_response_usage(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    events.append(dict(event_id=events[-1]['event_id']+1,type='model_request',turn=99,attempt=1,
        timestamp=events[-1]['timestamp'],elapsed_seconds=events[-1]['elapsed_seconds']))
    summary=reanalyze(folder,result,primary,events)
    row=reporting.read_csv(folder/'llm_invocations.csv')[-1]
    assert row['status']=='NO OBSERVED RESPONSE' and row['total_tokens'] is None
    assert summary['llm_invocations']==summary['returned_responses']+1


def test_failed_repeat_simulation_invalidates_current_save_prerequisite():
    calls=[dict(tool=name,success=ok,result_event_id=i) for i,(name,ok) in enumerate(
        [('generate_protocol',True),('simulate_protocol',True),('simulate_protocol',False),('save_completed_experiment',False)],1)]
    workflow=perf.workflow_analysis(calls,[],1)
    assert workflow['prerequisite_violations']==[dict(event_id=4,tool='save_completed_experiment',missing_prerequisites=['successful current simulation'],tool_succeeded=False)]


def test_artifact_reached_without_event_time_is_unavailable(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    events=[e for e in events if e['type']!='configuration_checkpoint' and not (e['type']=='model_response' and any(c['name']=='set_experiment_plan' for c in e['tool_calls']))]
    reanalyze(folder,result,primary,events)
    assert next(r for r in reporting.read_json(folder/'performance_metrics.json')['milestones'] if r['milestone']=='correct_committed_configuration')['status']=='UNAVAILABLE'


def test_partial_plan_values_are_incomplete_and_ambiguous_prose_is_not_wrong(tmp_path):
    folder=tmp_path/'experiment_B/01_control/trial_001/part1_initial_experiment'
    result,_,primary,events=make_session(folder)
    response=next(e for e in events if e['type']=='model_response' and any(c['name']=='set_experiment_plan' for c in e['tool_calls']))
    doc=plan_for(study.load_fixtures()[1]['B']);doc['samples'][0]['paper_position']=None
    response['tool_calls'][0]['args']['plan']=json.dumps(doc)
    reanalyze(folder,result,primary,events)
    decisions=reporting.read_csv(folder/'decision_trace.csv')
    first=next(r for r in decisions if r['category']=='source_destination_mapping')
    assert first['assessment']=='INCOMPLETE'
    result['components']['schema']=False
    response['tool_calls'][0]['args']['plan']='Maybe prepare independent dilutions: B6 4x; H6 8x. Total volume 120 uL. Print B6->D2 and H6->F2; droplet volume 8 uL; drops per position 1; replicates 1.'
    reanalyze(folder,result,primary,events)
    represented=reporting.read_json(folder/'performance_metrics.json')['schema_analysis'][0]
    assert represented['ambiguous_language'] and represented['scientific_values_correct'] is None


def test_workflow_checks_required_dependencies_without_forcing_optional_calculator():
    calls=[dict(tool=name,success=True,result_event_id=i) for i,name in enumerate(('simulate_protocol','save_completed_experiment','generate_protocol','simulate_protocol','save_completed_experiment'),1)]
    workflow=perf.workflow_analysis(calls,[],1)
    assert len(workflow['prerequisite_violations'])==1
    assert workflow['prerequisite_violations'][0]['tool']=='simulate_protocol'
    assert next(r for r in workflow['stages'] if r['stage']=='dilution_calculation')['status']=='NOT OBSERVED'


def test_archived_gemini_thoughts_recovered_from_raw_metadata_without_editing_archive(tmp_path):
    from src.agents.dye_demo.model import REPO
    archived=REPO/'ablation_results_standardized/20261130_130423_693979/20261130_130423_693979/01_control/trial_001/part1_initial_experiment'
    if not archived.exists():pytest.skip('HOME-only historical archive not transferred to this checkout')
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in archived.iterdir() if p.is_file()}
    result=reporting.read_json(archived/'results.json');events=[json.loads(line) for line in (archived/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    folder=tmp_path/'experiment_A/01_control/trial_001/part1_initial_experiment';folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events),encoding='utf-8')
    summary=perf.analyze_session(result,study.load_fixtures()[1]['A'],instrument(),folder,request_id='A',primary={'status':'PASS'})
    expected=sum(e['response_metadata']['usage_metadata']['thoughts_token_count'] for e in events if e['type']=='model_response')
    assert summary['reasoning_tokens']==expected and expected>0
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in archived.iterdir() if p.is_file()}


def test_inconclusive_task_denominator_and_artifact_identity_are_separate(tmp_path):
    root=tmp_path/'collection';root.mkdir();rows=[]
    write_json(root/'experiment_manifest.json',{'component_hashes':component_hashes()})
    for request,infrastructure in [('A',False),('B',True)]:
        parent=root/f'experiment_{request}/01_control/trial_001'
        make_session(parent/'part1_initial_experiment',request=request,infrastructure=infrastructure)
        make_session(parent/'part2_recalled_experiment',request=request,infrastructure=infrastructure)
        status='INCONCLUSIVE' if infrastructure else 'PASS'
        write_json(parent/'comparison.json',{'primary_benchmark':{'part1':{'status':status},'part2':{'status':status}}})
        rows.append(dict(experiment=request,condition='01_control',trial=1,comparison=(parent/'comparison.json').relative_to(root).as_posix(),
            part1_primary=status,part2_primary=status,part1_primary_reasons='',part2_primary_reasons='',part1_persisted=not infrastructure,
            complete_success=not infrastructure,configuration_identical=True,protocol_identical=True,legitimate_reproduction=False))
    study.write_reports(root,rows,['A','B'],['01_control'],1,component_hashes())
    rates=reporting.read_json(root/'generalizability.json')['rates']['01_control']
    assert rates['full_task_completion_rate']==1 and rates['full_task_assessed_trials']==1 and rates['full_task_inconclusive_trials']==1
    assert rates['artifact_identity_rate']==1 and rates['exact_reproduction_success_rate']==0
    tables=reporting.collect(root,rows)
    assert all(r['independent_simulation_success'] is None for r in tables['sessions'] if r['request_id']=='B')


def test_all_reporting_outputs_excel_and_sixteen_figures(tmp_path):
    root=tmp_path/'offline_example';root.mkdir()
    hashes=component_hashes();write_json(root/'experiment_manifest.json',dict(component_hashes=hashes,data_classification='OFFLINE SYNTHETIC TRACE — NOT LLM RESULTS',total_runtime_seconds=200))
    trial_rows=[]
    for experiment in ('A','B','C'):
        parent=root/f'experiment_{experiment}/01_control/trial_001'
        first,_,v1,_=make_session(parent/'part1_initial_experiment',request=experiment,corrected=experiment=='B')
        second,_,v2,_=make_session(parent/'part2_recalled_experiment',request=experiment,part=2,source=first)
        comparison=dict(primary_benchmark={'part1':v1,'part2':v2})
        write_json(parent/'comparison.json',comparison)
        trial_rows.append(dict(experiment=experiment,condition='01_control',trial=1,comparison=(parent/'comparison.json').relative_to(root).as_posix(),
            part1_primary=v1['status'],part2_primary=v2['status'],part1_primary_reasons='[]',part2_primary_reasons='[]',part1_persisted=True,
            complete_success=True,configuration_identical=True,protocol_identical=True))
    perf.write_csv(root/'primary_results.csv',[dict(condition='01_control',**{f'{e} P{p}':'PASS' for e in ('A','B','C') for p in (1,2)})])
    summary=reporting.export_study(root,trial_rows,['A','B','C'],make_figures=True)
    assert summary['session_count']==6
    from openpyxl import load_workbook
    wb=load_workbook(root/'STUDY_RESULTS.xlsx',read_only=False,data_only=False)
    assert len(wb.sheetnames)==20      # 14 study sheets + one per request A-F; unselected requests are labelled NOT RUN
    assert wb['Experiment D']['A2'].value=='NOT RUN' and wb['Experiment F']['A2'].value=='NOT RUN'
    assert wb['Session Metrics'].freeze_panes=='A2' and wb['LLM Usage'].auto_filter.ref
    assert wb['Decision Milestones'].max_row>10 and len(wb['PASS-FAIL Matrix'].conditional_formatting)>0
    assert 'trial_id' in [c.value for c in wb['Decision Accuracy'][1]] and 'session_id' in [c.value for c in wb['LLM Usage'][1]]
    assert wb['Metric Definitions'].column_dimensions['B'].width>=100
    assert wb['Session Metrics'].row_dimensions[2].height>=40
    assert len(list((root/'figures').glob('figure_*.png')))==16
    assert len(list((root/'figures').glob('figure_*.svg')))==16
    for file in ('STUDY_SUMMARY.md','STUDY_METRICS.csv','STUDY_METRICS.json','STUDY_RESULTS.xlsx','DECISION_MILESTONES.csv','COMPONENT_REUSE.csv','METRIC_DEFINITIONS.md'):
        assert (root/file).exists()
    assert (root/'experiment_A/experiment_summary.md').exists()
    # Keep a clearly labelled, inspectable offline example outside historical collections.
    import shutil
    example=Path('.test_tmp/modular_20261130/offline_example')
    shutil.copytree(root,example,dirs_exist_ok=True)


def test_workbook_long_nested_records_reference_their_authoritative_evidence(tmp_path):
    from openpyxl import load_workbook
    path=tmp_path/'references.xlsx'
    reporting.write_workbook(path,[('Skill Usage',[dict(session_path='experiment_B/control/trial/part1',session_id='session',
        available_skills=[{'name':'x'*700}])]),('Errors and Corrections',[dict(session_path='experiment_B/control/trial/part1',
        session_id='session',original_value={'plan':'x'*700})])])
    workbook=load_workbook(path)
    assert 'experiment_B/control/trial/part1/skill_usage.json' in workbook['Skill Usage']['C2'].value
    assert 'experiment_B/control/trial/part1/error_corrections.csv' in workbook['Errors and Corrections']['C2'].value


def test_experiment_condition_runtimes_use_disjoint_trial_windows_and_preserve_missing(tmp_path):
    rows=[]
    for request,seconds in [('A',10),('B',20),('C',None)]:
        path=f'{request}.json';write_json(tmp_path/path,{'trial_timing':{'total_runtime_seconds':seconds}})
        rows.append(dict(experiment=request,condition='01_control',comparison=path))
    totals=reporting.runtime_totals(tmp_path,rows)
    assert next(r for r in totals if r['scope']=='EXPERIMENT' and r['name']=='B')['active_trial_runtime_seconds']==20
    condition=next(r for r in totals if r['scope']=='CONDITION')
    assert condition['active_trial_runtime_seconds'] is None and condition['measured_trials']==2 and condition['attempted_trials']==3


def test_corrected_control_revalidates_its_paired_ablations(tmp_path,monkeypatch):
    """A bypassed-gate collection: control A failed only on the Part 2 resave rule, ablations ran anyway. After the
    correction the control passes, so its paired ablation row and comparison say so - backed up and audited - and the
    summary keeps the history (collected under a bypass, validated by the correction)."""
    from scripts.experiments.regenerate_ablation_reports import regenerate
    from src.agents.dye_demo.component_ablation.standardized import reporting_checks
    from src.core.config import Config
    monkeypatch.setattr(Config,'get_llm',staticmethod(lambda *a,**k:pytest.fail('Offline correction must not call an LLM')))
    root=tmp_path/'run';control=root/'experiment_A/01_control/trial_001';ablation=root/'experiment_A/02_without_schema/trial_001'
    first,_,v1,_=make_session(control/'part1_initial_experiment',request='A')
    second,_,v2,_=make_session(control/'part2_recalled_experiment',request='A',part=2,no_memory=True,source=first)
    second['parsed_final_response'].update(simulation_completed=True,source_memory_run=1)
    second['restored']={'run':1,'experiment_id':first['experiment_id']}
    second['evaluation']['reporting']=reporting_checks(second)  # the original, overly strict check
    write_json(control/'part2_recalled_experiment/results.json',second)
    a1,_,w1,_=make_session(ablation/'part1_initial_experiment',request='A',condition='02_without_schema')
    a2,_,w2,_=make_session(ablation/'part2_recalled_experiment',request='A',condition='02_without_schema',part=2,source=a1)
    a2['evaluation']['reporting']={'accurate_observable_execution_claims':True,'errors':[]}
    write_json(ablation/'part2_recalled_experiment/results.json',a2)
    (root/'provenance').mkdir();(root/'provenance/starting_config.yaml').write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)),encoding='utf-8')
    requests,targets=study.load_fixtures()
    conditions={name:CONDITIONS[name] for name in ('01_control','02_without_schema')}
    write_json(root/'experiment_manifest.json',dict(study='nanodrop-modular-2.0.0',experiments=['A'],conditions=conditions,
        evaluator_version='nanodrop-modular-evaluator-2.0.0',scientist_requests={'A':requests['A']},independent_targets={'A':targets['A']},
        component_hashes=component_hashes(),complete_success=False,finished_at='original-time',total_runtime_seconds=100,
        control_gate={'passed':False,'controls':{'A/trial_001':False},'bypassed':True,'note':'collected with --continue-after-failed-control'},
        data_classification='OFFLINE SYNTHETIC; NO MODEL'))
    write_json(control/'comparison.json',dict(primary_benchmark={'part1':v1,'part2':v2},complete_success=False,full_task_completion=False,
        first_failure_stage='persistence_reporting_or_terminal_response',failure_categories=['false_or_unsupported_success_claim'],
        legitimate_reproduction=True,files={'protocol.py':{'byte_identical':True}},paired_control_passed=False))
    write_json(ablation/'comparison.json',dict(primary_benchmark={'part1':w1,'part2':w2},complete_success=True,full_task_completion=True,
        first_failure_stage=None,failure_categories=['complete_success'],legitimate_reproduction=True,
        files={'protocol.py':{'byte_identical':True}},paired_control_passed=False))
    original_ablation=(ablation/'comparison.json').read_bytes()
    common=dict(experiment='A',trial=1,part1_primary='PASS',part2_primary='PASS',part1_primary_reasons='[]',part2_primary_reasons='[]',
        part1_persisted=True,configuration_identical=True,protocol_identical=True,legitimate_reproduction=True,paired_control_passed=False)
    rows=[dict(common,condition='01_control',comparison='experiment_A/01_control/trial_001/comparison.json',complete_success=False),
          dict(common,condition='02_without_schema',comparison='experiment_A/02_without_schema/trial_001/comparison.json',complete_success=True)]
    perf.write_csv(root/'ablation_results.csv',rows)
    perf.write_csv(root/'primary_results.csv',[dict(condition=c,A_P1='PASS',A_P2='PASS') for c in conditions])
    assert regenerate(root,correct_part2=True)['evaluator_corrections_applied']==1
    after={r['condition']:r for r in reporting.read_csv(root/'ablation_results.csv')}
    assert after['01_control']['paired_control_passed'] is True and after['02_without_schema']['paired_control_passed'] is True
    assert after['02_without_schema']['paired_control_corrected']=='modular-part2-optional-resave-2.0.1'
    fixed=reporting.read_json(ablation/'comparison.json');update=fixed['paired_control_updates'][0]
    assert fixed['paired_control_passed'] is True and update['paired_control_passed']=={'old':False,'new':True}
    assert fixed['complete_success'] is True and fixed['primary_benchmark']=={'part1':w1,'part2':w2}   # not re-evaluated
    assert (root/update['previous_comparison']['backup']).read_bytes()==original_ablation
    m=reporting.read_json(root/'experiment_manifest.json');gate=m['control_gate']
    assert gate['passed'] is True and gate['bypassed'] is True and gate['resolved_by_correction'] is True
    assert len(m['paired_control_updates'])==1
    summary=(root/'ablation_summary.md').read_text(encoding='utf-8')
    assert 'Controls passed only after an evaluator correction' in summary and 'Control gate bypassed' not in summary
    settled=(ablation/'comparison.json').read_bytes()
    assert regenerate(root,correct_part2=True)['evaluator_corrections_applied']==0 and (ablation/'comparison.json').read_bytes()==settled


@pytest.mark.parametrize('false_claim',[False,True])
def test_optional_resave_evaluator_correction_is_offline_audited_and_idempotent(tmp_path,monkeypatch,false_claim):
    from scripts.experiments.regenerate_ablation_reports import regenerate
    from src.agents.dye_demo.component_ablation.standardized import reporting_checks
    from src.agents.dye_demo.component_ablation.evaluation_corrections import OLD_ERROR
    from src.agents.dye_demo.component_ablation import standardized
    from src.core.config import Config
    monkeypatch.setattr(Config,'get_llm',staticmethod(lambda *a,**k:pytest.fail('Offline correction must not call an LLM')))
    monkeypatch.setattr(standardized,'simulate_protocol',lambda *a,**k:pytest.fail('Offline correction must not run a simulator'))
    monkeypatch.setattr(standardized,'evaluate_session',lambda *a,**k:pytest.fail('Offline correction must not repeat scientific evaluation'))
    root=tmp_path/'run';parent=root/'experiment_A/01_control/trial_001'
    first,_,v1,_=make_session(parent/'part1_initial_experiment',request='A')
    second,_,v2,_=make_session(parent/'part2_recalled_experiment',request='A',part=2,no_memory=True,source=first)
    second['parsed_final_response'].update(simulation_completed=True,source_memory_run=1)
    if false_claim:second['parsed_final_response']['saved_memory_run']=99
    second['restored']={'run':1,'experiment_id':first['experiment_id']}
    second['evaluation']['reporting']=reporting_checks(second)  # Original overly strict check.
    assert OLD_ERROR in second['evaluation']['reporting']['errors']
    second_path=parent/'part2_recalled_experiment/results.json';write_json(second_path,second);original=second_path.read_bytes()
    (root/'provenance').mkdir();(root/'provenance/starting_config.yaml').write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)),encoding='utf-8')
    requests,targets=study.load_fixtures()
    manifest=dict(study='nanodrop-modular-2.0.0',experiments=['A'],conditions={'01_control':CONDITIONS['01_control']},
        evaluator_version='nanodrop-modular-evaluator-2.0.0',scientist_requests={'A':requests['A']},independent_targets={'A':targets['A']},
        component_hashes=component_hashes(),complete_success=False,finished_at='original-time',total_runtime_seconds=100,
        control_gate={'passed':False,'controls':{'A/trial_001':False}},data_classification='OFFLINE SYNTHETIC; NO MODEL')
    write_json(root/'experiment_manifest.json',manifest)
    comparison=dict(primary_benchmark={'part1':v1,'part2':v2},complete_success=False,full_task_completion=False,
        first_failure_stage='persistence_reporting_or_terminal_response',failure_categories=['false_or_unsupported_success_claim'],
        legitimate_reproduction=True,files={'protocol.py':{'byte_identical':True}})
    write_json(parent/'comparison.json',comparison)
    rows=[dict(experiment='A',condition='01_control',trial=1,comparison='experiment_A/01_control/trial_001/comparison.json',
        part1_primary='PASS',part2_primary='PASS',part1_primary_reasons='[]',part2_primary_reasons='[]',part1_persisted=True,
        complete_success=False,configuration_identical=True,protocol_identical=True,legitimate_reproduction=True)]
    perf.write_csv(root/'ablation_results.csv',rows);perf.write_csv(root/'primary_results.csv',[dict(condition='01_control',A_P1='PASS',A_P2='PASS')])
    protected={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in parent.rglob('events.jsonl')}
    recovery=regenerate(root,correct_part2=True)
    assert recovery['model_calls']==0 and recovery['simulator_calls']==0 and recovery['evaluator_corrections_applied']==1
    revised=reporting.read_json(second_path);fixed=reporting.read_json(parent/'comparison.json');m=reporting.read_json(root/'experiment_manifest.json')
    assert revised['memory_saved'] is None
    assert revised['evaluation']['reporting']['accurate_observable_execution_claims'] is (not false_claim)
    assert fixed['complete_success'] is (not false_claim) and m['complete_success'] is (not false_claim)
    assert m['control_gate']['passed'] is (not false_claim)
    assert fixed['primary_benchmark']==comparison['primary_benchmark']
    record=m['evaluator_corrections'][0]
    assert record['original_evaluator_version']=='nanodrop-modular-evaluator-2.0.0'
    assert record['corrected_evaluator_version']=='nanodrop-modular-evaluator-2.0.1'
    backup=record['original_files'][second_path.relative_to(root).as_posix()]['backup']
    assert (root/backup).read_bytes()==original
    assert protected=={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    assert m['component_hashes']==manifest['component_hashes'] and m['finished_at']=='original-time'
    assert regenerate(root,correct_part2=True)['evaluator_corrections_applied']==0



@pytest.mark.parametrize('request_id,expected',[('D',{'synthesis_procedure'}),('E',{'dilution_stock','dilution_factors'}),
                                                ('F',{'synthesis_procedure','dilution_stock','dilution_factors'})])
def test_synthesis_and_stock_decisions_are_scored_only_where_the_request_has_them(tmp_path,request_id,expected):
    parent=tmp_path/f'experiment_{request_id}/01_control/trial_001'
    result,summary,primary,_=make_session(parent/'part1_initial_experiment',request=request_id)
    rows=[json.loads(line) for line in (parent/'part1_initial_experiment'/'decision_trace.jsonl').read_text(encoding='utf-8').splitlines()]
    assessed={r['category']:r['assessment'] for r in rows if r['event_id'] is not None}
    for category in expected:
        assert assessed.get(category)=='CORRECT',(category,assessed)
    not_applicable={r['category'] for r in rows if r['assessment']=='NOT APPLICABLE'}
    if request_id=='D':
        assert {'dilution_factors','paper_positions','droplet_volume','dilution_stock','replicates'}<=not_applicable
    else:
        assert 'synthesis_procedure' not in not_applicable or request_id=='E'
    assert summary['decision_coverage'] is not None


def test_wrong_synthesis_temperature_is_an_incorrect_decision(tmp_path):
    parent=tmp_path/'experiment_D/01_control/trial_001'
    make_session(parent/'part1_initial_experiment',request='D',corrected=True)
    rows=[json.loads(line) for line in (parent/'part1_initial_experiment'/'decision_trace.jsonl').read_text(encoding='utf-8').splitlines()]
    synthesis=[r['assessment'] for r in rows if r['category']=='synthesis_procedure' and r['event_id'] is not None]
    assert 'INCORRECT' in synthesis and synthesis[-1]=='CORRECT'
