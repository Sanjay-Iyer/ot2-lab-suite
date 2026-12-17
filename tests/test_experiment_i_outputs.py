"""Exercise the Experiment I file layout without models, workers or a simulator."""
import csv
import json

import pytest

from scripts.experiments import run_experiment_i as runner
from scripts.experiments.organize_experiment_i import organize
from src.agents.dye_demo.experiment_i.variants.report import sessions


def test_organize_previous_run(tmp_path):
    old = tmp_path/'old'
    rel = 'experiment_I/carbon/full/I6-D/trial_001/session_1'
    folder = old/rel
    (folder/'debug').mkdir(parents=True)
    (folder/'debug'/'requests.jsonl').write_text('raw request')
    (folder/'evaluation.json').write_text('{"status":"FAIL"}')
    (folder/'variant_metrics.json').write_text('{"source_type":"agent","completed":false}')
    (folder/'results.json').write_text('{"metrics":{"input_tokens":13,"provider_api_requests":2}}')
    (old/'analysis').mkdir()
    (old/'analysis'/'figure.svg').write_text('<svg/>')
    (old/'benchmark_summary.csv').write_text('model,scenario,trial,status,folder\ncarbon,I6-D,1,FAIL,C:/work/old\n')
    manifest = dict(version='nanodrop-I6v-1.0.0', planned_sessions=1)
    (old/'run_manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='finished'):
        organize(old)
    (old/'run_manifest.json').write_text(json.dumps(dict(manifest, finished_at='done')))
    result = organize(old)
    paper = result/'paper'
    assert (folder/'debug'/'requests.jsonl').read_text() == (result/'debug'/rel/'debug'/'requests.jsonl').read_text()
    assert (paper/'analysis'/'figure.svg').is_file()
    assert not list(paper.rglob('*.jsonl')) and not (paper/rel/'results.json').exists()
    with (paper/'benchmark_summary.csv').open() as stream:
        row, = csv.DictReader(stream)
    assert (row['folder'], row['llm_calls'], row['input_tokens']) == (rel, '2', '13')
    assert sessions(result, 'agent') == sessions(paper, 'agent') == sessions(old, 'agent')
    with pytest.raises(FileExistsError):
        organize(old)


def test_runner_exports_inconclusive_session(tmp_path, monkeypatch):
    def stub_collect(root, job, *args):
        folder = root/'experiment_I'/job['model']/'full'/'I0'/'trial_001'/'session_1'
        runner.write(folder/'evaluation.json', dict(status='INCONCLUSIVE'))
        return dict(model=job['model'], scenario='I0', trial=1, status='INCONCLUSIVE')
    monkeypatch.setattr(runner, 'collect', stub_collect)
    monkeypatch.setattr(runner, 'version_hash', lambda: 'mock')
    monkeypatch.setattr(runner.v5, 'environment', lambda: {})
    assert runner.main(['--validate-references', '--tasks', 'I0', '--output', str(tmp_path)]) == 1
    collection, = tmp_path.iterdir()
    assert {p.name for p in collection.iterdir()} == {'debug', 'paper'}
    for root in collection.iterdir():
        assert (root/'conventional_comparison.csv').is_file()
        assert 'INCONCLUSIVE' in (root/'benchmark_summary.csv').read_text()
        assert json.loads((root/'run_manifest.json').read_text())['counts']['INCONCLUSIVE'] == 1
