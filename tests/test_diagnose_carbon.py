"""Essential offline checks only: never loads credentials or calls a provider."""
import copy
import csv
import json
from types import SimpleNamespace

import pytest
import requests

from scripts.experiments import diagnose_carbon as diagnostic


@pytest.fixture
def source(tmp_path):
    root = tmp_path/'source'
    for part, name in [(1, 'part1_initial_experiment'), (2, 'part2_recalled_experiment')]:
        folder = root/'experiment_D/01_control/trial_001'/name/'debug'
        folder.mkdir(parents=True)
        body = {'contents': [{'role': 'user', 'parts': [{'text': f'Captured part {part}'}]}],
                'generationConfig': {'temperature': 0.0, 'candidateCount': 1},
                'systemInstruction': {'parts': [{'text': 'Original instructions'}]},
                'safetySettings': [{'category': 4, 'threshold': 3}]}
        record = dict(stage='http_prepared_request', turn=1, attempt=1, body=body, body_bytes=len(json.dumps(body).encode()),
                      url='https://aiplatform.us.rep.googleapis.com/v1beta1/projects/p/locations/us/publishers/google/models/original:generateContent')
        (folder/'llm_requests.jsonl').write_text(json.dumps(record)+'\n', encoding='utf-8')
    return root


def test_capture_hash_and_safety_settings_are_preserved(source):
    originals = diagnostic.captured(source)
    before = copy.deepcopy(originals)
    scenarios = diagnostic.scenarios(originals)
    assert scenarios[1] == originals[1]['body'] and scenarios[2] == originals[2]['body']
    assert all(body['safetySettings'] == originals[2]['body']['safetySettings'] for body in scenarios.values())
    assert originals == before
    assert diagnostic.digest({'a': 1, 'b': 2}) == diagnostic.digest({'b': 2, 'a': 1})


@pytest.mark.parametrize('body,status,error,expected', [
    ({'promptFeedback': {'blockReason': 1}}, 200, None, 'INPUT_SAFETY_BLOCK'),
    ({'candidates': [{'finishReason': 3}]}, 200, None, 'OUTPUT_SAFETY_BLOCK'),
    ({'candidates': [{'finishReason': 9}]}, 200, None, 'TOOL_CALL_ERROR'),
    ({'candidates': []}, 200, None, 'EMPTY_RESPONSE'),
    ({'candidates': [{'content': {'parts': [{'text': 'Paris'}]}}]}, 200, None, 'SUCCESS'),
    ({}, 429, None, 'RATE_LIMIT'),
    ({}, 503, None, 'API_ERROR'),
    ({}, None, {'type': 'ReadTimeout', 'module': 'requests'}, 'TIMEOUT'),
    ({}, None, {'type': 'ValueError', 'module': 'builtins'}, 'OTHER_ERROR'),
])
def test_response_categories(body, status, error, expected):
    assert diagnostic.classify(body, status, error) == expected


def test_function_validation_and_missing_usage_remain_distinct():
    body = {'candidates': [{'content': {'parts': [{'functionCall': {'name': 'record_bookmark', 'args': {'label': 'Cedar', 'page': 12}}}]}}]}
    request = {'tools': [{'functionDeclarations': [diagnostic.function('record_bookmark')]}]}
    assert diagnostic.classify(body, 200, request=request) == 'SUCCESS'
    assert diagnostic.classify(body, 200, request={}) == 'TOOL_CALL_ERROR'
    assert diagnostic.evidence(body)['usage_metadata'] is None
    assert diagnostic.evidence({})['candidate_count'] is None


def test_redaction_omits_authentication_headers(monkeypatch):
    monkeypatch.setenv('GOOGLE_API_KEY', 'environment-secret-123')
    result = diagnostic.clean({'headers': {'Authorization': 'Bearer secret', 'Set-Cookie': 'private', 'x-request-id': '123'},
                               'text': 'environment-secret-123 api_key=private-value'})
    assert result['headers'] == {'x-request-id': '123'}
    encoded = json.dumps(result)
    assert all(value not in encoded for value in ['Bearer secret', 'private-value', 'environment-secret-123'])


def test_native_sdk_capture_guards_payload_and_never_retries(monkeypatch):
    sends, calls = [], []
    blocked = {'promptFeedback': {'blockReason': 1, 'blockReasonMessage': 'The prompt is blocked due to safety'}}
    class Session:
        def send(self, prepared, **kwargs):
            sends.append(prepared)
            response = requests.Response()
            response.status_code = 200
            response._content = json.dumps(blocked).encode()
            response.headers = {'Authorization': 'private', 'x-request-id': 'id'}
            return response
    class Client:
        def __init__(self, **kwargs):
            self._transport = SimpleNamespace(_session=Session(), close=lambda: None)
        def generate_content(self, request, **kwargs):
            calls.append(kwargs)
            body = {k: v for k, v in request.items() if k != 'model'}
            prepared = requests.Request('POST', 'https://host/v1/models/model:generateContent', json=body).prepare()
            return json.loads(self._transport._session.send(prepared).content)
    module = SimpleNamespace(PredictionServiceClient=Client, GenerateContentRequest=SimpleNamespace(from_json=json.loads))
    monkeypatch.setattr(diagnostic.importlib, 'import_module', lambda name: module)
    route = dict(version='v1beta1', host='host', project='p', location='us')
    lane = diagnostic.Lane(route, 'carbon', 10)
    job = dict(model='carbon', test_id=12, step='single', repetition=1, request_id='id', mode='native_sdk', body={'contents': []})
    events = []
    result = diagnostic.run_request(job, lane, lambda stage, value: events.append((stage, value)))
    assert result['classification'] == 'INPUT_SAFETY_BLOCK'
    assert result['input_tokens'] is None and result['total_tokens'] is None
    assert calls == [{'retry': None, 'timeout': 10}] and len(sends) == 1
    assert next(v for stage, v in events if stage == 'raw_response')['headers'] == {'x-request-id': 'id'}
    changed = copy.deepcopy(job)
    changed['body']['model'] = 'must-not-be-removed-silently'
    result = diagnostic.run_request(changed, lane, lambda *args: None)
    assert result['classification'] == 'OTHER_ERROR' and len(sends) == 1


def test_dry_run_all_cases_without_clients(source, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Dry run must not create clients or subprocesses')
    monkeypatch.setattr(diagnostic, 'Lane', forbidden)
    monkeypatch.setattr(diagnostic.subprocess, 'run', forbidden)
    output = tmp_path/'output'
    assert diagnostic.main(['--source-run', str(source), '--dry-run', '--output', str(output)]) == 0
    run = next(output.iterdir())
    assert {p.name for p in run.iterdir()} == {'results.csv', 'debug.jsonl', 'summary.md'}
    results = list(csv.DictReader((run/'results.csv').open(encoding='utf-8')))
    assert len(results) == 45 and all(r['classification'] == '' for r in results)
    assert 'DRY RUN: no requests sent' in (run/'summary.md').read_text(encoding='utf-8')


def test_summary_reports_evidence_without_claiming_a_trigger(source):
    rows = [dict(test_id=2, model=diagnostic.DEMO_MODELS['carbon'], step='single', repetition=1,
                 request_hash='same', test='captured_part2', classification='INPUT_SAFETY_BLOCK', latency_s=1),
            dict(test_id=2, model=diagnostic.DEMO_MODELS['neon'], step='single', repetition=1,
                 request_hash='same', test='captured_part2', classification='SUCCESS', latency_s=1)]
    report = diagnostic.summary(rows, diagnostic.captured(source))
    assert 'reproduces outside the V4' in report and 'Identical body, different outcomes' in report
    assert 'Underlying safety trigger remains unresolved' in report


def test_client_modes_and_sequential_pair_are_isolated(source, tmp_path, monkeypatch):
    from src.core.config import Config
    monkeypatch.setattr(Config, 'get_llm_provider', staticmethod(lambda: 'vertexai'))
    monkeypatch.setattr(Config, 'get_google_cloud_project', staticmethod(lambda: 'p'))
    monkeypatch.setattr(Config, 'get_google_cloud_location', staticmethod(lambda: 'us-central1'))
    monkeypatch.setattr(Config, 'get_vertex_api_transport', staticmethod(lambda: 'grpc'))
    clients, closed = [], []
    class FakeLane:
        def __init__(self, route, *args):
            assert route['location'] == 'us' and route['host'] == 'aiplatform.us.rep.googleapis.com'
            self.client_id = str(len(clients))
            clients.append(self)
        def invoke(self, job, emit):
            body = {'candidates': [{'content': {'parts': [{'text': 'OK'}]}, 'finishReason': 1}]}
            return dict(client_id=self.client_id, provider_latency_s=0.001,
                        raw_response=dict(body=body, http_status=200), error=None)
        def close(self):
            closed.append(self.client_id)
    monkeypatch.setattr(diagnostic, 'Lane', FakeLane)
    output = tmp_path/'out'
    assert diagnostic.main(['--source-run', str(source), '--models', 'carbon', '--tests', '1', '2', '11', '12', '14', '--output', str(output)]) == 0
    results = list(csv.DictReader((next(output.iterdir())/'results.csv').open(encoding='utf-8')))
    assert len(results) == 6 and all(r['classification'] == 'SUCCESS' for r in results)
    assert results[0]['client_id'] == results[1]['client_id']
    assert results[4]['client_id'] == results[5]['client_id']
    assert len(set(r['client_id'] for r in results)) == 4 and len(closed) == 4


def test_project_mismatch_reports_actual_and_expected_without_api_call(source, tmp_path, monkeypatch, capsys):
    from src.core.config import Config
    monkeypatch.setattr(Config, 'get_llm_provider', staticmethod(lambda: 'vertexai'))
    monkeypatch.setattr(Config, 'get_google_cloud_project', staticmethod(lambda: 'another-project'))
    monkeypatch.setattr(diagnostic, 'Lane', lambda *args: pytest.fail('No client should be initialized'))
    with pytest.raises(SystemExit) as exc:
        diagnostic.main(['--source-run', str(source), '--output', str(tmp_path/'out')])
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "configured='another-project'" in error and "captured='p'" in error
