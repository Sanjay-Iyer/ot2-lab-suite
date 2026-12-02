"""No network, credentials or live generations: capacity limits and interpretation."""
import json
import socket
from types import SimpleNamespace

import google.auth
import pytest
import requests

from scripts.maintenance import test_vertex_rate_limits as rate
from scripts.maintenance import vertex_capacity_info as info


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a,**k):raise AssertionError('Unexpected live capacity operation')
    monkeypatch.setattr(google.auth,'default',forbidden)
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setattr(requests.Session,'post',forbidden)
    monkeypatch.setattr(rate.probe,'run_job',forbidden)
    monkeypatch.setattr(rate.probe.nd.NetworkDiagnostics,'inspect',lambda *a,**k:None)
    monkeypatch.setattr(rate.Config,'get_llm_provider',staticmethod(lambda:'vertexai'))


@pytest.mark.parametrize('reason,expected',[('SERVICE_DISABLED','api_disabled'),('IAM_PERMISSION_DENIED','permission_denied'),(None,'unresolved_forbidden')])
def test_403_is_interpreted_only_from_structured_evidence(reason,expected):
    payload={'error':{'message':'forbidden','details':[{'reason':reason}] if reason else []}}
    result=info.error_evidence(payload,403)
    assert result['classification']==expected and result['original_error']==payload['error']


def test_monitoring_keeps_model_region_traffic_and_io_labels():
    calls=[]
    def get(url,token,project,**kwargs):
        calls.append(kwargs['params'])
        name='input' if 'token_count' in kwargs['params']['filter'] else '200'
        return 200,{'timeSeries':[{'metric':{'labels':{'type':name,'request_type':'shared','response_code':'200'}},'points':[{'value':{'int64Value':'17'}}]}]},None
    result=info.fetch_model_metrics('project','secret',get,model='gemini-2.5-flash',location='us-central1',minutes=60)
    assert all('resource.labels.model_user_id="gemini-2.5-flash"' in c['filter'] and 'resource.labels.location="us-central1"' in c['filter'] for c in calls)
    assert result['metrics']['token_count']['total']==17
    assert 'shared' in str(result)


def test_no_series_and_inaccessible_metadata_are_unknown_not_zero_or_unlimited():
    result=info.fetch_model_metrics('p','t',lambda *a,**k:(200,{},None),model='gemini-2.5-flash',location='us-central1',minutes=60)
    assert result['metrics']['token_count']['total'] is None
    quota=info.fetch_cloud_quotas('p','123','t',lambda *a,**k:(403,{'error':{'message':'blocked'}},'blocked'),location='us-central1',model='gemini-2.5-flash')
    assert quota['evidence']['classification']=='unresolved_forbidden' and not quota['complete']


def test_live_requires_explicit_confirmation_before_any_operation(tmp_path):
    with pytest.raises(SystemExit):rate.main(['--output',str(tmp_path)])
    assert list(tmp_path.iterdir())==[]


def test_dry_run_never_calls_credentials_or_a_worker(tmp_path):
    assert rate.main(['--dry-run','--output',str(tmp_path)])==0
    plan=json.loads(next(tmp_path.glob('*/plan.json')).read_text(encoding='utf-8'))
    assert plan['rates']==[3,5,10,20,30,60] and plan['automatic_retries']==0


@pytest.mark.parametrize('limited,budget',[(False,200),(True,200),(False,40)])
def test_worker_respects_schedule_budget_and_stops_on_429(tmp_path,monkeypatch,limited,budget):
    class Clock:
        value=0
        def sleep(self,seconds):self.value+=seconds
        def now(self):return self.value
    clock=Clock();calls=[]
    monkeypatch.setattr(rate.time,'monotonic',clock.now)
    monkeypatch.setattr(rate.time,'sleep',clock.sleep)
    class Credentials:
        def before_request(self,request,method,url,headers):headers['Authorization']='Bearer ya29.TESTSECRET'
    monkeypatch.setattr(google.auth,'default',lambda **k:(Credentials(),'p'))
    class Response:
        headers={}
        def __init__(self,status,data):self.status_code=status;self.ok=status<400;self.data=data
        def json(self):return self.data
    class Session:
        def close(self):pass
        def post(self,url,**kwargs):
            assert 'us-central1-aiplatform.googleapis.com' in url
            if url.endswith(':countTokens'):return Response(200,{'totalTokens':4})
            calls.append(clock.value);clock.value+=.1
            assert kwargs['json']['generationConfig']['thinkingConfig']=={'thinkingBudget':0}
            if limited and len(calls)==2:return Response(429,{'error':{'message':'RESOURCE_EXHAUSTED'}})
            return Response(200,{'candidates':[{'content':{'parts':[{'text':'OK'}]},'finishReason':'STOP'}],
                                 'usageMetadata':{'promptTokenCount':4,'candidatesTokenCount':2,'totalTokenCount':6}})
    monkeypatch.setattr(requests,'Session',Session)
    spec=dict(folder=str(tmp_path),project='p',location='us-central1',model='gemini-2.5-flash',rates=[3,5,10],seconds_per_rate=20,
              max_requests=10,max_tokens=budget,max_output_tokens=16,timeout=2,live_confirmed=True)
    code=rate.worker(spec)
    stop=json.loads((tmp_path/'stop.json').read_text(encoding='utf-8'));rows=json.loads((tmp_path/'results.json').read_text(encoding='utf-8'))
    assert stop['reserved_tokens']<=budget and len(rows)<=10 and stop['automatically_retried_requests']==0
    if limited:assert len(calls)==2 and code==1 and stop['reason']=='rate_limit_429'
    if budget==40:assert len(calls)==2 and stop['reason']=='maximum_reserved_token_budget'
    assert 'TESTSECRET' not in (tmp_path/'events.jsonl').read_text(encoding='utf-8')


def test_internal_worker_also_refuses_unconfirmed_live_requests(tmp_path):
    with pytest.raises(ValueError,match='explicit live confirmation'):
        rate.worker({'folder':str(tmp_path)})
