"""Local authenticated JSON IPC: warm model transport, fresh OS agent processes.

Uses an authenticated loopback socket on every platform. No robot endpoint,
credential file, network policy, experimental tool or arbitrary Python execution.
"""
import json
import os
from multiprocessing.connection import Client, Listener
import threading
import time
import uuid

from .network_diagnostics import exception_evidence, redact
from .standardized_support import Events

AUTH_ENV='OT2_BATCH_BROKER_AUTH'
MAX_MESSAGE=32*1024*1024
GENERATION_FIELDS=('temperature','top_p','top_k','max_output_tokens','max_tokens','seed','max_retries',
                   'timeout','request_timeout','cache','thinking_config','thinking_budget','include_thoughts','reasoning_effort','api_endpoint')


class RemoteModelError(RuntimeError):
    def __init__(self,evidence):
        self.remote_exception_evidence=evidence
        super().__init__('Warm client exception: '+'; '.join(n['type']+': '+n['message'] for n in evidence['chain']))


def send(connection,payload):
    connection.send_bytes(json.dumps(payload,ensure_ascii=False,default=str).encode('utf-8'))


def receive(connection):
    return json.loads(connection.recv_bytes(MAX_MESSAGE).decode('utf-8'))


class ModelBroker:
    def __init__(self,shared,folder):
        self.shared=shared;self.authkey=os.urandom(32);self.closed=False
        self.events=Events(folder,'model-broker-'+uuid.uuid4().hex)
        self.listener=Listener(address=('127.0.0.1',0),family='AF_INET',authkey=self.authkey)
        self.address=self.listener.address;self.handlers=[]
        self.thread=threading.Thread(target=self._accept,daemon=True,name='warm-model-broker');self.thread.start()

    def _accept(self):
        while not self.closed:
            try:connection=self.listener.accept()
            except (OSError,EOFError):break
            if self.closed:
                connection.close();break
            thread=threading.Thread(target=self._session,args=(connection,),daemon=True)
            self.handlers.append(thread);thread.start()

    def _session(self,connection):
        model=self.shared.model
        try:
            while not self.closed:
                request=receive(connection);operation=request['operation'];session=request.get('session_id');debug=None
                try:
                    if operation=='settings':
                        response=dict(settings={key:getattr(self.shared.model,key,None) for key in GENERATION_FIELDS},
                                      model_fields=[key for key in GENERATION_FIELDS if key in getattr(type(self.shared.model),'model_fields',{})],
                                      client_id=self.shared.metadata['client_id'])
                    elif operation=='bind_tools':
                        # This wrapper exists only for this fresh worker connection.
                        model=self.shared.model.bind_tools(request['tools'])
                        response={'bound':True}
                    elif operation=='invoke':
                        from langchain_core.messages import messages_from_dict, message_to_dict
                        started=time.perf_counter()
                        messages=messages_from_dict(request['messages'])
                        self.events.emit('broker_request',session_id_origin=session,message_count=len(messages))
                        debug_request=request.get('debug_context')
                        if debug_request:
                            from pathlib import Path
                            from .llm_debug import DebugLog
                            target=Path(debug_request['directory']).resolve()
                            if target.name=='debug' and target.is_relative_to(self.events.folder.parent.parent.resolve()):
                                debug=DebugLog(target,enabled=False)
                                debug.enabled=True;debug.context=debug_request['session'];debug.request=debug_request['request']
                            else:print('[llm-debug] Ignored debug directory outside the collection; request continues.',flush=True)
                        reply=debug.invoke(model,messages) if debug else model.invoke(messages)
                        response={'reply':message_to_dict(reply)}
                        if debug:response['debug_trace']=debug.trace()
                        self.events.emit('broker_response',session_id_origin=session,seconds=time.perf_counter()-started,http_status=None)
                        del messages,reply
                    else:raise ValueError('Unknown local model operation.')
                    send(connection,{'ok':True,**response})
                except Exception as exc:
                    evidence=exception_evidence(exc)
                    self.events.emit('broker_exception',session_id_origin=session,exception=evidence)
                    failed={'ok':False,'exception':evidence}
                    if operation=='invoke' and debug:failed['debug_trace']=debug.trace()
                    send(connection,failed)
                finally:
                    # Do not retain prompt/response/history across worker sessions.
                    request=None;response=None
        except (EOFError,OSError):pass
        finally:
            connection.close();model=None

    def close(self):
        if self.closed:return
        self.closed=True
        # Wake the blocking accept before closing its socket. Closing underneath
        # accept can block on Windows even after all agent workers have exited.
        try:
            connection=Client(self.address,family='AF_INET',authkey=self.authkey)
            connection.close()
        except (OSError,EOFError):pass
        self.thread.join(timeout=1)
        self.listener.close()


class RemoteClient:
    model_fields={key:None for key in GENERATION_FIELDS}
    def __init__(self,spec):
        address=spec['broker_address']
        if isinstance(address,list):address=tuple(address)
        self.connection=Client(address,family='AF_INET',
                               authkey=bytes.fromhex(os.environ[AUTH_ENV]))
        self.session_id=spec['session_id']
        self.debug_context=None
        settings=self._call('settings')
        self.remote_model_fields={key:None for key in settings['model_fields']}
        self.client_id=settings['client_id']
        for key,value in settings['settings'].items():setattr(self,key,value)
    def _call(self,operation,**fields):
        try:return self._exchange(operation,**fields)
        except (EOFError,OSError) as exc:
            raise ConnectionError('Warm model IPC connection lost; original local transport exception retained.') from exc
    def _exchange(self,operation,**fields):
        send(self.connection,dict(operation=operation,session_id=self.session_id,**fields))
        started=time.perf_counter()
        while not self.connection.poll(5):
            print(f'[llm] Waiting for warm client: {operation}, {time.perf_counter()-started:.1f}s; SDK request timeout remains active.',flush=True)
        response=receive(self.connection)
        self.debug_trace=response.get('debug_trace')
        if not response['ok']:raise RemoteModelError(response['exception'])
        return response
    def bind_tools(self,tools):
        from langchain_core.utils.function_calling import convert_to_openai_tool
        self._call('bind_tools',tools=[convert_to_openai_tool(tool) for tool in tools])
        return self
    def invoke(self,messages):
        from langchain_core.messages import messages_to_dict, messages_from_dict
        extra={'debug_context':self.debug_context} if getattr(self,'debug_context',None) else {}
        response=self._call('invoke',messages=messages_to_dict(messages),**extra)
        self.debug_trace=response.get('debug_trace')
        return messages_from_dict([response['reply']])[0]
    def close(self):self.connection.close()
    def __del__(self):
        try:self.close()
        except Exception:pass
