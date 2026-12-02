"""Small, bounded WORK Vertex/ADC timing probe; no experiment, agent or robot.

Default: two direct REST generations and two calls through the ablation's actual
LangChain factory, no automatic retries and no artificial request interval.
Run on WORK in its existing LLM environment. Never logs credentials or headers.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
import importlib.metadata
import json
import os
from pathlib import Path
import statistics
import signal
import subprocess
import sys
import threading
import time
import traceback
from urllib.parse import quote

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO))
from src.core.config import Config
from src.agents.dye_demo.component_ablation import network_diagnostics as nd


class Log:
    def __init__(self,folder: Path):
        self.folder=folder;folder.mkdir(parents=True,exist_ok=True)
    def emit(self,kind: str,**fields):
        record=nd.redact({'timestamp':nd.timestamp(),'type':kind,'pid':os.getpid(),**fields})
        with (self.folder/'events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(record,ensure_ascii=False,default=str)+'\n')
        if fields.get('message'):
            text=f"[{record['timestamp']}] {nd.redact(fields['message'])}"
            with (self.folder/'console.txt').open('a',encoding='utf-8') as stream:stream.write(text+'\n')
            print(text,flush=True)
        return record
    def stage(self,name: str,**fields):
        record=dict(stage=name,started_epoch=time.time(),timestamp=nd.timestamp(),**fields)
        temporary=self.folder/'stage.tmp';temporary.write_text(json.dumps(nd.redact(record)),encoding='utf-8')
        temporary.replace(self.folder/'stage.json')
        self.emit('stage_started',message=f"{name} started",**record)


def save(path: Path,value):
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(nd.redact(value),indent=2,default=str),encoding='utf-8')
    temporary.replace(path)


def prompt(input_chars: int, tool_call: bool) -> str:
    instruction="Call diagnostic_echo once with value OK." if tool_call else "Reply with only OK."
    return (('diagnostic padding ' * ((input_chars+18)//19))[:input_chars]+'\n' if input_chars else '')+instruction


def timed(log: Log,stage: str,function,**progress):
    log.stage(stage,**progress);start=time.perf_counter()
    result=function()
    seconds=time.perf_counter()-start
    log.emit('stage_completed',stage=stage,seconds=seconds,message=f"{stage}: {seconds:.3f}s")
    return result,seconds


def observe_adc_project_lookup(log: Log):
    """Observe the existing ADC path without changing credentials or its result."""
    from google.auth import _cloud_sdk
    original=_cloud_sdk.get_project_id
    def observed():
        stage_file=log.folder/'stage.json'
        previous=json.loads(stage_file.read_text(encoding='utf-8')) if stage_file.exists() else None
        log.stage('gcloud_project_lookup');start=time.perf_counter()
        try:return original()
        finally:
            log.emit('gcloud_project_lookup_completed',seconds=time.perf_counter()-start,
                     message=f'ADC gcloud project lookup: {time.perf_counter()-start:.3f}s')
            if previous:
                temporary=log.folder/'stage.tmp';temporary.write_text(json.dumps(previous),encoding='utf-8');temporary.replace(stage_file)
    _cloud_sdk.get_project_id=observed
    return lambda:setattr(_cloud_sdk,'get_project_id',original)


def stop_worker(process):
    """Stop this owned worker tree, including a gcloud credential/helper child."""
    if os.name=='nt':
        try:
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,text=True,timeout=5,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except (OSError,subprocess.SubprocessError):pass
    else:
        try:os.killpg(process.pid,signal.SIGKILL)
        except (ProcessLookupError,PermissionError):pass
    if process.poll() is None:process.kill()


def bounded_process(command,**kwargs):
    """Network diagnostic subprocess runner with process-tree cleanup on timeout."""
    timeout=kwargs.pop('timeout',20);payload=kwargs.pop('input',None)
    kwargs.pop('capture_output',None)
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        start_new_session=os.name!='nt',**kwargs)
    try:
        stdout,stderr=process.communicate(payload,timeout=timeout)
        return subprocess.CompletedProcess(command,process.returncode,stdout,stderr)
    except subprocess.TimeoutExpired:
        stop_worker(process)
        stdout,stderr=process.communicate(timeout=5)
        raise subprocess.TimeoutExpired(command,timeout,output=stdout,stderr=stderr) from None


def worker(spec: dict) -> int:
    folder=Path(spec['folder']);log=Log(folder);rows=[];restore_lookup=lambda:None
    context=dict(provider='vertexai',location=spec['location'])
    try:
        if Config.get_llm_provider()!='vertexai' or Config.get_google_cloud_project()!=spec['project'] or Config.get_google_cloud_location()!=spec['location']:
            raise ValueError('Worker requires the existing matching Vertex/ADC project and region; no API-key fallback.')
        restore_lookup=observe_adc_project_lookup(log)
        if spec.get('transport'):os.environ['GOOGLE_VERTEX_API_TRANSPORT']=spec['transport']
        os.environ['GEMINI_MODEL']=spec['model']
        log.emit('worker_started',python=sys.executable,backend=spec['backend'],retries=0,
                 location=spec['location'],model=spec['model'],input_chars=spec['input_chars'])
        text=prompt(spec['input_chars'],spec['tool_call'])
        if spec['backend']=='rest':
            import google.auth
            from google.auth.transport.requests import Request
            import requests
            credentials,_=timed(log,'adc_load',lambda:google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform']))[0]
            log.emit('adc_type',credential_type=type(credentials).__module__+'.'+type(credentials).__name__,
                     token_logged=False)
            session=requests.Session()   # existing proxy/CA configuration remains effective
            auth_request=Request(session=session)
            def bounded_auth(*args,**kwargs):
                kwargs['timeout']=(5,spec['timeout']);return auth_request(*args,**kwargs)
            host=nd.diagnostic_targets(context)[-1]
            url=f"https://{host}/v1/projects/{quote(spec['project'],safe='')}/locations/{quote(spec['location'],safe='')}/publishers/google/models/{quote(spec['model'].split('/')[-1],safe='')}:generateContent"
            payload=dict(contents=[dict(role='user',parts=[dict(text=text)])],
                         generationConfig=dict(temperature=0,maxOutputTokens=spec.get('max_output_tokens',256)))
            if spec['tool_call']:
                payload['tools']=[dict(functionDeclarations=[dict(name='diagnostic_echo',description='Harmless diagnostic; no tool is executed.',
                    parameters=dict(type='OBJECT',properties=dict(value=dict(type='STRING')),required=['value']))])]
            for number in range(1,spec['requests']+1):
                if number>1 and spec['interval']:
                    log.stage('interval_wait',seconds=spec['interval']);time.sleep(spec['interval'])
                headers={}
                _,auth_seconds=timed(log,'adc_authorization',lambda:credentials.before_request(bounded_auth,'POST',url,headers))
                start=time.perf_counter();log.stage('model_request',request=number,backend='rest')
                response=session.post(url,json=payload,headers=headers,timeout=(5,spec['timeout']),allow_redirects=False)
                elapsed=time.perf_counter()-start
                try:data=response.json()
                except ValueError:data={}
                allowed={k:response.headers.get(k) for k in ('retry-after','x-request-id','x-goog-request-id','x-envoy-upstream-service-time','date') if response.headers.get(k)}
                log.emit('http_response',status=response.status_code,seconds=elapsed,response_headers=allowed,
                         provider_error=data.get('error'),message=f"REST #{number}: HTTP {response.status_code} in {elapsed:.3f}s; ADC {auth_seconds:.3f}s")
                if not response.ok:
                    error=requests.HTTPError(f"HTTP {response.status_code}: "+json.dumps(data.get('error',{})))
                    error.response=response;raise error
                candidates=data.get('candidates') or []
                parts=(candidates[0].get('content',{}).get('parts') or []) if candidates else []
                row=dict(backend='rest',request=number,ok=True,http_status=response.status_code,seconds=elapsed,
                         auth_seconds=auth_seconds,usage=data.get('usageMetadata'),finish_reason=candidates[0].get('finishReason') if candidates else None,
                         reply_received=any(not p.get('thought') and (p.get('text') or p.get('functionCall')) for p in parts))
                rows.append(row);log.emit('model_result',**row);save(folder/'results.json',rows)
        else:
            llm,initialization=timed(log,'model_initialization',lambda:Config.get_llm(temperature=0,max_retries=0))
            fields=getattr(type(llm),'model_fields',{})
            selected=next((k for k in ('timeout','request_timeout') if k in fields),None)
            if selected:setattr(llm,selected,spec['timeout'])
            output_field=next((k for k in ('max_output_tokens','max_tokens') if k in fields),None)
            if output_field:setattr(llm,output_field,spec.get('max_output_tokens',256))
            log.emit('adapter_settings',model_class=type(llm).__module__+'.'+type(llm).__name__,
                     initialization_seconds=initialization,timeout_field=selected,
                     effective_timeout=getattr(llm,selected,None) if selected else None,
                     max_retries=getattr(llm,'max_retries',None),transport=getattr(llm,'api_transport',None),
                     endpoint=getattr(llm,'api_endpoint',None),hard_parent_deadline=True)
            if spec['tool_call']:
                from langchain_core.tools import StructuredTool
                def diagnostic_echo(value: str) -> str:
                    """Harmless schema-only diagnostic. The probe never executes it."""
                    return value
                llm,_=timed(log,'tool_schema_binding',lambda:llm.bind_tools([StructuredTool.from_function(diagnostic_echo)]))
            from langchain_core.messages import HumanMessage
            for number in range(1,spec['requests']+1):
                if number>1 and spec['interval']:
                    log.stage('interval_wait',seconds=spec['interval']);time.sleep(spec['interval'])
                reply,seconds=timed(log,'model_request',lambda:llm.invoke([HumanMessage(text)]),request=number,backend='adapter')
                metadata=getattr(reply,'response_metadata',{}) or {}
                row=dict(backend='adapter',request=number,ok=True,http_status=None,seconds=seconds,auth_seconds=None,
                         usage=getattr(reply,'usage_metadata',None),finish_reason=metadata.get('finish_reason'),
                         reply_received=bool(getattr(reply,'content',None) or getattr(reply,'tool_calls',None)))
                rows.append(row);log.emit('model_result',**row,message=f"Adapter #{number}: response in {seconds:.3f}s (HTTP status not exposed by SDK)")
                save(folder/'results.json',rows)
        log.stage('finished');return 0
    except Exception as exc:
        evidence=nd.exception_evidence(exc);classification=nd.classify_failure(evidence,[])
        log.emit('failure',exception=evidence,classification=classification,traceback=nd.redact(''.join(traceback.format_exception(exc))),
                 message=f"FAILED: {classification['category']}; {type(exc).__name__}: "+evidence['chain'][0]['message'][:400])
        save(folder/'failure.json',dict(exception=evidence,classification=classification))
        state=json.loads((folder/'stage.json').read_text(encoding='utf-8')) if (folder/'stage.json').exists() else {}
        rows.append(dict(backend=spec['backend'],request=locals().get('number'),ok=False,
            http_status=next(iter(classification.get('http_status_codes',[])),None),
            seconds=time.time()-state['started_epoch'] if state.get('started_epoch') else None,
            auth_seconds=None,usage=None,finish_reason=None,reply_received=False,
            error_category=classification['category'],error_stage=state.get('stage')))
        save(folder/'results.json',rows)
        log.stage('failure_diagnostics')
        nd.NetworkDiagnostics(folder,log,context,runner=bounded_process,resolver=nd.socket.getaddrinfo).inspect(exc,stage='vertex_probe',attempt=1)
        log.stage('finished');return 1
    finally:
        restore_lookup()


def network_check(root: Path,context: dict,log: Log):
    """Fresh-process probes; their own 20-second deadline contains stuck DNS/ADC."""
    started=time.perf_counter();log.emit('network_check_started',message='Checking OAuth/Vertex DNS, TCP, HTTPS, ADC and proxy/adapter configuration (bounded).')
    probe=nd.NetworkDiagnostics(root,log,context,enabled=False,runner=bounded_process)
    checks,status=probe._collect()
    save(root/'network_preflight.json',dict(status=status,seconds=time.perf_counter()-started,checks=checks))
    for check in checks:
        flag='PASS' if check.get('ok') is True else 'FAIL' if check.get('ok') is False else 'UNKNOWN'
        log.emit('network_check',check=check,message=f"{check['check']}@{check.get('host') or 'local'}: {flag} ({check.get('duration_seconds')}s)")
    return checks


def run_job(spec: dict,log: Log,popen=None,worker_script=None) -> dict:
    popen=popen or subprocess.Popen
    folder=Path(spec['folder']);folder.mkdir(parents=True,exist_ok=True);save(folder/'spec.json',spec)
    started=time.monotonic();last_heartbeat=started
    process=popen([sys.executable,str(worker_script or Path(__file__).resolve()),'--worker',str(folder/'spec.json')],
                  cwd=REPO,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                  start_new_session=os.name!='nt',
                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def drain(pipe,name):
        # Sanitize complete blocks so a multi-line private key cannot evade a
        # line-by-line redactor. Own structured events/stage files provide progress.
        clean=nd.redact(pipe.read())
        with (folder/name).open('w',encoding='utf-8') as stream:
            stream.write(clean)
        if name=='worker_stdout.txt' and clean.strip():print(clean.rstrip(),flush=True)
    readers=[threading.Thread(target=drain,args=(process.stdout,'worker_stdout.txt'),daemon=True),
             threading.Thread(target=drain,args=(process.stderr,'worker_stderr.txt'),daemon=True)]
    for thread in readers:thread.start()
    timed_out=False;last_stage='process_startup'
    while process.poll() is None:
        try:stage=json.loads((folder/'stage.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):stage=dict(stage='process_startup',started_epoch=time.time()-(time.monotonic()-started))
        last_stage=stage['stage'];elapsed=time.time()-stage['started_epoch']
        budget=27 if last_stage=='failure_diagnostics' else 5 if last_stage=='finished' else spec['interval']+5 if last_stage=='interval_wait' else spec['timeout']
        if elapsed>budget:
            timed_out=True;stop_worker(process)
            log.emit('hard_timeout',stage=last_stage,seconds=elapsed,backend=spec['backend'],
                     message=f"HARD TIMEOUT: {spec['backend']} stalled in {last_stage} for {elapsed:.1f}s; worker stopped.")
            save(folder/'hard_timeout.json',dict(stage=last_stage,seconds=elapsed,classification='bounded_process_timeout',
                interpretation='Stage exceeded the probe deadline; this alone does not identify DNS, quota or server root cause.'))
            break
        if time.monotonic()-last_heartbeat>=5:
            log.emit('heartbeat',message=f"Waiting: {spec['backend']} / {last_stage}, request={stage.get('request')}, target RPM={stage.get('target_rpm')}, {elapsed:.1f}s of {budget:.0f}s deadline")
            last_heartbeat=time.monotonic()
        time.sleep(.2)
    process.wait(timeout=5)
    for thread in readers:thread.join(timeout=2)
    rows=json.loads((folder/'results.json').read_text(encoding='utf-8')) if (folder/'results.json').exists() else []
    if timed_out:
        rows.append(dict(backend=spec['backend'],request=stage.get('request'),ok=False,http_status=None,seconds=elapsed,
                         auth_seconds=None,usage=None,finish_reason=None,reply_received=False,
                         error_category='bounded_process_timeout',error_stage=last_stage))
    events=[]
    if (folder/'events.jsonl').exists():
        for line_number,line in enumerate((folder/'events.jsonl').read_text(encoding='utf-8',errors='replace').splitlines(),1):
            try:events.append(json.loads(line))
            except ValueError:
                log.emit('incomplete_worker_event',folder=str(folder),line=line_number,
                         message=f'Incomplete worker event at line {line_number}; original log preserved.')
    logical_calls=sum(e.get('type')=='stage_started' and e.get('stage')=='model_request' for e in events)
    return dict(backend=spec['backend'],folder=str(folder),pid=process.pid,exit_code=process.returncode,logical_model_requests_started=logical_calls,
                hard_timeout=timed_out,last_stage=last_stage,seconds=time.monotonic()-started,results=rows)


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--mode',choices=['rest','adapter','both'],default='both')
    parser.add_argument('--requests',type=int,default=2,help='Requests per selected backend; default both = four generations.')
    parser.add_argument('--interval',type=float,default=0,help='Seconds between calls; no 25-second ablation pacing.')
    parser.add_argument('--timeout',type=float,default=30,help='Hard wall-clock deadline for each blocking stage.')
    parser.add_argument('--model',default=None)
    parser.add_argument('--transport',choices=['rest','grpc'],default=None,help='Adapter-only process-local transport override; region stays unchanged.')
    parser.add_argument('--input-chars',type=int,default=0,help='Synthetic context size; never reads experiment data.')
    parser.add_argument('--max-output-tokens',type=int,default=256,help='Small output cap; increase if finish reason shows truncation.')
    parser.add_argument('--tool-call',action='store_true',help='Include a harmless native tool schema; no tool execution.')
    parser.add_argument('--fresh-process',action='store_true',help='One Python/ADC/client per request, like fresh ablation sessions.')
    parser.add_argument('--network-only',action='store_true',help='DNS/TCP/HTTPS/ADC probes without model generations.')
    parser.add_argument('--output',type=Path,default=Path('C:/01_agents/llm_diagnostics') if os.name=='nt' else REPO/'.test_tmp/llm_diagnostics')
    args=parser.parse_args(argv)
    if args.worker:return worker(json.loads(args.worker.read_text(encoding='utf-8')))
    if not 1<=args.requests<=10 or not 0<=args.interval<=60 or not 1<=args.timeout<=120 or not 0<=args.input_chars<=100000 or not 16<=args.max_output_tokens<=4096:
        parser.error('Use 1-10 requests, interval 0-60s, timeout 1-120s, input-chars 0-100000, and output tokens 16-4096.')
    if Config.get_llm_provider()!='vertexai' or not Config.get_google_cloud_project():
        parser.error('Run on WORK using its existing Vertex AI/ADC configuration; API-key fallback is intentionally disabled.')
    root=args.output.resolve()/datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f');log=Log(root)
    context=dict(provider='vertexai',location=Config.get_google_cloud_location())
    base=dict(project=Config.get_google_cloud_project(),location=context['location'],model=args.model or Config.get_gemini_model(),
              timeout=args.timeout,interval=args.interval,input_chars=args.input_chars,tool_call=args.tool_call,transport=args.transport,
              max_output_tokens=args.max_output_tokens)
    versions={}
    for package in ('google-auth','google-cloud-aiplatform','langchain-google-vertexai','langchain-core','requests','grpcio'):
        try:versions[package]=importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:versions[package]=None
    save(root/'environment.json',dict(**base,python=sys.executable,versions=versions,retries=0,
         configured_transport=Config.get_vertex_api_transport(),region_changed=False,auth_configuration_changed=False,robot_contact=False))
    log.emit('probe_started',message=f"Vertex probe: {base['model']} / {base['location']}; logs {root}; no robot or experiments.")
    preflight=network_check(root,context,log)
    network_failures=[c for c in preflight if c.get('check') in ('python_dns','tcp','https','adc') and c.get('ok') is False]
    jobs=[]
    if not args.network_only:
        modes=['rest','adapter'] if args.mode=='both' else [args.mode]
        stop=False
        for backend in modes:
            if stop:break
            for batch in range(args.requests if args.fresh_process else 1):
                if batch and args.interval:
                    log.emit('interval_wait',message=f'Intentional inter-process wait: {args.interval}s')
                    time.sleep(args.interval)
                spec=dict(**base,backend=backend,requests=1 if args.fresh_process else args.requests,
                          folder=str(root/f'{backend}_{batch+1:02d}'))
                result=run_job(spec,log);jobs.append(result)
                if result['exit_code']:
                    if result['hard_timeout']:network_check(Path(spec['folder']),context,log)
                    failure=Path(spec['folder'])/'failure.json'
                    if failure.exists():stop=json.loads(failure.read_text(encoding='utf-8')).get('classification',{}).get('permanent_failure',False)
                    break
    rows=[dict(folder=Path(job['folder']).name,**row) for job in jobs for row in job['results']]
    with (root/'requests.csv').open('w',newline='',encoding='utf-8') as stream:
        fields=['folder','backend','request','ok','http_status','seconds','auth_seconds','usage','finish_reason','reply_received','error_category','error_stage']
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        writer.writerows({**row,'usage':json.dumps(row.get('usage'))} for row in rows)
    successes=sum(r['ok'] for r in rows)
    empty=sum(r['ok'] and not r['reply_received'] for r in rows)
    summary=dict(jobs=jobs,successful_responses=successes,failed_jobs=sum(j['exit_code']!=0 for j in jobs),
                 logical_model_requests_started=sum(j.get('logical_model_requests_started',0) for j in jobs),
                 empty_model_responses=empty,
                 failed_network_checks=network_failures,network_only=args.network_only,
                 intentionally_added_interval_seconds=args.interval,automatic_retries=0,
                 conclusion='Small connectivity/latency sample; cannot establish unlimited capacity or guaranteed sustainable throughput.')
    save(root/'summary.json',summary)
    lines=['# Vertex call diagnostic','',f"Successful responses: {successes}; failed/stalled jobs: {summary['failed_jobs']}.",
           f'Completed responses with no visible text/tool call: {empty}. Inspect finish reasons and token usage.',
           'No experiment or robot was run. No automatic model retries. ADC and network probes are not model generations.','']
    for backend in ('rest','adapter'):
        durations=[r['seconds'] for r in rows if r['backend']==backend and r['ok']]
        if durations:lines.append(f'- {backend}: n={len(durations)}, median {statistics.median(durations):.3f}s, max {max(durations):.3f}s.')
    lines += ['', 'Interpretation:',
        '- DNS/ADC failure: examine network_preflight.json and per-job network_diagnostics.*; longer model spacing does not repair DNS.',
        '- REST works, adapter stalls: investigate recorded adapter transport, timeout fields, initialization and SDK versions; this is evidence of a stack difference, not proof of one root cause.',
        '- Both work promptly: investigate ablation pacing, growing input tokens, tools, validation/recovery loops and local simulation time. Tiny probes do not rule out longer-context/provider failures.',
        '- HTTP 429: read the actual provider error; quotas and shared capacity are different possibilities. HTTP 503/504 are availability/deadline evidence.',
        '- Compare reused-client calls with --fresh-process, then --tool-call --input-chars 20000. Region and authentication are retained.',
        '- A hard timeout names the blocked stage; it does not establish the underlying network/provider cause.','']
    (root/'SUMMARY.md').write_text('\n'.join(lines),encoding='utf-8')
    log.emit('probe_completed',message=f"Done: {successes} responses ({empty} empty); {summary['failed_jobs']} failed jobs. Read {root/'SUMMARY.md'}")
    return 1 if summary['failed_jobs'] or empty or (args.network_only and network_failures) else 0


if __name__=='__main__':raise SystemExit(main())
