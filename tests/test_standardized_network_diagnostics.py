"""Focused offline probes: all network, credentials and child processes are mocked."""
from __future__ import annotations

import io
import json
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agents.dye_demo.component_ablation import network_diagnostics as nd
from src.agents.dye_demo.component_ablation.standardized_support import Events


@pytest.fixture(autouse=True)
def forbid_live_probes(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Offline test attempted a real network/credential/process operation')
    import google.auth
    import requests
    monkeypatch.setattr(socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(subprocess, 'run', forbidden)
    monkeypatch.setattr(requests.Session, 'send', forbidden)
    monkeypatch.setattr(google.auth, 'default', forbidden)


def evidence(message, status=None):
    error = RuntimeError(message)
    if status is not None: error.status_code = status
    return nd.exception_evidence(error)


@pytest.mark.parametrize('message,status,category', [
    ('NameResolutionError: getaddrinfo failed', None, 'dns_resolution_failure'),
    ('ConnectTimeout: connection refused', None, 'tcp_connectivity_failure'),
    ('SSLError: certificate verify failed', None, 'tls_https_connection_failure'),
    ('RefreshError: invalid_grant', None, 'authentication_failure'),
    ('PermissionDenied', 403, 'authentication_failure'),
    ('RESOURCE_EXHAUSTED', 429, 'api_rate_limit'),
    ('RequestsPerDay daily quota exhausted', 429, 'daily_quota_exhaustion'),
    ('ServiceUnavailable', 503, 'provider_service_unavailable'),
    ('DEADLINE_EXCEEDED', 504, 'provider_timeout'),
    ('ReadTimeout', None, 'provider_timeout'),
    ('TransportError: remote closed unexpectedly', None, 'unknown_infrastructure_failure'),
])
def test_evidence_based_classifications(message, status, category):
    assert nd.classify_failure(evidence(message, status), [])['category'] == category


def test_python_dns_disparity_requires_same_host_evidence():
    checks = [dict(check='windows_dns', host='oauth2.googleapis.com', ok=True),
              dict(check='python_dns', host='oauth2.googleapis.com', ok=False)]
    original = evidence('NameResolutionError: getaddrinfo failed')
    assert nd.classify_failure(original, checks)['category'] == 'python_dns_resolution_failure'
    checks[0]['host'] = 'us-central1-aiplatform.googleapis.com'
    assert nd.classify_failure(original, checks)['category'] == 'dns_resolution_failure'
    checks[1]['ok'] = True
    assert nd.classify_failure(original, checks)['category'] == 'dns_resolution_failure'
    assert nd.classify_failure(evidence('TransportError: failed'), checks)['category'] == 'unknown_infrastructure_failure'


@pytest.mark.parametrize('exception', [TypeError('bad call'), ValueError('bad local configuration')])
def test_local_software_errors_are_not_network_failures(exception):
    assert nd.classify_failure(nd.exception_evidence(exception), [])['category'] == 'software_implementation_failure'


@pytest.mark.parametrize('exception', [ConnectionAbortedError('Windows connection aborted'),
    ConnectionRefusedError('Connection refused'), ConnectionResetError('Connection reset'),
    BrokenPipeError('Pipe closed'), TimeoutError('Operation exceeded deadline')])
def test_native_connection_errors_trigger_diagnostics_and_remain_retryable(exception):
    from src.agents.dye_demo.component_ablation.standardized_support import retryable_provider_error
    original = nd.exception_evidence(exception)
    assert nd.infrastructure_exception(original)
    assert nd.classify_failure(original,[])['category'] != 'software_implementation_failure'
    assert retryable_provider_error(nd.evidence_text(original))


def test_probe_auth_rejection_can_stop_retry_without_replacing_original():
    original = evidence('TransportError: getaddrinfo failed')
    result = nd.classify_failure(original, [dict(check='adc', exception=evidence('RefreshError: invalid_grant'))])
    assert result['category'] == 'authentication_failure' and result['permanent_failure']
    assert 'getaddrinfo failed' in nd.evidence_text(original)


def test_exception_graph_preserves_all_causes_and_status_without_secrets():
    nested = socket.gaierror(11001, 'getaddrinfo failed')
    wrapper = RuntimeError('TransportError password=secret-password', nested)
    wrapper.reason = nested
    wrapper.__cause__ = nested
    wrapper.__context__ = ValueError('Bearer ya29.secret-token')
    wrapper.response = SimpleNamespace(status_code=503)
    result = nd.exception_evidence(wrapper)
    assert len(result['chain']) == 3 and len(result['links']) == 4
    assert result['chain'][0]['http_status'] == 503
    assert 'secret-password' not in json.dumps(result) and 'secret-token' not in json.dumps(result)


def test_redaction_covers_credentials_and_preserves_useful_failure(monkeypatch):
    monkeypatch.setenv('GOOGLE_API_KEY', 'environment-api-secret')
    raw = {'access_token':'access-secret', 'token':'opaque-secret', 'token_saved':False,
           'exception': 'TransportError environment-api-secret https://user:pass@proxy.example:8080 '
                        'Authorization: "Basic basic-secret" refresh_token="refresh-secret" '
                        'https://example.test/?key=query-secret&x=1 '
                        '-----BEGIN PRIVATE KEY-----\nprivate-secret\n-----END PRIVATE KEY-----'}
    serialized = json.dumps(nd.redact(raw))
    for secret in ('access-secret','opaque-secret','environment-api-secret','user:pass','basic-secret',
                   'refresh-secret','query-secret','private-secret'):
        assert secret not in serialized
    assert 'TransportError' in serialized and nd.redact(raw)['token_saved'] is False


def test_proxy_configuration_retains_host_port_only(monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY', 'http://proxy-user:proxy-secret@proxy.example:8080/private?key=secret')
    monkeypatch.setenv('NO_PROXY', 'private.example,10.0.0.0/8')
    result = nd._proxy_summary()
    assert result['HTTPS_PROXY'] == dict(configured=True, scheme='http', host='proxy.example', port=8080, userinfo_present=True)
    assert result['no_proxy_configured']
    assert 'proxy-secret' not in json.dumps(result) and 'private.example' not in json.dumps(result)


def test_only_expected_google_hosts_can_be_probed():
    assert nd.diagnostic_targets(dict(provider='vertexai', location='global')) == ['oauth2.googleapis.com','aiplatform.googleapis.com']
    assert nd.diagnostic_targets(dict(provider='vertexai', location='us-east1'))[-1] == 'us-east1-aiplatform.googleapis.com'
    assert nd.diagnostic_targets(dict(provider='vertexai', vertex_endpoint='169.254.46.57')) == ['oauth2.googleapis.com']
    assert nd.diagnostic_targets(dict(provider='vertexai', vertex_endpoint='https://aiplatform.googleapis.com.evil.test')) == ['oauth2.googleapis.com']
    assert nd.diagnostic_targets(dict(provider='api-key')) == ['generativelanguage.googleapis.com']


@pytest.mark.parametrize('status', [200, 401, 404, 405])
def test_https_uses_existing_proxy_ca_and_sends_no_auth(monkeypatch, status):
    import requests
    observed = {}
    class Session:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def merge_environment_settings(self, *args):
            return {'proxies':{'https':'http://proxy.example:8080'}, 'verify':'existing-corporate-ca.pem'}
        def send(self, prepared, **kwargs):
            observed.update(method=prepared.method, headers=dict(prepared.headers), **kwargs)
            return SimpleNamespace(status_code=status)
    monkeypatch.setattr(requests, 'Session', Session)
    result = nd._https('oauth2.googleapis.com')
    assert result['ok'] and result['http_status'] == status
    assert observed['method'] == 'HEAD' and observed['allow_redirects'] is False
    assert observed['verify'] == 'existing-corporate-ca.pem' and observed['proxies']
    assert not any(name.lower() in ('authorization','x-goog-api-key') for name in observed['headers'])
    assert observed['timeout'] == (3, 3)


def test_adc_refresh_checks_status_without_reading_or_saving_token(monkeypatch):
    import google.auth
    import google.auth.transport.requests
    calls = []
    class Credentials:
        valid = True
        @property
        def token(self): raise AssertionError('diagnostic code must not inspect token')
        def refresh(self, request): request('https://oauth2.googleapis.com/token', timeout=999)
    monkeypatch.setattr(google.auth, 'default', lambda **kwargs: (Credentials(), 'existing-project'))
    monkeypatch.setattr(google.auth.transport.requests, 'Request', lambda **kwargs: lambda *a,**k: calls.append(k))
    result = nd._adc()
    assert result == dict(ok=True, method='existing ADC refresh', token_saved=False)
    assert calls == [{'timeout':3}]


def test_diagnostic_deadline_keeps_partial_results_and_redacts_logs(tmp_path, capsys):
    context = dict(provider='vertexai', location='us-central1')
    partial = dict(kind='probe_result', check='python_dns', host='oauth2.googleapis.com', ok=False,
                   exception=evidence('gaierror: getaddrinfo failed access_token=secret-access'))
    seen = []
    def runner(command, **kwargs):
        seen.append(kwargs)
        raise subprocess.TimeoutExpired(command, kwargs['timeout'], output=(json.dumps(partial)+'\n').encode())
    diagnostics = nd.NetworkDiagnostics(tmp_path, Events(tmp_path,'offline'), context, runner=runner)
    result = diagnostics.inspect(RuntimeError('TransportError: getaddrinfo failed'), stage='model_invocation', attempt=1, turn=1)
    assert seen[0]['timeout'] == 20 and result['diagnostic_status'] == 'deadline_exhausted'
    assert result['classification']['category'] == 'dns_resolution_failure'
    assert result['checks'][0]['ok'] is False
    assert all(c['ok'] is None for c in result['checks'][1:])
    assert result['started_at'] <= result['finished_at'] and result['duration_seconds'] >= 0
    diagnostics.recovered(stage='model_invocation', attempt=2, turn=1)
    for filename in ('network_diagnostics.jsonl','network_diagnostics.txt','events.jsonl'):
        text = (tmp_path/filename).read_text(encoding='utf-8')
        assert 'secret-access' not in text and 'getaddrinfo failed' in text
    assert 'connectivity recovered; continuing original turn' in capsys.readouterr().out


def test_successful_probes_do_not_claim_original_failure_cause_disappeared(tmp_path):
    context = dict(provider='vertexai', location='us-central1')
    output = '\n'.join(json.dumps(dict(kind='probe_result',check=name,host=host,ok=True))
                       for name,host,_ in nd._jobs(context))
    diagnostics = nd.NetworkDiagnostics(tmp_path,Events(tmp_path,'offline'),context,
        runner=lambda *a,**k: SimpleNamespace(stdout=output,returncode=0))
    result = diagnostics.inspect(RuntimeError('TransportError: getaddrinfo failed'),stage='model_invocation',attempt=1)
    assert result['connectivity'] == 'reachable_now'
    assert result['classification']['category'] == 'dns_resolution_failure'


VERTEX = dict(provider='vertexai', location='us-central1')


def worker_output(python_dns_ok=True):
    return '\n'.join(json.dumps(dict(kind='probe_result', check=name, host=host,
                                     ok=python_dns_ok if name == 'python_dns' else True))
                     for name, host, _ in nd._jobs(VERTEX))


def diagnostics_with(tmp_path, resolver, python_dns_ok=True):
    return nd.NetworkDiagnostics(tmp_path, Events(tmp_path, 'offline'), dict(VERTEX), resolver=resolver,
        runner=lambda *a, **k: SimpleNamespace(stdout=worker_output(python_dns_ok), returncode=0))


def failing_resolver(host, port, **kwargs):
    raise socket.gaierror(11001, 'getaddrinfo failed')


def test_in_process_failure_with_fresh_process_success_is_agent_process_only(tmp_path, capsys):
    result = diagnostics_with(tmp_path, failing_resolver).inspect(
        RuntimeError('TransportError: getaddrinfo failed'), stage='model_invocation', attempt=1, turn=1)
    assert result['process_scope'] == 'agent_process_only'
    assert {c['host'] for c in result['in_process_checks']} == {'oauth2.googleapis.com', 'us-central1-aiplatform.googleapis.com'}
    assert all(c['ok'] is False and c['check'] == 'in_process_dns' for c in result['in_process_checks'])
    # The category, retry policy inputs and worker checks are unchanged; only evidence is added.
    assert result['classification']['category'] == 'dns_resolution_failure'
    assert result['connectivity'] == 'reachable_now' and all(c['check'] != 'in_process_dns' for c in result['checks'])
    assert any('fresh process resolved' in line for line in result['classification']['evidence'])
    assert 'scope=agent_process_only' in capsys.readouterr().out
    saved = json.loads((tmp_path/'network_diagnostics.jsonl').read_text(encoding='utf-8').splitlines()[-1])
    assert saved['process_scope'] == 'agent_process_only'


def test_failure_in_both_processes_is_system_wide(tmp_path):
    result = diagnostics_with(tmp_path, failing_resolver, python_dns_ok=False).inspect(
        RuntimeError('TransportError: getaddrinfo failed'), stage='model_invocation', attempt=1)
    assert result['process_scope'] == 'system_wide'


def test_successful_in_process_lookup_and_named_host_is_added(tmp_path):
    seen = []
    def resolver(host, port, **kwargs):
        seen.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('142.250.1.10', port))]
    error = RuntimeError("NameResolutionError: Failed to resolve 'aiplatform.googleapis.com' (getaddrinfo failed)")
    result = diagnostics_with(tmp_path, resolver).inspect(error, stage='model_invocation', attempt=1)
    assert result['process_scope'] == 'agent_process_resolves_now'
    assert 'aiplatform.googleapis.com' in seen and result['in_process_checks'][0]['addresses'] == ['142.250.1.10']


def test_named_hosts_are_restricted_to_google_endpoints():
    text = evidence("Failed to resolve 'us-east1-aiplatform.googleapis.com'; also evil.googleapis.com.attacker.test")
    assert nd.named_google_hosts(text) == ['us-east1-aiplatform.googleapis.com']


def test_blocked_in_process_lookup_is_reported_not_waited_on(tmp_path, monkeypatch):
    import threading
    release = threading.Event()
    monkeypatch.setattr(nd, 'IN_PROCESS_TIMEOUT', 0.2)
    def blocked(host, port, **kwargs):
        release.wait(5)
        raise socket.gaierror(11002, 'getaddrinfo failed')
    try:
        result = diagnostics_with(tmp_path, blocked).inspect(
            RuntimeError('TransportError: getaddrinfo failed'), stage='model_invocation', attempt=1)
    finally:
        release.set()
    assert all(c['status'] == 'blocked_beyond_deadline' for c in result['in_process_checks'])
    assert result['process_scope'] == 'agent_process_only'


def test_substituted_runner_without_resolver_never_resolves_in_process(tmp_path):
    diagnostics = nd.NetworkDiagnostics(tmp_path, Events(tmp_path, 'offline'), dict(VERTEX),
        runner=lambda *a, **k: SimpleNamespace(stdout=worker_output(), returncode=0))
    result = diagnostics.inspect(RuntimeError('TransportError: getaddrinfo failed'), stage='model_invocation', attempt=1)
    assert result['process_scope'] == 'not_probed' and result['in_process_checks'] == []


def test_daily_quota_does_not_launch_adc_or_network_probe(tmp_path):
    diagnostics = nd.NetworkDiagnostics(tmp_path,Events(tmp_path,'offline'),dict(provider='vertexai'))
    result = diagnostics.inspect(RuntimeError('429 RequestsPerDay exhausted'),stage='model_invocation',attempt=1)
    assert result['diagnostic_status'] == 'not_needed_or_disabled'
    assert result['classification']['permanent_failure']


def test_worker_catches_probe_exceptions_and_streams_sanitized_results(monkeypatch, capsys):
    def fail(): raise socket.gaierror('getaddrinfo failed password=secret-password')
    monkeypatch.setattr(nd,'_jobs',lambda _: [('python_dns','oauth2.googleapis.com',fail)])
    nd._worker({})
    result = json.loads(capsys.readouterr().out)
    assert result['ok'] is False and result['duration_seconds'] >= 0
    assert 'secret-password' not in json.dumps(result)


def test_parent_relays_network_status_and_saves_redacted_worker_output(tmp_path, monkeypatch, capsys):
    from src.agents.dye_demo.component_ablation import standardized
    folder = tmp_path/'session'
    class Process:
        returncode = 0
        stdout = io.StringIO('[network] Retry 1/3 in 30s\nordinary output access_token=secret-access\n')
        stderr = io.StringIO('Authorization: "Basic basic-secret"\n-----BEGIN PRIVATE KEY-----\nprivate-secret\n-----END PRIVATE KEY-----\n')
        def __enter__(self):
            (folder/'results.json').write_text('{}',encoding='utf-8')
            return self
        def __exit__(self,*args): pass
        def wait(self): return 0
    monkeypatch.setattr(subprocess,'Popen',lambda *a,**k: Process())
    result = standardized.launch_part(dict(folder=str(folder),simulator='mock'))
    assert result['worker_exit_code'] == 0
    assert capsys.readouterr().out == '[network] Retry 1/3 in 30s\n'
    for filename in ('worker_stdout.log','worker_stderr.log'):
        output = (folder/filename).read_text(encoding='utf-8')
        assert not any(secret in output for secret in ('secret-access','basic-secret','private-secret'))
