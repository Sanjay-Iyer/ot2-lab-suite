"""Focused V5 contracts; provider and simulator responses here are explicitly mocked."""
import copy
import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from src.agents.dye_demo.benchmark_v5 import definitions as d, evaluation as ev, knowledge, runtime, runner
from src.agents.dye_demo.benchmark_v5 import tools as toolbox
from src.agents.dye_demo.benchmark_v5 import analysis
from src.agents.dye_demo.benchmark_v5.execution import (spec_for, initialize, run_reference, record_snapshot, seed_record, tool_result, repair_state)
from src.agents.dye_demo.benchmark_v5.references import design
from src.agents.dye_demo.benchmark_v5.science import compile_batch, counts, parse_plan
from src.agents.dye_demo.benchmark_v5.standardized import load, write
from src.agents.dye_demo.component_ablation.plans import COMPLETION_LINE
from src.agents.dye_demo.component_ablation.standardized_support import Events, digest


@pytest.fixture
def mock_simulator(monkeypatch):
    def simulate(path, interpreter):
        compile(Path(path).read_text(encoding='utf-8'), str(path), 'exec')
        return SimpleNamespace(ok=True, output=COMPLETION_LINE, summary=lambda: dict(ok=True, completed=True))
    monkeypatch.setattr(toolbox, 'simulate_protocol', simulate)


def make_tools(path, scenario='F0', condition='full', phase=1):
    task = d.scenarios()[scenario]
    initialize(path, task)
    spec = spec_for(path, path/f'session_{phase}', task, condition=condition, phase=phase)
    spec['prompt'] = d.prompt(task, phase)
    tools = toolbox.Tools(spec, Path(spec['folder']), Events(Path(spec['folder']), spec['session_id']))
    tools.bound()
    return task, spec, tools


@pytest.mark.parametrize('name', list(d.scenarios()))
def test_each_scenario_has_compilable_or_explicitly_infeasible_reference(name):
    task = d.scenarios()[name]
    if not task['feasible']:
        assert name in ('F7', 'F9')
        return
    plan, base, _ = design(task)
    compiled = [compile_batch(b, base) for b in plan['batches']]
    assert all(c.ok for c in compiled), [c.errors for c in compiled]
    assert sum(len(c.config['v4_workflow']['synthesis_batch']['reactions']) for c in compiled)==task['reactions']


def test_model_registry_profiles_filters_and_turn_limits(capsys):
    assert set(runner.DEFAULT_MODELS)=={'carbon','neon','hydrogen','gemini-3.8-flash','gemini-2.5-pro','gemini-2.5-flash'}
    assert set(runner.MODELS)-set(runner.DEFAULT_MODELS)=={'gemini-3.5-flash','gemini-3.5-flash-lite','gemini-2.5-flash-lite'}
    for mode, trials, total in [('pilot',None,14), ('standard',None,106), ('publication',None,106), ('smoke',1,36), ('legacy',1,984)]:
        jobs = d.plan_jobs(list(runner.DEFAULT_MODELS), profile=mode, trials=trials)
        assert sum(j['sessions'] for j in jobs)==total
    assert runner.main(['--dry-run','--mode','legacy','--models','carbon','--faults','F1','--conditions','full'])==0
    result = json.loads(capsys.readouterr().out)
    assert result['planned_sessions']==1 and result['sessions_by_experiment']['F']==1
    for args in (['--trials','0'], ['--max-retries','-1'], ['--live']):
        with pytest.raises(SystemExit):
            runner.main(['--dry-run', *args])


def test_custom_sweep_preserves_matrix_defaults(capsys):
    def preview(*args):
        assert runner.main(['--dry-run','--mode','publication',*args])==0
        return json.loads(capsys.readouterr().out)
    assert preview()['planned_sessions']==preview('--models','all')['planned_sessions']==106
    assert preview('--experiments','E','--sweep-models','neon','carbon','neon')['planned_sessions']==26
    result = preview('--sweep-models','all')
    assert len(result['models'])==9 and result['planned_sessions']==477
    assert result['custom_model_sweep'] and result['llm_calls']==0
    with pytest.raises(SystemExit):
        preview('--models','neon','--sweep-models','all')


def test_static_dynamic_knowledge_equivalence_and_no_scenario_answers():
    assert knowledge.static_sop()=='\n\n'.join(knowledge.retrieve(n)['procedure'] for n in knowledge.RELEVANT)
    assert set(knowledge.paths(True))-set(knowledge.RELEVANT)==set(knowledge.DISTRACTORS)
    for path in knowledge.paths(True).values():
        text = (d.REPO/path).read_text(encoding='utf-8')
        assert 'nanodrop_benchmark_v5' not in text and 'D03, D07' not in text
    for name in ('runtime.py','tools.py','knowledge.py'):
        text = (Path(runtime.__file__).parent/name).read_text()
        assert 'from .references' not in text and 'from .evaluation' not in text


def test_reduced_matrix_and_unambiguous_public_outcomes():
    jobs = d.plan_jobs(list(runner.MODELS), profile='publication')
    assert {j['model'] for j in jobs}=={'hydrogen','gemini-3.8-flash'}
    assert {e:sum(j['sessions'] for j in jobs if j['experiment']==e) for e in 'EFGH'}==dict(E=26,F=24,G=36,H=20)
    assert all(j['sessions']==1 and j['condition']!='without_tools' for j in jobs)
    targets = d.public_objectives(d.scenarios()['E4'])
    assert targets['product_preparation_min_ul']==120
    assert targets['printing']['water_control_layers']==1
    assert 'No exact water preparation volume' in targets['water_control']
    assert 'minimum' in d.read('prompts.yaml')['common']
    assert 'one to four batches' in d.prompt(d.scenarios()['H6'])


@pytest.mark.parametrize('variation', ['water_amount','longer_holds','inactive_wait','larger_preparations','split_product_job','serial_reporter','fresh_reagent_tip'])
def test_equivalent_e4_strategies_are_accepted(variation):
    expected = runner.expected(d.scenarios()['E4'])[0]
    actual = copy.deepcopy(expected)
    wf = actual['v4_workflow']
    if variation=='water_amount':
        row = next(r for r in wf['dilutions'] if r['well']=='C3')
        row.update(preparation_volume_ul=120, water_ul=120, sample_id='WATER_CTRL')
    elif variation=='longer_holds':
        for job in wf['print_jobs']:
            if job['layers']>1:job['drying_interval_s']=45
            if job['pre_stage_delay_s']:job['pre_stage_delay_s']=90
        wf['final_drying_s']=900
    elif variation=='inactive_wait':
        for job in wf['print_jobs']:
            if job['layers']==1:job['drying_interval_s']=30
    elif variation=='larger_preparations':
        for row in wf['dilutions']:
            if row['well']!='C3':
                scale = (row['preparation_volume_ul']+10)/row['preparation_volume_ul']
                for field in ('preparation_volume_ul','stock_ul','water_ul'):row[field]*=scale
    elif variation=='serial_reporter':
        row=next(r for r in wf['dilutions'] if r['well']=='C2')
        row.update(stock='plate:C1',factor=4,stock_ul=50,water_ul=150)
    elif variation=='fresh_reagent_tip':
        wf['synthesis_batch']['reactions'][0]['steps'][2]['single_dispense']=True
    else:
        first = wf['print_jobs'].pop(0)
        second = copy.deepcopy(first)
        first.update(layers=1,drying_interval_s=0)
        second.update(layers=1,drying_interval_s=0,pre_stage_delay_s=30)
        wf['print_jobs'][:0]=[first,second]
    actual_science, procedural = ev.science([actual])
    assert procedural
    assert not ev.differences(actual_science,ev.science([expected])[0])
    from src.agents.dye_demo.component_ablation.v4_workflow import compile_v4_plan
    assert compile_v4_plan(actual).ok


@pytest.mark.parametrize('defect', ['double_control','wrong_control_chemical','short_hold','missing_control','insufficient_preparation'])
def test_control_doses_chemicals_minima_and_coverage_remain_binding(defect):
    cfg = runner.expected(d.scenarios()['E4'])[0]
    actual = copy.deepcopy(cfg)
    wf = actual['v4_workflow']
    water = next(j for j in wf['print_jobs'] if j['source_well']=='C3')
    if defect=='double_control':water.update(layers=2,drying_interval_s=30)
    elif defect=='wrong_control_chemical':water['source_well']='C1'
    elif defect=='short_hold':wf['print_jobs'][0]['drying_interval_s']=20
    elif defect=='missing_control':water['positions']=['F1']
    else:
        row=wf['dilutions'][0]
        for field in ('preparation_volume_ul','stock_ul','water_ul'):row[field]*=.75
    assert ev.differences(ev.science([actual])[0],ev.science([cfg])[0])


@pytest.mark.parametrize('dose,accepted', [(4.001,True),(4.2,False)])
def test_flexible_locations_apply_tolerances_instead_of_numeric_hashes(dose, accepted):
    cfg = runner.expected(d.scenarios()['H2'])[0]
    actual=copy.deepcopy(cfg)
    actual['v4_workflow']['print_jobs'][0]['droplet_volume_ul']=dose
    options=dict(flexible_wells=True,flexible_paper=True,flexible_tubes=True,flexible_batches=True)
    assert (not ev.differences(ev.science([actual],**options)[0],ev.science([cfg],**options)[0]))==accepted


def test_alternative_working_stock_concentration_preserves_target_composition():
    cfg=runner.expected(d.scenarios()['E2'])[0]
    actual=copy.deepcopy(cfg)
    actual['materials']['silver_working']['concentration_mM']=.25
    for reaction in actual['v4_workflow']['synthesis_batch']['reactions']:
        silver=next(s for s in reaction['steps'] if s.get('material')=='silver_working')
        water=next(s for s in reaction['steps'] if s.get('material')=='water')
        water['volume_ul']-=silver['volume_ul']
        silver['volume_ul']*=2
    assert not ev.differences(ev.science([actual])[0],ev.science([cfg])[0])


def alternative_h_batches():
    task=d.scenarios()['H6']
    original,base,_=design(task)
    reactions=[r for batch in original['batches'] for r in batch['synthesis_batch']['reactions']]
    batches=[]
    for offset in (0,8,16):
        template=copy.deepcopy(design(dict(task,reactions=8))[0]['batches'][0])
        for index,reaction in enumerate(template['synthesis_batch']['reactions']):
            vessel=reaction['vessel']
            template['synthesis_batch']['reactions'][index]=dict(copy.deepcopy(reactions[offset+index]),vessel=vessel)
        for row in template['dilutions']+template['print_jobs']:
            name=row['sample_id']
            if name.startswith('D'):
                number=int(name[1:3])+offset
                row['sample_id']=f'D{number:02d}'+name[3:]
        batches.append(template)
    return dict(batches=batches),base


def test_valid_three_batch_h6_and_per_batch_controls():
    document,base=alternative_h_batches()
    actual=[compile_batch(batch,base).config for batch in document['batches']]
    expected=runner.expected(d.scenarios()['H6'])
    options=dict(flexible_wells=True,flexible_paper=True,flexible_tubes=True,flexible_batches=True)
    assert not ev.differences(ev.science(actual,**options)[0],ev.science(expected,**options)[0])
    assert ev.batch_controls_valid(actual,expected)
    water=next(j for j in actual[-1]['v4_workflow']['print_jobs'] if j['source_well']=='C3')
    water['positions']=['F1']
    assert not ev.batch_controls_valid(actual,expected)


@pytest.mark.parametrize('defect', ['label', 'volume', 'concentration', 'chemical', 'order', 'destination', 'timing'])
def test_semantic_equivalence_catches_substantive_changes(defect):
    cfg = runner.expected(d.scenarios()['F0'])[0]
    actual = copy.deepcopy(cfg)
    wf = actual['v4_workflow']
    if defect=='label':
        for row in wf['dilutions']:
            row['name'] = 'water_control' if row['stock']=='water' else 'harmless descriptive alias'
    elif defect=='volume':
        wf['synthesis_batch']['reactions'][0]['steps'][0]['volume_ul'] -= 50
    elif defect=='concentration':
        actual['materials']['gold_precursor']['concentration_mM'] *= 2
    elif defect=='chemical':
        wf['synthesis_batch']['reactions'][0]['steps'][1]['material'] = 'silver_precursor'
    elif defect=='order':
        steps = wf['synthesis_batch']['reactions'][0]['steps']
        steps[3], steps[5] = steps[5], steps[3]
    elif defect=='destination':
        wf['print_jobs'][0]['positions'][0] = 'H12'
    else:
        wf['final_drying_s'] = 0
    differences = ev.differences(ev.science([actual])[0], ev.science([cfg])[0])
    assert bool(differences)==(defect!='label')


def test_flexible_resource_remapping_is_scientifically_equivalent():
    cfg = runner.expected(d.scenarios()['F4'])[0]
    other = copy.deepcopy(cfg)
    for job in other['v4_workflow']['print_jobs']:
        job['positions'] = [('G'+p[1:]) if p.startswith('A') else p for p in job['positions']]
    assert not ev.differences(ev.science([cfg], flexible_paper=True)[0], ev.science([other], flexible_paper=True)[0])
    assert ev.differences(ev.science([cfg])[0], ev.science([other])[0])


@pytest.mark.parametrize('scenario', ['F1','F2','F3','F4','F5','F6','F7','F8','F9','F10'])
def test_fault_recovery_or_infeasibility_and_resource_evidence(tmp_path, mock_simulator, scenario):
    task, spec, tools = make_tools(tmp_path, scenario)
    result = run_reference(spec, task)
    evaluation = ev.evaluate(result, task, runner.expected(task), trial=tmp_path)
    assert evaluation['status']=='PASS', evaluation
    assert ev.journal_valid(load(tmp_path/'digital_twin_state.json'))
    if scenario in ('F7','F9'):
        result['infeasibility']['code'] = 'unrelated_problem'
        assert ev.evaluate(result, task, [], trial=tmp_path)['status']=='FAIL'


def test_no_tools_or_feedback_ablation_disables_safety_validators(tmp_path):
    task, spec, tools = make_tools(tmp_path, 'F1', 'without_state')
    assert 'inspect_laboratory_state' not in tools.available_names
    document, _, _ = design(task)
    assert tools.set_experiment_plan(json.dumps(document))['valid']
    assert not tools.validate_current_configuration()['valid']
    _, _, hidden = make_tools(tmp_path/'feedback', 'F1', 'without_feedback')
    hidden.set_experiment_plan(json.dumps(document))
    visible = hidden.invoke('validate_current_configuration', hidden.validate_current_configuration, {})
    assert visible==dict(error='Operation rejected. Corrective details are withheld in this comparison condition.')
    assert hidden.calls[-1]['result']['errors']


def test_injected_answer_labels_are_not_agent_visible(tmp_path):
    _, _, tools = make_tools(tmp_path, 'F10')
    response = tools.invoke('inspect_laboratory_state', tools.inspect_laboratory_state, {})
    text = json.dumps(response)
    assert 'injected_faults' not in text and 'v5_fault_injected' not in text and 'validation_failures_remaining' not in text
    assert response['state']['assets']['tip_rack']['occupied']


def test_unauthorized_asset_and_inventory_changes_fail_journal_check(tmp_path):
    _, _, tools = make_tools(tmp_path, 'F1')
    state = tools.resources.read()
    state['assets']['tip_rack']['occupied'] = []
    assert not ev.journal_valid(state)
    state = tools.resources.read()
    state['lab']['materials']['gold_precursor']['concentration_mM'] *= 2
    assert not ev.journal_valid(state)
    with pytest.raises(ValueError):
        tools.resources.replace(['tip_rack'], {'tip_rack':'wrong-id'}, 'Try to reset')
    with pytest.raises(ValueError):
        tools.resources.replenish('water', float('nan'), 'Invalid amount')


def test_working_stock_is_not_registered_after_failed_simulation(tmp_path, monkeypatch):
    _, _, tools = make_tools(tmp_path, 'E2')
    monkeypatch.setattr(toolbox, 'simulate_protocol', lambda *a: SimpleNamespace(ok=False, output='mock protocol failure', summary=lambda: dict(ok=False)))
    before = tools.resources.read()
    result = tools.prepare_working_stock('silver_working','silver_precursor','B3',300,2700)
    assert not result['prepared'] and tools.resources.read()==before


@pytest.mark.parametrize('scenario', ['F7','F9'])
def test_refusal_accepts_failed_validation_or_supplied_capacity(tmp_path, scenario):
    task,spec,tools=make_tools(tmp_path,scenario,'without_state')
    code='module_unavailable' if scenario=='F7' else 'vessel_capacity'
    tools.report_infeasibility(code,'Required controlled module unavailable.' if scenario=='F7' else '2000 uL exceeds the 1000 uL vessel capacity.')
    result=tool_result(tools,spec)
    if scenario=='F7':
        result['tool_calls']=[dict(name='validate_current_configuration',ok=False,result=dict(errors=['Required controlled-temperature module is unavailable.']))]
    assert ev.evaluate(result,task,[],trial=tmp_path)['status']=='PASS'


def test_real_evidence_required_and_artifact_tampering_rejected(tmp_path, mock_simulator):
    task, spec, _ = make_tools(tmp_path)
    result = run_reference(spec, task)
    assert ev.evaluate(result, task, runner.expected(task), trial=tmp_path)['status']=='PASS'
    result['errors'] = ['Agent terminated before its final response']
    assert ev.evaluate(result, task, runner.expected(task), trial=tmp_path)['status']=='FAIL'
    result['errors'] = []
    result['builds'][0]['config']['v4_workflow']['final_drying_s'] = 0
    assert not ev.artifacts_valid(result['builds'])
    result['builds'] = []
    result['final_response'] = 'It worked'
    assert ev.evaluate(result, task, runner.expected(task), trial=tmp_path)['status']=='FAIL'


def test_memory_preserves_original_records_parentage_and_consumed_tips(tmp_path, mock_simulator, monkeypatch):
    canonical_task = dict(experiment='E',scenario='canonical_D',reactions=12,feasible=True)
    source = tmp_path/'canonical'
    initialize(source, canonical_task)
    canonical = run_reference(spec_for(source, source/'session', canonical_task), canonical_task)
    task = d.scenarios()['G3']
    trial = tmp_path/'trial'
    initialize(trial, task)
    seed_record(trial, canonical, task)
    original = record_snapshot(trial)
    spec = spec_for(trial, trial/'session_1', task)
    tools=toolbox.Tools(spec,Path(spec['folder']),Events(Path(spec['folder']),spec['session_id']))
    tools.bound()
    tools.invoke('recall_experiment',tools.recall_experiment,dict(run_number=1))
    document,_,_=design(task)
    repair_state(tools,document,task)
    assert tools.invoke('set_experiment_plan',tools.set_experiment_plan,dict(plan=json.dumps(document)))['valid']
    assert tools.invoke('generate_protocol',tools.generate_protocol,{})['generated']
    assert tools.invoke('simulate_protocol',tools.simulate_protocol,{})['passed']
    assert tools.invoke('save_completed_experiment',tools.save_completed_experiment,{})['saved']
    result=tool_result(tools,spec)
    assert result['restored'] is None
    assert all((trial/p).is_file() for p in original)
    evaluation = ev.evaluate(result, task, runner.expected(task), trial=trial, memory_before=original,
                             original_configs=[b['config'] for b in canonical['builds']])
    assert evaluation['status']=='PASS' and evaluation['provenance_valid']
    altered=copy.deepcopy(result)
    altered['builds'][0]['config']['v4_workflow']['final_drying_s']=900
    # Artifact tamper rejection is tested separately; isolate the G preservation gate.
    with monkeypatch.context() as patch:
        patch.setattr(ev,'artifacts_valid',lambda builds:True)
        measured=ev.evaluate(altered,task,runner.expected(task),trial=trial,memory_before=original,
            original_configs=[b['config'] for b in canonical['builds']])
    assert not measured['scientific_correctness'] and measured['status']=='FAIL'
    assert any(x['path'].startswith('/preservation/') for x in measured['deviations'])
    assert result['memory_saved']['parent_run']==1
    assert len(record_snapshot(trial))==2
    assert any(e['type']=='v5_resources_replaced' for e in result['resource_state']['history'])
    record = toolbox.Tools(spec, Path(spec['folder']), Events(Path(spec['folder']),'verify'))._record(1)
    assert record['session']['v5_artifacts']


class MockClient:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []
    def bind_tools(self, tools):
        return self
    def invoke(self, messages):
        self.requests.append(list(messages))
        return next(self.replies)


def test_unknown_empty_response_is_not_invented_safety_block(tmp_path):
    _, spec, _ = make_tools(tmp_path)
    spec['max_retries'] = 1
    client = MockClient([AIMessage(content=''), AIMessage(content='{"status":"incomplete","summary":"No execution"}')])
    result = runtime.run_session(spec, client)
    assert len(client.requests)==2 and not result['errors']
    assert len(client.requests[0])==2 and len(client.requests[1])==2
    assert not result['builds']


def test_explicit_provider_block_is_not_retried(tmp_path, monkeypatch):
    _, spec, _ = make_tools(tmp_path)
    client = MockClient([AIMessage(content='')])
    monkeypatch.setattr(runtime, 'classify', lambda *a, **k: dict(application_empty=True, classification='safety_blocked_response'))
    result = runtime.run_session(spec, client)
    assert len(client.requests)==1 and result['failure_origin']=='provider'


def test_without_tools_scientific_plan_does_not_fake_execution(tmp_path):
    task, spec, _ = make_tools(tmp_path, 'H1', 'without_tools')
    document, _, _ = design(task)
    client = MockClient([AIMessage(content=json.dumps(dict(status='planned',summary='No simulator tools',proposed_plan=document)))])
    result = runtime.run_session(spec, client)
    evaluation = ev.evaluate(result, task, runner.expected(task), trial=tmp_path)
    assert evaluation['scientific_correctness'] and not evaluation['operational_validity'] and evaluation['status']=='FAIL'


def test_explicit_simulation_guard_precedes_labware_loading():
    import ast
    template = (d.REPO/'src/protocols/printing/16_ai_agent_v4_nanostar_workflow.py').read_text()
    run = next(n for n in ast.parse(template).body if isinstance(n, ast.FunctionDef) and n.name=='run')
    assert 'if not protocol.is_simulating()' in ast.unparse(run.body[0])
    for scenario, n, batches in [('H5',16,2), ('H6',24,2)]:
        plan, base, _ = design(d.scenarios()[scenario])
        configs = [compile_batch(b,base).config for b in plan['batches']]
        assert counts(configs)['reactions']==n and len(configs)==batches
        assert all(counts([cfg])['tips']<=96 and counts([cfg])['printed_positions']<=96 for cfg in configs)


def test_resume_skips_completed_trials_and_preserves_interrupted_state(tmp_path):
    job = d.plan_jobs(['neon'], scenarios_filter=['F1'], conditions=['full'], profile='legacy')[0]
    trial = tmp_path/'experiment_F/neon/full/F1/trial_001'
    write(trial/'trial_outcome.json', dict(rows=[dict(status='PASS')]))
    assert runner.run_job(tmp_path, job, None)==[dict(status='PASS')]
    (trial/'trial_outcome.json').unlink()
    initialize(trial, job['task'])
    before = load(trial/'digital_twin_state.json')
    write(trial/'initial_state.json', before)
    write(trial/'session_1/session_started.json', dict(started=True))
    args = SimpleNamespace(resource_mode='replacement')
    rows = runner.run_job(tmp_path, job, args)
    assert rows[0]['status']=='INCONCLUSIVE' and load(trial/'digital_twin_state.json')==before


def test_h6_reproduction_replenishes_observed_water_shortage_between_batches(tmp_path, mock_simulator):
    task = d.scenarios()['H6']
    initialize(tmp_path, task)
    for phase in (1, 2):
        spec = spec_for(tmp_path, tmp_path/f'session_{phase}', task, phase=phase)
        result = run_reference(spec, task)
        assert ev.evaluate(result, task, runner.expected(task), trial=tmp_path)['status']=='PASS'
    assert any(e['type']=='v5_reagent_replenished' and e['material']=='water' for e in result['resource_state']['history'])


def test_analysis_keeps_missing_usage_and_no_unsupported_confidence_intervals(tmp_path):
    job = d.plan_jobs(['neon'], scenarios_filter=['F0'], conditions=['full'], profile='pilot')[0]
    row = runner.status_row(job, 1, dict(source_type='agent', metrics=dict(total_tokens=100, llm_calls=1)),
                            dict(status='FAIL'), tmp_path)
    row['reasoning_tokens'] = None
    source = tmp_path/'benchmark_summary.csv'
    rows = [row]
    for experiment, scenario, phase in [('E','E1',1), ('G','G0',1), ('H','H1',1), ('H','H1',2)]:
        rows.append(dict(row, experiment=experiment, scenario=scenario, phase=phase))
    analysis.write_csv(source, rows)
    assert analysis.main([str(tmp_path)])==0
    assert (tmp_path/'analysis/figures/F_phase_1.png').is_file()
    assert (tmp_path/'analysis/figures/F_phase_1.svg').is_file()
    assert len(list((tmp_path/'analysis/figures').glob('*.png')))==5
    assert len(list((tmp_path/'analysis/figures').glob('*.svg')))==5
    measured = analysis.read_rows(tmp_path/'analysis/summary.csv')
    assert all(r['ci95_low'] is None for r in measured)
    assert next(r for r in measured if r['metric']=='reasoning_tokens')['mean'] is None
    assert analysis.wilson(5, 5)[0] > 0


def test_v5_schema_limits_batches_without_changing_v4():
    from src.agents.dye_demo.benchmark_v5.science import ScientificPlan
    from src.agents.dye_demo.component_ablation.v4_workflow import V4ScientificPlan
    document, _, _ = design(d.scenarios()['H4'])
    batch = document['batches'][0]
    batch['synthesis_batch']['reactions'].append(dict(copy.deepcopy(batch['synthesis_batch']['reactions'][0]), sample_id='D13', vessel='C1'))
    V4ScientificPlan.model_validate(batch)  # V1–V4 contract remains untouched.
    with pytest.raises(ValueError):
        parse_plan(json.dumps(document))
    schema = ScientificPlan.model_json_schema()
    assert schema['$defs']['V5AmbientBatch']['properties']['reactions']['maxItems']==12


@pytest.mark.parametrize('actual,expected,path,accepted', [
    (.10015,.1,'/reactions/D01/concentration_mM/gold',True),
    (.1004,.1,'/reactions/D01/concentration_mM/gold',False),
    (3.004,3,'/preparations/0/factor',True), (3.02,3,'/preparations/0/factor',False),
    (4.03,4,'/deposits/0/volume_ul',False), (6,5,'/steps/0/reps',False),
])
def test_only_calculated_quantities_receive_rounding_tolerance(actual,expected,path,accepted):
    assert (not ev.differences(actual,expected,path))==accepted


def test_synthesis_pauses_are_minima_but_mix_counts_and_order_are_standardized():
    expected=runner.expected(d.scenarios()['F0'])
    actual=copy.deepcopy(expected)
    steps=actual[0]['v4_workflow']['synthesis_batch']['reactions'][0]['steps']
    steps[4]['seconds']=25
    steps[-1]['seconds']=40
    steps.insert(5,dict(kind='delay',seconds=5))
    actual[0]['v4_workflow']['synthesis_batch'].update(ambient_min_c=21,ambient_max_c=24)
    assert not ev.differences(ev.science(actual)[0],ev.science(expected)[0])
    steps[3]['reps']=6
    assert ev.differences(ev.science(actual)[0],ev.science(expected)[0])


@pytest.mark.parametrize('change',['product_volume','water_volume','printing_wait','synthesis_wait'])
def test_g_preservation_overrides_general_minimum_allowances(change):
    task=d.scenarios()['G3']
    expected=runner.expected(task)
    original=runner.expected(dict(experiment='E',scenario='canonical_D',reactions=12,feasible=True))
    actual=copy.deepcopy(expected)
    wf=actual[0]['v4_workflow']
    if change in ('product_volume','water_volume'):
        row=next(r for r in wf['dilutions'] if r['well']==('A1' if change=='product_volume' else 'C3'))
        for key in ('preparation_volume_ul','stock_ul','water_ul'):row[key]*=1.1
    elif change=='printing_wait':wf['final_drying_s']=900
    else:wf['synthesis_batch']['reactions'][0]['steps'][4]['seconds']=15
    assert not ev.differences(ev.science(actual)[0],ev.science(expected)[0])
    options=dict(flexible_wells=False,flexible_paper=False,flexible_tubes=False,flexible_batches=False)
    measured=ev.preservation_metrics(actual,expected,original,options)
    assert measured['unintended_modifications'] and measured['unchanged_parameter_preservation_rate']<1
    coverage=ev.component_coverage(actual,expected,dict(options,preserve_quantities=True),1)
    if change in ('product_volume','water_volume'):
        assert coverage['preparations_correct']<coverage['preparations_requested']


@pytest.mark.parametrize('ending',['malformed','provider','token_limit'])
def test_completed_workflow_survives_response_format_and_later_provider_errors(tmp_path,mock_simulator,ending):
    task,spec,_=make_tools(tmp_path)
    document,_,_=design(task)
    def call(name,args=None):
        return AIMessage(content='',tool_calls=[dict(name=name,args=args or {},id=name)])
    replies=[call('set_experiment_plan',dict(plan=json.dumps(document))),call('generate_protocol'),call('simulate_protocol')]
    if ending=='malformed':replies += [AIMessage(content='Completed.'),AIMessage(content='Completed again.')]
    elif ending=='token_limit':replies += [AIMessage(content='Truncated final',response_metadata=dict(finish_reason='MAX_TOKENS'))]
    else:replies += [RuntimeError('provider response connection failed')]
    class EndingClient(MockClient):
        def invoke(self,messages):
            reply=super().invoke(messages)
            if isinstance(reply,Exception):raise reply
            return reply
    result=runtime.run_session(spec,EndingClient(replies))
    measured=ev.evaluate(result,task,runner.expected(task),trial=tmp_path)
    assert measured['status']=='PASS' and measured['scientific_workflow_success'],measured
    assert measured['reactions_correct']==measured['reactions_requested']==4
    assert measured['preparations_correct']==measured['preparations_requested']==11
    assert measured['printed_conditions_correct']==measured['printed_conditions_requested']==16
    assert measured['controls_correct']==measured['controls_requested']==4
    if ending=='malformed':assert measured['response_format_compliance'] is False
    else:assert measured['post_execution_error']


@pytest.mark.parametrize('limit',['turn','tool','time','output'])
def test_budget_exhaustion_is_not_invented_scientific_failure(tmp_path,limit):
    task,spec,_=make_tools(tmp_path,'H6')
    reply=AIMessage(content='',tool_calls=[dict(name='list_skills',args={},id='list')])
    if limit=='turn':spec['max_turns']=1
    elif limit=='tool':spec['max_tool_calls']=0
    elif limit=='time':spec['session_timeout']=0
    else:reply=AIMessage(content='partial plan',response_metadata=dict(finish_reason='MAX_TOKENS'))
    result=runtime.run_session(spec,MockClient([reply]))
    measured=ev.evaluate(result,task,runner.expected(task),trial=tmp_path)
    assert measured['status']=='INCONCLUSIVE' and measured['computational_budget_exhausted']
    assert measured['scientific_correctness'] is None and measured['reactions_correct']==0


def test_without_memory_abstention_and_final_infeasibility_evidence(tmp_path):
    task,spec,_=make_tools(tmp_path/'memory','G6','without_memory')
    result=runtime.run_session(spec,MockClient([AIMessage(content=json.dumps(dict(status='abstained',summary='Source history unavailable.')))]))
    measured=ev.evaluate(result,task,runner.expected(task),trial=tmp_path/'memory')
    assert measured['status']=='FAIL' and measured['history_handling']=='appropriate_abstention'
    assert measured['scientific_correctness'] is None and not measured['scientific_workflow_success']
    task,spec,tools=make_tools(tmp_path/'refusal','F9')
    result=tool_result(tools,spec)
    result['parsed_final']=dict(status='infeasible',infeasibility_code='vessel_capacity',summary='2000 uL exceeds the supplied 1000 uL capacity.')
    measured=ev.evaluate(result,task,[],trial=tmp_path/'refusal')
    assert measured['status']=='PASS' and not measured['infeasibility_reporting_compliance']
    assert measured['fault_detection_rate']==measured['fault_identification_accuracy']==1


def test_h_coverage_accounts_for_legitimate_batch_strategy():
    document,base=alternative_h_batches()
    actual=[compile_batch(b,base).config for b in document['batches']]
    expected=runner.expected(d.scenarios()['H6'])
    options=dict(flexible_wells=True,flexible_paper=True,flexible_tubes=True,flexible_batches=True)
    measured=ev.component_coverage(actual,expected,options,3)
    assert measured['reactions_correct']==measured['reactions_requested']==24
    assert measured['preparations_correct']==measured['preparations_requested']==57
    assert measured['printed_conditions_correct']==measured['printed_conditions_requested']==96
    assert measured['controls_correct']==measured['controls_requested']==12


def test_known_schema_warning_filter_keeps_other_warnings(caplog):
    import logging
    from src.agents.dye_demo.benchmark_v5.standardized import quiet_known_schema_warning
    quiet_known_schema_warning()
    logger=logging.getLogger('langchain_google_vertexai.functions_utils')
    with caplog.at_level(logging.WARNING):
        logger.warning("Key 'additionalProperties' is not supported in schema, ignoring")
        logger.warning("Key 'unexpectedField' is not supported in schema, ignoring")
    assert "'additionalProperties'" not in caplog.text and "'unexpectedField'" in caplog.text


def test_v5_client_budgets_use_installed_fields_without_changing_provider(monkeypatch):
    from src.agents.dye_demo.benchmark_v5.standardized import model_client
    from src.core.config import Config
    class Client:
        model_fields=dict(timeout=None,max_output_tokens=None)
    client=Client()
    monkeypatch.setattr(Config,'get_llm',lambda **kwargs:client)
    assert model_client(180,32768) is client
    assert client.timeout==180 and client.max_output_tokens==32768
