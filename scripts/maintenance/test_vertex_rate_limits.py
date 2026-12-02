"""Bounded sequential WORK capacity sample. Live generations require --confirm-live.

No experiment, laboratory action, quota adjustment, routing change or automatic retry.
"""
import argparse
import csv
from datetime import datetime
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time
from urllib.parse import quote

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO))
from src.core.config import Config
from scripts.maintenance import probe_vertex_calls as probe


def worker(spec):
    if not spec.get('live_confirmed') or Config.get_llm_provider()!='vertexai':
        raise ValueError('Capacity worker refused: explicit live confirmation and existing Vertex configuration are required.')
    import google.auth
    from google.auth.transport.requests import Request
    import requests
    folder=Path(spec['folder']);log=probe.Log(folder);rows=[];reserved=0;stop=None;stages=[]
    restore=probe.observe_adc_project_lookup(log)
    try:
        credentials,_=probe.timed(log,'adc_load',lambda:google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform']))[0]
        session=requests.Session();request=Request(session=session)
        def bounded_auth(*a,**k):k['timeout']=(5,spec['timeout']);return request(*a,**k)
        host=probe.nd.diagnostic_targets(dict(provider='vertexai',location=spec['location']))[-1]
        base=f"https://{host}/v1/projects/{quote(spec['project'],safe='')}/locations/{quote(spec['location'],safe='')}/publishers/google/models/{quote(spec['model'].split('/')[-1],safe='')}"
        contents=[dict(role='user',parts=[dict(text='Reply with only OK.')])]
        def send(method,body):
            headers={}
            credentials.before_request(bounded_auth,'POST',base+':'+method,headers)
            response=session.post(base+':'+method,json=body,headers=headers,timeout=(5,spec['timeout']),allow_redirects=False)
            try:payload=response.json()
            except ValueError:payload={}
            return response,payload
        log.stage('count_tokens')
        response,data=send('countTokens',dict(contents=contents))
        if response.status_code!=200 or not isinstance(data.get('totalTokens'),int):
            raise RuntimeError(f'countTokens failed: HTTP {response.status_code}; '+json.dumps(data.get('error',{})))
        per_request=data['totalTokens']+spec['max_output_tokens']
        probe.save(folder/'token_budget.json',dict(input_tokens_per_request=data['totalTokens'],output_cap=spec['max_output_tokens'],
                   reservation_per_request=per_request,budget=spec['max_tokens'],method='Reserve counted input plus maximum output for every attempt, including failed/unknown responses.'))
        payload=dict(contents=contents,generationConfig=dict(temperature=0,maxOutputTokens=spec['max_output_tokens']))
        if spec['model'].split('/')[-1] in ('gemini-2.5-flash','gemini-2.5-flash-lite'):
            payload['generationConfig']['thinkingConfig']=dict(thinkingBudget=0)
        for rpm in spec['rates']:
            start=time.monotonic();end=start+spec['seconds_per_rate'];next_start=start;initial=len(rows)
            log.emit('rate_stage_started',target_rpm=rpm,seconds=spec['seconds_per_rate'],message=f'Capacity stage {rpm} RPM; sequential, no retries.')
            while time.monotonic()<end:
                if len(rows)>=spec['max_requests']:stop='maximum_request_count';break
                if reserved+per_request>spec['max_tokens']:stop='maximum_reserved_token_budget';break
                wait=min(next_start,end)-time.monotonic()
                if wait>0:
                    log.stage('interval_wait',target_rpm=rpm,request=len(rows)+1);time.sleep(wait)
                if time.monotonic()>=end:break
                reserved+=per_request
                began=time.monotonic();timestamp=probe.nd.timestamp();number=len(rows)+1
                log.stage('model_request',target_rpm=rpm,request=number)
                response,data=send('generateContent',payload)
                elapsed=time.monotonic()-began;measured=data.get('usageMetadata') or {}
                parts=((data.get('candidates') or [{}])[0].get('content') or {}).get('parts') or []
                row=dict(request=number,target_rpm=rpm,started_at=timestamp,seconds=elapsed,http_status=response.status_code,
                    ok=response.ok,reply_received=any(p.get('text') and not p.get('thought') for p in parts),
                    input_tokens=measured.get('promptTokenCount'),output_tokens=measured.get('candidatesTokenCount'),
                    thought_tokens=measured.get('thoughtsTokenCount'),total_tokens=measured.get('totalTokenCount'),
                    retry_after=response.headers.get('retry-after'),reserved_tokens=per_request,
                    finish_reason=(data.get('candidates') or [{}])[0].get('finishReason'),
                    provider_error=probe.nd.redact(data.get('error')),backend='rate_test')
                rows.append(row);probe.save(folder/'results.json',rows)
                log.emit('rate_response',**row,message=f'#{number}: HTTP {response.status_code}, {elapsed:.3f}s, target {rpm} RPM')
                if not response.ok:
                    stop='rate_limit_429' if response.status_code==429 else 'provider_or_transport_failure';break
                if not row['reply_received']:stop='empty_response';break
                # No catch-up bursts: a slow response lowers the achieved rate.
                next_start=began+60/rpm
            duration=time.monotonic()-start;count=len(rows)-initial
            stages.append(dict(target_rpm=rpm,requests=count,seconds=duration,achieved_rpm=60*count/duration if duration else None,
                               completed_full_window=stop is None))
            probe.save(folder/'stages.json',stages)
            if stop:break
        probe.save(folder/'stop.json',dict(reason=stop or 'requested_schedule_completed',reserved_tokens=reserved,
                    automatically_retried_requests=0,peak_concurrent_generations=1))
        log.stage('finished')
        return 1 if stop in ('rate_limit_429','provider_or_transport_failure','empty_response') else 0
    except Exception as exc:
        log.emit('failure',exception=probe.nd.exception_evidence(exc),message='Capacity test stopped: '+str(exc))
        probe.save(folder/'failure.json',dict(exception=probe.nd.exception_evidence(exc)))
        probe.save(folder/'stop.json',dict(reason='infrastructure_or_client_failure',reserved_tokens=reserved,automatically_retried_requests=0))
        log.stage('failure_diagnostics')
        probe.nd.NetworkDiagnostics(folder,log,dict(provider='vertexai',location=spec['location']),runner=probe.bounded_process,
                                    resolver=probe.nd.socket.getaddrinfo).inspect(exc,stage='capacity_test',attempt=1)
        log.stage('finished');return 1
    finally:restore()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--rates',nargs='+',type=float,default=[3,5,10,20,30,60])
    parser.add_argument('--seconds-per-rate',type=float,default=60)
    parser.add_argument('--max-requests',type=int,default=150)
    parser.add_argument('--max-tokens',type=int,default=6000)
    parser.add_argument('--max-output-tokens',type=int,default=16)
    parser.add_argument('--timeout',type=float,default=30)
    parser.add_argument('--model',default=None)
    parser.add_argument('--input-usd-per-million',type=float,default=None)
    parser.add_argument('--output-usd-per-million',type=float,default=None)
    parser.add_argument('--output',type=Path,default=Path('C:/01_agents/vertex_capacity'))
    parser.add_argument('--confirm-live',action='store_true',help='One explicit authorization for this bounded schedule of billable generations.')
    parser.add_argument('--dry-run',action='store_true',help='Save the plan; no ADC, network, model or child process.')
    args=parser.parse_args(argv)
    if args.worker:return worker(json.loads(args.worker.read_text(encoding='utf-8')))
    if not all(math.isfinite(r) and 1<=r<=60 for r in args.rates) or len(args.rates)>6 or args.rates!=sorted(set(args.rates)):
        parser.error('Use 1-6 increasing, unique rates between 1 and 60 RPM.')
    if not 1<=args.seconds_per_rate<=600 or not 1<=args.max_requests<=1000 or not 1<=args.max_tokens<=1000000 or not 1<=args.max_output_tokens<=128 or not 1<=args.timeout<=120:
        parser.error('Bounds: seconds/rate 1-600, requests 1-1000, tokens 1-1000000, output tokens 1-128, timeout 1-120.')
    if any(v is not None and (not math.isfinite(v) or v<0) for v in (args.input_usd_per_million,args.output_usd_per_million)):
        parser.error('Optional prices must be finite and nonnegative.')
    if not args.dry_run and not args.confirm_live:
        parser.error('No live requests submitted. Review --dry-run, then add --confirm-live once to authorize the bounded schedule.')
    if not args.dry_run and (Config.get_llm_provider()!='vertexai' or not Config.get_google_cloud_project()):
        parser.error('Use WORK existing Vertex/ADC configuration; no API-key fallback or auth changes.')
    folder=args.output.resolve()/datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f');log=probe.Log(folder)
    spec=dict(folder=str(folder/'worker'),backend='rate_test',project=Config.get_google_cloud_project(),location=Config.get_google_cloud_location(),
        model=args.model or Config.get_gemini_model(),rates=args.rates,seconds_per_rate=args.seconds_per_rate,
        max_requests=args.max_requests,max_tokens=args.max_tokens,max_output_tokens=args.max_output_tokens,timeout=args.timeout,
        interval=60/min(args.rates),automatic_retries=0,peak_concurrent_generations=1,live_confirmed=args.confirm_live)
    probe.save(folder/'plan.json',dict(**spec,dry_run=args.dry_run,pricing_input=args.input_usd_per_million,pricing_output=args.output_usd_per_million))
    print(f'Capacity sample: {args.rates} RPM; at most {args.max_requests} generations and {args.max_tokens} reserved tokens. Evidence: {folder}',flush=True)
    if args.dry_run:return 0
    job=probe.run_job(spec,log,worker_script=Path(__file__).resolve())
    rows=job['results'];fields=sorted({key for row in rows for key in row})
    with (folder/'requests.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)
    stages=json.loads((folder/'worker/stages.json').read_text(encoding='utf-8')) if (folder/'worker/stages.json').exists() else []
    successful=[r for r in rows if r.get('ok')];latencies=[r['seconds'] for r in successful]
    known_cost=bool(rows) and args.input_usd_per_million is not None and args.output_usd_per_million is not None and all(r.get('input_tokens') is not None and r.get('output_tokens') is not None for r in rows)
    estimated=sum(r['input_tokens']*args.input_usd_per_million+(r['output_tokens']+(r.get('thought_tokens') or 0))*args.output_usd_per_million for r in rows)/1000000 if known_cost else None
    summary=dict(successful_requests=len(successful),failed_requests=max(sum(not r.get('ok') for r in rows),job.get('logical_model_requests_started',0)-len(successful)),http_429=sum(r.get('http_status')==429 for r in rows),
        stages=stages,median_latency_seconds=statistics.median(latencies) if latencies else None,
        p95_latency_seconds=sorted(latencies)[math.ceil(.95*len(latencies))-1] if latencies else None,
        estimated_cost_usd=estimated,cost_scope='User-supplied rates only; excludes unknown failed-request billing, discounts and caching adjustments.',
        retry_backoff_requirements='No retries were attempted; 429 stops escalation. Use bounded exponential backoff in production.',
        guarantee='None: short sequential samples do not establish sustained, hourly/daily or concurrent capacity.',job=job)
    probe.save(folder/'summary.json',summary)
    (folder/'SUMMARY.md').write_text('# Vertex capacity sample\n\n'+json.dumps(probe.nd.redact({k:v for k,v in summary.items() if k!='job'}),indent=2)+'\n',encoding='utf-8')
    print(f'Done: {len(successful)} successful; {summary["http_429"]} HTTP 429. Read {folder/"SUMMARY.md"}',flush=True)
    return 1 if job['exit_code'] else 0


if __name__=='__main__':raise SystemExit(main())
