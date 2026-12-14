"""Readiness and stateless transport reuse. No experimental history is retained here."""
from dataclasses import dataclass
import importlib
import os
from pathlib import Path
import queue
import sys
import threading
import time
import uuid

from src.core.config import Config
from .network_diagnostics import NetworkDiagnostics, exception_evidence
from .standardized_support import Events, now, provider_retry_delay, retryable_provider_error, scrub, usage, write_json

RUNTIME_VERSION='persistent-1.0.0'


class ReadinessError(RuntimeError):
    pass


@dataclass
class SharedClient:
    model: object
    metadata: dict


def verify_simulator(folder):
    """Use the exact existing simulator bootstrap and active Python environment.

    Opentrons remains isolated from the persistent agent, including its existing
    NumPy compatibility shim and simulated hardware globals.
    """
    from scripts.manual.build_vial_dilution_print import simulate
    source="metadata = {'apiLevel': '2.15'}\ndef run(ctx):\n    ctx.comment('Readiness simulation complete')\n"
    path=Path(folder)/'readiness_protocol.py';path.write_text(source,encoding='utf-8')
    ok,output=simulate(path,sys.executable)
    (Path(folder)/'simulation.log').write_text(output,encoding='utf-8')
    if not ok or 'Readiness simulation complete' not in output:
        raise RuntimeError('Existing simulator bootstrap did not complete the readiness protocol; see startup/simulation.log.')


class Readiness:
    def __init__(self, folder, timeout):
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True)
        self.events=Events(self.folder,'batch-startup-'+uuid.uuid4().hex)
        self.timeout=timeout
        self.report=dict(started_at=now(),finished_at=None,pid=os.getpid(),checks=[],passed=False,
                         scientific_sessions_started=0,scope='Startup only; no experimental memory or history',
                         model_probe_requests=0)
        self.started=time.perf_counter()

    def save(self):
        write_json(self.folder/'initialization_report.json',self.report)
        lines=['# Batch initialization','',f"Passed: {self.report['passed']}; PID: {os.getpid()}",'',
               '| Check | Status | Seconds |','|---|---|---|']
        lines += [f"| {c['name']} | {c['status']} | {c['seconds']:.4f} |" for c in self.report['checks']]
        (self.folder/'initialization_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

    def check(self, name, function, *, critical=True, slow_warning_only=True):
        self.events.emit('readiness_started',name=name)
        print(f'[startup] {name}: starting (slow-warning threshold {self.timeout:g}s)',flush=True)
        started=time.perf_counter();result=queue.Queue()
        def run():
            try:result.put((True,function()))
            except BaseException as exc:result.put((False,exc))
        # Never reuse a partially initialized object or retry it concurrently.
        # Slow imports retain progress; optional bounded checks may become warnings.
        failure=None;value=None;slow_warning=False
        if slow_warning_only:
            # Preserve normal main-thread import/client initialization semantics
            # (some SDK versions construct event-loop-aware helper clients).
            finished=threading.Event()
            def heartbeat():
                warned=False
                while not finished.wait(min(5,max(.05,self.timeout))):
                    elapsed=time.perf_counter()-started
                    if elapsed>self.timeout and not warned:
                        warned=True
                        print(f'[startup] WARNING: {name} is slow; retaining initialization progress.',flush=True)
                    print(f'[startup] {name}: still initializing ({elapsed:.1f}s)',flush=True)
            progress=threading.Thread(target=heartbeat,daemon=True,name='readiness-progress');progress.start()
            try:value=function()
            except BaseException as exc:failure=exc
            finally:finished.set();progress.join(timeout=1)
        else:
            thread=threading.Thread(target=run,daemon=True,name='readiness-'+name);thread.start()
            while True:
                remaining=self.timeout-(time.perf_counter()-started)
                if remaining<=0:
                    if not slow_warning:
                        slow_warning=True
                        self.events.emit('slow_initialization_warning',name=name,seconds=time.perf_counter()-started)
                        print(f'[startup] WARNING: {name} is slow; continuing initialization without discarding progress.',flush=True)
                    if not slow_warning_only:
                        failure=ReadinessError(f'{name} did not finish within its bounded check window.')
                        break
                try:
                    ok,value=result.get(timeout=min(5,remaining) if remaining>0 else 5)
                    if not ok:failure=value
                    break
                except queue.Empty:
                    print(f'[startup] {name}: still initializing ({time.perf_counter()-started:.1f}s)',flush=True)
        elapsed=time.perf_counter()-started
        if elapsed>self.timeout and not slow_warning:
            slow_warning=True
            self.events.emit('slow_initialization_warning',name=name,seconds=elapsed)
        record=dict(name=name,status=('FAIL' if critical else 'WARN') if failure else 'PASS',critical=critical,
                    slow_initialization_warning=slow_warning,seconds=time.perf_counter()-started,
                    finished_at=now(),error=exception_evidence(failure) if failure else None)
        self.report['checks'].append(record);self.events.emit('readiness_completed',**record);self.save()
        print(f"[startup] {name}: {record['status']} in {record['seconds']:.3f}s",flush=True)
        if failure and critical:raise ReadinessError(f'{name}: {scrub(str(failure))}') from failure
        return None if failure else value


def prepare_batch(folder, *, temperature, max_retries, llm_timeout, initialization_timeout, base, expected,
                  modular=False, figures=False, execution_mode='persistent',debug_llm=False):
    """One warm client, one auth check and one successful probe before any agent session."""
    readiness=Readiness(folder,initialization_timeout)
    events=readiness.events
    diagnostics=NetworkDiagnostics(readiness.folder,events,dict(provider=Config.get_llm_provider(),
        location=Config.get_google_cloud_location(),transport=Config.get_vertex_api_transport()))
    def recover(name, function):
        for attempt in range(1,max_retries+2):
            try:
                value=function()
                if attempt>1:diagnostics.recovered(stage=name,attempt=attempt)
                return value
            except Exception as exc:
                failed_at=time.perf_counter()
                try:record=diagnostics.inspect(exc,stage=name,attempt=attempt)
                except Exception as diagnostic_error:
                    from .network_diagnostics import classify_failure
                    events.emit('optional_diagnostics_warning',error=exception_evidence(diagnostic_error),original_exception=exception_evidence(exc))
                    record={'classification':classify_failure(exception_evidence(exc),[])}
                classification=record['classification']
                delay=provider_retry_delay(str(exc),attempt) if retryable_provider_error(str(exc)) and not classification['permanent_failure'] else None
                if attempt>max_retries or delay is None:raise
                remaining=max(0,delay-(time.perf_counter()-failed_at))
                events.emit('startup_retry',stage=name,attempt=attempt,seconds=remaining,original_exception=exception_evidence(exc))
                print(f'[startup] {name}: retry {attempt}/{max_retries} after {remaining:.1f}s',flush=True)
                time.sleep(remaining)
    try:
        packages=['langchain_core.messages','langchain_core.tools','yaml','pydantic',
                  'src.agents.dye_demo.component_ablation.standardized_agent','src.agents.dye_demo.llm',
                  'src.agents.dye_demo.component_ablation.batch_transport',
                  'langchain_google_vertexai' if Config.get_llm_provider()=='vertexai' else 'langchain_google_genai']
        if modular:packages += ['openpyxl']
        if figures:packages += ['matplotlib.pyplot']
        for name in packages:
            already_loaded=name in sys.modules
            readiness.check('import:'+name,lambda name=name:importlib.import_module(name),critical=name!='matplotlib.pyplot')
            readiness.report['checks'][-1]['previously_loaded']=already_loaded
        def validate():
            from src.agents.dye_demo.compiler import compile_plan
            from src.agents.dye_demo.component_ablation.workflow_api import is_v3_config
            compiled=list(expected.values()) if isinstance(expected,dict) else [expected]
            base_ok = True if is_v3_config(base) else compile_plan(base).ok
            if not base_ok or not all(p.ok for p in compiled):
                raise ValueError('Starting or expected configurations failed local compilation.')
        readiness.check('configuration_validation',validate)
        def writable():
            for attempt in range(4):
                try:
                    path=readiness.folder/'write_probe.tmp';path.write_text('ready',encoding='utf-8');path.unlink()
                    return
                except OSError as exc:
                    events.emit('output_check_exception',attempt=attempt+1,error=exception_evidence(exc))
                    if attempt==3:raise
                    time.sleep(.1*2**attempt)
        readiness.check('output_directory',writable)
        credentials=None
        if Config.get_llm_provider()=='vertexai':
            def authenticate():
                import google.auth
                from google.auth.transport.requests import Request
                creds,_=google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
                request=Request()
                def bounded_request(*args,**kwargs):
                    kwargs['timeout']=min(llm_timeout,30);return request(*args,**kwargs)
                if not creds.valid:creds.refresh(bounded_request)
                if not creds.valid:raise RuntimeError('ADC did not produce valid credentials.')
                return creds
            credentials=readiness.check('adc_authentication',lambda:recover('adc_authentication',authenticate))
        else:
            readiness.report['adc_authentication']='Not applicable: existing API-key provider retained.'
        llm=readiness.check('client_initialization',lambda:recover('client_initialization',lambda:Config.get_llm(
            temperature=temperature,max_retries=0,timeout=llm_timeout,credentials=credentials)))
        # No LangChain response-cache lookup can substitute an old answer for a new trial.
        if 'cache' in getattr(type(llm),'model_fields',{}):llm.cache=False
        def generation_probe():
            from langchain_core.messages import HumanMessage
            from src.agents.dye_demo.llm import message_text
            model=llm.bind(max_output_tokens=256) if hasattr(llm,'bind') else llm
            start=time.perf_counter();readiness.report['model_probe_requests']+=1
            readiness.report['last_probe_request_epoch']=time.time()
            events.emit('startup_model_request',prompt='Reply with only OK.',experimental=False)
            if debug_llm:
                from .llm_debug import DebugLog
                probe_debug=DebugLog(readiness.folder/'debug',{'session_id':'startup-probe','part':'startup'},enabled=True)
                probe_messages=[HumanMessage('Reply with only OK.')]
                probe_debug.begin(probe_messages,[],Config.get_gemini_model(),{'max_output_tokens':256,'temperature':temperature},1,readiness.report['model_probe_requests'])
                response=probe_debug.invoke(model,probe_messages)
                probe_debug.processed(response,message_text(response),list(getattr(response,'tool_calls',None) or []))
                probe_debug.finish({'metrics':usage(response)})
            else:
                response=model.invoke([HumanMessage('Reply with only OK.')])
            text=message_text(response)
            events.emit('startup_model_response',seconds=time.perf_counter()-start,usage=usage(response),
                        http_status=None,http_status_note='Adapter does not expose successful HTTP status.',
                        finish_reason=(getattr(response,'response_metadata',{}) or {}).get('finish_reason'),experimental=False)
            if not text.strip():raise ValueError('Empty readiness response; inspect finish reason and usage. This alone does not establish a connectivity failure.')
        # The client/auth checks and bounded invocation recovery remain essential.
        # A short probe's output-format/truncation issue is a warning, not a new
        # scientific criterion or evidence that experimental execution is impossible.
        try:
            readiness.check('gemini_test_request',lambda:recover('gemini_test_request',generation_probe),critical=False)
        except ReadinessError:
            raise
        probe_check=readiness.report['checks'][-1]
        if probe_check['status']=='WARN' and probe_check['error']:
            from .network_diagnostics import classify_failure
            interpretation=classify_failure(probe_check['error'],[])
            if interpretation['category'] in ('authentication_failure','daily_quota_exhaustion','api_rate_limit','dns_resolution_failure','python_dns_resolution_failure','provider_service_unavailable','provider_timeout','tcp_connectivity_failure','tls_https_connection_failure'):
                # recover() has already exhausted permitted retries or identified
                # a permanent rejection; no functioning generation path is available.
                probe_check['status']='FAIL';probe_check['critical']=True
                raise ReadinessError('Persistent critical generation infrastructure failure after bounded recovery.')
        readiness.check('opentrons_simulation',lambda:verify_simulator(readiness.folder))
        metadata=dict(client_id=uuid.uuid4().hex,pid=os.getpid(),runtime_version=RUNTIME_VERSION,
                      initialization_report='startup/initialization_report.json',
                      shared_state='stateless model/ADC/transport only',response_cache_enabled=False,
                      last_probe_request_epoch=readiness.report.get('last_probe_request_epoch'))
        shared=SharedClient(llm,metadata)
        if execution_mode=='persistent':
            def transport():
                from .batch_transport import ModelBroker,Client,send,receive
                broker=ModelBroker(shared,readiness.folder/'broker')
                try:
                    connection=Client(broker.address,family='AF_INET',authkey=broker.authkey)
                    send(connection,dict(operation='settings',session_id='startup-self-test'))
                    answer=receive(connection);connection.close()
                    if not answer['ok']:raise RuntimeError('Local warm-client handshake failed.')
                    return broker
                except Exception:broker.close();raise
            shared.broker=readiness.check('persistent_transport',transport,critical=False,slow_warning_only=False)
            if shared.broker is None:
                metadata['effective_execution_mode']='subprocess'
                print('[startup] WARNING: local optimization unavailable; using the original isolated client-per-worker path.',flush=True)
        readiness.report.update(passed=True,finished_at=now(),total_seconds=time.perf_counter()-readiness.started,
                                import_seconds=sum(c['seconds'] for c in readiness.report['checks'] if c['name'].startswith('import:')))
        readiness.save()
        metadata['startup_seconds']=readiness.report['total_seconds']
        print('[startup] READY: critical checks passed; warnings retained; starting the requested batch automatically.',flush=True)
        return shared
    except Exception as exc:
        readiness.report.update(passed=False,finished_at=now(),total_seconds=time.perf_counter()-readiness.started,
                                error=exception_evidence(exc))
        readiness.save()
        print(f'[startup] STOPPED: {scrub(str(exc))}. No experimental sessions started.',flush=True)
        raise ReadinessError(str(exc)) from exc
