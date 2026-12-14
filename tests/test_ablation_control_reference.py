"""Offline control-reference guards and separate-run integration; no LLM/network."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

from src.agents.dye_demo.component_ablation import standardized,modular_evaluation as study,performance_reporting as reporting
from src.agents.dye_demo.component_ablation.control_reference import load_reference
from src.agents.dye_demo.component_ablation.skill_library import component_hashes
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS,Events,write_json,sha_file
from src.agents.dye_demo.component_ablation.virtual_resources import PART2_PROMPT,VERSION,VirtualResources,reproduction_checks
from src.agents.dye_demo.model import load_config,DEFAULT_CONFIG,REPO


@pytest.fixture
def reference(tmp_path):
    root=tmp_path/'saved_control';root.mkdir();base=load_config(REPO/study.INSTRUMENT);requests,targets=study.load_fixtures();hashes=component_hashes()
    settings=dict(provider='OFFLINE',model='SCRIPTED',temperature=0,max_turns=20,max_retries=3,
        request_interval=25,llm_timeout=60,simulator_version='offline',dependencies={})
    (root/'provenance').mkdir();(root/'provenance/starting_config.yaml').write_text(yaml.safe_dump(base),encoding='utf-8')
    config=study.expected_configuration(base,targets['A']).config;parent=root/'experiment_A/01_control/trial_001'
    parent.mkdir(parents=True)
    from src.agents.dye_demo.compiler import compile_plan
    ledger=VirtualResources(parent,Events(parent/'synthetic_resource_events','offline-fixture'))
    consumption1=ledger.consume(compile_plan(config).plan,'synthetic-sim-1')
    usage=consumption1['usage']
    preparation=ledger.prepare(usage['printed_positions'],usage['used_tips'])
    consumption2=ledger.consume(compile_plan(config).plan,'synthetic-sim-2')
    for part,name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
        folder=parent/name;folder.mkdir(parents=True)
        (folder/'protocol.py').write_text('# OFFLINE SYNTHETIC EVIDENCE; NOT AN LLM OR PHYSICAL RUN\n',encoding='utf-8')
        (folder/'config.yaml').write_text(yaml.safe_dump(config),encoding='utf-8');(folder/'events.jsonl').write_text('',encoding='utf-8')
        # This fixture tests provenance/import, not the simulator. Supply an
        # explicit synthetic flow trace; missing traces no longer qualify as
        # verified execution under the semantic evaluator.
        from src.agents.dye_demo.component_ablation.evaluation_trace import expected_transfers
        lines=[]
        for index,operation in enumerate(expected_transfers(compile_plan(config),config)):
            lines.append(f'Picking up tip from A{index+1} of tiprack on slot 9')
            remaining=operation['volume_ul']
            while remaining>1e-8:
                dose=min(19,remaining);source=operation['source'];destination=operation['destination']
                lines.extend([f'Aspirating {dose} uL from {source[1]} of labware on slot {source[0]}',
                              f'Dispensing {dose} uL into {destination[1]} of labware on slot {destination[0]}'])
                remaining-=dose
        lines.append('=== AI Agent Dilution -> Paper Print Demo Completed ===')
        (folder/'simulation.log').write_text('\n'.join(lines),encoding='utf-8')
        saved={'run':part};source={'run':1,'experiment_id':'synthetic-control/part1','virtual_resource_usage':usage}
        result=dict(session_id=f'control-session-{part}',experiment_id=f'synthetic-control/part{part}',trial_id='source/A/01_control/trial_001',
            condition='01_control',part=part,trial=1,components=CONDITIONS['01_control'],component_hashes=hashes,configuration=config,
            plan_set=part==1,agent_generated_protocol=True,agent_simulation={'ok':True},memory_saved=saved,
            recalled=source if part==2 else None,restored=source if part==2 else None,errors=[],final_response='OFFLINE SYNTHETIC',
            protocol_sha256=sha_file(folder/'protocol.py'),simulation_id=f'synthetic-sim-{part}',pid=part,
            simulation_started_at=f'2026-11-30T10:0{part}:00',simulation_finished_at=f'2026-11-30T10:0{part}:01',metrics={},
            evaluation={'checks':{'scientific_correctness':True},'plan_valid':True,'yaml_rebuild_matches_protocol':True,'errors':[]})
        result.update(resource_memory_enabled=True,virtual_consumption=consumption1 if part==1 else consumption2,
                      resource_preparation=preparation if part==2 else None)
        if part==2:
            result['resource_reproduction']=reproduction_checks({'virtual_consumption':consumption1},result)
        write_json(folder/'results.json',result)
        write_json(folder/'session_spec.json',{**{k:settings[k] for k in ('temperature','max_turns','max_retries','request_interval','llm_timeout')},
            'study':'modular','resource_memory':True,'components':CONDITIONS['01_control'],'prompt':requests['A'] if part==1 else PART2_PROMPT})
        write_json(folder/'performance_metrics.json',{'summary':{'request_id':'A','condition':'01_control','part':part,
            'session_id':result['session_id'],'trial_id':result['trial_id'],'primary_outcome':'PASS','llm_invocations':6,'total_tokens':100},
            'timing':{'wall_clock_seconds':150},'milestones':[{'milestone':'correct_complete_plan','status':'REACHED',
            'elapsed_seconds':50,'returned_turns':2,'total_tokens':20}]})
    write_json(parent/'comparison.json',{'complete_success':True,'legitimate_reproduction':True,
        'primary_benchmark':{'part1':{'status':'PASS'},'part2':{'status':'PASS'}},
        'reproduction_fidelity':{'new_independent_agent_simulation':True}})
    manifest={**{k:settings[k] for k in ('provider','model','temperature','simulator_version','dependencies')},'run_id':'synthetic-source',
        'finished_at':'2026-11-30T10:30:00','physical_status':'NOT RUN','component_hashes':hashes,'evaluator_version':study.EVALUATOR_VERSION,
        'scientist_requests':{'A':requests['A']},'independent_targets':{'A':targets['A']}}
    manifest['resource_memory']={'version':VERSION}
    write_json(root/'experiment_manifest.json',manifest)
    refresh_hashes(root)
    return root,dict(base=base,requests=requests,targets=targets,hashes=hashes,settings=settings)


def refresh_hashes(root):
    manifest=json.loads((root/'experiment_manifest.json').read_text(encoding='utf-8'))
    manifest['artifact_hashes']={p.relative_to(root).as_posix():sha_file(p) for p in root.rglob('*') if p.is_file() and p.name!='experiment_manifest.json'}
    write_json(root/'experiment_manifest.json',manifest)


def test_control_reference_is_read_only_and_has_separate_reference_costs(reference):
    root,kwargs=reference;before={p:sha_file(p) for p in root.rglob('*') if p.is_file()}
    parts,capsule=load_reference(root,['A'],1,**kwargs)
    assert set(parts)=={('A',1)} and len(capsule['reference_sessions'])==2
    assert not capsule['memory_reused_by_agent'] and not capsule['experimental_information_supplied_to_agent']
    assert before=={p:sha_file(p) for p in root.rglob('*') if p.is_file()}


def test_equivalent_nonidentical_python_is_eligible_but_wrong_trace_is_not(reference):
    root,kwargs=reference
    folder=root/'experiment_A/01_control/trial_001/part2_recalled_experiment'
    (folder/'protocol.py').write_text('# A different equivalent implementation\n',encoding='utf-8')
    result=json.loads((folder/'results.json').read_text());result['protocol_sha256']=sha_file(folder/'protocol.py')
    write_json(folder/'results.json',result);refresh_hashes(root)
    assert load_reference(root,['A'],1,**kwargs)[1]['validated']
    trace=folder/'simulation.log';trace.write_text(trace.read_text().replace('Dispensing 19','Dispensing 9',1),encoding='utf-8')
    refresh_hashes(root)
    with pytest.raises(ValueError,match='executed operations'):load_reference(root,['A'],1,**kwargs)


@pytest.mark.parametrize('change',['unfinished','failed','hashes','model','timeout','request','target','corrupt_file','wrong_science','missing_trial'])
def test_invalid_reference_stops_before_new_llm_calls(reference,change):
    root,kwargs=reference;manifest=json.loads((root/'experiment_manifest.json').read_text(encoding='utf-8'));trials=1
    first=root/'experiment_A/01_control/trial_001/part1_initial_experiment'
    if change=='unfinished':manifest['finished_at']=None
    elif change=='hashes':manifest['component_hashes']={}
    elif change=='model':kwargs['settings']['model']='DIFFERENT'
    elif change=='timeout':kwargs['settings']['llm_timeout']=2
    elif change=='request':manifest['scientist_requests']['A']='Different prompt'
    elif change=='target':manifest['independent_targets']['A']['preparation_volume_ul']+=1
    elif change=='failed':
        path=first.parent/'comparison.json';data=json.loads(path.read_text());data['complete_success']=False;write_json(path,data)
    elif change=='corrupt_file':(first/'protocol.py').write_text('changed')
    elif change=='wrong_science':
        path=first/'results.json';data=json.loads(path.read_text());data['configuration']=kwargs['base'];write_json(path,data)
    elif change=='missing_trial':trials=2
    write_json(root/'experiment_manifest.json',manifest)
    if change!='corrupt_file':refresh_hashes(root)
    with pytest.raises((ValueError,OSError)):load_reference(root,['A'],trials,**kwargs)


@pytest.mark.parametrize('flags',[['--conditions','02_without_schema'],['--conditions','all','--control-reference','missing'],
    ['--study','legacy','--conditions','02_without_schema','--control-reference','missing']])
def test_invalid_reference_cli_never_starts_worker(monkeypatch,flags):
    monkeypatch.setattr(standardized, 'prepare_batch', lambda *a, **k: SimpleNamespace(metadata={'client_id':'offline-startup'}))
    monkeypatch.setattr(standardized,'launch_part',lambda *_:pytest.fail('Unexpected worker'))
    with pytest.raises(SystemExit):standardized.main(['--study','modular','--allow-ablations',*flags])


def test_separate_ablation_runs_only_two_fresh_sessions_and_uses_reference_for_reports(reference,tmp_path,monkeypatch):
    root,kwargs=reference;seen=[]
    monkeypatch.setattr(standardized,'dependencies',lambda:{})
    monkeypatch.setattr(standardized,'simulator_version',lambda *_:'offline')
    monkeypatch.setattr(standardized,'source_snapshot',lambda *_:{})
    from src.core.config import Config
    monkeypatch.setattr(Config,'get_llm_provider',staticmethod(lambda:'OFFLINE'))
    monkeypatch.setattr(Config,'get_gemini_model',staticmethod(lambda:'SCRIPTED'))
    def launch(spec, **launch_options):
        seen.append(spec);folder=Path(spec['folder']);folder.mkdir(parents=True);(folder/'events.jsonl').write_text('')
        assert 'control_reference' not in spec and 'reference_sessions' not in spec
        assert not Path(spec['memory_directory']).is_relative_to(root)
        return dict(session_id=spec['session_id'],experiment_id=spec['experiment_id'],trial_id=spec['trial_id'],condition=spec['condition'],
            part=spec['part'],trial=1,components=spec['components'],configuration=kwargs['base'],metrics={},errors=[],final_response='OFFLINE PARTIAL',
            agent_generated_protocol=False,agent_simulation=None,memory_saved=None,tool_calls=[],component_hashes=kwargs['hashes'])
    monkeypatch.setattr(standardized, 'prepare_batch', lambda *a, **k: SimpleNamespace(metadata={'client_id':'offline-startup'}))
    monkeypatch.setattr(standardized,'launch_part',launch)
    monkeypatch.setattr(standardized,'evaluate_session',lambda *a:dict(checks={'scientific_correctness':None},errors=[],execution_seconds=0))
    original_export=reporting.export_study
    monkeypatch.setattr(reporting,'export_study',lambda *a,**k:original_export(*a,**{**k,'make_figures':False}))
    code=standardized.main(['--execution-mode','subprocess','--study','modular','--experiments','A','--conditions','02_without_schema','--allow-ablations',
        '--control-reference',str(root),'--output',str(tmp_path/'output'),'--simulator-python',sys.executable,
        '--max-turns','20','--max-retries','3','--request-interval','25','--llm-timeout','60','--temperature','0'])
    assert code==1 and len(seen)==2 and all(s['condition']=='02_without_schema' for s in seen)
    assert seen[1]['prompt']==PART2_PROMPT and seen[0]['memory_directory']==seen[1]['memory_directory']
    output=next((tmp_path/'output').iterdir());manifest=json.loads((output/'experiment_manifest.json').read_text())
    assert manifest['control_gate']['passed'] is True and manifest['completed_sessions']==2
    summary=json.loads((output/'STUDY_METRICS.json').read_text())
    assert summary['session_count']==2 and summary['reference_session_count']==2
    assert len(summary['condition_totals'])==1 and summary['condition_totals'][0]['condition']=='02_without_schema'
    token_comparison=next(r for r in summary['control_relative_comparisons'] if r['part']==1 and r['metric']=='total_tokens')
    assert token_comparison['control']==100 and token_comparison['reference_validated'] is True
