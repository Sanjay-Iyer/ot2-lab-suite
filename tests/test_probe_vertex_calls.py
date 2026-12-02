"""All cloud, DNS, credentials and subprocesses are mocked. No live LLM calls."""
import io
import json
import socket
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import google.auth
import pytest
import requests

from scripts.maintenance import probe_vertex_calls as probe

STOP_WORKER=probe.stop_worker


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('Live operation forbidden in probe unit tests')
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setattr(socket,'create_connection',forbidden)
    monkeypatch.setattr(google.auth,'default',forbidden)
    monkeypatch.setattr(requests.Session,'post',forbidden)
    monkeypatch.setattr(requests.Session,'send',forbidden)
    monkeypatch.setattr(subprocess,'Popen',forbidden)
    monkeypatch.setattr(subprocess,'run',forbidden)
    monkeypatch.setattr(probe.Config,'get_llm',staticmethod(forbidden))
    monkeypatch.setattr(probe.Config,'get_llm_provider',staticmethod(lambda:'vertexai'))
    monkeypatch.setattr(probe.Config,'get_google_cloud_project',staticmethod(lambda:'test-project'))
    monkeypatch.setattr(probe.Config,'get_google_cloud_location',staticmethod(lambda:'us-central1'))
    monkeypatch.setenv('GEMINI_MODEL','test-model')
    monkeypatch.setattr(probe.nd.NetworkDiagnostics,'inspect',lambda *a,**k:None)
    monkeypatch.setattr(probe,'stop_worker',lambda process:process.kill())


def spec(tmp_path,backend='adapter'):
    return dict(folder=str(tmp_path),backend=backend,project='test-project',location='us-central1',
                model='test-model',requests=2,interval=0,timeout=2,input_chars=0,tool_call=False,transport=None)


def test_logging_redacts_secrets_and_stage_updates_do_not_conflict(tmp_path,monkeypatch):
    monkeypatch.setenv('GOOGLE_API_KEY','secret-key-for-this-test')
    log=probe.Log(tmp_path)
    log.stage('model_request',request=1)
    log.emit('failure',message='Bearer ya29.secret and secret-key-for-this-test',
             headers={'Authorization':'Bearer sensitive'},refresh_token='sensitive-refresh')
    text=(tmp_path/'events.jsonl').read_text()
    assert 'sensitive-refresh' not in text and 'secret-key-for-this-test' not in text and 'ya29.secret' not in text
    assert json.loads((tmp_path/'stage.json').read_text())['request']==1


def test_adapter_uses_actual_factory_without_retries_and_keeps_region(tmp_path,monkeypatch):
    calls=[]
    class Fake:
        model_fields={'request_timeout':None,'max_output_tokens':None}
        request_timeout=None;max_output_tokens=None;max_retries=0;api_transport='rest';api_endpoint='us-central1-aiplatform.googleapis.com'
        def invoke(self,messages):
            calls.append(messages)
            return SimpleNamespace(content='OK',tool_calls=[],response_metadata={'finish_reason':'STOP'},usage_metadata={'total_tokens':2})
    model=Fake();factory=[]
    monkeypatch.setattr(probe.Config,'get_llm',staticmethod(lambda **kw:factory.append(kw) or model))
    assert probe.worker(spec(tmp_path))==0
    assert factory==[dict(temperature=0,max_retries=0)] and len(calls)==2
    assert model.request_timeout==2 and model.max_output_tokens==256
    rows=json.loads((tmp_path/'results.json').read_text());assert len(rows)==2 and all(r['http_status'] is None for r in rows)


def test_adapter_error_preserves_original_chain_and_classification(tmp_path,monkeypatch):
    class Fake:
        model_fields={}
        def invoke(self,messages):
            try:raise socket.gaierror(11001,'getaddrinfo failed')
            except socket.gaierror as exc:raise RuntimeError('TransportError: failed to resolve oauth2.googleapis.com') from exc
    monkeypatch.setattr(probe.Config,'get_llm',staticmethod(lambda **k:Fake()))
    assert probe.worker(spec(tmp_path))==1
    failure=json.loads((tmp_path/'failure.json').read_text())
    assert failure['classification']['category']=='dns_resolution_failure'
    assert len(failure['exception']['chain'])==2
    row=json.loads((tmp_path/'results.json').read_text())[0]
    assert row['ok'] is False and row['error_stage']=='model_request'


def test_tool_schema_probe_does_not_execute_a_tool_or_agent_loop(tmp_path,monkeypatch):
    class Fake:
        model_fields={}
        def bind_tools(self,tools):
            assert len(tools)==1 and tools[0].name=='diagnostic_echo'
            return self
        def invoke(self,messages):
            return SimpleNamespace(content='',tool_calls=[{'name':'diagnostic_echo','args':{'value':'OK'}}],response_metadata={},usage_metadata={})
    monkeypatch.setattr(probe.Config,'get_llm',staticmethod(lambda **k:Fake()))
    s=spec(tmp_path);s['tool_call']=True
    assert probe.worker(s)==0
    events=[json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
    assert any(e.get('stage')=='tool_schema_binding' for e in events)
    assert not any(e['type']=='tool_executed' for e in events)


@pytest.mark.parametrize('status,category',[(429,'api_rate_limit'),(503,'provider_service_unavailable'),(504,'provider_timeout')])
def test_rest_status_and_errors_are_logged_without_headers_or_tokens(tmp_path,monkeypatch,status,category):
    class Credentials:
        def before_request(self,request,method,url,headers):headers['Authorization']='Bearer ya29.TESTSECRET'
    class Response:
        status_code=status;ok=False;headers={'retry-after':'5','Set-Cookie':'private-cookie'}
        def json(self):return {'error':{'code':status,'message':f'HTTP {status} service error'}}
    class Session:
        def close(self):pass
        def post(self,url,**kwargs):
            assert 'us-central1-aiplatform.googleapis.com' in url
            assert kwargs['headers']['Authorization']=='Bearer ya29.TESTSECRET'
            assert kwargs['timeout']==(5,2)
            return Response()
    monkeypatch.setattr(google.auth,'default',lambda **kw:(Credentials(),'test-project'))
    monkeypatch.setattr(requests,'Session',Session)
    assert probe.worker(spec(tmp_path,'rest'))==1
    failure=json.loads((tmp_path/'failure.json').read_text());assert failure['classification']['category']==category
    log=(tmp_path/'events.jsonl').read_text();assert 'TESTSECRET' not in log and 'private-cookie' not in log
    assert 'retry-after' in log


def test_rest_warm_calls_and_usage_metadata(tmp_path,monkeypatch):
    observed=[]
    class Credentials:
        def before_request(self,*args):args[-1]['Authorization']='Bearer ya29.TESTSECRET'
    class Response:
        status_code=200;ok=True;headers={}
        def json(self):return {'candidates':[{'content':{'parts':[{'text':'OK'}]},'finishReason':'STOP'}],'usageMetadata':{'totalTokenCount':2}}
    class Session:
        def close(self):pass
        def post(self,url,**kw):observed.append(kw);return Response()
    monkeypatch.setattr(google.auth,'default',lambda **kw:(Credentials(),'test-project'))
    monkeypatch.setattr(requests,'Session',Session)
    assert probe.worker(spec(tmp_path,'rest'))==0 and len(observed)==2
    rows=json.loads((tmp_path/'results.json').read_text());assert all(r['ok'] and r['usage']['totalTokenCount']==2 for r in rows)


@pytest.mark.parametrize('stage',['adc_load','model_initialization','model_request','finished'])
def test_hard_deadline_stops_worker_even_if_sdk_timeout_or_shutdown_hangs(tmp_path,stage):
    class FakeProcess:
        pid=123;returncode=None;stdout=io.StringIO('');stderr=io.StringIO('')
        def poll(self):return self.returncode
        def kill(self):self.returncode=-9
        def wait(self,timeout):return self.returncode
    (tmp_path/'job').mkdir()
    (tmp_path/'job/stage.json').write_text(json.dumps({'stage':stage,'started_epoch':time.time()-100,'request':1}))
    s=spec(tmp_path/'job');process=FakeProcess()
    result=probe.run_job(s,probe.Log(tmp_path/'parent'),popen=lambda *a,**k:process)
    assert result['hard_timeout'] and result['last_stage']==stage and process.returncode==-9
    assert result['results'][-1]['error_category']=='bounded_process_timeout'


def test_parent_defaults_make_only_four_small_calls_and_no_interval(tmp_path,monkeypatch):
    jobs=[]
    monkeypatch.setattr(probe,'network_check',lambda *args:[])
    def fake_job(s,log):
        jobs.append(s)
        return dict(backend=s['backend'],folder=s['folder'],exit_code=0,hard_timeout=False,results=[dict(backend=s['backend'],request=i,ok=True,http_status=None,seconds=.1,auth_seconds=None,usage=None,finish_reason='STOP',reply_received=True) for i in range(1,s['requests']+1)])
    monkeypatch.setattr(probe,'run_job',fake_job)
    assert probe.main(['--output',str(tmp_path)])==0
    assert len(jobs)==2 and sum(j['requests'] for j in jobs)==4 and all(j['interval']==0 for j in jobs)
    assert {j['location'] for j in jobs}=={'us-central1'}


def test_network_only_never_generates_and_reports_failed_connectivity(tmp_path,monkeypatch):
    monkeypatch.setattr(probe,'network_check',lambda *a:[dict(check='python_dns',ok=False)])
    monkeypatch.setattr(probe,'run_job',lambda *a:pytest.fail('Unexpected model job'))
    assert probe.main(['--network-only','--output',str(tmp_path)])==1


def test_api_key_path_is_refused_before_network_or_output(tmp_path,monkeypatch):
    monkeypatch.setattr(probe.Config,'get_llm_provider',staticmethod(lambda:'api-key'))
    with pytest.raises(SystemExit):probe.main(['--output',str(tmp_path/'unused')])
    assert not (tmp_path/'unused').exists()


def test_fresh_process_mode_honors_requested_spacing(tmp_path,monkeypatch):
    jobs=[];waits=[]
    monkeypatch.setattr(probe,'network_check',lambda *a:[])
    monkeypatch.setattr(probe.time,'sleep',lambda seconds:waits.append(seconds))
    def run(s,log):
        jobs.append(s)
        return dict(backend=s['backend'],folder=s['folder'],exit_code=0,hard_timeout=False,results=[])
    monkeypatch.setattr(probe,'run_job',run)
    assert probe.main(['--mode','adapter','--requests','3','--fresh-process','--interval','5','--output',str(tmp_path)])==0
    assert len(jobs)==3 and all(j['requests']==1 for j in jobs) and waits==[5,5]


def test_empty_response_is_reported_instead_of_claiming_healthy_model_output(tmp_path,monkeypatch):
    monkeypatch.setattr(probe,'network_check',lambda *a:[])
    monkeypatch.setattr(probe,'run_job',lambda s,log:dict(backend=s['backend'],folder=s['folder'],exit_code=0,hard_timeout=False,
        results=[dict(backend=s['backend'],request=1,ok=True,http_status=200,seconds=.1,auth_seconds=0,usage={},finish_reason='MAX_TOKENS',reply_received=False)]))
    assert probe.main(['--mode','rest','--output',str(tmp_path)])==1
    summary=json.loads(next(tmp_path.glob('*/summary.json')).read_text());assert summary['empty_model_responses']==1


def test_confirmed_permanent_failure_stops_additional_backend_calls(tmp_path,monkeypatch):
    jobs=[]
    monkeypatch.setattr(probe,'network_check',lambda *a:[])
    def run(s,log):
        jobs.append(s);p=Path(s['folder']);p.mkdir()
        (p/'failure.json').write_text(json.dumps({'classification':{'permanent_failure':True,'category':'daily_quota_exhaustion'}}))
        return dict(backend=s['backend'],folder=s['folder'],exit_code=1,hard_timeout=False,results=[])
    monkeypatch.setattr(probe,'run_job',run)
    assert probe.main(['--output',str(tmp_path)])==1 and len(jobs)==1


def test_adc_project_lookup_is_observed_without_changing_result_or_parent_timer(tmp_path,monkeypatch):
    from google.auth import _cloud_sdk
    original=lambda:'original-project'
    monkeypatch.setattr(_cloud_sdk,'get_project_id',original)
    log=probe.Log(tmp_path);log.stage('adc_load')
    before=json.loads((tmp_path/'stage.json').read_text())
    restore=probe.observe_adc_project_lookup(log)
    try:
        assert _cloud_sdk.get_project_id()=='original-project'
        assert json.loads((tmp_path/'stage.json').read_text())==before
        events=[json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
        assert any(e.get('stage')=='gcloud_project_lookup' for e in events)
        assert any(e['type']=='gcloud_project_lookup_completed' for e in events)
    finally:restore()
    assert _cloud_sdk.get_project_id is original


@pytest.mark.parametrize('timeout',[False,True])
def test_network_diagnostic_runner_bounds_and_cleans_owned_process(tmp_path,monkeypatch,timeout):
    waits=[];killed=[];calls=[]
    class Process:
        returncode=0;pid=123
        def communicate(self,payload=None,timeout=None):
            waits.append((payload,timeout))
            if len(waits)==1 and timeout==7 and should_timeout:raise subprocess.TimeoutExpired('diagnostic',7)
            return ('partial diagnostic','sanitized stderr')
    should_timeout=timeout
    process=Process()
    monkeypatch.setattr(subprocess,'Popen',lambda *a,**k:calls.append(k) or process)
    monkeypatch.setattr(probe,'stop_worker',lambda p:killed.append(p.pid))
    if timeout:
        with pytest.raises(subprocess.TimeoutExpired) as caught:
            probe.bounded_process(['diagnostic'],input='{}',capture_output=True,text=True,timeout=7)
        assert caught.value.output=='partial diagnostic' and killed==[123]
        assert waits==[('{}',7),(None,5)]
    else:
        result=probe.bounded_process(['diagnostic'],input='{}',capture_output=True,text=True,timeout=7)
        assert result.stdout=='partial diagnostic' and not killed
    assert calls[0]['stdin']==subprocess.PIPE


def test_timeout_cleanup_targets_only_owned_worker_tree(monkeypatch):
    actions=[]
    class Process:
        pid=12345
        def poll(self):return None
        def kill(self):actions.append('fallback_kill')
    monkeypatch.setattr(subprocess,'run',lambda command,**kwargs:actions.append((command,kwargs)))
    monkeypatch.setattr(probe.os,'killpg',lambda pid,sig:actions.append((pid,sig)),raising=False)
    STOP_WORKER(Process())
    if probe.os.name=='nt':
        assert actions[0][0]==['taskkill','/PID','12345','/T','/F'] and actions[0][1]['timeout']==5
    else:assert actions[0]==(12345,probe.signal.SIGKILL)
    assert actions[-1]=='fallback_kill'


def test_interrupted_event_write_does_not_erase_completed_evidence(tmp_path):
    class Process:
        pid=123;returncode=0;stdout=io.StringIO('');stderr=io.StringIO('')
        def poll(self):return self.returncode
        def wait(self,timeout):return self.returncode
    folder=tmp_path/'job';folder.mkdir()
    evidence='{"type":"stage_started","stage":"model_request"}\n{"type":'
    (folder/'events.jsonl').write_text(evidence)
    result=probe.run_job(spec(folder),probe.Log(tmp_path/'parent'),popen=lambda *a,**k:Process())
    assert result['logical_model_requests_started']==1
    assert (folder/'events.jsonl').read_text()==evidence
    assert 'incomplete_worker_event' in (tmp_path/'parent/events.jsonl').read_text()
