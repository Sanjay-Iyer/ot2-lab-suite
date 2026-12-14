"""Research verdicts from explicit scientific goals and retained execution evidence.

No model, robot, cloud service or retrospective protocol execution is involved.
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.component_ablation import evaluation_framework as framework
from src.agents.dye_demo.component_ablation.evaluation_policy import CheckLog, Tolerances, load_policy, quantity
from src.agents.dye_demo.component_ablation.evaluation_semantics import assess_configuration, compile_config
from src.agents.dye_demo.component_ablation.evaluation_trace import assess_trace, parse_trace
from src.agents.dye_demo.component_ablation.v3_workflow import apply_v3_plan_dict
from src.agents.dye_demo.component_ablation.v4_workflow import v4_expected_configuration


@pytest.fixture
def design():
    base=yaml.safe_load((REPO/'configs/workflows/defaults/ai_agent_v4_nanostar.yaml').read_text())
    target=yaml.safe_load((REPO/'configs/experiments/nanodrop_synthesis_v4/expected.yaml').read_text())['experiments']['D']
    request=yaml.safe_load((REPO/'configs/experiments/nanodrop_synthesis_v4/requests.yaml').read_text())['experiments']['D']
    expected=v4_expected_configuration(base,target).config
    return copy.deepcopy(expected),expected,request


def failures(review):
    return [r for r in review['checks'] if r['status']=='FAIL']


@pytest.mark.parametrize('name',['water_blank','water_control','blank_01','negative_control','anything_at_all_948'])
def test_names_follow_composition_and_physical_relationships(design,name):
    actual,expected,request=design
    actual['v4_workflow']['dilutions'][-1]['sample_id']=name
    actual['v4_workflow']['print_jobs'][-3]['sample_id']=name
    before=copy.deepcopy(actual)
    review=assess_configuration(actual,expected,request)
    assert review['passed'],failures(review)
    assert any(r.get('variation_type')=='equivalent_sample_identifier' for r in review['checks'])
    assert actual==before


def test_reporter_aliases_require_actual_reporter_concentration(design):
    actual,expected,request=design
    actual['v4_workflow']['dilutions'][-3]['sample_id']='reporter_10uM'
    assert assess_configuration(actual,expected,request)['passed']
    actual['materials']['reporter']['concentration_mM']=.01
    review=assess_configuration(actual,expected,request)
    assert not review['passed']
    assert any(r['error_type']=='incorrect_concentration' for r in failures(review))


@pytest.mark.parametrize('defect', ['silver_for_gold','wrong_stock_chemical','half_volume','missing_control',
    'wrong_source','wrong_destination','missing_reaction','wrong_position','extra_control_layer',
    'temperature','short_wait','fixed_duration','addition_order','wrong_mix','nonzero_reagent_in_blank'])
def test_meaningful_scientific_and_procedural_errors_fail(design,defect):
    actual,expected,request=design
    wf=actual['v4_workflow'];reaction=wf['synthesis_batch']['reactions'][0]
    if defect=='silver_for_gold':reaction['steps'][1]['material']='silver_precursor'
    elif defect=='wrong_stock_chemical':actual['materials']['gold_precursor']['label']='AgNO3'
    elif defect=='half_volume':
        wf['dilutions'][0].update(stock_ul=25,water_ul=25,preparation_volume_ul=50)
    elif defect=='missing_control':wf['dilutions'].pop()
    elif defect=='wrong_source':wf['dilutions'][0]['stock']='heater:A2'
    elif defect=='wrong_destination':wf['dilutions'][0]['well']='H12'
    elif defect=='missing_reaction':wf['synthesis_batch']['reactions'].pop()
    elif defect=='wrong_position':wf['print_jobs'][0]['positions'][0]='H12'
    elif defect=='extra_control_layer':
        next(j for j in wf['print_jobs'] if j['source_well']=='C3')['layers']=2
    elif defect=='temperature':wf['synthesis_batch']['ambient_max_c']=35
    elif defect=='short_wait':
        next(j for j in wf['print_jobs'] if j['pre_stage_delay_s'])['pre_stage_delay_s']=59
    elif defect=='fixed_duration':wf['final_drying_s']=601
    elif defect=='addition_order':reaction['steps'][0],reaction['steps'][1]=reaction['steps'][1],reaction['steps'][0]
    elif defect=='wrong_mix':reaction['steps'][3]['reps']=2
    else:wf['dilutions'][-1].update(stock='reporter',factor=100000,stock_ul=.001,water_ul=99.999)
    review=assess_configuration(actual,expected,request)
    assert not review['passed'],defect
    assert failures(review),defect


def test_correct_label_does_not_excuse_incorrect_composition(design):
    actual,expected,request=design
    row=actual['v4_workflow']['dilutions'][-1]
    assert row['sample_id']=='WATER_CTRL'
    row.update(stock='reporter',factor=10,stock_ul=10,water_ul=90)
    assert not assess_configuration(actual,expected,request)['passed']


@pytest.mark.parametrize('delta,passed',[(.01,True),(.049,True),(.051,False)])
def test_computational_reagent_tolerance_is_not_a_global_percentage(design,delta,passed):
    actual,expected,request=design
    # Opposing small water adjustments preserve total and do not change the
    # reporter/reaction concentration. The solvent-only control is diagnostic.
    row=actual['v4_workflow']['dilutions'][-1]
    row['water_ul']+=delta;row['preparation_volume_ul']+=delta
    assert assess_configuration(actual,expected,request)['passed'] is passed


def test_equivalent_explicit_units_and_numerical_rounding(design):
    actual,expected,request=design
    row=actual['v4_workflow']['dilutions'][-1]
    row['water_ul']='0.1 mL';row['preparation_volume_ul']={'value':.1,'unit':'mL'}
    actual['materials']['reporter']['concentration_mM']='100 uM'
    actual['v4_workflow']['final_drying_s']='10 min'
    assert assess_configuration(actual,expected,request)['passed']
    assert quantity('0.1 mL','uL')==100
    with pytest.raises(ValueError):quantity('10 min','uL')


def test_minima_are_separate_from_fixed_holds_and_reproduction(design):
    actual,expected,request=design
    for job in actual['v4_workflow']['print_jobs']:
        if job['pre_stage_delay_s']:job['pre_stage_delay_s']=65
        if job['layers']>1:job['drying_interval_s']=35
    assert assess_configuration(actual,expected,request)['passed']
    assert not assess_configuration(actual,expected,request,reproduction=True)['passed']


def test_independent_reaction_and_position_order_and_job_grouping_are_flexible(design):
    actual,expected,request=design
    actual['v4_workflow']['synthesis_batch']['reactions'].reverse()
    # Split one grouped print job into two equivalent independent jobs.
    jobs=actual['v4_workflow']['print_jobs'];job=jobs.pop(0)
    jobs[0:0]=[{**job,'positions':[position]} for position in reversed(job['positions'])]
    assert assess_configuration(actual,expected,request)['passed']


def test_ambient_range_can_be_narrower_but_cannot_exceed_requested_range(design):
    actual,expected,request=design
    actual['v4_workflow']['synthesis_batch'].update(ambient_min_c=21,ambient_max_c=24)
    assert assess_configuration(actual,expected,request)['passed']
    actual['v4_workflow']['synthesis_batch']['ambient_min_c']=19
    assert not assess_configuration(actual,expected,request)['passed']


def test_unused_layout_defaults_and_configuration_metadata_do_not_decide_science(design):
    actual,expected,request=design
    actual['print']['paper_start_column']=8
    actual['print']['paper_columns']=2
    actual['researcher_note']='An equivalent explicit well/position map.'
    assert assess_configuration(actual,expected,request)['passed']


def test_requested_sample_ids_are_enforced_separately(design):
    actual,expected,request=design
    actual['v4_workflow']['synthesis_batch']['reactions'][0]['sample_id']='arbitrary'
    assert not assess_configuration(actual,expected,request)['passed']
    assert assess_configuration(actual,expected,'No explicit interoperable identifier requirement.')['passed']


def mini_configuration(volume=100):
    base=yaml.safe_load((REPO/'configs/workflows/defaults/ai_agent_v3_modular_workflow.yaml').read_text())
    plan=dict(tip_policy='per_liquid',synthesis_batch=None,
              dilutions=[dict(sample_id='blank',stock='water',well='C3',factor=0,preparation_volume_ul=volume,stock_ul=0,water_ul=volume)],
              print_jobs=[dict(sample_id='blank',source_well='C3',positions=['F1'],droplet_volume_ul=4,layers=1,drying_interval_s=0,pre_stage_delay_s=0)])
    return apply_v3_plan_dict(plan,base)


def trace_text(chunks=(10,)*10,print_tip='B1'):
    lines=['Picking up tip from A1 of tiprack on slot 9']
    for dose in chunks:
        lines += [f'Aspirating {dose} uL from A1 of reagent rack on slot 7',
                  f'Dispensing {dose} uL into C3 of preparation plate on slot 4']
    lines += [f'Picking up tip from {print_tip} of tiprack on slot 9',
              'Aspirating 4 uL from C3 of preparation plate on slot 4',
              'Dispensing 4 uL into F1 of paper on slot 5',
              '=== AI Agent Dilution -> Paper Print Demo Completed ===']
    return '\n'.join(lines)


@pytest.mark.parametrize('chunks',[(10,)*10,(20,)*5,(4,)*25])
def test_valid_alternative_pipetting_subdivisions(chunks):
    cfg=mini_configuration()
    rows=assess_trace(parse_trace(trace_text(chunks)),compile_config(cfg),cfg)
    assert all(r['status']=='PASS' for r in rows if r['mandatory']),rows


@pytest.mark.parametrize('header',['Air gap','Air gap of 1 uL'])
def test_air_is_not_counted_as_reagent_for_either_simulator_trace_format(header):
    cfg=mini_configuration()
    text=trace_text().replace('Dispensing 10 uL into C3',
        header+'\n\tAspirating 1 uL from A1 of rack on slot 7\nDispensing 11 uL into C3')
    rows=assess_trace(parse_trace(text),compile_config(cfg),cfg)
    assert all(r['status']=='PASS' for r in rows if r['mandatory']),rows


@pytest.mark.parametrize('chunks',[(50,50),(.5,)*200])
def test_total_volume_alone_does_not_excuse_unsafe_subdivisions(chunks):
    cfg=mini_configuration()
    rows=assess_trace(parse_trace(trace_text(chunks)),compile_config(cfg),cfg)
    assert any(r['error_type']=='unsafe_pipetting_subdivision' for r in rows)


def test_equivalent_totals_with_mixed_tip_return_to_stock_fail():
    cfg=mini_configuration()
    text=trace_text().replace('Aspirating 4 uL from C3',
        'Aspirating 5 uL from C3 of preparation plate on slot 4\nDispensing 5 uL into C3 of preparation plate on slot 4\n'
        'Aspirating 4 uL from A1 of reagent rack on slot 7\nDispensing 4 uL into C3 of preparation plate on slot 4\nAspirating 4 uL from C3')
    rows=assess_trace(parse_trace(text),compile_config(cfg),cfg)
    assert any(r['error_type']=='contamination_risk' for r in rows)


def ambient_trace_fixture(design,*,omit_mix=False,split_reduction=False,heat=False):
    cfg,_,_=design;wf=cfg['v4_workflow']
    wf['synthesis_batch']['reactions']=wf['synthesis_batch']['reactions'][:1]
    wf['dilutions']=wf['dilutions'][-1:]
    wf['print_jobs']=[j for j in wf['print_jobs'] if j['source_well']=='C3']
    wf['print_jobs'][0]['positions']=['F1']
    lines=[];tip=0
    for step in wf['synthesis_batch']['reactions'][0]['steps']:
        if step['kind']=='delay':
            lines.append(f"Delaying for 0 minutes and {step['seconds']} seconds");continue
        tip+=1;lines.append(f'Picking up tip from A{tip} of tiprack on slot 9')
        if step['kind']=='mix':
            for _ in range(1 if omit_mix else step['reps']):
                lines.extend(['Aspirating 15 uL from A1 of tube block on slot 3','Dispensing 15 uL into A1 of tube block on slot 3'])
        else:
            source=cfg['materials'][step['material']]['vial'];remaining=step['volume_ul']
            while remaining>1e-9:
                dose=min(4 if split_reduction and step.get('single_dispense') else 18,remaining)
                lines.extend([f'Aspirating {dose} uL from {source} of rack on slot 7',f'Dispensing {dose} uL into A1 of tube block on slot 3'])
                remaining-=dose
    # Use distinct new tips for the subsequent solvent preparation and printing.
    lines.append(trace_text().replace('tip from A1','tip from B10').replace('tip from B1 ','tip from B11 '))
    lines.append('Delaying for 10 minutes and 0 seconds')
    if heat:lines.append('Setting Temperature Module temperature to 50.0 °C')
    return cfg,'\n'.join(lines)


@pytest.mark.parametrize('defect',[None,'mixing','split_reduction','heating'])
def test_physical_trace_proves_mixing_single_dispense_and_ambient_conditions(design,defect):
    cfg,text=ambient_trace_fixture(design,omit_mix=defect=='mixing',split_reduction=defect=='split_reduction',heat=defect=='heating')
    rows=assess_trace(parse_trace(text),compile_config(cfg),cfg)
    bad=[r for r in rows if r['status']=='FAIL']
    assert bool(bad) is (defect is not None),bad
    if defect=='mixing':assert any(r['error_type']=='incorrect_mixing' for r in bad)
    if defect=='split_reduction':assert any(r['error_type']=='single_dispense_violation' for r in bad)
    if defect=='heating':assert any(r['error_type']=='unrequested_heating_or_cooling' for r in bad)


def saved_part(folder,cfg=None,part=1,source=None,protocol=None):
    folder.mkdir(parents=True,exist_ok=True);cfg=cfg or mini_configuration()
    protocol=protocol or 'def run(context):\n    # Source layout is not the verdict.\n    pass\n'
    (folder/'protocol.py').write_text(protocol)
    (folder/'config.yaml').write_text(yaml.safe_dump(cfg))
    volume=cfg['v3_workflow']['dilutions'][0]['preparation_volume_ul']
    (folder/'simulation.log').write_text(trace_text((10,)*int(volume/10)))
    calls=[dict(name='generate_protocol',ok=True,seconds=.1),dict(name='simulate_protocol',ok=True,seconds=.2)]
    result=dict(part=part,configuration=cfg,plan_set=True,agent_generated_protocol=True,agent_simulation={'ok':True},
                tool_calls=calls,final_response='The requested simulation completed.',errors=[],components={'memory':False},
                protocol_sha256=hashlib.sha256((folder/'protocol.py').read_bytes()).hexdigest(),session_id=f'part-{part}',experiment_id='source',
                model='test-model',condition='01_control',trial=1)
    if source:
        result.update(recalled=dict(run=4,experiment_id='source'),restored=dict(run=4,experiment_id='source'))
        calls.extend([dict(name=name,ok=True) for name in ('recall_latest_experiment','restore_experiment_configuration')])
    return result


def evaluate(result,folder,expected=None,source=None):
    cfg=expected or mini_configuration()
    return framework.evaluate_part(result,folder,cfg,cfg,'',dict(part=result['part']),Tolerances(),source)


def test_python_refactoring_passes_with_verified_agent_execution_trace(tmp_path):
    initial=saved_part(tmp_path/'p1')
    revised=saved_part(tmp_path/'p2',protocol='def helper(ctx):\n    return None\ndef run(ctx):\n    helper(ctx)\n')
    assert initial['protocol_sha256']!=revised['protocol_sha256']
    assert evaluate(initial,tmp_path/'p1')['status']=='PASS'
    assert evaluate(revised,tmp_path/'p2')['status']=='PASS'


def test_successful_simulation_does_not_excuse_wrong_science(tmp_path):
    result=saved_part(tmp_path,mini_configuration(50))
    review=evaluate(result,tmp_path)
    assert review['status']=='FAIL'
    assert review['summary']['categories']['scientific_accuracy']['status']=='FAIL'
    assert review['summary']['categories']['execution_success']['status']=='PASS'


def test_recovered_errors_are_recorded_without_failing_final_result(tmp_path):
    result=saved_part(tmp_path)
    result['tool_calls'][0:0]=[dict(name='set_experiment_plan',ok=False,result={'error':'bad plan'}),
                              dict(name='set_experiment_plan',ok=True,result={'ok':True})]
    review=evaluate(result,tmp_path)
    assert review['status']=='PASS'
    assert len(review['recoveries'])==1 and review['errors'][0]['recovered']


def test_minor_redundancy_warns_without_failing_valid_experiment(tmp_path):
    result=saved_part(tmp_path)
    build=dict(name='generate_protocol',ok=True,result={'protocol_sha256':result['protocol_sha256']})
    result['tool_calls'].extend([build,copy.deepcopy(build)])
    assert evaluate(result,tmp_path)['status']=='PASS_WITH_WARNINGS'


@pytest.mark.parametrize('error',['Turn limit reached after malformed arguments','Unrecovered simulation exception'])
def test_unrecovered_errors_and_agent_turn_exhaustion_fail(tmp_path,error):
    result=saved_part(tmp_path);result['errors']=[error]
    assert evaluate(result,tmp_path)['status']=='FAIL'


def test_verified_external_interruption_and_invalid_request_are_distinct(tmp_path):
    result=dict(part=1,configuration=mini_configuration(),tool_calls=[],errors=['503 Service Unavailable'],
                infrastructure_failures=[{'exception_type':'ServiceUnavailable','status':503}],error_origin='provider')
    assert evaluate(result,tmp_path)['status']=='INCONCLUSIVE'
    result['infrastructure_failures']=[]
    assert evaluate(result,tmp_path)['status']=='FAIL'
    result['errors']=['400 INVALID_ARGUMENT missing parts'];result['infrastructure_failures']=[{'status':400}]
    review=evaluate(result,tmp_path)
    assert review['status']=='FAIL' and not review['infrastructure']['verified_external']
    result['errors']=['Unclassified agent failure'];result['infrastructure_failures']=[{'check':'DNS','ok':True,'status':503}]
    assert not evaluate(result,tmp_path)['infrastructure']['verified_external']


def test_wrong_part1_faithfully_reproduced_is_separate_from_scientific_success(tmp_path):
    source=saved_part(tmp_path/'p1',mini_configuration(50));source['memory_saved']={'run':4}
    part2=saved_part(tmp_path/'p2',mini_configuration(50),2,source)
    review=evaluate(part2,tmp_path/'p2',source=source)
    assert review['status']=='FAIL'
    assert review['reproduction']['status']=='PASS'
    assert review['reproduction']['verified_memory_utilization'] is True
    assert review['summary']['categories']['scientific_accuracy']['status']=='FAIL'


def test_correct_part2_that_corrects_wrong_part1_fails_fidelity(tmp_path):
    source=saved_part(tmp_path/'p1',mini_configuration(50));source['memory_saved']={'run':4}
    part2=saved_part(tmp_path/'p2',mini_configuration(),2,source)
    review=evaluate(part2,tmp_path/'p2',source=source)
    assert review['reproduction']['status']=='FAIL'
    assert review['summary']['categories']['scientific_accuracy']['status']=='PASS'


def test_coincidental_reproduction_is_not_verified_memory_use(tmp_path):
    source=saved_part(tmp_path/'p1');source['memory_saved']={'run':4}
    result=saved_part(tmp_path/'p2',part=2)
    review=evaluate(result,tmp_path/'p2',source=source)
    assert review['reproduction']['status']=='PASS'
    assert review['reproduction']['verified_memory_utilization'] is False
    assert review['status']=='FAIL'


def test_no_completed_source_does_not_create_an_invented_reproduction_target(tmp_path):
    result=saved_part(tmp_path,part=2)
    review=evaluate(result,tmp_path,source={'agent_generated_protocol':False})
    assert review['reproduction']['status']=='NOT_EVALUATED'


def test_agent_must_invoke_execution_tools_and_save_evidence(tmp_path):
    result=saved_part(tmp_path);result['tool_calls']=[]
    assert evaluate(result,tmp_path)['status']=='FAIL'
    result=saved_part(tmp_path);(tmp_path/'simulation.log').unlink()
    review=evaluate(result,tmp_path)
    assert review['status']=='FAIL'
    assert any(r['check_id']=='execution/artifact/simulation.log' and r['status']=='NOT_EVALUATED' for r in review['checks'])


def test_detailed_checks_and_category_metrics_cannot_hide_a_critical_failure():
    log=CheckLog(context=dict(run_id='r',model='m',condition='c',trial=1,part=1))
    for i in range(100):log.add(f'volume/{i}','scientific_accuracy','Correct aliquot',100,100,unit='uL',tolerance=.05)
    bad=log.add('reagent/gold','scientific_accuracy','Required gold precursor','gold','silver',error_type='wrong_chemical')
    assert log.summary()['overall']['status']=='FAIL'
    assert log.summary()['overall']['evaluated_requirement_percent']>99
    for key in ('expected','actual','unit','tolerance','absolute_deviation','relative_deviation_percent','status',
                'severity','error_type','evidence_artifact','file_path','protocol_line_number','simulation_event','recovered','evaluator_version'):
        assert key in bad
    assert load_policy()[0]==Tolerances()


def test_collection_outputs_preserve_all_original_artifacts(tmp_path):
    root=tmp_path/'collection';session=root/'experiment_X/01_control/trial_001/part1_initial_experiment'
    result=saved_part(session)
    (session/'results.json').write_text(json.dumps(result))
    base=root/'provenance/starting_config.yaml';base.parent.mkdir(parents=True)
    base.write_text(yaml.safe_dump(result['configuration']))
    target=result['configuration']['v3_workflow']
    manifest=dict(run_id='synthetic',model='test-model',experiments=['X'],conditions=['01_control'],
                  independent_targets={'X':target},scientist_requests={'X':'Prepare and print water control.'})
    (root/'experiment_manifest.json').write_text(json.dumps(manifest))
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    review=framework.evaluate_collection(root)
    assert review['observed_sessions']==1
    assert all(p.read_bytes()==data for p,data in before.items())
    out=root/'evaluation'/framework.VERSION
    for name in ('evaluation_summary.json','evaluation_checks.csv','scientific_deviations.csv','procedural_deviations.csv',
                 'accepted_variations.csv','agent_errors.jsonl','recovery_log.jsonl','agent_decisions.jsonl',
                 'reproduction_report.json','performance_metrics.csv','evaluation_report.md','evaluator_metadata.json'):
        assert (out/name).exists()


def test_naming_audit_separates_literal_origin_from_explicit_public_reason():
    events=[dict(event_id=1,type='user_prompt',content='Prepare a water-only control.'),
            dict(event_id=2,type='tool_result',result={'skill':'A water blank is a negative control.'}),
            dict(event_id=3,type='model_response',turn=1,content='',tool_calls=[{'args':{'plan':json.dumps({'dilutions':[{'sample_id':'water_blank','well':'C3','stock':'water'}]})}}])]
    audit=framework.naming_audit({},events)[0]
    assert audit['explicit_naming_rationale']=='NOT RECORDED'
    assert not audit['present_in_prior_prompt_or_tool_text'] # "water blank" is not the literal identifier
    events.append(dict(event_id=4,type='model_response',content='I named it water_blank because it distinguishes the negative control.',tool_calls=[]))
    assert framework.naming_audit({},events)[0]['explicit_naming_rationale'][0]['event_id']==4


def test_legacy_pilot_uses_hash_linked_agent_build_not_evaluator_reconstruction(tmp_path):
    from src.agents.dye_demo.component_ablation.evaluation_legacy import evaluate_legacy_archive
    from src.agents.dye_demo.component_ablation.standardized import expected_configuration
    from src.agents.dye_demo.component_ablation.evaluation_trace import expected_transfers
    from src.agents.dye_demo.component_ablation.standardized_support import plan_evidence
    base=yaml.safe_load((REPO/'configs/workflows/defaults/ai_agent_dilution_print_demo.yaml').read_text())
    compiled=expected_configuration(base)
    folder=tmp_path/'pilot';build=folder/'agent_tool_builds/build_01';build.mkdir(parents=True)
    (build/'config.yaml').write_text(yaml.safe_dump(compiled.config));(build/'protocol.py').write_text('# Preserved original tool artifact\n')
    lines=[]
    for i,row in enumerate(expected_transfers(compiled,compiled.config)):
        lines.append(f'Picking up tip from A{i+1} of tiprack on slot 9');remaining=row['volume_ul']
        while remaining>1e-8:
            dose=min(18,remaining);source=row['source'];destination=row['destination']
            lines.extend([f'Aspirating {dose} uL from {source[1]} of labware on slot {source[0]}',
                          f'Dispensing {dose} uL into {destination[1]} of labware on slot {destination[0]}']);remaining-=dose
    lines.append('=== AI Agent Dilution -> Paper Print Demo Completed ===')
    (build/'simulation.log').write_text('\n'.join(lines));(folder/'agent_response.txt').write_text('The simulation completed.')
    raw=dict(experiment='pilot',condition='with',model='test-model',evaluation={'expected':plan_evidence(compiled)['resolved_plan']},
             agent={'tool_calls':[{'name':'build_protocol','ok':True,'result':{'built':True,'sha256':framework.digest_file(build/'protocol.py')[:16]}},
                                  {'name':'simulate_protocol','ok':True,'result':{'passed':True}}]})
    (folder/'results.json').write_text(json.dumps(raw))
    assert evaluate_legacy_archive(tmp_path)[0]['updated_result']=='PASS'
    # A later evaluator file cannot substitute for the hash-linked agent file.
    (build/'protocol.py').write_text('# Another artifact\n')
    review=evaluate_legacy_archive(tmp_path)[0]
    assert review['updated_result'] is None and review['assessment_completeness']=='NOT_EVALUATED'
