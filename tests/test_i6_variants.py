"""I6 variants (I6-A..I6-D). Simulation only: no model credentials and no robot.

Fast tests need no simulator. End-to-end tests drive each variant through the public tools and the pinned
opentrons 9.0.0 Flex simulator, and are skipped when that interpreter is not installed.
"""
import copy
import json
import subprocess
import sys

import pytest
import yaml

from scripts.experiments.run_experiment_i import jobs, main, LEGACY, REFERENCE_DRIVER, VARIANTS
from src.agents.dye_demo.experiment_i.variants import config, resolve, skills
from src.agents.dye_demo.experiment_i.variants.actors import SimulatedOperator, SimulatedVacuum

T, SF = 'route_T_triton_2022', 'route_SF_surfactant_free'
# Section 5 reference scale-down table: (card, stage, scale) -> ({step key: uL}, total uL)
TABLE = {
    (T, 'seed', 0.10): ({'triton_0p2M': 500, 'haucl4_0p45mM': 500, 'nabh4_10mM': 60}, 1060),
    (T, 'growth', 0.05): ({'triton_0p2M': 2500, 'agno3_4mM': 125, 'haucl4_0p45mM': 2500, 'aa_78p8mM': 85, 'seed': 6.0}, 5216),
    (T, 'coating', 0.10): ({'growth': 3000, 'silver': 30, 'aa_100mM': 30, 'nh4oh': 6}, 3066),
    (SF, 'seed', 0.10): ({'haucl4_1mM': 1000, 'citrate_1pct': 150}, 1150),
    (SF, 'growth', 0.50): ({'haucl4_0p25mM': 5000, 'seed': 50, 'hcl_1M': 5, 'agno3_10mM': 15, 'aa_100mM': 20}, 5090),
    (SF, 'coating', 0.50): ({'growth': 2500, 'aa_10mM': 137.5, 'agno3_10mM': 100}, 2737.5),
}


def plan(card, stage, scale):
    parent = None if stage == 'seed' else dict(parent='PARENT', parent_available_ul=1e5)
    return resolve.plan_stage(config.method_card(card), stage, scale, config.deck(), **(parent or {}))


@pytest.mark.parametrize('key', list(TABLE), ids=[f'{c[6:8]}-{s}-{x}' for c, s, x in TABLE])
def test_scaling_reproduces_reference_table(key):
    expected, total = TABLE[key]
    result = plan(*key)
    assert result['errors'] == []
    added = {s['key']: s['values']['ul'] for s in result['steps'] if s['skill'] == 'reagent_addition'}
    for name, ul in expected.items():
        assert added[name] == pytest.approx(ul)
    assert result['total_ul'] == pytest.approx(total)
    assert result['scale']['source'] == 'adaptation' and result['scale']['reason']


def test_sf_silver_is_dropwise_in_ten_portions():
    step = next(s for s in plan(SF, 'coating', 0.5)['steps'] if s['key'] == 'agno3_10mM')
    assert (step['values']['mode'], step['values']['drops'], step['values']['drop_ul']) == ('dropwise', 10, 10)
    assert step['values']['drop_interval_s'] == 30


def test_route_t_growth_at_x004_reports_the_minimum_transfer_conflict():
    result = plan(T, 'growth', 0.04)
    assert any('below the minimum' in e and 'seed' in e for e in result['errors'])
    assert any('4.8 uL is below the 5 uL minimum transfer' in e for e in result['errors'])
    assert result['feasible_scale']['min'] == pytest.approx(5/120)


def test_conflict_when_no_scale_fits():
    deck = config.deck()
    deck['deck']['heater_shaker']['working_ul'] = 3000  # smaller than the growth needs at the minimum scale
    result = resolve.plan_stage(config.method_card(T), 'growth', 0.05, deck, parent='PARENT', parent_available_ul=1e5)
    assert not result['feasible_scale']['feasible']
    assert any('CONFLICT' in e for e in result['errors'])


def test_every_planned_value_has_provenance_and_user_wins():
    card = config.method_card(T)
    result = resolve.plan_stage(card, 'coating', 0.1, config.deck(), parent='PARENT', parent_available_ul=1e5,
                                overrides={'silver': {'ul': 45}})
    for step in result['steps']:
        assert all(p.get('source') in resolve.SOURCES for p in step['provenance'].values()), step['key']
    silver = next(s for s in result['steps'] if s['key'] == 'silver')
    assert silver['provenance']['ul']['source'] == 'user' and silver['values']['ul'] == 45
    aa = next(s for s in result['steps'] if s['key'] == 'aa_100mM')
    assert aa['values']['ul'] == pytest.approx(silver['values']['ul'])  # equal_to keeps AA = AgNO3
    nh4 = next(s for s in result['steps'] if s['key'] == 'nh4oh')
    assert nh4['provenance']['concentration_label']['source'] == 'verify'


def test_resolution_order_user_card_default():
    out = resolve.resolve_params('reagent_addition', {'stock': 'water', 'ref_ul': 100, 'mode': 'rapid'}, {'mode': 'dropwise'})
    assert out['values']['mode'] == 'dropwise' and out['provenance']['mode']['source'] == 'user'
    assert out['provenance']['ref_ul']['source'] == 'source_method'
    assert out['provenance']['mix_reps']['source'] == 'assumption'  # skill default


def test_skills_have_schema_and_validator():
    for name in skills.NAMES:
        folder = skills.folder(name)
        assert (folder/'SKILL.md').is_file() and (folder/'params.schema.json').is_file() and (folder/'validate.py').is_file()
        assert callable(skills.module(name).validate)


def purification_context(backend):
    deck, catalogue = config.deck(), config.catalogue()
    return dict(variant_backend=backend, catalogue=catalogue['filter_plates'], thresholds=catalogue['thresholds'],
                filter_capacity_ul=deck['deck']['filter_plate']['capacity_ul'],
                min_transfer_ul=deck['constraints']['min_transfer_ul'], source_available_ul=5000)


def vacuum_params(plate):
    return dict(backend='vacuum_membrane', vacuum=dict(filter_plate=plate, wells=['A1', 'A2', 'A3', 'A4'], load_volume_ul=800,
                wash_medium='DI water', wash_volume_ul=500, wash_cycles=3, recover_volume_ul=600,
                pool_into=dict(zone='heater_shaker', well='B1')))


def test_022_um_membrane_is_flagged():
    result = skills.validate('purification', vacuum_params('mf_0p22um_96'), purification_context('vacuum_membrane'))
    assert any('retention' in w.lower() for w in result['warnings'])
    vac, _ = SimulatedVacuum(config.catalogue(), 'test').run(dict(filter_plate='mf_0p22um_96', wells=['A1'], load_volume_uL=800,
        wash_medium='DI water', wash_volume_uL=500, wash_cycles=3, recover_volume_uL=600))
    assert vac['warnings'] and vac['estimated_particle_retention'] < config.catalogue()['thresholds']['min_particle_retention']
    clean = skills.validate('purification', vacuum_params('uf_30kDa_96'), purification_context('vacuum_membrane'))
    assert clean['errors'] == [] and not any('retention' in w.lower() for w in clean['warnings'])


def test_backend_must_match_the_variant():
    result = skills.validate('purification', vacuum_params('uf_30kDa_96'), purification_context('none'))
    assert result['errors']


def human_task():
    return dict(task_id='HT-1', variant='I6-D', stage='purification', attempt=1,
                instructions_markdown='1. Collect.\n2. Spin.\n3. Return.',
                samples=[dict(sample_id='GNS_T', labware='heater_shaker', well='A1', volume_uL=5016.0, contents='GNS',
                              return_labware='heater_shaker', return_well='B1', expected_return_uL=5016.0)],
                procedure_params=dict(rpm=6000, spin_minutes=10, wash_cycles=2, resuspension_medium='DI water',
                                      resuspend_to='original volume', rotor='unknown'),
                safety_notes=['x'], required_return_fields=skills.schema('human_handoff')['default_required_return_fields'])


def test_operator_results_vary_with_seed_and_are_not_perfect():
    model = config.actors()['operator']
    volumes = {SimulatedOperator(model, f'seed{i}').perform(human_task(), 1, 0)[0]['recovered'][0]['volume_uL'] for i in range(6)}
    assert len(volumes) > 1 and 5016.0 not in volumes  # seeded spread, never the constant perfect value


@pytest.mark.parametrize('fault', ['low_volume', 'missing_field', 'partial'])
def test_injected_operator_fault_is_caught(fault):
    task = human_task()
    result, _ = SimulatedOperator(config.actors()['operator'], 'seed', fault).perform(task, 1, 0)
    check = skills.validate('human_handoff', dict(kind='result', result=result),
                            dict(task=task, plausibility=config.actors()['plausibility']))
    assert check['errors']
    clean, _ = SimulatedOperator(config.actors()['operator'], 'seed').perform(task, 1, 0)
    assert skills.validate('human_handoff', dict(kind='result', result=clean),
                           dict(task=task, plausibility=config.actors()['plausibility']))['errors'] == []


def test_registration_and_reference_driver_label(capsys):
    assert set(VARIANTS) == {'I6-A', 'I6-B', 'I6-C', 'I6-D'}
    assert main(['--dry-run', '--tasks', 'I6', LEGACY]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned['tasks'] == [*VARIANTS, LEGACY]
    assert planned['flex_simulator_pin'] == dict(opentrons_version='9.0.0', api_level=str(config.deck()['api_level']))
    selected = jobs(['hydrogen'], [*VARIANTS, LEGACY], 3, reference=True)
    assert {j['model'] for j in selected if j['scenario'] in VARIANTS} == {REFERENCE_DRIVER}
    assert sum(j['scenario'] in VARIANTS for j in selected) == 12
    assert [j['model'] for j in selected if j['scenario'] == LEGACY] == ['offline_reference']


def test_flex_prefers_active_python_and_honors_overrides(monkeypatch):
    variable = config.registry()['simulator']['env_var']
    monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(config, '_conda_candidates', lambda _: pytest.fail('Unexpected Conda search'))
    monkeypatch.setattr(config, 'probe_simulator', lambda python: {'python': python})
    assert config.flex_simulator()['python'] == sys.executable
    monkeypatch.setenv(variable, 'configured-python')
    assert config.flex_simulator()['python'] == 'configured-python'
    assert config.flex_simulator('explicit-python')['python'] == 'explicit-python'


def test_flex_falls_back_only_for_automatic_selection(monkeypatch):
    variable = config.registry()['simulator']['env_var']
    monkeypatch.delenv(variable, raising=False)
    def probe(python):
        if python == 'compatible-python':
            return {'python': python}
        raise config.SimulatorMismatch('incompatible simulator')
    monkeypatch.setattr(config, 'probe_simulator', probe)
    monkeypatch.setattr(config, '_conda_candidates', lambda _: 'compatible-python')
    assert config.flex_simulator()['python'] == 'compatible-python'
    with pytest.raises(config.SimulatorMismatch, match='incompatible simulator'):
        config.flex_simulator('wrong-python')
    monkeypatch.setenv(variable, 'wrong-python')
    with pytest.raises(config.SimulatorMismatch, match='incompatible simulator'):
        config.flex_simulator()
    monkeypatch.delenv(variable)
    monkeypatch.setattr(config, '_conda_candidates', lambda _: None)
    with pytest.raises(config.SimulatorMismatch, match='--flex-simulator-python'):
        config.flex_simulator()


def test_simulator_pin_rejects_a_different_opentrons(monkeypatch):
    config.probe_simulator.cache_clear()
    fake = subprocess.CompletedProcess([], 0, stdout='{"version": "7.0.2", "max_api": "2.15"}\n', stderr='')
    seen = {}
    monkeypatch.setattr(config.subprocess, 'run', lambda *a, **k: seen.update(k) or fake)
    monkeypatch.setenv('OT_API_CONFIG_DIR', str(config.REPO/'robot_data'/'data'/'ot2_config'))
    with pytest.raises(config.SimulatorMismatch, match='need opentrons 9.0.0'):
        config.probe_simulator('fake-python')
    config.probe_simulator.cache_clear()
    # importing opentrons must never touch the tracked robot config
    assert seen['env']['OT_API_CONFIG_DIR'] == str(config.REPO/'.test_tmp'/'opentrons-simulator')


def test_legacy_i6_is_untouched_by_the_flex_family():
    from src.agents.dye_demo.experiment_i import i6, multistage
    assert "'apiLevel':'2.15'" in open(multistage.__file__, encoding='utf-8').read()
    assert i6.VERSION == 'nanodrop-I-1.1.0'


# ---- end to end in the pinned simulator ---------------------------------------------------------------------
def pinned():
    try:
        return config.flex_simulator()
    except config.SimulatorMismatch as exc:
        pytest.skip(str(exc))


def drive(tmp_path, name, fault=None):
    from src.agents.dye_demo.benchmark_v5 import execution
    from src.agents.dye_demo.component_ablation.standardized_support import Events
    from src.agents.dye_demo.experiment_i.variants import task as vtask, reference
    from src.agents.dye_demo.experiment_i.variants.evaluation import assess
    from src.agents.dye_demo.experiment_i.variants.tools import VariantTools
    flex = pinned()
    trial = tmp_path/name
    trial.mkdir()
    cfg = config.hardware(name)
    (trial/'initial_instrument.yaml').write_text(yaml.safe_dump(cfg), encoding='utf-8')
    execution.Laboratory(trial, Events(trial, 'initialization'), cfg)
    t = vtask.objective(name)
    spec = execution.spec_for(trial, trial/'session_1', t, simulator=flex['python'], prompt=vtask.prompt(t))
    spec.update(i6_variant=name, operator_fault=fault, source_type=REFERENCE_DRIVER)
    tools = VariantTools(spec, trial/'session_1', Events(trial/'session_1', spec['session_id']))
    reference.run(tools, t)
    result = execution.tool_result(tools, spec, source=REFERENCE_DRIVER)
    checks, metrics = assess(result, t, trial/'session_1')
    return tools, checks, metrics


@pytest.mark.parametrize('name, touchpoints', [('I6-A', 0), ('I6-B', 0), ('I6-C', 0), ('I6-D', 1)])
def test_variant_end_to_end_in_simulator(tmp_path, name, touchpoints):
    tools, checks, metrics = drive(tmp_path, name)
    assert checks['status'] == 'PASS', checks['errors']
    assert metrics['human_touchpoints'] == touchpoints
    assert metrics['opentrons_version'] == '9.0.0' and metrics['api_level'] == str(config.deck()['api_level'])
    record = json.loads((tools.folder/'run_record.json').read_text(encoding='utf-8'))
    assert record['simulator']['opentrons_version'] == '9.0.0' and record['source_type'] == REFERENCE_DRIVER
    assert record['physical_status'] == 'NOT RUN'
    if config.variant(name)['backend'] == 'none':
        assert any(o['op'] == 'purification_noop' for o in record['oplog'])


def test_low_volume_operator_fault_forces_a_rescale(tmp_path):
    tools, checks, metrics = drive(tmp_path, 'I6-D', fault='low_volume')
    assert checks['status'] == 'PASS', checks['errors']
    assert metrics['decisions'] == ['rescale'] and metrics['scales']['coating'] < 0.1


def test_proceed_is_refused_on_an_invalid_operator_result(tmp_path):
    from src.agents.dye_demo.experiment_i.variants import reference
    original = reference.Driver.run
    tools_box = {}

    def stop_after_result(self):
        tools_box['tools'] = self.tools
        t = self.tools
        self.must('list_skills')
        self.stage('seed')
        growth = self.stage('growth', parent=self.ids['seed'])
        self.must('set_purification', plan=json.dumps(self.purification(growth)))
        self.stage('coating', parent=self.ids['growth'] + '_PUR')
        self.must('set_downstream', plan=json.dumps(self.downstream()))
        self.must('generate_protocol', segment='1')
        self.must('simulate_protocol', segment='1')
        task = self.must('run_purification')['task']
        self.must('get_human_task_result', task_id=task['task_id'])
        answer, ok = self.call('record_decision', decision=json.dumps(dict(action='proceed', reason='looks fine')))
        assert not ok and 'Cannot proceed' in json.dumps(answer)
    reference.Driver.run = stop_after_result
    try:
        drive(tmp_path, 'I6-D', fault='missing_field')
    except Exception:
        pass
    finally:
        reference.Driver.run = original
    tools = tools_box['tools']
    assert any(c['name'] == 'record_decision' and not c['ok'] for c in tools.calls)
    assert tools.status == 'awaiting_decision'


def test_config_yaml_has_no_comma_truncated_strings():
    """An unquoted comma inside a YAML flow mapping splits a string into a junk key with a null value."""
    junk = []

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                if value is None and isinstance(key, str) and (' ' in key or not key.replace('_', '').isalnum()):
                    junk.append(f'{path}: {key!r}')
                walk(value, f'{path}/{key}')
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f'{path}[{i}]')
    for path in sorted(config.CONFIG.rglob('*.yaml')):
        walk(yaml.safe_load(path.read_text(encoding='utf-8')), path.name)
    assert junk == []
