"""Offline observability tests. All provider/transport responses are local fakes."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
import yaml
from langchain_core.messages import AIMessage,HumanMessage,messages_to_dict
from langchain_core.outputs import ChatGeneration,ChatResult

from src.agents.dye_demo.component_ablation.llm_debug import DebugLog,classify,rest_send,sanitize,trial_transition
from src.agents.dye_demo.llm import message_text


def read_lines(folder,name):
    return [json.loads(line) for line in (folder/(name+'.jsonl')).read_text(encoding='utf-8').splitlines() if line.strip()]


class FakeSession:
    def __init__(self,body,status=200):self.body=body;self.status=status;self.sent=[]
    def send(self,request,**kwargs):
        self.sent.append((request.body,dict(request.headers),copy.deepcopy(kwargs)))
        response=requests.Response();response.status_code=self.status
        response.headers={'x-request-id':'provider-request-42','Set-Cookie':'private-cookie'}
        response._content=json.dumps(self.body).encode() if isinstance(self.body,dict) else self.body
        return response


class FakeSDK:
    def __init__(self,session):self._transport=SimpleNamespace(_session=session)
    def generate_content(self,request,**kwargs):
        prepared=requests.Request('POST','https://aiplatform.us.rep.googleapis.com/v1beta1/projects/p/locations/us/publishers/google/models/gemini-4-carbon:generateContent',
            json=request,headers={'Authorization':'Bearer credential-secret','x-goog-api-key':'secret-key'}).prepare()
        response=self._transport._session.send(prepared,stream=False)
        response.raise_for_status()
        return json.loads(response.content)


class FakeVertex:
    def __init__(self,body,*,drop=False,conversion_error=False,status=200):
        self.client=FakeSDK(FakeSession(body,status));self.drop=drop;self.conversion_error=conversion_error
        self.temperature=0;self.max_retries=0;self.model_name='gemini-4-carbon';self.streaming=False
    @property
    def prediction_client(self):return self.client
    def _prepare_request_gemini(self,messages,**kwargs):
        return dict(model='projects/p/locations/us/publishers/google/models/gemini-4-carbon',
                    contents=[dict(role='user',parts=[{'text':m.content}]) for m in messages],
                    generation_config={'temperature':self.temperature},tools=[{'function_declarations':[{'name':'recall_latest_experiment','parameters':{'type':'object'}}]}])
    def _gemini_response_to_chat_result(self,response):
        if self.conversion_error:raise ValueError('Cannot parse returned function args')
        texts=[];calls=[]
        for candidate in response.get('candidates',[]):
            for part in candidate.get('content',{}).get('parts',[]):
                if 'text' in part and not part.get('thought'):texts.append(part['text'])
                if 'functionCall' in part:
                    call=part['functionCall'];calls.append(dict(name=call['name'],args=call['args'],id='call-1',type='tool_call'))
        reply=AIMessage(content='' if self.drop else ''.join(texts),tool_calls=[] if self.drop else calls)
        return ChatResult(generations=[ChatGeneration(message=reply)])
    def _generate(self,messages):
        request=self._prepare_request_gemini(messages)
        response=self.prediction_client.generate_content(request=request)
        return self._gemini_response_to_chat_result(response)
    def invoke(self,messages):return self._generate(messages).generations[0].message


def response(parts=None,finish='STOP'):
    return dict(candidates=[{'content':{'role':'model','parts':parts or []},'finishReason':finish,
                            'safetyRatings':[{'category':'HARM_CATEGORY_DANGEROUS_CONTENT','probability':'NEGLIGIBLE'}]}],
                usageMetadata={'promptTokenCount':4729,'candidatesTokenCount':13,'thoughtsTokenCount':22,'cachedContentTokenCount':0,'totalTokenCount':4764},
                modelVersion='gemini-4-carbon',responseId='provider-response-1')


@pytest.mark.parametrize('body,expected',[
    (response([{'text':'OK'}]),'normal_response'),
    (response([{'functionCall':{'name':'recall_latest_experiment','args':{}}}]),'tool_call_only'),
    ({'candidates':[]},'no_candidates'),
    (b'','sdk_conversion_error'),
    ({'promptFeedback':{'blockReason':'SAFETY'}},'safety_blocked_response'),
    (response([],finish='MAX_TOKENS'),'output_token_limit'),
    (response([],finish='MALFORMED_FUNCTION_CALL'),'invalid_function_call'),
    (response([{'thought':True,'text':'Exposed thinking block'}]),'reasoning_only_content'),
    (response([{'unknownBlock':{}}]),'unrecognized_content_block'),
    (response([]),'candidate_without_content'),
])
def test_pipeline_retains_raw_provider_data_and_classifies_without_inventing_causes(tmp_path,body,expected):
    debug=DebugLog(tmp_path/'debug',{'session_id':'s','part':2},enabled=True);model=FakeVertex(body)
    messages=[HumanMessage('Recall my most recently completed experiment.')]
    debug.begin(messages,[],'gemini-4-carbon',{'temperature':0},1,1)
    if body==b'':
        with pytest.raises(ValueError):debug.invoke(model,messages)
        assert debug.failure_stage==expected
    else:
        reply=debug.invoke(model,messages);debug.processed(reply,message_text(reply),reply.tool_calls)
        assert read_lines(debug.folder,'response_processing')[-1]['classification']==expected
    raw=[r for r in read_lines(debug.folder,'vertex_raw_responses') if r.get('stage')=='transport_response']
    assert len(raw)==1 and raw[0]['body']==body.decode() if isinstance(body,bytes) else raw[0]['body']==body
    assert raw[0]['http_status']==200 and raw[0]['headers']['x-request-id']=='provider-request-42'
    assert raw[0]['headers']['Set-Cookie']=='[REDACTED]'
    requests_log=[r for r in read_lines(debug.folder,'llm_requests') if r.get('stage')=='http_prepared_request']
    assert requests_log[0]['headers']['Authorization']=='[REDACTED]'
    assert requests_log[0]['request_id']==raw[0]['request_id']==debug.request['request_id']


def test_raw_valid_function_call_lost_by_adapter_is_identified(tmp_path):
    body=response([{'functionCall':{'name':'recall_latest_experiment','args':{}}}])
    model=FakeVertex(body,drop=True);debug=DebugLog(tmp_path/'debug',enabled=True)
    debug.begin([HumanMessage('same')],[],'carbon',{},1,1)
    reply=debug.invoke(model,[HumanMessage('same')]);debug.processed(reply,message_text(reply),reply.tool_calls)
    assert read_lines(debug.folder,'response_processing')[-1]['classification']=='langchain_conversion_loss'


def test_adapter_conversion_and_http_errors_remain_original_exceptions(tmp_path):
    for name,model,expected,exception in [
        ('adapter',FakeVertex(response([{'text':'x'}]),conversion_error=True),'langchain_candidate_conversion_error',ValueError),
        ('http',FakeVertex({'error':{'message':'service unavailable'}},status=503),'provider_http_error',requests.HTTPError)]:
        debug=DebugLog(tmp_path/name,enabled=True)
        with pytest.raises(exception):debug.invoke(model,[HumanMessage('same')])
        assert debug.failure_stage==expected
        assert read_lines(debug.folder,'vertex_raw_responses')[-1]['body']
        assert any(r.get('traceback') for r in read_lines(debug.folder,'exceptions'))


def test_debug_does_not_change_provider_payload_messages_or_returned_result_and_restores_hooks(tmp_path):
    body=response([{'functionCall':{'name':'recall_latest_experiment','args':{}}}]);model=FakeVertex(body)
    messages=[HumanMessage('same input')];before=messages_to_dict(messages)
    normal=model.invoke(messages)
    debug=DebugLog(tmp_path/'debug',enabled=True);debug.begin(messages,[],'carbon',{},1,1)
    observed=debug.invoke(model,messages)
    assert normal.model_dump()==observed.model_dump()
    assert model.client._transport._session.sent[0]==model.client._transport._session.sent[1]
    assert messages_to_dict(messages)==before
    assert '_generate' not in model.__dict__ and 'send' not in model.client._transport._session.__dict__
    assert 'generate_content' not in model.client.__dict__


def test_log_write_failure_does_not_fail_provider_request(tmp_path):
    invalid=tmp_path/'not-a-directory';invalid.write_text('file')
    debug=DebugLog(invalid,enabled=True)
    reply=debug.invoke(FakeVertex(response([{'text':'OK'}])),[HumanMessage('same')])
    assert reply.content=='OK' and debug.logging_errors


def test_redaction_in_nested_payload_headers_urls_exceptions_and_environment(monkeypatch):
    monkeypatch.setenv('GOOGLE_API_KEY','sensitive-environment-secret')
    value={'headers':{'Authorization':'Bearer value','Cookie':'cookie-value','x-goog-api-key':'key-value'},
           'text':'sensitive-environment-secret api_key=another-secret https://user:password@host/path?access_token=token-secret',
           'access_token':'secret','usage':{'total_token_count':123},'credentials':{'private_key':'private'}}
    encoded=json.dumps(sanitize(value))
    for secret in ('cookie-value','key-value','another-secret','token-secret','sensitive-environment-secret','user:password'):
        assert secret not in encoded
    assert '123' in encoded
    assert sanitize([('authorization','opaque-secret'),('x-goog-api-key','opaque-key')])==[
        ['authorization','[REDACTED]'],['x-goog-api-key','[REDACTED]']]


def test_missing_metadata_stays_unknown_and_valid_tool_only_reply_is_not_empty():
    assert classify({},AIMessage(content=''))['classification']=='unknown'
    reply=AIMessage(content='',tool_calls=[dict(name='recall_latest_experiment',args={},id='1',type='tool_call')])
    assert classify({},reply)['classification']=='tool_call_only'
    assert not classify({},reply)['application_empty']
    reply=AIMessage(content='',invalid_tool_calls=[{'name':'x','args':'{','id':'bad','error':'invalid JSON','type':'invalid_tool_call'}])
    assert classify({},reply)['classification']=='invalid_function_call'
    assert classify({},AIMessage(content=''),stream_incomplete=True)['classification']=='incomplete_streaming_response'


def test_retry_ids_link_unchanged_payload_and_exhaustion_summary(tmp_path):
    debug=DebugLog(tmp_path/'debug',{'session_id':'s'},enabled=True);model=FakeVertex({'candidates':[]})
    messages=[HumanMessage('unchanged')]
    for attempt in range(1,5):
        debug.begin(messages,[],'carbon',{},1,attempt)
        reply=debug.invoke(model,messages);debug.processed(reply,'',[])
    debug.event('retry_events',event='retry_exhausted',attempts=4,reason='existing budget')
    debug.finish({'metrics':{'total_tokens':0},'errors':['EmptyModelResponseError']})
    retries=[r for r in read_lines(debug.folder,'retry_events') if r.get('event')=='retry_submitted']
    assert len(retries)==3 and all(r['same_agent_input'] for r in retries)
    prepared=[r for r in read_lines(debug.folder,'llm_requests') if r.get('stage')=='http_prepared_request']
    assert all(r['same_as_previous_provider_payload'] for r in prepared[1:])
    assert len({r['original_request_id'] for r in retries})==1
    summary=json.loads((debug.folder/'diagnostic_summary.json').read_text())
    assert summary['total_llm_requests']==4 and summary['empty_responses']==4 and summary['retries']==3
    assert summary['raw_transport_responses']==4
    assert summary['missing_information']==['No finish reason was present in captured transport responses.']


def test_streaming_capture_is_lazy_and_preserves_original_chunks(tmp_path):
    debug=DebugLog(tmp_path/'debug',enabled=True);consumed=[]
    class Stream:
        status_code=200;headers={}
        def iter_content(self,**kwargs):
            for chunk in [b'{"candidates":',b'[] }']:
                consumed.append(chunk);yield chunk
    original=Stream()
    wrapped=rest_send(lambda *a,**k:original,debug)
    request=requests.Request('POST','https://host/v1/models/m:streamGenerateContent',json={'contents':[]}).prepare()
    returned=wrapped(request,stream=True)
    assert not consumed
    assert list(returned.iter_content())==consumed
    assert debug.raw=={'candidates':[]} and not debug.stream_incomplete


def test_grpc_fallback_captures_transport_proto_without_changing_rpc(tmp_path):
    body={'candidates':[]};seen=[]
    def rpc(request,**kwargs):seen.append(request);return body
    transport=SimpleNamespace(generate_content=rpc,_wrapped_methods={rpc:rpc})
    class SDK:
        _transport=transport
        def generate_content(self,request):return self._transport._wrapped_methods[self._transport.generate_content](request)
    model=FakeVertex(body);model.client=SDK();debug=DebugLog(tmp_path/'debug',enabled=True)
    debug.begin([HumanMessage('x')],[],'carbon',{},1,1)
    assert debug.invoke(model,[HumanMessage('x')]).content==''
    raw=read_lines(debug.folder,'vertex_raw_responses')[-1]
    assert raw['boundary']=='grpc_transport_decoded_protobuf' and raw['body']==body
    assert raw['rpc_status'] is None and len(seen)==1
    assert transport._wrapped_methods[rpc] is rpc


def test_persistent_broker_routes_debug_with_same_correlation_id(tmp_path,monkeypatch):
    from src.agents.dye_demo.component_ablation.batch_runtime import SharedClient
    from src.agents.dye_demo.component_ablation.batch_transport import ModelBroker,RemoteClient,AUTH_ENV
    model=FakeVertex(response([{'text':'OK'}]));broker=ModelBroker(SharedClient(model,{'client_id':'shared'}),tmp_path/'startup/broker')
    monkeypatch.setenv(AUTH_ENV,broker.authkey.hex())
    debug=DebugLog(tmp_path/'part2/debug',{'session_id':'second'},enabled=True)
    debug.begin([HumanMessage('same')],[],'carbon',{},1,1)
    client=RemoteClient(dict(broker_address=broker.address,session_id='second'))
    try:
        client.debug_context=dict(directory=str(debug.folder),session=debug.context,request=debug.request)
        reply=client.invoke([HumanMessage('same')]);debug.accept_trace(client.debug_trace)
        debug.processed(reply,reply.content,reply.tool_calls)
        raw=read_lines(debug.folder,'vertex_raw_responses')[-1]
        assert reply.content=='OK' and raw['request_id']==debug.request['request_id'] and raw['session_id']=='second'
        assert debug.raw['candidates'][0]['content']['parts'][0]['text']=='OK'
    finally:client.close();broker.close()


def test_memory_summary_describes_v4_actual_layout():
    from src.agents.dye_demo.component_ablation.v4_workflow import v4_expected_configuration,V4_INSTRUMENT
    from src.agents.dye_demo.memory import summarize
    base=yaml.safe_load(Path(V4_INSTRUMENT).read_text())
    target=yaml.safe_load(Path('configs/experiments/nanodrop_synthesis_v4/expected.yaml').read_text())['experiments']['D']
    config=v4_expected_configuration(base,target).config;original=copy.deepcopy(config)
    text=summarize(config)
    assert '12 synthesis reactions' in text and '27 prepared wells' in text and '52 paper positions' in text
    assert '148 deposits' in text and config==original


def test_model_sweep_propagates_debug_flag_without_other_setting_changes(capsys):
    from scripts.experiments.run_synthesis_ablation_v4_models import main
    assert main(['--models','carbon','--dry-run','--debug-llm'])==0
    output=capsys.readouterr().out
    assert '--debug-llm' in output and '--conditions all' in output and '--max-retries 3' in output
    assert 'gemini-4-carbon' in output and '--location us' in output


def test_model_sweep_routes_each_study(capsys):
    from scripts.experiments.run_synthesis_ablation_v4_models import main
    assert main(['--dry-run']) == 0
    assert capsys.readouterr().out.count('--experiments D') == 6
    assert main(['--dry-run','--experiments','A','C','D','--sweep-models','all']) == 0
    output = capsys.readouterr().out
    assert output.count('run_synthesis_ablation_v3.py --experiments A C') == 9
    assert output.count('run_synthesis_ablation_v4.py --experiments D') == 9
    assert 'gemini-2.5-flash-lite --location us-central1' in output
    assert 'gemini-3.5-flash-lite --location us ' in output


def test_transport_exception_is_logged_and_reraised_without_retry(tmp_path):
    model=FakeVertex({});calls=[]
    def broken(*args,**kwargs):calls.append(1);raise requests.ConnectionError('Connection reset')
    model.client._transport._session.send=broken
    debug=DebugLog(tmp_path/'debug',enabled=True)
    with pytest.raises(requests.ConnectionError):debug.invoke(model,[HumanMessage('same')])
    assert len(calls)==1 and debug.failure_stage=='transport_error'


def test_actual_langchain_base_model_invocation_keeps_payload_and_output(tmp_path):
    from typing import Any
    from pydantic import Field
    from langchain_core.language_models.chat_models import BaseChatModel
    class Chat(BaseChatModel):
        client:Any=Field(exclude=True)
        temperature:float=0
        drop:bool=False
        conversion_error:bool=False
        @property
        def _llm_type(self):return 'offline-vertex-shape'
        prediction_client=FakeVertex.prediction_client
        _prepare_request_gemini=FakeVertex._prepare_request_gemini
        _gemini_response_to_chat_result=FakeVertex._gemini_response_to_chat_result
        def _generate(self,messages,stop=None,run_manager=None,**kwargs):return FakeVertex._generate(self,messages)
    client=FakeSDK(FakeSession(response([{'text':'OK'}])));model=Chat(client=client)
    normal=model.invoke([HumanMessage('same')]);debug=DebugLog(tmp_path/'debug',enabled=True)
    observed=debug.invoke(model,[HumanMessage('same')])
    assert normal.content==observed.content=='OK'
    assert client._transport._session.sent[0]==client._transport._session.sent[1]


def test_agent_debug_preserves_existing_empty_retry_budget_and_messages(tmp_path,monkeypatch):
    from src.agents.dye_demo.component_ablation.standardized_agent import run_session
    from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS
    from src.agents.dye_demo.model import DEFAULT_CONFIG,load_config
    from src.core.config import Config
    snapshot=tmp_path/'start.yaml';snapshot.write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)))
    observed=[]
    class Empty:
        model_fields={}
        def bind_tools(self,tools):return self
        def invoke(self,messages):observed.append(messages_to_dict(messages));return AIMessage(content='')
    monkeypatch.setattr(Config,'get_llm',staticmethod(lambda **kwargs:Empty()))
    spec=dict(part=2,session_id='s',experiment_id='trial/part2',condition='01_control',trial=1,
              components=CONDITIONS['01_control'],starting_config=str(snapshot),memory_directory=str(tmp_path/'agent_memory'),
              operator='test',simulator='unused',prompt='Recall the previous experiment.',max_retries=3,max_turns=48,
              temperature=0,request_interval=0,llm_timeout=180,network_diagnostics_enabled=False)
    first=run_session({**spec,'folder':str(tmp_path/'without_debug')})
    second=run_session({**spec,'folder':str(tmp_path/'with_debug'),'debug_llm':True})
    assert first['errors']==second['errors']
    assert first['metrics']['provider_api_requests']==second['metrics']['provider_api_requests']==4
    assert all(m==observed[0] for m in observed) and len(observed)==8
    summary=json.loads((tmp_path/'with_debug/debug/diagnostic_summary.json').read_text())
    assert summary['total_llm_requests']==4 and summary['empty_responses']==4
    assert summary['memory_tool_status']['recall_latest_experiment']==dict(available=True,invoked=False,succeeded=False)


def test_memory_tool_verification_consumables_and_session_transition_are_logged(tmp_path,monkeypatch):
    from src.agents.dye_demo.component_ablation.standardized_agent import StandardTools
    from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS,Events
    from src.agents.dye_demo.model import DEFAULT_CONFIG,load_config
    snapshot=tmp_path/'start.yaml';snapshot.write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG)))
    folder=tmp_path/'part1_initial_experiment';folder.mkdir()
    spec=dict(folder=str(folder),part=1,session_id='first',experiment_id='trial/part1',condition='01_control',trial=1,
              components=CONDITIONS['01_control'],starting_config=str(snapshot),memory_directory=str(tmp_path/'agent_memory'),
              operator='test',simulator='unused',study='modular',resource_memory=True,debug_llm=True)
    tools=StandardTools(spec,folder,Events(folder,'first'));tools.bound()
    monkeypatch.setattr('src.agents.dye_demo.component_ablation.standardized_agent.simulate_protocol',
        lambda *a:SimpleNamespace(ok=True,output='offline successful simulation',key_lines=['completed'],error_lines=[],summary=lambda:{'ok':True}))
    assert tools.invoke('generate_protocol',tools.generate_protocol,{})['generated']
    assert tools.invoke('simulate_protocol',tools.simulate_protocol,{})['passed']
    assert tools.invoke('save_completed_experiment',tools.save_completed_experiment,{})['saved']
    assert tools.invoke('recall_latest_experiment',tools.recall_latest_experiment,{})['found']
    records=read_lines(tools.debug.folder,'memory_events')
    assert any(r.get('stage')=='artifact_verification' and r['passed'] for r in records)
    assert any(r.get('event')=='memory_tool_completed' and r['name']=='save_completed_experiment' and r['ok'] for r in records)
    first=dict(session_id='first',experiment_id='trial/part1',memory_saved=tools.saved,configuration=tools.current,agent_simulation={'ok':True})
    trial_transition(tmp_path,first,{**spec,'part':2,'session_id':'second'},phase='before_part2')
    transition=json.loads((tmp_path/'debug/session_transition.json').read_text())
    assert transition['latest']['memory_verification']['status']=='PASS'
    assert transition['latest']['experimental_information_supplied_to_agent'] is False
    assert transition['latest']['conversation_reset'] is True
