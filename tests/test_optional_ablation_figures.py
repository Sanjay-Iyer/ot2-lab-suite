"""Data-only export/recovery checks. No model, network or simulation calls."""
import copy
import ast
import json
from pathlib import Path
import subprocess
import sys

import pytest

from src.agents.dye_demo.component_ablation import performance_reporting as reporting
from src.agents.dye_demo.component_ablation.performance import write_csv
from src.agents.dye_demo.component_ablation.standardized_support import sha_file,write_json
from src.agents.dye_demo.component_ablation.control_reference import parent_reporting_differences
from src.agents.dye_demo.component_ablation.skill_library import component_hashes
from src.agents.dye_demo.model import REPO
from scripts.experiments.regenerate_ablation_reports import regenerate


@pytest.fixture
def collection(tmp_path,monkeypatch):
    root=tmp_path/'run';root.mkdir();trial=root/'experiment_A/01_control/trial_001';trial.mkdir(parents=True)
    write_json(trial/'comparison.json',{'trial_timing':{'total_runtime_seconds':10},'primary_benchmark':{'part1':{'status':'PASS'},'part2':{'status':'PASS'}}})
    (trial/'events.jsonl').write_text('OFFLINE SYNTHETIC EVIDENCE\n',encoding='utf-8')
    rows=[dict(experiment='A',condition='01_control',trial=1,comparison='experiment_A/01_control/trial_001/comparison.json')]
    write_csv(root/'ablation_results.csv',rows);write_csv(root/'primary_results.csv',[dict(condition='01_control',A_P1='PASS',A_P2='PASS')])
    write_json(root/'experiment_manifest.json',dict(experiments=['A'],complete_success=True,finished_at='original-time',
        total_runtime_seconds=10,component_hashes={'original':'unchanged'},data_classification='OFFLINE SYNTHETIC; NO MODEL'))
    tables={k:[] for k in ('sessions','llm','tools','decisions','milestones','errors','skills','schema','timing','reuse','infrastructure')}
    monkeypatch.setattr(reporting,'collect',lambda *_:tables)
    return root,rows,trial


def test_data_exports_default_to_no_figures(collection,monkeypatch):
    root,rows,_=collection
    monkeypatch.setattr(reporting,'write_figures',lambda *_:pytest.fail('Plotting must not run by default'))
    summary=reporting.export_study(root,rows,['A'])
    assert summary['figure_generation']=={'requested':False,'status':'NOT_REQUESTED'}
    for name in ('STUDY_METRICS.csv','STUDY_METRICS.json','STUDY_SUMMARY.md','STUDY_RESULTS.xlsx','DECISION_MILESTONES.csv'):
        assert (root/name).is_file()
    assert not (root/'figures').exists()


def test_requested_figure_import_error_keeps_data_and_outcomes(collection,monkeypatch):
    root,rows,_=collection
    def broken(*_):raise ImportError('Synthetic NumPy DLL failure')
    monkeypatch.setattr(reporting,'write_figures',broken)
    summary=reporting.export_study(root,rows,['A'],make_figures=True)
    assert summary['figure_generation']['status']=='FAILED'
    assert (root/'STUDY_RESULTS.xlsx').is_file() and (root/'STUDY_METRICS.csv').is_file()
    assert 'Synthetic NumPy DLL failure' in (root/'figure_generation_error.txt').read_text()


@pytest.mark.parametrize('scientific_success',[True,False])
def test_recovery_preserves_original_evidence_outcomes_and_component_hashes(collection,scientific_success):
    root,_,trial=collection
    manifest_path=root/'experiment_manifest.json';manifest=json.loads(manifest_path.read_text());manifest['complete_success']=scientific_success;write_json(manifest_path,manifest)
    before=manifest_path.read_bytes();evidence={p:sha_file(p) for p in trial.iterdir()}
    record=regenerate(root)
    recovered=json.loads(manifest_path.read_text())
    assert recovered['complete_success'] is scientific_success and recovered['finished_at']=='original-time'
    assert recovered['component_hashes']==manifest['component_hashes']
    assert {p:sha_file(p) for p in evidence}==evidence
    assert (root/record['backup_directory']/'original_manifest.json').read_bytes()==before
    assert record['model_calls']==0 and record['simulator_calls']==0
    assert 'experiment_A/01_control/trial_001/events.jsonl' in recovered['artifact_hashes']


def test_recovery_failure_does_not_finalize_manifest(collection):
    root,_,_=collection;before=(root/'experiment_manifest.json').read_bytes()
    def broken(*_,**kwargs):raise RuntimeError('Synthetic export failure')
    with pytest.raises(RuntimeError):regenerate(root,exporter=broken)
    assert (root/'experiment_manifest.json').read_bytes()==before
    assert list((root/'reporting_recovery').glob('*/original_manifest.json'))


def test_report_only_controller_change_retains_eligible_agent_components(tmp_path):
    current=component_hashes();recorded=copy.deepcopy(current)
    relative='src/agents/dye_demo/component_ablation/standardized.py'
    snapshot=tmp_path/'provenance/source'/relative;snapshot.parent.mkdir(parents=True)
    snapshot.write_text((REPO/relative).read_text(encoding='utf-8')+'\n# Synthetic previous reporting version\n',encoding='utf-8')
    recorded['implementation'][relative]=sha_file(snapshot)
    differences=parent_reporting_differences(recorded,current,tmp_path)
    assert set(differences)=={relative}
    # A changed worker body must not pass this exception for reporting updates.
    tree=ast.parse(snapshot.read_text(encoding='utf-8'))
    worker=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='worker')
    worker.body.insert(0,ast.parse('raise RuntimeError("changed worker")').body[0])
    snapshot.write_text(ast.unparse(tree),encoding='utf-8')
    recorded['implementation'][relative]=sha_file(snapshot)
    with pytest.raises(ValueError,match='scientific/worker'):parent_reporting_differences(recorded,current,tmp_path)


def test_agent_changes_cannot_be_accepted_as_reporting_changes(tmp_path):
    current=component_hashes();recorded=copy.deepcopy(current)
    recorded['implementation']['src/agents/dye_demo/component_ablation/standardized_agent.py']='changed'
    with pytest.raises(ValueError,match='scientific/agent'):parent_reporting_differences(recorded,current,tmp_path)


def test_data_only_recovery_works_without_numpy_or_matplotlib(collection):
    root,_,_=collection
    code="import sys; sys.modules['numpy']=None; sys.modules['matplotlib']=None; from pathlib import Path; from scripts.experiments.regenerate_ablation_reports import regenerate; regenerate(Path(sys.argv[1]))"
    outcome=subprocess.run([sys.executable,'-c',code,str(root)],cwd=REPO,capture_output=True,text=True,timeout=45)
    assert outcome.returncode==0,outcome.stdout+outcome.stderr
    assert json.loads((root/'experiment_manifest.json').read_text())['figure_generation']['status']=='NOT_REQUESTED'
    assert (root/'STUDY_RESULTS.xlsx').is_file()


def test_reporting_correction_compatibility_requires_matching_audit_and_frozen_science(tmp_path):
    current=component_hashes();recorded=copy.deepcopy(current);relative='src/agents/dye_demo/component_ablation/standardized.py'
    snapshot=tmp_path/'provenance/source'/relative;snapshot.parent.mkdir(parents=True)
    original=(REPO/relative).read_text(encoding='utf-8').replace('failures = []','failures = []\n        save_required = True',1)
    snapshot.write_text(original,encoding='utf-8');recorded['implementation'][relative]=sha_file(snapshot)
    with pytest.raises(ValueError,match='scientific/worker'):parent_reporting_differences(recorded,current,tmp_path)
    write_json(tmp_path/'experiment_manifest.json',{'evaluator_corrections':[{'correction':'modular-part2-optional-resave-2.0.1',
        'corrected_reporting_code_sha256':current['implementation'][relative]}]})
    assert parent_reporting_differences(recorded,current,tmp_path)
    snapshot.write_text(original.replace('def evaluate_session(', 'def evaluate_session(').replace('evidence["plan_offered"]','evidence["CHANGED_SCIENCE"]'),encoding='utf-8')
    recorded['implementation'][relative]=sha_file(snapshot)
    with pytest.raises(ValueError,match='scientific/worker'):parent_reporting_differences(recorded,current,tmp_path)
