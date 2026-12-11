"""V4 D-only resource, ordering, physical guard and schema-free interface checks."""
import copy
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.experiments import run_synthesis_ablation_v4 as runner
from src.agents.dye_demo.component_ablation import v4_workflow as v4
from src.agents.dye_demo.component_ablation.plans import export_protocol, yaml_matches_protocol
from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.redteam.fake_opentrons import FakeProtocol, FakePipette, load_protocol_module


@pytest.fixture
def design():
    base = yaml.safe_load((REPO / v4.V4_INSTRUMENT).read_text())
    target = yaml.safe_load((REPO / 'configs/experiments/nanodrop_synthesis_v4/expected.yaml').read_text())['experiments']['D']
    return base, target


def test_runner_contains_only_d_and_reuses_work_environment():
    args = runner.prepare_argv(['--experiments', 'all', '--profile', 'configs/work/agent.yaml'])
    assert runner.EXPERIMENTS.keys() == {'D'}
    assert args[args.index('--max-turns') + 1] == '48'
    assert Path(args[args.index('--output') + 1]).name == 'synthesis_v4'
    for name in ('A', 'B', 'C', 'E', 'F'):
        with pytest.raises(SystemExit, match='Unknown experiment'):
            runner.prepare_argv(['--experiments', name])


def test_target_resources_concentrations_and_schema_free_plan(design, tmp_path):
    base, target = design
    compiled = v4.v4_expected_configuration(base, target)
    assert compiled.plan.tips_needed == 81
    assert len(set(compiled.plan.print_positions)) == 52
    assert len(compiled.plan.dilutions) == 27  # 24 products, two reporters, water
    for reaction in target['synthesis_batch']['reactions']:
        assert sum(s['volume_ul'] for s in reaction['steps'] if s['kind'] == 'add') == 210
    reference = (0.36 / 1.044, 0.02 / 1.044, 0.6 / 1.044)
    d06 = (2 * 36 / 210, 0.5 * 8 / 210, 10 * 12 / 210)
    assert all(abs(new / old - 1) < 0.006 for new, old in zip(d06, reference))
    reporter = {d['well']: d for d in target['dilutions']}
    assert 100 / reporter['C1']['factor'] == 10
    assert 10 / reporter['C2']['factor'] == 1
    plain = v4.read_v4_text_plan(v4.plain_v4_plan(target), base)
    plain_compiled = v4.compile_v4_plan(v4.apply_v4_plan_dict(plain, base))
    assert plain_compiled.ok, plain_compiled.errors
    assert v4.canonical_v4_science_projection(plain_compiled.config) == v4.canonical_v4_science_projection(compiled.config)
    config, protocol = export_protocol(compiled, tmp_path)
    assert yaml_matches_protocol(config, protocol)


@pytest.mark.parametrize('defect', ['single_capacity', 'air_gap', 'plate_order', 'inventory', 'tip_budget', 'minimum_transfer'])
def test_resource_failures_are_refused(design, defect):
    base, target = design
    if defect == 'single_capacity':
        target['synthesis_batch']['reactions'][3]['steps'][5]['volume_ul'] = 21
    elif defect == 'air_gap':
        base['liquid_handling']['synthesis_air_gap_ul'] = 1
    elif defect == 'plate_order':
        target['dilutions'][-3], target['dilutions'][-2] = target['dilutions'][-2], target['dilutions'][-3]
    elif defect == 'inventory':
        base['materials']['gold_precursor']['virtual_available_ul'] = 2700
    elif defect == 'tip_budget':
        base['tips']['start_tip'] = 'H12'
    else:
        target['synthesis_batch']['reactions'][0]['steps'][2]['volume_ul'] = 3
    compiled = v4.compile_v4_plan(v4.apply_v4_plan_dict(target, base))
    assert not compiled.ok, defect


@pytest.mark.parametrize('defect', ['premix_delay', 'final_drying', 'sample_identity', 'mapping'])
def test_independent_evaluator_detects_scientific_changes(design, defect):
    base, target = design
    bad = copy.deepcopy(target)
    if defect == 'premix_delay':
        bad['synthesis_batch']['reactions'][0]['steps'][4]['seconds'] = 9
    elif defect == 'final_drying':
        bad['final_drying_s'] = 0
    elif defect == 'sample_identity':
        bad['synthesis_batch']['reactions'][0]['sample_id'] = 'incorrect_identity'
    else:
        bad['print_jobs'][0]['positions'] = ['H1', 'H2']
    compiled = v4.compile_v4_plan(v4.apply_v4_plan_dict(bad, base))
    assert compiled.ok, compiled.errors
    assert not v4.v4_scientific_checks(compiled, base, target)['checks']['scientific_correctness']


def test_derived_display_labels_do_not_fail_a_correct_experiment(design):
    base, target = design
    renamed = copy.deepcopy(target)
    for i, dilution in enumerate(renamed['dilutions']):
        dilution['sample_id'] = f'preparation_{i+1}'
    for i, job in enumerate(renamed['print_jobs']):
        job['sample_id'] = f'deposition_{i+1}'
    compiled = v4.compile_v4_plan(v4.apply_v4_plan_dict(renamed, base))
    assert compiled.ok, compiled.errors
    original = copy.deepcopy(compiled.config)
    assert v4.v4_scientific_checks(compiled, base, target)['checks']['scientific_correctness']
    assert v4.canonical_v4_science_projection(compiled.config) == v4.canonical_v4_science_projection(
        v4.v4_expected_configuration(base, target).config)
    # Scoring does not relabel actual artifacts or relax synthesis IDs. Exact
    # configuration/protocol reproduction still compares the saved originals.
    assert compiled.config == original
    assert compiled.config['v4_workflow']['dilutions'][0]['sample_id'] == 'preparation_1'
    assert compiled.config != v4.v4_expected_configuration(base, target).config


@pytest.mark.parametrize('defect', ['underfilled_reactions', 'double_water_controls'])
def test_label_fix_still_rejects_the_observed_25_model_errors(design, defect):
    base, target = design
    bad = copy.deepcopy(target)
    for dilution in bad['dilutions']:
        dilution['sample_id'] += '_other_label'
    if defect == 'underfilled_reactions':
        for reaction in bad['synthesis_batch']['reactions']:
            reaction['steps'][0]['volume_ul'] -= 18
        expected_failure = 'synthesis_steps_and_sample_ids_exact'
    else:
        water = next(job for job in bad['print_jobs'] if job['source_well'] == 'C3')
        water.update(layers=2, drying_interval_s=30)
        expected_failure = 'deposition_mapping_layers_and_timing_exact'
    compiled = v4.compile_v4_plan(v4.apply_v4_plan_dict(bad, base))
    assert compiled.ok, compiled.errors  # executable does not imply correct goals
    checks = v4.v4_scientific_checks(compiled, base, target)['checks']
    assert checks[expected_failure] is False and checks['scientific_correctness'] is False


def test_executable_trace_has_single_reduction_immediate_mix_and_no_heat(design, tmp_path, monkeypatch):
    base, target = design
    compiled = v4.v4_expected_configuration(base, target)
    _, path = export_protocol(compiled, tmp_path)
    module = load_protocol_module(path)
    context = FakeProtocol()
    context.is_simulating = lambda: True
    monkeypatch.setattr(FakePipette, 'move_to', lambda self, location: self.log.append(('move_to', location.key())), raising=False)
    module.run(context)
    log = context.log
    assert not any('temperature' in row[0] or row[0] == 'deactivate' for row in log)
    additions = [(i, row) for i, row in enumerate(log) if row[0] == 'aspirate' and
                 row[2][0] == 'tuberack_3dprint_20ml_8vials_v2' and row[2][1] == 'A4']
    assert [row[1] for _, row in additions] == [8, 12, 16, 20] * 3
    assert len({row[3] for _, row in additions}) == 12  # never return mixed tip to stock
    for index, row in additions:
        next_aspiration = next(item for item in log[index+1:] if item[0] == 'aspirate')
        assert next_aspiration[2][0] == 'opentrons_24_aluminumblock_nest_1.5ml_snapcap'
        assert next_aspiration[1] == 15
        assert next_aspiration[3] == row[3]
    actual_tips = list(dict.fromkeys(row[1] for row in log if row[0] == 'pick_up_tip'))
    assert actual_tips == [t.tip for t in compiled.plan.tips]
    assert all(4 <= row[1] <= 20 for row in log if row[0] == 'aspirate')
    comments = [text for text in context.comments if 'V4 reaction ' in text]
    assert len(comments) == 24
    for i in range(12):
        assert f'D{i+1:02d}' in comments[2*i] and 'start' in comments[2*i]
        assert f'D{i+1:02d}' in comments[2*i+1] and 'complete' in comments[2*i+1]
    assert [row[1] for row in log if row[0] == 'delay'][-1] == 600


def test_live_protocol_context_is_refused_before_any_operation(design, tmp_path):
    base, target = design
    _, path = export_protocol(v4.v4_expected_configuration(base, target), tmp_path)
    module = load_protocol_module(path)
    context = FakeProtocol()
    context.is_simulating = lambda: False
    with pytest.raises(RuntimeError, match='simulation-only'):
        module.run(context)
    assert context.log == []


def test_fresh_v4_runtime_dispatches_schema_and_parent_evaluator():
    script = '''
import yaml
from pathlib import Path
from types import SimpleNamespace
from src.agents.dye_demo.component_ablation import modular_evaluation as m, skill_library as s
from src.agents.dye_demo.component_ablation.standardized import candidate_configuration
from src.agents.dye_demo.component_ablation.workflow_api import V3ScientificPlan, parse_v3_final_answer
base=yaml.safe_load(Path(m.INSTRUMENT).read_text())
requests,targets=m.load_fixtures()
assert list(requests)==['D'] and V3ScientificPlan.__name__=='V4ScientificPlan'
result={'parsed_final_response':{'proposed_plan':targets['D']},'components':{'schema':True}}
cfg,origin=candidate_configuration(result,base)
assert cfg['protocol_version']==22 and origin=='evaluator_decoded_final_proposal_only'
assert s.component_hashes()['plan_schema']
assert '16_ai_agent_v4_nanostar_workflow.py' in str(s.component_hashes())
assert 'D01' not in s.retrieve('nanoparticle-synthesis')['procedure']
tools=SimpleNamespace(initial=base,resources=None,components={'schema':False,'skills':False})
prompt=s.system_prompt(tools)
assert 'reaction-step Markdown table' in prompt and 'heating temperature/duration' not in prompt
assert '5 repetitions' not in prompt and '10 immediate' not in prompt
assert parse_v3_final_answer('{"status":"completed","summary":"simulation only"}')[0]['status']=='completed'
print('V4 runtime and parent-only proposed-plan evaluation passed')
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=REPO,
                            env=dict(os.environ, ABLATION_REQUEST_SET='synthesis_v4'),
                            text=True, capture_output=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
