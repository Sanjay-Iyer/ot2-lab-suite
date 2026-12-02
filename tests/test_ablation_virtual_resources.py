"""Consumable-aware A-F memory tests. No model/API or physical robot calls."""
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.experiments.validate_ablation_digital_twin import fixture_plan
from src.agents.dye_demo.component_ablation import modular_evaluation as study, standardized
from src.agents.dye_demo.component_ablation import standardized_agent as agent
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS, Events
from src.agents.dye_demo.component_ablation.virtual_resources import reproduction_checks
from src.agents.dye_demo.model import REPO, load_config


@pytest.fixture
def setup(tmp_path, monkeypatch):
    calls=[]
    def fake_simulate(*args):
        calls.append(args)
        return SimpleNamespace(ok=True,output='OFFLINE MOCK SIMULATION',key_lines=[],error_lines=[],summary=lambda:{'ok':True})
    monkeypatch.setattr(agent,'simulate_protocol',fake_simulate)
    start=tmp_path/'starting.yaml';start.write_text(yaml.safe_dump(load_config(REPO/study.INSTRUMENT)),encoding='utf-8')
    def make(part=1,condition='01_control',schema=None):
        folder=tmp_path/'trial'/f'part{part}';folder.mkdir(parents=True,exist_ok=True)
        flags=copy.deepcopy(CONDITIONS[condition])
        if schema is not None:flags['schema']=schema
        spec=dict(study='modular',resource_memory=True,part=part,folder=str(folder),components=flags,
                  starting_config=str(start),memory_directory=str(tmp_path/'trial/agent_memory'),operator='offline',
                  session_id=f'part{part}',experiment_id=f'offline/part{part}',condition=condition,trial=1,
                  simulator=sys.executable,prompt=study.PART2_PROMPT if part==2 else 'Offline supplied scientific fixture')
        return agent.StandardTools(spec,folder,Events(folder,spec['session_id']))
    return make,calls


def capture(tools):
    return dict(virtual_consumption=tools.virtual_consumption,resource_preparation=tools.resource_preparation,
                recalled=tools.recalled,restored=tools.restored)


def completed(make,experiment='A',schema=True,condition='01_control'):
    target=study.load_fixtures()[1][experiment];first=make(1,condition,schema)
    assert first.set_experiment_plan(fixture_plan(target,schema))['valid']
    assert first.generate_protocol()['generated']
    assert first.simulate_protocol()['passed']
    if first.components['memory']:assert first.save_completed_experiment()['saved']
    return first,target


@pytest.mark.parametrize('experiment',list('ABCDEF'))
@pytest.mark.parametrize('schema',[True,False])
def test_all_requests_remember_usage_and_replace_virtual_assets_before_exact_reproduction(setup,experiment,schema):
    make,calls=setup;first,target=completed(make,experiment,schema)
    prior=first.resources.read();usage=first.virtual_consumption['usage']
    assert usage['printed_positions']==sorted(target.get('paper_positions',[]))
    assert len(usage['used_tips'])==({'D':3,'F':4}.get(experiment,1))
    second=make(2,schema=schema)
    assert second.resources.read()==prior
    recalled=second.recall_latest_experiment()
    assert recalled['virtual_resource_usage']==usage
    assert second.restore_experiment_configuration(recalled['run'])['restored']
    assert second.resources.read()==prior
    assert not second.validate_current_configuration()['valid']
    assert second.generate_protocol()['generated']
    refused=second.simulate_protocol()
    assert refused['passed'] is False and refused['simulator_invoked'] is False and len(calls)==1
    assert not second.prepare_reproduction_resources([],[])['prepared']
    assert second.resources.read()==prior
    prepared=second.prepare_reproduction_resources(usage['printed_positions'],usage['used_tips'])
    assert prepared['prepared']
    assert second.validate_current_configuration()['valid']
    assert second.simulate_protocol()['passed'] and len(calls)==2
    assert second.save_completed_experiment()['saved']
    assert first.last_build['protocol_sha256']==second.last_build['protocol_sha256']
    assert reproduction_checks(capture(first),capture(second))['complete']
    assert len(second.resources.read()['history'])==3
    assert second.resources.read()['history'][0]['usage']==usage
    if experiment=='D':assert prepared['prior_printed_positions']==[] and 'paper' not in prepared['replacements']
    if experiment=='F':assert 'reaction_tubes' in prepared['replacements']
    if experiment in ('D','F'):
        assert f"{len(usage['used_tips'])} tips used" in first.saved['summary']
        assert 'synthesis protocol' in first.saved['summary']


def test_memory_disabled_cannot_clear_or_read_prior_usage_but_safety_ledger_persists(setup):
    make,calls=setup;first,_=completed(make,condition='05_without_memory')
    second=make(2,'05_without_memory');before=second.resources.read()
    bound={t.name:t for t in second.bound()}
    assert 'recall_latest_experiment' not in bound and 'restore_experiment_configuration' not in bound
    assert 'prepare_reproduction_resources' in bound
    assert 'error' in json.loads(second.dispatch(bound,'recall_latest_experiment',{}))
    assert second.resources.read()==before and before['history']
    assert second.virtual_consumption is None


def test_without_tools_does_not_expose_virtual_reset_or_execution(setup):
    make,_=setup;second=make(2,'04_without_tools');names={t.name for t in second.bound()}
    assert 'prepare_reproduction_resources' not in names and 'simulate_protocol' not in names


def test_repeated_simulation_cannot_consume_same_tips_or_paper_twice(setup):
    make,calls=setup;first,_=completed(make);state=first.resources.read()
    assert not first.simulate_protocol()['passed'] and len(calls)==1
    assert first.resources.read()==state
    assert first.save_completed_experiment()['already_saved']


def test_failed_simulation_does_not_consume_virtual_resources(setup,monkeypatch):
    make,_=setup;first=make();target=study.load_fixtures()[1]['A']
    first.set_experiment_plan(fixture_plan(target,True));first.generate_protocol();before=first.resources.read()
    monkeypatch.setattr(agent,'simulate_protocol',lambda *args:SimpleNamespace(ok=False,output='failure',key_lines=[],error_lines=['failure'],summary=lambda:{'ok':False}))
    assert not first.simulate_protocol()['passed']
    assert first.resources.read()==before and not first.save_completed_experiment()['saved']


def test_tampered_usage_or_snapshot_is_not_recalled_as_true(setup):
    make,_=setup;first,_=completed(make);second=make(2)
    path=next(first.memory.rglob('run_0001.yaml'));record=yaml.safe_load(path.read_text())
    original=copy.deepcopy(record)
    record['session']['virtual_consumption']['usage']['used_tips']=[]
    path.write_text(yaml.safe_dump(record),encoding='utf-8')
    with pytest.raises(ValueError,match='does not match'):second.recall_latest_experiment()
    path.write_text(yaml.safe_dump(original),encoding='utf-8')
    snapshot=first.last_build['simulation_evidence_directory']/'resources_after.json'
    snapshot.write_text('{}',encoding='utf-8')
    with pytest.raises(ValueError,match='snapshot'):second.recall_latest_experiment()


def test_wrong_trial_state_is_refused(setup):
    make,_=setup;first=make();state=first.resources.read();state['trial_identity']='OTHER TRIAL'
    first.resources.path.write_text(json.dumps(state),encoding='utf-8')
    with pytest.raises(ValueError,match='trial identity'):first.resources.read()


def test_single_environment_ignores_pinned_second_environment(monkeypatch):
    monkeypatch.setenv('OT2_API_2_15_PYTHON','C:/unused/second-environment/python.exe')
    assert standardized.single_environment_python()==str(Path(sys.executable).resolve())
    assert standardized.single_environment_python(sys.executable)==str(Path(sys.executable).resolve())
    with pytest.raises(ValueError,match='one Python environment'):
        standardized.single_environment_python('C:/unused/second-environment/python.exe')
