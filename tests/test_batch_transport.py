"""Authenticated local IPC only; no model provider or robot connection."""
import socket
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool

from src.agents.dye_demo.component_ablation.batch_runtime import SharedClient
from src.agents.dye_demo.component_ablation.batch_transport import AUTH_ENV,ModelBroker,RemoteClient,RemoteModelError
from src.agents.dye_demo.component_ablation.network_diagnostics import exception_evidence,classify_failure,redact


def test_ipc_rebinds_tools_preserves_messages_usage_and_discards_previous_binding(tmp_path,monkeypatch):
    observed=[]
    class Model:
        model_fields={'request_timeout':None,'cache':None};request_timeout=180;cache=False
        def bind_tools(self,tools):
            names=[tool['function']['name'] for tool in tools]
            class Bound:
                def invoke(self,messages):
                    observed.append((names,list(messages)))
                    return AIMessage(content='OK',usage_metadata={'input_tokens':4,'output_tokens':1,'total_tokens':5},response_metadata={'finish_reason':'STOP'})
            return Bound()
    broker=ModelBroker(SharedClient(Model(),{'client_id':'one-client'}),tmp_path)
    monkeypatch.setenv(AUTH_ENV,broker.authkey.hex())
    def echo(value:str)->str:
        """Diagnostic schema, never executed."""
        return value
    try:
        first=RemoteClient(dict(broker_address=broker.address,session_id='first'))
        first.bind_tools([StructuredTool.from_function(echo)])
        response=first.invoke([SystemMessage('first'),HumanMessage('hello')]);first.close()
        second=RemoteClient(dict(broker_address=broker.address,session_id='second'))
        second.bind_tools([])
        second.invoke([SystemMessage('second'),HumanMessage('new')]);second.close()
        assert observed[0][0]==['echo'] and observed[1][0]==[]
        assert len(observed[0][1])==len(observed[1][1])==2 and observed[1][1][0].content=='second'
        assert response.usage_metadata['total_tokens']==5 and response.response_metadata['finish_reason']=='STOP'
        assert first.client_id==second.client_id=='one-client'
        assert redact(broker.authkey.hex())=='[REDACTED]'
    finally:broker.close()


def test_original_provider_chain_survives_ipc_without_consuming_a_response(tmp_path,monkeypatch):
    class Model:
        model_fields={}
        def invoke(self,messages):
            try:raise socket.gaierror(11001,'getaddrinfo failed')
            except OSError as exc:raise RuntimeError('TransportError: failed to resolve oauth2.googleapis.com') from exc
    broker=ModelBroker(SharedClient(Model(),{'client_id':'one-client'}),tmp_path)
    monkeypatch.setenv(AUTH_ENV,broker.authkey.hex())
    try:
        client=RemoteClient(dict(broker_address=broker.address,session_id='first'))
        with pytest.raises(RemoteModelError) as caught:client.invoke([HumanMessage('test')])
        evidence=exception_evidence(caught.value)
        assert len(evidence['chain'])==2 and evidence['chain'][1]['type']=='gaierror'
        assert evidence['origin']=='persistent_parent_model_client'
        assert classify_failure(evidence,[])['category']=='dns_resolution_failure'
        client.close()
    finally:broker.close()


def test_local_connection_loss_is_infrastructure_not_software_failure():
    client=RemoteClient.__new__(RemoteClient);client.session_id='offline'
    class Closed:
        def send_bytes(self,*a):raise BrokenPipeError('local peer disconnected')
        def close(self):pass
    client.connection=Closed()
    with pytest.raises(ConnectionError) as caught:client.invoke([HumanMessage('test')])
    evidence=exception_evidence(caught.value)
    assert len(evidence['chain'])==2
    assert classify_failure(evidence,[])['category']!='software_implementation_failure'
