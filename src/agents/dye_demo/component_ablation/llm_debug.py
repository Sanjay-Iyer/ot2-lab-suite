"""Opt-in, observational diagnostics. Never changes prompts, tool results or retries.

REST capture is on AuthorizedSession.send, before GAPIC protobuf parsing.
gRPC capture is at the GAPIC transport return boundary (decoded protobuf, not
encrypted wire bytes). All hooks are scoped to an invocation and restored.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid

from .network_diagnostics import redact, timestamp

VERSION = 'llm-debug-1.0.0'
CURRENT = ContextVar('ot2_llm_debug', default=None)
MEMORY_TOOLS = {'save_completed_experiment', 'recall_latest_experiment',
                'restore_experiment_configuration', 'prepare_reproduction_resources'}
FILES = ('llm_requests', 'vertex_raw_responses', 'sdk_responses', 'langchain_responses',
         'response_processing', 'tool_calls', 'retry_events', 'exceptions', 'memory_events')
SETTINGS = ('temperature', 'top_p', 'top_k', 'max_output_tokens', 'max_tokens', 'seed',
            'timeout', 'request_timeout', 'max_retries', 'cache', 'thinking_config',
            'thinking_budget', 'include_thoughts', 'reasoning_effort', 'safety_settings',
            'response_mime_type', 'response_schema', 'streaming', 'api_transport',
            'api_endpoint', 'location', 'project', 'model_name')


def sanitize(value):
    sensitive=r'authorization|credentials|cookie|auth.?key|api.?key|access.token|refresh.token|id.token|client.secret|private.key|password|passwd|^token$'
    if isinstance(value, dict):
        return {str(k): '[REDACTED]' if re.search(
            sensitive,
            str(k), re.I) else sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        if len(value)==2 and isinstance(value[0],str) and re.search(sensitive,value[0],re.I):
            return [value[0],'[REDACTED]']
        return [sanitize(v) for v in value]
    return redact(value)


def data(value):
    try:return _data(value)
    except Exception as exc:return {'serialization_error':str(exc),'object_type':type(value).__module__+'.'+type(value).__name__}


def _data(value):
    """Serialize known data objects, never traverse a client/credential __dict__."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        try:return value.decode('utf-8')
        except UnicodeDecodeError:return {'binary_bytes': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
    if isinstance(value, dict):return {str(k): data(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):return [data(v) for v in value]
    pb = getattr(value, '_pb', value)
    if hasattr(pb, 'DESCRIPTOR'):
        from google.protobuf.json_format import MessageToDict
        return MessageToDict(pb, preserving_proto_field_name=True)
    if hasattr(value, 'model_dump'):
        return data(value.model_dump(mode='json'))
    return {'object_type': type(value).__module__+'.'+type(value).__name__, 'serialization': 'unavailable'}


def fingerprint(value):
    return hashlib.sha256(json.dumps(sanitize(data(value)), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def describe(value):
    payload = data(value)
    return dict(object_type=type(value).__module__+'.'+type(value).__name__,
                available_fields=list(payload) if isinstance(payload, dict) else None, value=payload)


def signals(payload):
    """Only infer from observed fields. Missing metadata remains unavailable."""
    if not isinstance(payload, dict):
        return dict(candidate_count=None, text=[], functions=[], thoughts=[], finish_reasons=[],
                    block_reasons=[], usage=None, recognized_content=False)
    candidates = payload.get('candidates')
    text=[];functions=[];thoughts=[];finishes=[];blocks=[];recognized=False
    feedback=payload.get('prompt_feedback', payload.get('promptFeedback', {})) or {}
    block=feedback.get('block_reason', feedback.get('blockReason'))
    if block and str(block) not in ('0', 'BLOCK_REASON_UNSPECIFIED'):blocks.append(block)
    for candidate in candidates or []:
        finish=candidate.get('finish_reason',candidate.get('finishReason'))
        if finish is not None:finishes.append(str(finish))
        for part in (candidate.get('content') or {}).get('parts') or []:
            if 'text' in part:
                (thoughts if part.get('thought') else text).append(part['text']);recognized=True
            call=part.get('function_call',part.get('functionCall'))
            if call is not None:functions.append(call);recognized=True
    return dict(candidate_count=len(candidates) if isinstance(candidates,list) else None,
                text=text, functions=functions, thoughts=thoughts, finish_reasons=finishes,
                block_reasons=blocks, usage=payload.get('usage_metadata',payload.get('usageMetadata')),
                recognized_content=recognized)


def classify(raw=None, reply=None, *, application_text=None, calls=None, error_stage=None, stream_incomplete=False):
    observed=signals(raw)
    converted=data(reply) if reply is not None else {}
    content=converted.get('content') if isinstance(converted,dict) else None
    actual_calls=calls if calls is not None else (converted.get('tool_calls') or []) if isinstance(converted,dict) else []
    invalid=(converted.get('invalid_tool_calls') or []) if isinstance(converted,dict) else []
    usable_text=bool(application_text.strip()) if isinstance(application_text,str) else bool(content) if isinstance(content,str) else False
    raw_usable=any(observed['text']) or bool(observed['functions'])
    empty=not usable_text and not actual_calls
    cause='unknown'
    if error_stage:cause=error_stage
    elif stream_incomplete:cause='incomplete_streaming_response'
    elif not empty:cause='tool_call_only' if actual_calls and not usable_text else 'normal_response'
    elif observed['block_reasons'] or any(x in ('SAFETY','BLOCKLIST','PROHIBITED_CONTENT','SPII','RECITATION') for x in observed['finish_reasons']):cause='safety_blocked_response'
    elif 'MAX_TOKENS' in observed['finish_reasons']:cause='output_token_limit'
    elif invalid or 'MALFORMED_FUNCTION_CALL' in observed['finish_reasons']:cause='invalid_function_call'
    elif raw_usable and reply is not None:cause='langchain_conversion_loss'
    elif observed['thoughts']:cause='reasoning_only_content'
    elif raw == '':cause='no_response_body'
    elif observed['candidate_count']==0:cause='no_candidates'
    elif observed['candidate_count'] and not observed['recognized_content']:
        cause='unrecognized_content_block' if any((c.get('content') or {}).get('parts') for c in raw['candidates']) else 'candidate_without_content'
    elif isinstance(content,list) and content and not usable_text:cause='application_unrecognized_content_block'
    return dict(classification=cause, application_empty=empty, evidence=observed,
                invalid_tool_calls=invalid, cause_scope='Observed layers only; absent fields do not establish a provider cause.')


class DebugLog:
    def __init__(self, folder, spec=None, enabled=False):
        self.folder=Path(folder);self.spec=spec or {};self.enabled=enabled
        self.context={k:self.spec.get(k) for k in ('session_id','experiment_id','condition','trial','part','trial_id')}
        self.request={};self.previous=None;self.first_by_turn={};self.current_reply=None
        self.raw=None;self.raw_layer=None;self.failure_stage=None;self.logging_errors=[];self.hooks=[]
        self.transport_status=None
        self.provider_payload_sha256=None
        self.stream_incomplete=False;self.lock=threading.RLock()
        if enabled:
            self._write('session_initialization',dict(version=VERSION,pid=os.getpid(),thread_id=threading.get_ident(),
                fresh_agent_instance=True,conversation_reset=True,execution_mode=self.spec.get('execution_mode'),
                provider_client_reused=self.spec.get('execution_mode')=='persistent',capability_note='Transport hooks report installed boundaries per request.'))
            try:self._environment()
            except Exception as exc:self.warning(exc)
            for name in FILES:self._append(name,dict(event='debug_file_initialized',request_id=None))

    def warning(self,error):
        message=sanitize(str(error));self.logging_errors.append(message)
        if len(self.logging_errors)==1:
            print('[llm-debug] Logging incomplete; experimental execution continues: '+message,flush=True)

    def _write(self,name,value):
        if not self.enabled:return
        try:
            self.folder.mkdir(parents=True,exist_ok=True)
            (self.folder/(name+'.json')).write_text(json.dumps(sanitize(data(value)),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        except Exception as exc:self.warning(exc)

    def _append(self,name,value):
        if not self.enabled:return
        try:
            row={**self.context,**self.request,'request_id':self.request.get('request_id'),
                 'correlation_id':self.request.get('request_id') or self.context.get('session_id') or self.context.get('trial_id'),
                 'timestamp':timestamp(),'pid':os.getpid(),
                 'thread_id':threading.get_ident(),**value}
            serialized=json.dumps(sanitize(data(row)),ensure_ascii=False,allow_nan=False)
            with self.lock:
                self.folder.mkdir(parents=True,exist_ok=True)
                with (self.folder/(name+'.jsonl')).open('a',encoding='utf-8') as stream:
                    stream.write(serialized+'\n');stream.flush()
        except Exception as exc:self.warning(exc)

    def event(self,file,**value):self._append(file,value)

    def _environment(self):
        packages=['langchain-core','langchain','langgraph','langchain-google-vertexai','google-cloud-aiplatform',
                  'google-genai','google-auth','google-api-core','grpcio','protobuf','proto-plus','requests','httpx','opentrons']
        versions={}
        for package in packages:
            try:versions[package]=importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:versions[package]=None
        git={}
        for key,args in [('branch',['branch','--show-current']),('commit',['rev-parse','HEAD'])]:
            try:git[key]=subprocess.check_output(['git',*args],text=True,stderr=subprocess.DEVNULL,timeout=5).strip()
            except Exception:git[key]=None
        allowed=['CONDA_DEFAULT_ENV','CONDA_PREFIX','LLM_PROVIDER','GOOGLE_CLOUD_PROJECT','GOOGLE_CLOUD_LOCATION',
                 'GOOGLE_VERTEX_API_TRANSPORT','GEMINI_MODEL','LLM_TIMEOUT','LLM_REQUEST_INTERVAL']
        self._write('environment',dict(version=VERSION,python=sys.version,executable=sys.executable,
            platform=platform.platform(),dependencies=versions,git=git,environment={k:os.getenv(k) for k in allowed},
            session=self.context,execution_mode=self.spec.get('execution_mode'),physical_status='NOT RUN'))

    def begin(self,messages,tools,model,generation,turn,attempt):
        if not self.enabled:return
        try:
            from langchain_core.messages import messages_to_dict
            body=dict(messages=messages_to_dict(messages),tools=tools,generation_settings=generation)
            request_id=uuid.uuid4().hex;original=self.first_by_turn.setdefault(turn,request_id)
            old=self.previous
            self.request=dict(request_id=request_id,original_request_id=original,turn=turn,attempt=attempt)
            if attempt>1 and old:self.request['previous_provider_payload_sha256']=old.get('provider_payload_sha256')
            self.raw=None;self.raw_layer=None;self.failure_stage=None;self.current_reply=None;self.stream_incomplete=False;self.transport_status=None
            self.provider_payload_sha256=None
            self.event('llm_requests',stage='agent_input',**body,serialized_agent_input_sha256=fingerprint(body),
                       serialized_agent_input_bytes=len(json.dumps(data(body),ensure_ascii=False).encode()),
                       model_identifier=model,provider=self.spec.get('debug_provider'),
                       model_display_name=self.spec.get('debug_model_display_name'),
                       parameter_provenance={k:'explicit_model_value' if v is not None else 'not_explicitly_configured; provider/adapter default unavailable' for k,v in generation.items()},
                       context_token_count=None,context_token_count_source='No extra countTokens request is made.')
            if attempt>1 and old:
                self.event('retry_events',event='retry_submitted',previous_request_id=old['request_id'],
                           retry_number=attempt-1,reason=old.get('classification'),previous_response=old.get('classification'),
                           same_agent_input=fingerprint(body)==old['payload_sha256'],request_changes=None if fingerprint(body)==old['payload_sha256'] else 'See complete adjacent request records',
                           seconds_since_previous_request=time.monotonic()-old['started'],
                           seconds_since_previous_response=time.monotonic()-old['response_received'] if old.get('response_received') else None)
            self.previous=dict(request_id=request_id,payload_sha256=fingerprint(body),started=time.monotonic())
        except Exception as exc:self.warning(exc)

    def observe(self,stage,value,**extra):
        if not self.enabled:return
        try:
            payload=data(value)
            file='sdk_responses' if stage=='vertex_sdk' else 'langchain_responses'
            self.event(file,stage=stage,**describe(value),**extra)
            if stage=='vertex_sdk' and self.raw is None:self.raw=payload;self.raw_layer='vertex_sdk'
        except Exception as exc:self.warning(exc)

    def exception(self,stage,exc):
        if not self.enabled:return
        if self.failure_stage is None:self.failure_stage=stage
        self.event('exceptions',stage=stage,exception_type=type(exc).__name__,message=str(exc),
                   traceback=''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)))

    def processed(self,reply,text,calls):
        if not self.enabled:return
        try:
            self.current_reply=reply
            result=classify(self.raw,reply,application_text=text,calls=calls,error_stage=self.failure_stage,stream_incomplete=self.stream_incomplete)
            self.event('response_processing',stage='application_and_tool_extraction',ai_message=describe(reply),
                       extracted_text=text,extracted_tool_calls=calls,raw_capture_layer=self.raw_layer,**result)
            if self.previous:self.previous['classification']=result['classification']
            if self.previous:self.previous['provider_payload_sha256']=self.provider_payload_sha256
            if self.previous:self.previous['response_received']=time.monotonic()
        except Exception as exc:self.warning(exc)

    def trace(self):
        return sanitize(dict(raw=self.raw,raw_layer=self.raw_layer,failure_stage=self.failure_stage,
                    hooks=self.hooks,stream_incomplete=self.stream_incomplete,provider_payload_sha256=self.provider_payload_sha256,
                    logging_errors=self.logging_errors))

    def accept_trace(self,trace):
        if trace:
            self.raw=trace.get('raw');self.raw_layer=trace.get('raw_layer');self.failure_stage=trace.get('failure_stage')
            self.stream_incomplete=trace.get('stream_incomplete',False)
            self.provider_payload_sha256=trace.get('provider_payload_sha256')
            self.logging_errors.extend(e for e in trace.get('logging_errors',[]) if e not in self.logging_errors)

    @contextmanager
    def capture(self,model):
        if not self.enabled:
            yield;return
        token=CURRENT.set(self);restore=[];installed=set()
        def patch(obj,name,make):
            key=(id(obj),name)
            if key in installed:return
            try:
                original=getattr(obj,name);had=name in getattr(obj,'__dict__',{})
                replacement=make(original);object.__setattr__(obj,name,replacement)
                restore.append((obj,name,original,had));installed.add(key)
            except Exception as exc:self.warning('Hook '+name+': '+str(exc))
        def sdk_client(client):
            if client is None:return
            transport=getattr(client,'_transport',None)
            self.event('response_processing',stage='provider_client_state',sdk_client_type=type(client).__module__+'.'+type(client).__name__,
                       sdk_client_object_id=id(client),transport_type=type(transport).__module__+'.'+type(transport).__name__,
                       transport_object_id=id(transport),rest_session_object_id=id(getattr(transport,'_session',None)) if getattr(transport,'_session',None) is not None else None,
                       connection_state='Existing client/transport observed; no extra connection probe is performed.')
            if transport is not None:
                session=getattr(transport,'_session',None)
                if session is not None and hasattr(session,'send'):
                    patch(session,'send',lambda original:rest_send(original,self))
                    self.hooks.append('REST AuthorizedSession.send: actual prepared request and raw HTTP response')
                else:
                    wrapped=getattr(transport,'_wrapped_methods',{})
                    for method in ('generate_content','stream_generate_content'):
                        try:
                            rpc=getattr(transport,method);original=wrapped.get(rpc)
                            if original is not None:
                                wrapped[rpc]=rpc_capture(original,self,stream=method.startswith('stream'))
                                restore.append((wrapped,rpc,original,'mapping'))
                                self.hooks.append('gRPC GAPIC transport: decoded protobuf; wire bytes/status not exposed')
                        except Exception as exc:self.warning(exc)
            for name in ('generate_content','stream_generate_content'):
                if hasattr(client,name):patch(client,name,lambda original,n=name:sdk_capture(original,self,n.startswith('stream')))
        def install():
            base=getattr(model,'bound',model)
            self.event('llm_requests',stage='actual_client_configuration',client_type=type(base).__module__+'.'+type(base).__name__,
                       model_object_id=id(base),settings={key:data(getattr(base,key,None)) for key in SETTINGS},
                       bound_kwargs=data(getattr(model,'kwargs',{})),
                       parameter_note='None is unavailable/not configured; provider defaults are not inferred.')
            if hasattr(base,'_prepare_request_gemini'):
                def request_hook(original):
                    @wraps(original)
                    def call(*args,**kwargs):
                        try:request=original(*args,**kwargs)
                        except Exception as exc:self.exception('request_serialization_error',exc);raise
                        self.event('llm_requests',stage='vertex_serialized_request',request=describe(request),
                                   serialized_provider_request_sha256=fingerprint(request))
                        try:sdk_client(base.prediction_client)
                        except Exception as exc:self.warning(exc)
                        return request
                    return call
                patch(base,'_prepare_request_gemini',request_hook)
            else:
                client=getattr(base,'client',None)
                if client is not None:sdk_client(client)
            for name,stage in (('_gemini_response_to_chat_result','langchain_candidate_conversion'),('_generate','langchain_chat_result')):
                if hasattr(base,name):patch(base,name,lambda original,s=stage:stage_capture(original,self,s))
            self.event('response_processing',stage='capture_capabilities',model_type=type(base).__module__+'.'+type(base).__name__,
                       rest_or_grpc_hooks='Installed lazily when the actual Vertex request has been serialized.',
                       async_support=False,raw_wire_format='REST JSON bytes; gRPC decoded protobuf only')
        try:
            try:install()
            except Exception as exc:self.warning('Optional hook installation: '+str(exc))
            yield
        finally:
            self.event('response_processing',stage='capture_boundaries_installed',hooks=self.hooks,
                       raw_response_captured=self.raw is not None,raw_capture_layer=self.raw_layer)
            for obj,name,original,had in reversed(restore):
                try:
                    if had=='mapping':obj[name]=original
                    elif had:object.__setattr__(obj,name,original)
                    else:object.__delattr__(obj,name)
                except Exception as exc:self.warning(exc)
            CURRENT.reset(token)

    def invoke(self,model,messages):
        with self.capture(model):
            try:
                reply=model.invoke(messages);self.observe('converted_ai_message',reply)
                return reply
            except Exception as exc:
                self.exception('langchain_or_transport_error',exc);raise

    def finish(self,result):
        if not self.enabled:return
        try:
            def rows(name):
                path=self.folder/(name+'.jsonl');values=[]
                if path.exists():
                    for line in path.read_text(encoding='utf-8').splitlines():
                        try:values.append(json.loads(line))
                        except ValueError:pass
                return values
            processed=[r for r in rows('response_processing') if r.get('stage')=='application_and_tool_extraction']
            raw=rows('vertex_raw_responses');requests=[r for r in rows('llm_requests') if r.get('stage')=='agent_input']
            summary=dict(version=VERSION,session=self.context,total_llm_requests=len(requests),
                usable_responses=sum(not r.get('application_empty',True) for r in processed),
                empty_responses=sum(r.get('application_empty',False) for r in processed),
                failed_requests=len({r.get('request_id') for r in rows('exceptions') if r.get('request_id')}),
                retries=len([r for r in rows('retry_events') if r.get('event')=='retry_submitted']),
                classifications=[r['classification'] for r in processed],
                provider_finish_reasons=[reason for r in raw for reason in signals(r.get('body')).get('finish_reasons',[])],
                raw_transport_responses=len([r for r in raw if r.get('stage')=='transport_response']),
                tool_calls=len(result.get('tool_calls',[])),memory=dict(saved=bool(result.get('memory_saved')),
                    recall_invoked=any(c['name']=='recall_latest_experiment' for c in result.get('tool_calls',[])),
                    recalled=bool(result.get('recalled')),restored=bool(result.get('restored'))),
                token_usage={k:result.get('metrics',{}).get(k) for k in ('input_tokens','output_tokens','reasoning_tokens','cached_tokens','total_tokens')},
                errors=result.get('errors',[]),first_failed_processing_stage=next((r.get('stage') for r in rows('exceptions') if r.get('stage')),None),
                logging_errors=self.logging_errors,files={name:str(self.folder/(name+'.jsonl')) for name in FILES},
                missing_information=[] if any(r.get('stage')=='transport_response' for r in raw) else ['No raw transport response captured; inspect SDK evidence, capabilities and exceptions.'])
            available=set(next((r.get('names',[]) for r in rows('response_processing') if r.get('stage')=='tool_registration'),[]))
            summary['memory_tool_status']={name:dict(available=name in available,
                invoked=any(c['name']==name for c in result.get('tool_calls',[])),
                succeeded=any(c['name']==name and c.get('ok') for c in result.get('tool_calls',[]))) for name in sorted(MEMORY_TOOLS)}
            summary['processing_failures']=[r for r in rows('exceptions') if r.get('stage')]
            captured=[r for r in raw if r.get('stage')=='transport_response']
            if captured and not summary['provider_finish_reasons']:
                summary['missing_information'].append('No finish reason was present in captured transport responses.')
            for item in captured:
                if item.get('limitation') and item['limitation'] not in summary['missing_information']:
                    summary['missing_information'].append(item['limitation'])
            summary['first_failed_processing_stage']=next((r['stage'] for r in rows('exceptions')
                if r.get('stage') not in (None,'tool_execution_error','session_error','agent_model_invocation_error','langchain_or_transport_error')),None)
            summary['failure_timeline']=[dict(request_id=r.get('request_id'),turn=r.get('turn'),attempt=r.get('attempt'),
                classification=r['classification'],evidence=r.get('evidence')) for r in processed if r.get('application_empty')]
            if summary['first_failed_processing_stage'] in (None,'session_error') and summary['failure_timeline']:
                summary['first_failed_processing_stage']=next((r.get('raw_capture_layer') or 'unknown_missing_raw_response' for r in processed if r.get('application_empty')),None)
            self._write('diagnostic_summary',summary)
            timeline=['# LLM diagnostic session','',f"Requests: {len(requests)}; usable responses: {summary['usable_responses']}; empty responses: {summary['empty_responses']}.",'']
            for row in processed:timeline.append(f"- Turn {row.get('turn')}, attempt {row.get('attempt')}, request `{row.get('request_id')}`: {row['classification']} (capture: {row.get('raw_capture_layer')}).")
            for row in rows('exceptions'):
                if row.get('stage'):timeline.append(f"- {row['stage']}: {row.get('message')}")
            (self.folder/'diagnostic_report.md').write_text(sanitize('\n'.join(timeline)),encoding='utf-8')
        except Exception as exc:self.warning(exc)


def stage_capture(original,log,stage):
    @wraps(original)
    def call(*args,**kwargs):
        if stage=='langchain_candidate_conversion' and args:log.observe('vertex_sdk',args[0])
        try:result=original(*args,**kwargs)
        except Exception as exc:log.exception(stage+'_error',exc);raise
        log.observe(stage,result);return result
    return call


class ObservedIterator:
    """Preserve lazy iteration and cancellation/metadata methods; never prefetch."""
    def __init__(self,iterator,callback,complete):self.source=iterator;self.iterator=iter(iterator);self.callback=callback;self.complete=complete
    def __iter__(self):return self
    def __next__(self):
        try:value=next(self.iterator)
        except StopIteration:self.complete();raise
        self.callback(value);return value
    def __getattr__(self,name):return getattr(self.source,name)


def sdk_capture(original,log,stream=False):
    @wraps(original)
    def call(*args,**kwargs):
        request=kwargs.get('request',args[0] if args else None)
        log.event('llm_requests',stage='vertex_sdk_call',request=describe(request),metadata=kwargs.get('metadata'),streaming=stream)
        try:result=original(*args,**kwargs)
        except Exception as exc:
            stage=('provider_http_error' if log.transport_status is not None and log.transport_status>=400 else
                   'sdk_conversion_error' if log.raw_layer=='rest_http_before_sdk_deserialization' else 'sdk_or_transport_error')
            log.exception(stage,exc);raise
        if stream:
            log.stream_incomplete=True
            return ObservedIterator(result,lambda item:log.observe('vertex_sdk',item,stream_chunk=True),lambda:setattr(log,'stream_incomplete',False))
        log.observe('vertex_sdk',result);return result
    return call


def rpc_capture(original,log,stream=False):
    @wraps(original)
    def call(*args,**kwargs):
        log.provider_payload_sha256=fingerprint(args[0] if args else kwargs.get('request'))
        log.event('llm_requests',stage='grpc_transport_request',request=describe(args[0] if args else kwargs.get('request')),metadata=kwargs.get('metadata'))
        start=time.perf_counter()
        try:response=original(*args,**kwargs)
        except Exception as exc:log.exception('transport_error',exc);raise
        def record(value):
            body=data(value);log.raw=body;log.raw_layer='grpc_transport_decoded_protobuf'
            log.event('vertex_raw_responses',stage='transport_response',boundary=log.raw_layer,body=body,
                      rpc_status=None,metadata=None,seconds=time.perf_counter()-start,stream_chunk=stream,
                      limitation='Raw wire bytes and unary RPC status/trailers are not exposed by this observational hook.')
        if stream:return ObservedIterator(response,record,lambda:None)
        record(response);return response
    return call


def rest_send(original,log):
    @wraps(original)
    def call(request,*args,**kwargs):
        # Capture only generation traffic. Credential refresh requests never enter logs.
        if not re.search(r':(?:streamGenerateContent|generateContent)(?:\?|$)',str(request.url)):
            return original(request,*args,**kwargs)
        body=data(request.body)
        try:parsed=json.loads(body) if isinstance(body,str) else body
        except (ValueError,TypeError):parsed=body
        try:raw_size=len(request.body.encode() if isinstance(request.body,str) else request.body or b'')
        except TypeError:raw_size=None
        log.provider_payload_sha256=fingerprint(parsed)
        previous=log.request.get('previous_provider_payload_sha256')
        log.event('llm_requests',stage='http_prepared_request',method=request.method,url=request.url,
                  headers=dict(request.headers),body=parsed,body_bytes=raw_size,
                  sanitized_serialized_request_sha256=log.provider_payload_sha256,
                  same_as_previous_provider_payload=log.provider_payload_sha256==previous if previous else None,
                  streaming=bool(kwargs.get('stream',False)))
        start=time.perf_counter()
        try:response=original(request,*args,**kwargs)
        except Exception as exc:log.exception('transport_error',exc);raise
        def record(content,stream=False):
            text=data(content)
            try:body=json.loads(text) if isinstance(text,str) and text else text
            except ValueError:body=text
            log.raw=body;log.raw_layer='rest_http_before_sdk_deserialization';log.transport_status=response.status_code
            log.event('vertex_raw_responses',stage='transport_response',boundary=log.raw_layer,
                      http_status=response.status_code,headers=dict(response.headers),body=body,
                      seconds=time.perf_counter()-start,stream_complete=stream)
        if kwargs.get('stream',False):
            original_iter=response.iter_content;chunks=[];log.stream_incomplete=True
            @wraps(original_iter)
            def iter_content(*a,**kw):
                for chunk in original_iter(*a,**kw):
                    chunks.append(chunk.encode() if isinstance(chunk,str) else chunk)
                    log.event('vertex_raw_responses',stage='transport_stream_chunk',chunk_number=len(chunks),
                              bytes=len(chunks[-1]),sha256=hashlib.sha256(chunks[-1]).hexdigest(),
                              body_note='Fragment text withheld until assembled so split credentials cannot bypass redaction.')
                    yield chunk
                record(b''.join(chunks),True);log.stream_incomplete=False
            response.iter_content=iter_content
        else:
            try:record(response.content)
            except Exception as exc:log.warning(exc)
        return response
    return call


def memory_audit(trial,first):
    """Read-only parent verification. Never makes saved information agent context."""
    import yaml
    from .standardized_support import digest,normalize
    trial=Path(trial);saved=first.get('memory_saved') or {};checks={}
    candidates=list((trial/'agent_memory').glob('*/'+str(saved.get('file','run_0001.yaml'))))
    if len(candidates)!=1:return dict(status='NOT_EVALUATED',reason='No unique saved record',checks=checks)
    path=candidates[0];record=yaml.safe_load(path.read_text(encoding='utf-8'));session=record.get('session') or {}
    config=record.get('config');index=yaml.safe_load((path.parent/'index.yaml').read_text(encoding='utf-8'))
    checks.update(record_indexed=any(r.get('run')==saved.get('run') and r.get('file')==path.name for r in index.get('runs',[])),
                  completed=session.get('simulated_status')=='COMPLETED',mode=record.get('mode')=='SIMULATION',
                  experiment_id=session.get('experiment_id')==first.get('experiment_id'),
                  session_id=session.get('session_id')==first.get('session_id'),
                  configuration_matches=bool(config) and normalize(config)==normalize(first.get('configuration',{})),
                  configuration_hash=bool(config) and digest(normalize(config))==session.get('configuration_sha256'))
    directory=(trial/str(session.get('artifact_directory',''))).resolve()
    if not directory.is_relative_to(trial.resolve()):return dict(status='FAIL',checks=checks,reason='Artifact path leaves trial')
    artifacts=[('protocol.py','protocol_sha256'),('config.yaml','yaml_sha256'),('simulation.log','simulation_log_sha256')]
    if session.get('virtual_consumption'):
        artifacts += [('resources_before.json','virtual_resources_before_sha256'),('resources_after.json','virtual_resources_after_sha256')]
    for filename,key in artifacts:
        artifact=directory/filename
        checks[filename]=artifact.exists() and hashlib.sha256(artifact.read_bytes()).hexdigest()==session.get(key)
    return dict(status='PASS' if all(checks.values()) else 'FAIL',checks=checks,record_path=str(path),run=saved.get('run'),
                saved_configuration_sha256=session.get('configuration_sha256'),saved_protocol_sha256=session.get('protocol_sha256'),
                digital_twin=session.get('virtual_consumption'),human_summary=record.get('summary'),
                verification_scope='Parent diagnostics only; does not gate or modify experimental execution.')


def trial_transition(trial,first,spec,*,second=None,phase,comparison=None):
    """Best-effort transition report kept entirely outside the agent's inputs."""
    log=DebugLog(Path(trial)/'debug',enabled=False);log.enabled=True
    try:
        path=log.folder/'session_transition.json';previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        audit=memory_audit(trial,first)
        session=dict(phase=phase,timestamp=timestamp(),part1_session_id=first.get('session_id'),
                     part1_completed=bool((first.get('agent_simulation') or {}).get('ok')),
                     part1_scientific_assessment=first.get('evaluation',{}).get('checks',{}).get('scientific_correctness'),
                     memory_saved=bool(first.get('memory_saved')),memory_verification=audit,
                     part2_session_id=spec['session_id'],part2_initialization='PENDING' if second is None else 'RECORDED',
                     fresh_agent=True,conversation_reset=True,provider_client_reused=spec.get('execution_mode')=='persistent',
                     parent_pid=os.getpid(),thread_id=threading.get_ident(),part2_pid=(second or {}).get('pid'),
                     part2_recalled=bool((second or {}).get('recalled')),part2_restored=bool((second or {}).get('restored')),
                     part2_simulated=bool(((second or {}).get('agent_simulation') or {}).get('ok')),
                     primary_results=(comparison or {}).get('primary_benchmark'),
                     reproduction_evidence=(comparison or {}).get('reproduction_fidelity'),experimental_information_supplied_to_agent=False)
        history=previous.get('phases',[])+[session]
        log._write('session_transition',dict(version=VERSION,phases=history,latest=session))
        from datetime import datetime
        events=[]
        for name in ('part1_initial_experiment','part2_recalled_experiment'):
            ep=Path(trial)/name/'events.jsonl'
            events.append([json.loads(line) for line in ep.read_text(encoding='utf-8').splitlines() if line.strip()] if ep.exists() else [])
        requests=[[e for e in part if e['type']=='model_request'] for part in events]
        def first_event(part,kind):return next((e for e in part if e['type']==kind),{})
        registrations=[first_event(part,'tools_bound') for part in events]
        comparison_data=dict(part1_system_prompt_sha256=first.get('system_prompt_sha256'),
            part2_system_prompt_sha256=(second or {}).get('system_prompt_sha256'),
            part1_user_prompt_sha256=first.get('user_prompt_sha256'),part2_user_prompt_sha256=(second or {}).get('user_prompt_sha256'),
            user_prompt_difference_expected='Part 1 scientific request; Part 2 unchanged recall/reproduction request',
            tool_schema_sha256=[fingerprint(r.get('argument_schemas')) if r else None for r in registrations],
            tool_names=[r.get('names') for r in registrations],generation_sha256=[fingerprint(p.get('generation_settings')) for p in (first,second or {})],
            seconds_between_final_part1_request_and_first_part2_request=(datetime.fromisoformat(requests[1][0]['timestamp'])-datetime.fromisoformat(requests[0][-1]['timestamp'])).total_seconds() if all(requests) else None)
        initializations=[]
        for name in ('part1_initial_experiment','part2_recalled_experiment'):
            ip=Path(trial)/name/'debug/session_initialization.json'
            initializations.append(json.loads(ip.read_text(encoding='utf-8')) if ip.exists() else None)
        comparison_data['session_initialization']=initializations
        log._write('request_comparison',comparison_data)
        report=['# Part 1 to Part 2 diagnostics','',f"Phase: {phase}; P1 simulation completed: {session['part1_completed']}; memory verification: {audit['status']}.",
                f"P2 initialized: {session['part2_initialization']}; recalled: {session['part2_recalled']}; restored: {session['part2_restored']}; simulated: {session['part2_simulated']}.",
                'Prompt, tool, generation, client and request fingerprints are retained in the adjacent JSON and per-session debug logs. No prior experiment data was added to agent context.']
        log.folder.mkdir(parents=True,exist_ok=True)
        (log.folder/'diagnostic_report.md').write_text(sanitize('\n'.join(report)),encoding='utf-8')
    except Exception as exc:log.warning(exc)
