"""Focused offline tests. No model/API calls or physical robot access."""
from __future__ import annotations
import copy
import csv
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import pytest
import yaml

from src.agents.dye_demo.component_ablation import modular_evaluation as study, standardized
from src.agents.dye_demo.component_ablation.standardized_agent import StandardTools,system_prompt
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS,Events,PART2_PROMPT,digest,normalize
from src.agents.dye_demo.component_ablation.skill_library import SKILLS,INDEX,retrieve,component_hashes
from src.agents.dye_demo.component_ablation.plans import export_protocol,simulate_protocol
from src.agents.dye_demo.model import load_config,DEFAULT_CONFIG,REPO


@pytest.fixture
def modular_spec(tmp_path):
    starting=tmp_path/'starting.yaml';starting.write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)),encoding='utf-8')
    folder=tmp_path/'trial/part1_initial_experiment';folder.mkdir(parents=True)
    return dict(study='modular',folder=str(folder),starting_config=str(starting),memory_directory=str(tmp_path/'trial/agent_memory'),
        operator='offline_test',components=dict(CONDITIONS['01_control']),part=1,condition='01_control',trial=1,
        session_id='offline',experiment_id='offline/part1',prompt=study.load_fixtures()[0]['B'],simulator=sys.executable,
        network_diagnostics_enabled=False,max_turns=2,max_retries=0,request_interval=0,temperature=0,llm_timeout=5)


def tools(spec):return StandardTools(spec,Path(spec['folder']),Events(Path(spec['folder']),spec['session_id']))


def proposal(target):
    return dict(independent=True,samples=[dict(factor=f,well=w,preparation_volume_ul=target['preparation_volume_ul'],
        stock_ul=target['preparation_volume_ul']/f,water_ul=target['preparation_volume_ul']-target['preparation_volume_ul']/f,
        paper_position=p,droplet_volume_ul=target['droplet_volume_ul']) for f,w,p in zip(target['factors'],target['wells'],target['paper_positions'])],
        drops_per_position=target['drops_per_position'],replicates=target['replicates'])


def prose(target):
    text=['Prepare independent dilutions directly from dye stock and water.']
    text += [f"{f}x dilution in {w} ({target['preparation_volume_ul']} uL total volume)." for f,w in zip(target['factors'],target['wells'])]
    text += [f"Print {w} -> paper {p} ({target['drops_per_position']} drop of {target['droplet_volume_ul']} uL)." for w,p in zip(target['wells'],target['paper_positions'])]
    return '\n'.join(text+[f"Use {target['replicates']} replicate per sample."])


@pytest.mark.parametrize('experiment',['A','B','C'])
@pytest.mark.parametrize('schema',[True,False])
def test_one_schema_and_text_interface_represent_all_requests(modular_spec,experiment,schema):
    target=study.load_fixtures()[1][experiment];modular_spec['components']['schema']=schema
    instance=tools(modular_spec)
    returned=instance.set_experiment_plan(json.dumps(proposal(target)) if schema else prose(target))
    assert returned['valid']
    from src.agents.dye_demo.compiler import compile_plan
    checked=study.scientific_checks(compile_plan(instance.current),instance.initial,target)
    assert checked['checks']['scientific_correctness'],checked


@pytest.mark.parametrize('experiment',['A','B','C'])
def test_offline_fixture_exports_and_simulates_without_discovery(tmp_path,monkeypatch,experiment):
    import src.lab.robot_connection as robot
    cached=yaml.safe_load((REPO/'configs/robot.yaml').read_text(encoding='utf-8'))
    assert str(cached['capabilities']['max_protocol_api_version'])=='2.15'
    # The shared builder may read cached capability; any attempted discovery is a test failure.
    monkeypatch.setattr(robot,'max_api_level',lambda *a,**k:'2.15')
    target=study.load_fixtures()[1][experiment];base=load_config(DEFAULT_CONFIG)
    compiled=study.expected_configuration(base,target)
    cfg,protocol=export_protocol(compiled,tmp_path/experiment)
    result=simulate_protocol(protocol,sys.executable)
    (tmp_path/experiment/'offline_simulation.log').write_text(result.output,encoding='utf-8')
    assert result.ok,result.output
    assert yaml.safe_load(cfg.read_text(encoding='utf-8'))['dilution']['total_volume_ul']==target['preparation_volume_ul']
    assert study.scientific_checks(compiled,base,target)['checks']['scientific_correctness']


def test_generalized_skill_library_is_allowlisted_recipe_free_and_composed(modular_spec):
    full=tools(modular_spec);retrieved=full.read_skill('nanodrop')
    assert retrieved['found'] and len(retrieved['modules'])==7
    assert {m['name'] for m in retrieved['modules']}==set(SKILLS)
    assert not full.read_skill('../../configs/experiments/nanodrop_modular/expected.yaml')['found']
    assert not full.read_skill('nanodrop-standardized-ablation')['found']
    texts=[(REPO/p).read_text(encoding='utf-8') for p in (INDEX,*SKILLS.values())]
    assert not any(re.search(r'\b[A-H](?:1[0-2]|[1-9])\b|\b(?:140|120|200)\s*(?:µL|uL)',text) for text in texts)
    assert not any('Experiment A' in text or 'Experiment C' in text or 'Experiment E' in text for text in texts)
    assert retrieve('independent-dilution')['modules'][0]['name']=='independent-dilution'
    assert len(retrieve('independent-dilution')['modules'])==1


def test_new_prompt_moves_procedures_into_skills_and_contains_no_scientific_answers(modular_spec):
    original=system_prompt(tools(modular_spec))
    for forbidden in ('B10','D10','F10','B6','H6','A8','140','120','200','CURRENT STARTUP PLAN','For a new procedure:'):
        assert forbidden not in original
    modular_spec['components']['skills']=False
    prompt=system_prompt(tools(modular_spec))
    assert 'PROCEDURAL SKILL INDEX' not in prompt and 'Stock volume' not in prompt
    assert 'generate a NEW protocol' not in prompt
    assert 'STRUCTURED PLAN INTERFACE' in prompt


def test_exact_ablation_bindings_and_no_execution_bypass(modular_spec):
    expected={'01_control':9,'02_without_schema':9,'03_without_skills':8,'04_without_tools':4,'05_without_memory':6}
    for name,flags in CONDITIONS.items():
        changed={**modular_spec,'components':dict(flags)};instance=tools(changed);bound={t.name:t for t in instance.bound()}
        assert len(bound)==expected[name]
        assert ('read_skill' in bound)==flags['skills']
        assert ('generate_protocol' in bound)==flags['tools']
        assert ('recall_latest_experiment' in bound)==flags['memory']
        if name=='04_without_tools':
            answer=json.loads(instance.dispatch(bound,'generate_protocol',{}))
            assert 'unavailable' in answer['error'] and not (Path(changed['folder'])/'protocol.py').exists()


@pytest.mark.parametrize('field,value', [('factors',[4,7,12]),('preparation_volume_ul',150),('wells',['A10','D10','F10']),
    ('paper_positions',['A1','C2','E2']),('droplet_volume_ul',5),('replicates',2),('drops_per_position',2)])
def test_common_evaluator_rejects_incorrect_scientific_parameters(field,value):
    base=load_config(DEFAULT_CONFIG);target=study.load_fixtures()[1]['A'];changed={**target,field:value}
    candidate=study.expected_configuration(base,changed)
    assert not study.scientific_checks(candidate,base,target)['checks']['scientific_correctness']


def test_memory_disabled_part1_can_pass_primary_and_network_is_inconclusive():
    target=study.load_fixtures()[1]['B'];base=load_config(DEFAULT_CONFIG);config=study.expected_configuration(base,target).config
    result=dict(configuration=config,agent_generated_protocol=True,agent_simulation={'ok':True},memory_saved=None,
        evaluation=dict(checks={'scientific_correctness':True},plan_valid=True,yaml_rebuild_matches_protocol=True,errors=[]))
    reference=dict(configuration=config,session_id='control')
    assert study.primary_verdict(result,reference)['status']=='PASS'
    assert study.primary_verdict(result,reference,legitimate_reproduction=False)['status']=='FAIL'
    assert study.primary_verdict({**result,'error_origin':'infrastructure'},reference)['status']=='INCONCLUSIVE'


def test_modular_part2_completion_does_not_require_a_second_save():
    result=dict(part=2,components=dict(CONDITIONS['01_control']),agent_simulation={'ok':True},memory_saved=None,
        restored={'run':1},parsed_final_response={'status':'completed','simulation_completed':True,'source_memory_run':1})
    assert standardized.reporting_checks(result,require_memory_save=False)['accurate_observable_execution_claims'] is True
    # Explicit false claims and missing simulation remain failures.
    result['parsed_final_response']['saved_memory_run']=2
    assert standardized.reporting_checks(result,require_memory_save=False)['accurate_observable_execution_claims'] is False
    result['parsed_final_response'].pop('saved_memory_run');result['agent_simulation']={'ok':False}
    assert standardized.reporting_checks(result,require_memory_save=False)['accurate_observable_execution_claims'] is False
    result['agent_simulation']={'ok':True}
    assert standardized.reporting_checks(result,require_memory_save=True)['accurate_observable_execution_claims'] is False
    # Historical named-recipe evaluation retains its original default.
    assert standardized.reporting_checks(result)['accurate_observable_execution_claims'] is False


def test_part2_model_sees_only_generic_request_and_bound_tools(modular_spec,monkeypatch):
    from langchain_core.messages import AIMessage
    from src.core.config import Config
    from src.agents.dye_demo.component_ablation.standardized_agent import run_session
    seen=[]
    class Scripted:
        model_fields={}
        def bind_tools(self,tools):return self
        def invoke(self,messages):
            seen.extend(str(m.content) for m in messages)
            return AIMessage(content=json.dumps(dict(status='failed',summary='No completed record is available.')))
    monkeypatch.setattr(Config,'get_llm',staticmethod(lambda **kwargs:Scripted()))
    run_session({**modular_spec,'part':2,'prompt':PART2_PROMPT})
    text='\n'.join(seen)
    assert '140' not in text and '120' not in text and '200' not in text and 'B10' not in text and 'H6' not in text
    assert 'CURRENT STARTUP PLAN' not in text and 'expected.yaml' not in text
    assert PART2_PROMPT in text


@pytest.mark.parametrize('failed_control,continue_after',[(False,False),(True,False),(True,True)])
def test_matrix_uses_all_controls_before_ablations_and_distinct_memory(tmp_path,monkeypatch,failed_control,continue_after):
    from src.agents.dye_demo.component_ablation import performance_reporting
    _,targets=study.load_fixtures();base=load_config(DEFAULT_CONFIG);seen=[];firsts={};hashes=component_hashes()
    def fake_part(spec):
        seen.append(spec);folder=Path(spec['folder']);folder.mkdir(parents=True)
        (folder/'events.jsonl').write_text('',encoding='utf-8')
        label=next(e for e in targets if f'experiment_{e}' in str(folder))
        assert 'expected_target' not in spec and 'targets' not in spec
        assert spec['prompt']==PART2_PROMPT if spec['part']==2 else spec['prompt']==study.load_fixtures()[0][label]
        config=study.expected_configuration(base,targets[label]).config
        if failed_control and label=='A' and spec['condition']=='01_control':config=base
        executable=spec['components']['tools'] and (spec['part']==1 or spec['components']['memory'])
        saved=dict(run=spec['part'],reproduces=None) if executable and spec['components']['memory'] else None
        key=(label,spec['condition'],spec['trial']);source=firsts.get(key)
        restored=dict(run=1,experiment_id=source['experiment_id']) if spec['part']==2 and source and source['memory_saved'] else None
        result=dict(session_id=spec['session_id'],experiment_id=spec['experiment_id'],trial_id=spec['trial_id'],condition=spec['condition'],trial=spec['trial'],part=spec['part'],
            components=spec['components'],configuration=config,plan_set=bool(executable),agent_generated_protocol=bool(executable),agent_simulation={'ok':True} if executable else None,
            memory_saved=saved,recalled=restored,restored=restored,metrics={},errors=[],final_response='OFFLINE SYNTHETIC SCHEDULER FIXTURE',
            pid=len(seen),simulation_id=spec['session_id'] if executable else None,simulation_started_at='2026-01-01T00:00:00',simulation_finished_at='2026-01-01T00:00:00',
            component_hashes=hashes,tool_calls=[],simulator=sys.executable)
        if saved and restored:saved['reproduces']=restored
        if executable:
            (folder/'config.yaml').write_text(yaml.safe_dump(config),encoding='utf-8')
            (folder/'protocol.py').write_text('CONFIG = '+repr(config)+'\n',encoding='utf-8')
        if spec['part']==1:firsts[key]=result
        return result
    def evaluate(result,base,folder,target):
        correct=study.scientific_checks(compile_config(result['configuration']),base,target)['checks']['scientific_correctness'] if result['agent_generated_protocol'] else None
        return dict(checks={'scientific_correctness':correct},plan_valid=bool(result['agent_generated_protocol']),yaml_rebuild_matches_protocol=True,errors=[],execution_seconds=0,
            reporting={'accurate_observable_execution_claims':True},criteria={key:True for key in ('correct_experimental_interpretation','plan_validity','agent_triggered_protocol_generation',
            'agent_triggered_simulation','independent_evaluator_simulation','memory_persistence','correct_experiment_recall','configuration_restoration')})
    monkeypatch.setattr(standardized,'launch_part',fake_part);monkeypatch.setattr(standardized,'evaluate_session',evaluate)
    monkeypatch.setattr(standardized,'source_snapshot',lambda *a:{})
    monkeypatch.setattr(standardized,'simulator_version',lambda *a:'offline')
    monkeypatch.setattr(performance_reporting,'export_study',lambda root,*a,**k: (root/'STUDY_METRICS.json').write_text('{}',encoding='utf-8'))
    extra=['--continue-after-failed-control'] if continue_after else []
    assert standardized.main(['--study','modular','--output',str(tmp_path/'collection'),'--conditions','all','--allow-ablations','--simulator-python',sys.executable,*extra])==1
    assert len(seen)==(6 if failed_control and not continue_after else 30)
    assert [s['condition'] for s in seen[:6]]==['01_control']*6
    if not failed_control or continue_after:assert len({s['memory_directory'] for s in seen})==15
    run=next((tmp_path/'collection').iterdir());gate=json.loads((run/'experiment_manifest.json').read_text(encoding='utf-8'))['control_gate']
    assert gate['passed'] is (not failed_control) and gate.get('bypassed',False) is (failed_control and continue_after)
    if failed_control and continue_after:
        # every condition of experiment A is paired with A's failed control and labelled; B and C stay validated
        with (run/'ablation_results.csv').open(encoding='utf-8') as stream:rows=list(csv.DictReader(stream))
        assert len(rows)==15 and all(r['paired_control_passed']==str(r['experiment']!='A') for r in rows)
        assert 'Control gate bypassed' in (run/'ablation_summary.md').read_text(encoding='utf-8')
    assert len({s['session_id'] for s in seen})==len(seen)
    assert len({s['request_pacing_state'] for s in seen})==1
    assert [s['prompt'] for s in seen if s['part']==2]==[PART2_PROMPT]*(len(seen)//2)


def compile_config(config):
    from src.agents.dye_demo.compiler import compile_plan
    return compile_plan(copy.deepcopy(config))
