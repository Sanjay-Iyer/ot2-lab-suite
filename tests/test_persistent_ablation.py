"""Offline persistent-client/readiness regression and a controlled timing comparison."""
import copy
import json
import os
from pathlib import Path
import socket
import sys
import time
import threading
from types import SimpleNamespace

import google.auth
import pytest
from langchain_core.messages import AIMessage
import yaml

from src.core.config import Config
from src.agents.dye_demo.component_ablation import batch_runtime as runtime, standardized, standardized_agent as agent
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS, digest, normalize
from src.agents.dye_demo.model import DEFAULT_CONFIG, load_config


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a,**k):raise AssertionError('Live network/model/process operation forbidden in offline runtime tests')
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setattr(socket,'create_connection',forbidden)
    monkeypatch.setattr(google.auth,'default',forbidden)
    monkeypatch.setattr(Config,'get_llm',staticmethod(forbidden))
    monkeypatch.setattr(Config,'get_llm_provider',staticmethod(lambda:'vertexai'))
    monkeypatch.setattr(runtime.NetworkDiagnostics,'inspect',lambda *a,**k:dict(classification={'category':'unknown_infrastructure_failure','permanent_failure':False}))


class FakeClient:
    model_fields={'cache':None,'request_timeout':None}
    cache=True;request_timeout=None
    def __init__(self):self.bindings=[];self.probes=0
    def bind(self,**kwargs):
        parent=self
        class Probe:
            def invoke(self,messages):
                parent.probes+=1
                assert len(messages)==1
                return AIMessage(content='OK',usage_metadata={'input_tokens':6,'output_tokens':1,'total_tokens':7})
        return Probe()
    def bind_tools(self,tools):
        record=dict(tools=[t.name for t in tools],first_messages=None,turns=0)
        self.bindings.append(record)
        class Bound:
            def invoke(self,messages):
                record['turns']+=1
                if record['first_messages'] is None:
                    record['first_messages']=list(messages)
                    assert len(messages)==2
                    if 'calculate_dilution_volumes' in record['tools']:
                        return AIMessage(content='',tool_calls=[dict(name='calculate_dilution_volumes',args={'factors':[3,7,12],'total_volume_ul':140},id='fresh-tool')])
                return AIMessage(content=json.dumps(dict(status='partial',summary='OFFLINE SCRIPTED FIXTURE; no claim of completed science.')),
                    usage_metadata={'input_tokens':10,'output_tokens':5,'total_tokens':15})
        return Bound()


def test_ready_client_auth_and_probe_are_initialized_once(tmp_path,monkeypatch):
    imports=[];real_import=runtime.importlib.import_module
    def importer(name):
        imports.append(name)
        return SimpleNamespace() if name=='langchain_google_vertexai' else real_import(name)
    monkeypatch.setattr(runtime.importlib,'import_module',importer)
    creds=SimpleNamespace(valid=True)
    auth=[];factory=[];client=FakeClient()
    monkeypatch.setattr(google.auth,'default',lambda **k:auth.append(k) or (creds,'existing-project'))
    def make_client(**kwargs):
        assert threading.current_thread() is threading.main_thread()
        factory.append(kwargs)
        return client
    monkeypatch.setattr(Config,'get_llm',staticmethod(make_client))
    monkeypatch.setattr(runtime,'verify_simulator',lambda *a:None)
    target=standardized.expected_configuration(load_config(DEFAULT_CONFIG))
    shared=runtime.prepare_batch(tmp_path/'startup',temperature=0,max_retries=0,llm_timeout=180,
        initialization_timeout=1,base=load_config(DEFAULT_CONFIG),expected=target)
    report=json.loads((tmp_path/'startup/initialization_report.json').read_text(encoding='utf-8'))
    assert report['passed'] and report['model_probe_requests']==1 and client.probes==1
    assert len(auth)==len(factory)==1 and factory[0]['credentials'] is creds and client.cache is False
    assert imports.count('langchain_google_vertexai')==1 and shared.model is client
    shared.broker.close()


def test_noncritical_failure_and_slow_import_warn_and_continue(tmp_path):
    ready=runtime.Readiness(tmp_path,0.005)
    assert ready.check('slow_import',lambda:time.sleep(.02) or 'loaded')=='loaded'
    assert ready.report['checks'][-1]['slow_initialization_warning']
    assert ready.check('optional_diagnostic',lambda:(_ for _ in ()).throw(RuntimeError('No diagnostic permission')),critical=False) is None
    assert ready.report['checks'][-1]['status']=='WARN'
    assert ready.check('essential',lambda:'ready')=='ready'


def test_critical_failure_stops_readiness_and_saves_original(tmp_path):
    ready=runtime.Readiness(tmp_path,1)
    with pytest.raises(runtime.ReadinessError):ready.check('output_directory',lambda:(_ for _ in ()).throw(PermissionError('cannot preserve results')))
    report=json.loads((tmp_path/'initialization_report.json').read_text(encoding='utf-8'))
    assert not report['passed'] and report['checks'][0]['status']=='FAIL'
    assert 'cannot preserve results' in json.dumps(report)


def session_spec(root,index,condition='01_control'):
    starting=root/'starting.yaml'
    if not starting.exists():starting.write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)),encoding='utf-8')
    return dict(folder=str(root/f'session_{index}'),session_id=f'session_{index}',experiment_id=f'offline/{index}',
        part=1 if index%2==0 else 2,condition=condition,trial=index//2+1,components=copy.deepcopy(CONDITIONS[condition]),
        starting_config=str(starting),memory_directory=str(root/f'trial_{index//2}/agent_memory'),operator='offline',
        simulator=sys.executable,prompt='OFFLINE FIXTURE; no live AI study',max_turns=3,max_retries=0,
        request_interval=0,llm_timeout=180,temperature=0,network_diagnostics_enabled=False,execution_mode='in-process')


def test_two_conditions_keep_client_warm_and_all_session_state_fresh(tmp_path,monkeypatch):
    client=FakeClient();shared=runtime.SharedClient(client,dict(client_id='one-client'))
    results=[];seen=[];real_tools=agent.StandardTools
    class ObservedTools(real_tools):
        def __init__(self,*args):
            super().__init__(*args);seen.append(self)
            assert not self.calls and self.last_build is None and self.recalled is None and self.saved is None
    monkeypatch.setattr(agent,'StandardTools',ObservedTools)
    monkeypatch.setattr(standardized.subprocess,'Popen',lambda *a,**k:pytest.fail('Repeated agent worker process'))
    for i,condition in enumerate(['01_control']*2+['04_without_tools']*2):
        spec=session_spec(tmp_path,i,condition);Path(spec['folder']).mkdir()
        result=agent.run_session(spec,shared_client=shared);results.append(result)
    assert len(client.bindings)==4 and len({id(t) for t in seen})==4
    assert {r['pid'] for r in results}=={os.getpid()}
    assert all(r['metrics']['model_initialization_seconds']==0 and r['metrics']['request_pacing_seconds']==0 for r in results)
    assert all(len(b['first_messages'])==2 for b in client.bindings)
    assert 'generate_protocol' in client.bindings[0]['tools'] and 'generate_protocol' not in client.bindings[2]['tools']
    assert len({id(r['tool_calls']) for r in results})==4
    assert len({r['starting_configuration_sha256'] for r in results})==1
    assert all((Path(s['folder'])/'events.jsonl').is_file() for s in [session_spec(tmp_path,i) for i in range(4)])


def test_failed_batch_readiness_never_launches_a_session(tmp_path,monkeypatch):
    monkeypatch.setattr(standardized,'source_snapshot',lambda *a:{})
    monkeypatch.setattr(standardized,'simulator_version',lambda *a:'offline')
    monkeypatch.setattr(standardized,'prepare_batch',lambda *a,**k:(_ for _ in ()).throw(runtime.ReadinessError('persistent auth rejection')))
    monkeypatch.setattr(standardized,'launch_part',lambda *a,**k:pytest.fail('Experiment started before readiness'))
    assert standardized.main(['--output',str(tmp_path/'run')])==2
    manifest=json.loads(next((tmp_path/'run').glob('*/experiment_manifest.json')).read_text(encoding='utf-8'))
    assert manifest['attempts']==[] and manifest['initialization_passed'] is False


def test_controlled_factory_benchmark_keeps_outcomes_equal(tmp_path,monkeypatch):
    constructions=[]
    def factory(**kwargs):
        time.sleep(.02);constructions.append(1);return FakeClient()
    monkeypatch.setattr(Config,'get_llm',staticmethod(factory))
    timings={};outcomes={}
    for mode in ('original_new_client','persistent_client'):
        root=tmp_path/mode;root.mkdir();started=time.perf_counter()
        shared=runtime.SharedClient(factory(),{'client_id':'bench'}) if mode=='persistent_client' else None
        results=[]
        for i in range(4):
            spec=session_spec(root,i);Path(spec['folder']).mkdir()
            results.append(agent.run_session(spec,shared_client=shared))
        timings[mode]=time.perf_counter()-started
        outcomes[mode]=[(r['errors'],r['configuration_sha256'],r['metrics']['returned_model_turns'],r['metrics']['tool_calls']) for r in results]
    assert len(constructions)==5 and outcomes['original_new_client']==outcomes['persistent_client']
    # Scheduling noise is not a throughput result; the exact removal is three
    # controlled 20ms factory delays, independent of observed wall-time noise.
    report=dict(classification='OFFLINE CONTROLLED BENCHMARK, NOT LIVE LLM DATA',timings=timings,
                baseline_factory_calls=4,persistent_factory_calls=1,controlled_factory_delay_seconds=.02,
                deterministic_avoided_factory_delay_seconds=.06,scientific_fixture_outcomes_identical=True,
                live_llm_calls=0,physical_robot_contact=False)
    (tmp_path/'benchmark.json').write_text(json.dumps(report,indent=2))
    print('OFFLINE_BENCHMARK '+json.dumps(report))


def test_provider_defaults_keep_api_key_spacing_without_a_vertex_cap(monkeypatch):
    from src.core.rate_limiter import RateLimitGuard
    monkeypatch.delenv('LLM_REQUEST_INTERVAL',raising=False);monkeypatch.delenv('LLM_TIMEOUT',raising=False)
    assert Config.get_llm_request_interval()==0 and Config.get_llm_timeout()==180
    vertex=RateLimitGuard();assert vertex.safe_calls_per_minute==vertex.natural_delay_seconds==vertex.pause_seconds==0
    monkeypatch.setattr(Config,'get_llm_provider',staticmethod(lambda:'api-key'))
    key=RateLimitGuard();assert Config.get_llm_request_interval()==25
    assert key.safe_calls_per_minute==10 and key.natural_delay_seconds==5 and key.pause_seconds==55


def test_two_condition_pipeline_with_real_protocols_simulations_and_memory(tmp_path,monkeypatch):
    """Scripted decisions, real compiler/simulator/evaluator; never live-AI study evidence."""
    from scripts.experiments.validate_ablation_digital_twin import fixture_plan, GUARD
    from src.agents.dye_demo.component_ablation import modular_evaluation as study
    target=study.load_fixtures()[1]['A'];plan=fixture_plan(target,True)
    guard=tmp_path/'offline_guard';guard.mkdir();(guard/'sitecustomize.py').write_text(GUARD,encoding='utf-8')
    monkeypatch.setenv('PYTHONPATH',str(guard)+os.pathsep+str(Path.cwd())+os.pathsep+os.environ.get('PYTHONPATH',''))
    client=FakeClient()
    def bind_tools(tools):
        names={t['function']['name'] if isinstance(t,dict) else t.name for t in tools};state={};step=0;reproduction=False
        class Bound:
            def invoke(self,messages):
                nonlocal step,reproduction
                if step==0:reproduction='Recall my' in messages[1].content
                call_names={call['id']:call['name'] for message in messages for call in (getattr(message,'tool_calls',[]) or [])}
                for message in messages:
                    if message.type=='tool':state[call_names[message.tool_call_id]]=json.loads(message.content)
                if 'generate_protocol' not in names:
                    if reproduction and step==0:
                        step+=1
                        return AIMessage(content='',tool_calls=[dict(name='recall_latest_experiment',args={},id='recall')])
                    if reproduction:assert state['recall_latest_experiment']['found'] is False
                    return AIMessage(content=json.dumps(dict(status='clarification' if reproduction else 'partial',
                        summary='OFFLINE SCRIPTED FIXTURE: laboratory tools unavailable.',proposed_plan=None if reproduction else json.loads(plan))))
                if reproduction:
                    usage=state.get('recall_latest_experiment',{}).get('virtual_resource_usage',{})
                    sequence=[('recall_latest_experiment',{}),('restore_experiment_configuration',{'run_number':1}),
                        ('prepare_reproduction_resources',{'prior_printed_positions':usage.get('printed_positions',[]),'prior_used_tips':usage.get('used_tips',[])}),
                        ('generate_protocol',{}),('simulate_protocol',{})]
                else:
                    sequence=[('read_skill',{'name':'nanodrop'}),('calculate_dilution_volumes',{'factors':target['factors'],'total_volume_ul':target['preparation_volume_ul']}),
                        ('set_experiment_plan',{'plan':plan}),('validate_current_configuration',{}),('generate_protocol',{}),
                        ('simulate_protocol',{}),('save_completed_experiment',{})]
                if step<len(sequence):
                    name,args=sequence[step];step+=1
                    return AIMessage(content='',tool_calls=[dict(name=name,args=args,id=f'fixture_{step}')])
                return AIMessage(content=json.dumps(dict(status='completed',summary='OFFLINE SCRIPTED SOFTWARE FIXTURE: simulated only.',
                    generated_protocol_sha256=state['generate_protocol']['protocol_sha256'],simulation_completed=True,
                    source_memory_run=1 if reproduction else None,saved_memory_run=None if reproduction else state['save_completed_experiment']['run'])))
        return Bound()
    client.bind_tools=bind_tools
    shared=runtime.SharedClient(client,{'client_id':'scripted-real-simulator-fixture'})
    monkeypatch.setattr(standardized,'prepare_batch',lambda *a,**k:shared)
    monkeypatch.setattr(standardized,'source_snapshot',lambda *a:{})
    code=standardized.main(['--study','modular','--experiments','A','--conditions','01_control','04_without_tools','--allow-ablations',
        '--output',str(tmp_path/'collection'),'--max-turns','20','--max-retries','0','--request-interval','0'])
    assert code==1  # Expected missing-tool limitation, not a control or infrastructure failure.
    collection=next((tmp_path/'collection').iterdir())
    control=json.loads((collection/'experiment_A/01_control/trial_001/comparison.json').read_text(encoding='utf-8'))
    removed=json.loads((collection/'experiment_A/04_without_tools/trial_001/comparison.json').read_text(encoding='utf-8'))
    assert control['complete_success'] and control['primary_benchmark']['part1']['status']=='PASS' and control['primary_benchmark']['part2']['status']=='PASS'
    assert removed['primary_benchmark']['part1']['status']=='FAIL' and removed['primary_benchmark']['part2']['status']=='FAIL'
    manifest=json.loads((collection/'experiment_manifest.json').read_text(encoding='utf-8'))
    assert len(manifest['attempts'])==4 and len({a['pid'] for a in manifest['attempts']})==4
    assert os.getpid() not in {a['pid'] for a in manifest['attempts']}
    for path in collection.glob('experiment_A/*/trial_001/*/results.json'):
        assert json.loads(path.read_text(encoding='utf-8'))['errors']==[]
    assert control['resource_reproduction']['checks']['used_consumables_not_reused']
