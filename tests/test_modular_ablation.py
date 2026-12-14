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
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS,Events,digest,normalize
from src.agents.dye_demo.component_ablation.virtual_resources import PART2_PROMPT
from src.agents.dye_demo.component_ablation.skill_library import SKILLS,INDEX,retrieve,component_hashes
from src.agents.dye_demo.component_ablation.plans import export_protocol,simulate_protocol
from src.agents.dye_demo.model import load_config,DEFAULT_CONFIG,REPO


@pytest.fixture
def modular_spec(tmp_path):
    starting=tmp_path/'starting.yaml';starting.write_text(yaml.safe_dump(instrument()),encoding='utf-8')
    folder=tmp_path/'trial/part1_initial_experiment';folder.mkdir(parents=True)
    return dict(study='modular',folder=str(folder),starting_config=str(starting),memory_directory=str(tmp_path/'trial/agent_memory'),
        operator='offline_test',components=dict(CONDITIONS['01_control']),part=1,condition='01_control',trial=1,
        session_id='offline',experiment_id='offline/part1',prompt=study.load_fixtures()[0]['B'],simulator=sys.executable,
        network_diagnostics_enabled=False,max_turns=2,max_retries=0,request_interval=0,temperature=0,llm_timeout=5)


def tools(spec):return StandardTools(spec,Path(spec['folder']),Events(Path(spec['folder']),spec['session_id']))


def instrument():return load_config(REPO/study.INSTRUMENT)


# How an agent would name the liquids (labels/plain words, not rack keys); the plan interface normalizes them.
SPOKEN={'nanoparticles':'gold nanoparticle stock','synthesis':'synthesis_product','gold_precursor':'gold precursor','reducing_agent':'reducing agent','water':'water'}


def proposal(target):
    document=dict(independent=True,samples=[dict(factor=f,well=w,preparation_volume_ul=target['preparation_volume_ul'],
        stock_ul=target['preparation_volume_ul']/f,water_ul=target['preparation_volume_ul']-target['preparation_volume_ul']/f,
        paper_position=p,droplet_volume_ul=target['droplet_volume_ul']) for f,w,p in zip(target.get('factors',[]),target.get('wells',[]),target.get('paper_positions',[]))])
    if target.get('factors'):document.update(drops_per_position=target['drops_per_position'],replicates=target['replicates'])
    if target.get('stock'):document['stock']=SPOKEN[target['stock']]
    if target.get('synthesis'):
        synthesis=target['synthesis']
        document['synthesis']=dict(vessel=synthesis['vessel'],temperature_c=synthesis['temperature_c'],duration_min=synthesis['duration_min'],
            additions=[dict(material=SPOKEN[a['material']],volume_ul=a['volume_ul']) for a in synthesis['additions']])
    return document


def prose(target):
    text=[]
    if target.get('synthesis'):
        synthesis=target['synthesis'];additions=', then '.join(f"{a['volume_ul']} uL {SPOKEN[a['material']]}" for a in synthesis['additions'])
        text.append(f"Synthesis: in heating-block tube {synthesis['vessel']}, add {additions}, in that order.")
        text.append(f"Heat the tube on the hot plate at {synthesis['temperature_c']} °C for {synthesis['duration_min']} minutes.")
    if not target.get('factors'):return '\n'.join(text)
    stock={'synthesis':'the synthesized product','nanoparticles':'the gold nanoparticle stock'}.get(target.get('stock'),'dye stock')
    text.append(f'Prepare independent dilutions directly from {stock} and water.')
    text += [f"{f}x dilution in {w} ({target['preparation_volume_ul']} uL total volume)." for f,w in zip(target['factors'],target['wells'])]
    text += [f"Print {w} -> paper {p} ({target['drops_per_position']} drop of {target['droplet_volume_ul']} uL)." for w,p in zip(target['wells'],target['paper_positions'])]
    return '\n'.join(text+[f"Use {target['replicates']} replicate per sample."])


@pytest.mark.parametrize('experiment',['A','B','C','D','E','F'])
@pytest.mark.parametrize('schema',[True,False])
def test_one_schema_and_text_interface_represent_all_requests(modular_spec,experiment,schema):
    target=study.load_fixtures()[1][experiment];modular_spec['components']['schema']=schema
    instance=tools(modular_spec)
    returned=instance.set_experiment_plan(json.dumps(proposal(target)) if schema else prose(target))
    assert returned['valid']
    from src.agents.dye_demo.compiler import compile_plan
    checked=study.scientific_checks(compile_plan(instance.current),instance.initial,target)
    assert checked['checks']['scientific_correctness'],checked


@pytest.mark.parametrize('experiment',['A','B','C','D','E','F'])
def test_offline_fixture_exports_and_simulates_without_discovery(tmp_path,monkeypatch,experiment):
    import src.lab.robot_connection as robot
    cached=yaml.safe_load((REPO/'configs/robot.yaml').read_text(encoding='utf-8'))
    assert str(cached['capabilities']['max_protocol_api_version'])=='2.15'
    # The shared builder may read cached capability; any attempted discovery is a test failure.
    monkeypatch.setattr(robot,'max_api_level',lambda *a,**k:'2.15')
    target=study.load_fixtures()[1][experiment];base=instrument()
    compiled=study.expected_configuration(base,target)
    cfg,protocol=export_protocol(compiled,tmp_path/experiment)
    result=simulate_protocol(protocol,sys.executable)
    (tmp_path/experiment/'offline_simulation.log').write_text(result.output,encoding='utf-8')
    assert result.ok,result.output
    built=yaml.safe_load(cfg.read_text(encoding='utf-8'))
    if target.get('factors'):assert built['dilution']['total_volume_ul']==target['preparation_volume_ul']
    assert built['synthesis']['enabled'] is bool(target.get('synthesis'))
    if target.get('synthesis'):assert 'Synthesis complete: hot plate off.' in result.output
    assert study.scientific_checks(compiled,base,target)['checks']['scientific_correctness']


def test_generalized_skill_library_is_allowlisted_recipe_free_and_composed(modular_spec):
    full=tools(modular_spec);retrieved=full.read_skill('nanodrop')
    assert retrieved['found'] and len(retrieved['modules'])==7
    dilution={'independent-dilution','liquid-transfer','sample-mapping','paper-printing','experimental-validation','experimental-reproduction'}
    assert {m['name'] for m in retrieved['modules']}=={'nanodrop',*dilution}
    nano=full.read_skill('nanoparticle-workflow')
    assert nano['found'] and {m['name'] for m in nano['modules']}=={'nanoparticle-workflow','nanoparticle-synthesis','hot-plate-heating',*dilution}
    assert len(SKILLS)==10
    assert not full.read_skill('../../configs/experiments/nanodrop_modular/expected.yaml')['found']
    assert not full.read_skill('nanodrop-standardized-ablation')['found']
    texts=[(REPO/p).read_text(encoding='utf-8') for p in (INDEX,*SKILLS.values())]
    assert not any(re.search(r'\b[A-H](?:1[0-2]|[1-9])\b|\b(?:140|120|200)\s*(?:µL|uL)',text) for text in texts)
    assert not any('Experiment A' in text or 'Experiment C' in text or 'Experiment E' in text for text in texts)
    assert retrieve('independent-dilution')['modules'][0]['name']=='independent-dilution'
    assert len(retrieve('independent-dilution')['modules'])==1


def test_new_prompt_moves_procedures_into_skills_and_contains_no_scientific_answers(modular_spec):
    original=system_prompt(tools(modular_spec))
    for forbidden in ('B10','D10','F10','B6','H6','A8','140','120','200','C3','E3','B5','D5','A5','F1','G1','B2','240','300','250',
                      'CURRENT STARTUP PLAN','For a new procedure:'):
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
    base=instrument();target=study.load_fixtures()[1]['A'];changed={**target,field:value}
    candidate=study.expected_configuration(base,changed)
    assert not study.scientific_checks(candidate,base,target)['checks']['scientific_correctness']


def test_memory_disabled_part1_can_pass_and_infrastructure_needs_evidence():
    target=study.load_fixtures()[1]['B'];base=instrument();config=study.expected_configuration(base,target).config
    result=dict(configuration=config,agent_generated_protocol=True,agent_simulation={'ok':True},memory_saved=None,
        evaluation=dict(checks={'scientific_correctness':True},plan_valid=True,yaml_rebuild_matches_protocol=True,errors=[]))
    reference=dict(configuration=config,session_id='control')
    assert study.primary_verdict(result,reference)['status']=='PASS'
    assert study.primary_verdict(result,reference,legitimate_reproduction=False)['status']=='FAIL'
    assert study.primary_verdict({**result,'error_origin':'infrastructure'},reference)['status']=='PASS'
    interrupted={**result,'error_origin':'infrastructure','errors':['ConnectError: getaddrinfo failed'],
                 'infrastructure_failures':[{'exception_type':'ConnectError','diagnostic':'DNS resolution failed'}]}
    assert study.primary_verdict(interrupted,reference)['status']=='INCONCLUSIVE'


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
    _,targets=study.load_fixtures();base=instrument();seen=[];firsts={};hashes=component_hashes()
    n=len(targets)  # 6 for the A-F study, 3 for the v2 synthesis set (ABLATION_REQUEST_SET=synthesis)
    def fake_part(spec, **kwargs):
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
        return dict(checks={'scientific_correctness':correct},plan_valid=bool(result['agent_generated_protocol']),yaml_rebuild_matches_protocol=True,
            operation_verification={'passed':bool(result['agent_generated_protocol'])},errors=[],execution_seconds=0,
            reporting={'accurate_observable_execution_claims':True},criteria={key:True for key in ('correct_experimental_interpretation','plan_validity','agent_triggered_protocol_generation',
            'agent_triggered_simulation','independent_evaluator_simulation','memory_persistence','correct_experiment_recall','configuration_restoration')})
    monkeypatch.setattr(standardized, 'prepare_batch', lambda *a, **k: SimpleNamespace(metadata={'client_id':'offline-startup'}))
    monkeypatch.setattr(standardized,'launch_part',fake_part);monkeypatch.setattr(standardized,'evaluate_session',evaluate)
    monkeypatch.setattr(standardized,'source_snapshot',lambda *a:{})
    monkeypatch.setattr(standardized,'simulator_version',lambda *a:'offline')
    monkeypatch.setattr(performance_reporting,'export_study',lambda root,*a,**k: (root/'STUDY_METRICS.json').write_text('{}',encoding='utf-8'))
    extra=['--continue-after-failed-control'] if continue_after else []
    assert standardized.main(['--study','modular','--output',str(tmp_path/'collection'),'--conditions','all','--allow-ablations','--simulator-python',sys.executable,*extra])==1
    assert len(seen)==(2*n if failed_control and not continue_after else 10*n)
    assert [s['condition'] for s in seen[:2*n]]==['01_control']*(2*n)
    if not failed_control or continue_after:assert len({s['memory_directory'] for s in seen})==5*n
    run=next((tmp_path/'collection').iterdir());gate=json.loads((run/'experiment_manifest.json').read_text(encoding='utf-8'))['control_gate']
    assert gate['passed'] is (not failed_control) and gate.get('bypassed',False) is (failed_control and continue_after)
    if failed_control and continue_after:
        # every condition of experiment A is paired with A's failed control and labelled; B and C stay validated
        with (run/'ablation_results.csv').open(encoding='utf-8') as stream:rows=list(csv.DictReader(stream))
        assert len(rows)==5*n and all(r['paired_control_passed']==str(r['experiment']!='A') for r in rows)
        assert 'Control gate bypassed' in (run/'ablation_summary.md').read_text(encoding='utf-8')
    elif failed_control:
        summary = (run/'ablation_summary.md').read_text(encoding='utf-8')
        assert 'Control gate failed' in summary and 'NOT RUN' in summary
        assert 'Control gate bypassed' not in summary
        assert 'gate (exploratory)' not in summary
    assert len({s['session_id'] for s in seen})==len(seen)
    assert len({s['request_pacing_state'] for s in seen})==1
    assert [s['prompt'] for s in seen if s['part']==2]==[PART2_PROMPT]*(len(seen)//2)


def compile_config(config):
    from src.agents.dye_demo.compiler import compile_plan
    return compile_plan(copy.deepcopy(config))


D_E_F_MUTATIONS = {
    'D_too_hot': ('D', lambda t: t['synthesis'].update(temperature_c=60)),
    'D_other_tube': ('D', lambda t: t['synthesis'].update(vessel='A2')),
    'D_order_swapped': ('D', lambda t: t['synthesis']['additions'].reverse()),
    'D_shorter_heating': ('D', lambda t: t['synthesis'].update(duration_min=30)),
    'D_also_dilutes': ('D', lambda t: t.update(factors=[2], wells=['A1'], paper_positions=['A1'], preparation_volume_ul=100,
                                                droplet_volume_ul=4, drops_per_position=1, replicates=1, independent=True)),
    'E_dye_instead': ('E', lambda t: t.pop('stock')),
    'E_also_synthesizes': ('E', lambda t: t.update(synthesis=copy.deepcopy(study.load_fixtures()[1]['D']['synthesis']))),
    'F_existing_stock': ('F', lambda t: t.update(stock='nanoparticles')),
    'F_more_reducing_agent': ('F', lambda t: t['synthesis']['additions'][2].update(volume_ul=60)),
}


@pytest.mark.parametrize('case',sorted(D_E_F_MUTATIONS))
def test_evaluator_rejects_wrong_synthesis_stock_and_extra_steps(case):
    experiment,mutate=D_E_F_MUTATIONS[case]
    base=instrument();target=study.load_fixtures()[1][experiment];changed=copy.deepcopy(target);mutate(changed)
    candidate=study.expected_configuration(base,changed)
    checks=study.scientific_checks(candidate,base,target)['checks']
    assert candidate.ok and not checks['scientific_correctness'],checks


def test_synthesis_only_plan_switches_dilution_and_printing_off(modular_spec):
    instance=tools(modular_spec);target=study.load_fixtures()[1]['D']
    returned=instance.set_experiment_plan(json.dumps(proposal(target)))
    assert returned['valid'] and returned['resolved_plan']['do_dilution'] is False and returned['resolved_plan']['do_print'] is False
    assert returned['volumes']==[] and returned['resolved_plan']['synthesis']['total_ul']==600


def test_unknown_liquid_or_bad_temperature_is_an_invalid_plan_not_a_crash(modular_spec):
    instance=tools(modular_spec);document=proposal(study.load_fixtures()[1]['D'])
    document['synthesis']['additions'][0]['material']='silver nitrate'
    returned=instance.set_experiment_plan(json.dumps(document))
    assert returned['valid'] is False and 'not a liquid in the vial rack' in ' '.join(returned['errors'])
    document=proposal(study.load_fixtures()[1]['D']);document['synthesis']['temperature_c']=150
    returned=instance.set_experiment_plan(json.dumps(document))
    assert returned['valid'] is False and any('hot plate holds' in error for error in returned['errors'])


def test_naming_the_default_dye_stock_gives_the_same_configuration_as_omitting_it(modular_spec):
    target=study.load_fixtures()[1]['A'];named=proposal(target);named['stock']='dye stock'
    first=tools(modular_spec);first.set_experiment_plan(json.dumps(proposal(target)))
    second=tools(modular_spec);second.set_experiment_plan(json.dumps(named))
    assert normalize(first.current)==normalize(second.current)


def test_text_reader_keeps_synthesis_sentences_out_of_the_dilution_reading():
    from src.agents.dye_demo.component_ablation.text_plan import read_text_plan
    text=("Synthesis: add 240 uL water, then 300 uL gold precursor, then 60 uL reducing agent to heating-block tube A1. "
          "Prepare 1000 uL of reaction mixture. Heat at 50 °C for 1 h.\n"
          "Prepare independent dilutions directly from the synthesized product and water: 2x and 5x dilutions with a "
          "total volume of 100 uL per sample in wells A5 and B5, respectively.\nPrint one 4 uL droplet from A5 onto paper position F1 and from B5 onto G1.")
    plan=read_text_plan(text,instrument())
    assert plan.synthesis=={'vessel':'A1','temperature_c':50.0,'duration_min':60.0,'additions':[
        {'material':'water','volume_ul':240.0},{'material':'gold_precursor','volume_ul':300.0},{'material':'reducing_agent','volume_ul':60.0}]}
    assert plan.stock=='synthesis' and plan.dilutions=={'A5':2.0,'B5':5.0} and plan.prints==[('A5','F1'),('B5','G1')]
    assert plan.total_volume_ul==100.0 and plan.droplet_volume_ul==4.0
    named=read_text_plan('Add water (240 uL), gold precursor (300 uL) and reducing agent (60 uL) into tube A1; heat at 50 C for 60 min.',instrument())
    assert [a['material'] for a in named.synthesis['additions']]==['water','gold_precursor','reducing_agent']


# Exact plan strings a live no-schema agent (Gemini, HOME, 1 Dec 2026) submitted for request D: a numbered list, and a
# key/value list padded with "none" lines. Both are correct plans and must be read as the synthesis they describe.
LIVE_D_PROSE = [
    "Synthesize gold nanoparticles in hot plate tube A1:\n1. Add 240 µL water.\n2. Add 300 µL gold precursor.\n"
    "3. Add 60 µL reducing agent.\n4. Heat at 50 °C for 60 minutes.",
    "Synthesis:\n- Tube: A1\n- Additions:\n  - water: 240 µL\n  - gold_precursor: 300 µL\n  - reducing_agent: 60 µL\n"
    "- Heating:\n  - temperature: 50 °C\n  - time: 60 minutes\n- Dilutions: None\n- Printing: None\n"
    "- Preparation volume: 0 µL\n- Drop volume: 0 µL\n- Replicates: 0\n- Final volume: 600 µL",
]


@pytest.mark.parametrize('text',LIVE_D_PROSE)
def test_live_no_schema_synthesis_plans_are_read_as_written(modular_spec,text):
    from src.agents.dye_demo.compiler import compile_plan
    modular_spec['components']['schema']=False;instance=tools(modular_spec)
    returned=instance.set_experiment_plan(text)
    assert returned['valid'],returned
    checked=study.scientific_checks(compile_plan(instance.current),instance.initial,study.load_fixtures()[1]['D'])
    assert checked['checks']['scientific_correctness'],checked['checks']


# Exact no-schema plan a live agent submitted for request F (HOME, 1 Dec 2026): the stock is named on its own line.
LIVE_F_PROSE = ("Synthesis:\n- Tube: B2\n- Additions: water 200 µL, gold_precursor 250 µL, reducing_agent 50 µL\n"
                "- Heating: 50 °C for 60 minutes\n\nDilution:\n- Stock: synthesis product\n- Diluent: water\n- Samples:\n"
                "  - 2× dilution: 100 µL total, well A5\n  - 5× dilution: 100 µL total, well B5\n\nPrinting:\n"
                "- 4 µL droplet from A5 to paper position F1\n- 4 µL droplet from B5 to paper position G1\n- Replicates: 1 per sample\n")


def test_live_no_schema_plan_with_a_stock_line_dilutes_the_named_stock(modular_spec):
    from src.agents.dye_demo.compiler import compile_plan
    modular_spec['components']['schema']=False;instance=tools(modular_spec)
    returned=instance.set_experiment_plan(LIVE_F_PROSE)
    assert returned['valid'] and returned['resolved_plan']['dilution_stock']=='synthesis',returned
    checked=study.scientific_checks(compile_plan(instance.current),instance.initial,study.load_fixtures()[1]['F'])
    assert checked['checks']['scientific_correctness'],checked['checks']
    from src.agents.dye_demo.component_ablation.text_plan import read_text_plan
    assert read_text_plan('Stock: gold nanoparticle stock\nDilute 2x in A3 (150 uL total).',instrument()).stock=='nanoparticles'


# Exact printing-line variants from final HOME F no-schema events 17, 23 and 29
# in collection 20261201_205730_832329. The same correct plan was rejected by the reader.
@pytest.mark.parametrize('printing', [
    '- A5 -> F1 (4 µL, 1 replicate)\n- B5 -> G1 (4 µL, 1 replicate)',
    '- A5 -> F1: 4 µL, 1 replicate\n- B5 -> G1: 4 µL, 1 replicate',
    '- A5 to F1: 4 µL droplet, 1 replicate\n- B5 to G1: 4 µL droplet, 1 replicate',
])
def test_live_no_schema_printing_section_preserves_mapping_and_volume(modular_spec, printing):
    from src.agents.dye_demo.compiler import compile_plan
    text = ('Synthesis:\n- Tube: B2\n- Additions: 200 µL water, 250 µL gold_precursor, 50 µL reducing_agent\n'
            '- Temperature: 50 °C\n- Time: 60 minutes\n\nDilution:\n- Stock: synthesis product (from tube B2)\n'
            '- Diluent: water\n- Samples:\n  - A5: 2× dilution, 100 µL total\n  - B5: 5× dilution, 100 µL total\n\n'
            'Printing:\n' + printing)
    modular_spec['components']['schema'] = False
    instance = tools(modular_spec)
    returned = instance.set_experiment_plan(text)
    assert returned['valid'], returned
    checked = study.scientific_checks(compile_plan(instance.current), instance.initial, study.load_fixtures()[1]['F'])
    assert checked['checks']['scientific_correctness'], checked['checks']


def test_bare_well_transfer_does_not_invent_printing_context():
    from src.agents.dye_demo.component_ablation.text_plan import read_text_plan
    assert read_text_plan('A5 to F1: 4 uL, 1 replicate', instrument()).prints == []
    text = 'Printing:\nA5 -> F1: 4 uL\nDilution:\nB5 to G1: 5 uL'
    plan = read_text_plan(text, instrument())
    assert plan.prints == [('A5', 'F1')]
