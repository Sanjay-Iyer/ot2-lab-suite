"""Read-only audit of saved ablation timing and usage; no model/simulator calls."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
import statistics


def percentile(values, fraction):
    values=sorted(values)
    if not values:return None
    h=(len(values)-1)*fraction;lo=math.floor(h);hi=math.ceil(h)
    return values[lo]+(values[hi]-values[lo])*(h-lo)


def describe(values):
    values=[v for v in values if isinstance(v,(int,float)) and not isinstance(v,bool)]
    return dict(n=len(values),mean=statistics.mean(values) if values else None,
        median=statistics.median(values) if values else None,sd=statistics.stdev(values) if len(values)>1 else None,
        q1=percentile(values,.25),q3=percentile(values,.75),p95=percentile(values,.95),
        iqr=percentile(values,.75)-percentile(values,.25) if values else None,min=min(values) if values else None,
        max=max(values) if values else None,sum=sum(values) if values else None)


def load_events(path):
    return [dict(json.loads(line),source=path.as_posix(),source_line=i) for i,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1) if line.strip()]


def audit(collection):
    manifest=json.loads((collection/'experiment_manifest.json').read_text(encoding='utf-8'))
    startup=json.loads((collection/'startup/initialization_report.json').read_text(encoding='utf-8'))
    sessions=[];responses=[];requests=[];tools=[];event_types=Counter();broker=defaultdict(list)
    for e in load_events(collection/'startup/broker/events.jsonl'):
        if e['type']=='broker_response':broker[e['session_id_origin']].append(e)
    for path in sorted(collection.glob('experiment_*/*/trial_*/*/results.json')):
        result=json.loads(path.read_text(encoding='utf-8'));result['_source']=path.relative_to(collection).as_posix()
        result['_experiment']=path.parts[-5].replace('experiment_','');sessions.append(result)
        index=0
        for e in load_events(path.with_name('events.jsonl')):
            e.update(experiment=result['_experiment'],condition=result['condition'],part=result['part'])
            event_types[e['type']]+=1
            if e['type']=='model_response':
                parent=broker[e['session_id']][index];index+=1
                e['broker_seconds']=parent['seconds'];e['ipc_and_client_processing_seconds']=e['seconds']-parent['seconds']
                responses.append(e)
            if e['type']=='model_request':requests.append(e)
            if e['type']=='tool_result':tools.append(e)
    requests.sort(key=lambda e:datetime.fromisoformat(e['timestamp']))
    start_probe=startup.get('last_probe_request_epoch')
    counterfactuals=[]
    for spacing in (0,2,5,25,60):
        previous=start_probe;extra=0.;positive=0;within=0.;between=0.;last_session=None
        for event in requests:
            current=datetime.fromisoformat(event['timestamp']).timestamp()
            addition=max(0.,spacing-(current-previous)) if previous is not None else 0.
            if addition>0:positive+=1
            if last_session is not None and event['session_id']==last_session:within+=addition
            else:between+=addition
            extra+=addition;previous=current;last_session=event['session_id']
        counterfactuals.append(dict(minimum_start_spacing_seconds=spacing,inserted_wait_seconds=extra,
            affected_gaps=positive,within_session_wait_seconds=within,session_boundary_and_startup_wait_seconds=between,
            estimated_manifest_wall_seconds=manifest['total_runtime_seconds']+extra,
            formula='sum(max(0, interval - observed_start_to_start_gap)); first gap uses saved startup probe start',
            assumptions='Same request sequence, model/tool/evaluator durations and ordering; added waits shift all downstream events; no changes to responses, contention, caching or stochastic decisions. Not a measured historical runtime.'))
    metrics={k:describe([s['metrics'].get(k) for s in sessions]) for k in (
        'returned_model_turns','provider_api_requests','api_retries','initialization_retries','retry_wait_seconds',
        'request_pacing_seconds','network_diagnostics_seconds','model_invocation_seconds','model_initialization_seconds',
        'session_setup_seconds','bootstrap_import_seconds','total_agent_loop_seconds','input_tokens','output_tokens',
        'reasoning_tokens','total_tokens','cached_tokens','uncached_tokens')}
    conditions={}
    for condition in sorted({s['condition'] for s in sessions}):
        conditions[condition]={}
        for part in (1,2):
            subset=[s for s in sessions if s['condition']==condition and s['part']==part]
            conditions[condition][str(part)]=dict(n=len(subset),metrics={k:describe([s['metrics'].get(k) for s in subset]) for k in (
                'returned_model_turns','tool_calls','input_tokens','output_tokens','reasoning_tokens','total_tokens',
                'model_invocation_seconds','total_agent_loop_seconds','bootstrap_import_seconds','model_initialization_seconds')},
                worker_seconds=describe([s.get('worker_process_seconds') for s in subset]),
                evaluator_seconds=describe([s['evaluation'].get('execution_seconds') for s in subset]))
    by_tool=defaultdict(list)
    for s in sessions:
        for t in s['metrics']['individual_tool_seconds']:by_tool[t['name']].append(t['seconds'])
    tool_totals={k:describe(v) for k,v in by_tool.items()}
    worker_total=sum(s['worker_process_seconds'] for s in sessions)
    loop_total=sum(s['metrics']['total_agent_loop_seconds'] for s in sessions)
    invoke_total=sum(s['metrics']['model_invocation_seconds'] for s in sessions)
    tool_total=sum(v['sum'] for v in tool_totals.values())
    evaluation_total=sum(s['evaluation']['execution_seconds'] for s in sessions)
    additive=dict(initialization_seconds=startup['total_seconds'],model_invocation_seconds=invoke_total,
        tool_execution_seconds=tool_total,other_agent_loop_seconds=loop_total-invoke_total-tool_total,
        worker_outside_agent_loop_seconds=worker_total-loop_total,evaluator_seconds=evaluation_total,
        controller_and_reporting_residual_seconds=manifest['total_runtime_seconds']-startup['total_seconds']-worker_total-evaluation_total)
    reconciliations=[]
    for e in responses:
        u=e['usage'];vals=[u.get(k) for k in ('input_tokens','output_tokens','reasoning_tokens','total_tokens')]
        residual=vals[3]-sum(vals[:3]) if all(isinstance(v,(int,float)) for v in vals) else None
        reconciliations.append(residual)
    warnings=[]
    for path in collection.rglob('*'):
        if path.is_file() and path.suffix in ('.log','.txt','.md') and 'provenance' not in path.relative_to(collection).parts:
            for n,line in enumerate(path.read_text(encoding='utf-8',errors='replace').splitlines(),1):
                if any(marker in line.lower() for marker in ('langchaindeprecationwarning','unexpected argument','request_timeout is not','transferred to model_kwargs')):
                    warnings.append(dict(source=path.relative_to(collection).as_posix(),line=n,text=line))
    parent_durations=[e['broker_seconds'] for e in responses]
    return dict(input=str(collection),run_id=manifest['run_id'],recorded_start=manifest['started_at'],recorded_finish=manifest['finished_at'],
        manifest_wall_seconds=manifest['total_runtime_seconds'],timestamp_wall_seconds=(datetime.fromisoformat(manifest['finished_at'])-datetime.fromisoformat(manifest['started_at'])).total_seconds(),
        bootstrap_import_outside_manifest_seconds=manifest['runtime']['bootstrap_import_seconds'],
        full_process_wall_time='Unavailable: manifest timer excludes entry imports and other unmeasured pre-manifest preparation.',
        sessions=len(sessions),distinct_session_ids=len({s['session_id'] for s in sessions}),distinct_agent_pids=len({s['pid'] for s in sessions}),
        shared_client_ids=dict(Counter(s.get('shared_client_id') for s in sessions)),worker_exit_codes=dict(Counter(str(s['worker_exit_code']) for s in sessions)),
        requests=len(requests),responses=len(responses),event_counts=dict(event_types),
        per_response_latency_seconds=describe([e['seconds'] for e in responses]),parent_model_latency_seconds=describe(parent_durations),
        ipc_and_client_overhead_seconds=describe([e['ipc_and_client_processing_seconds'] for e in responses]),
        response_source_records=[dict(source=e['source'],line=e['source_line'],event_id=e['event_id'],seconds=e['seconds']) for e in responses],
        token_metrics=metrics,token_reconciliation=dict(n=len(reconciliations),n_reconciled=sum(v==0 for v in reconciliations),
            missing=sum(v is None for v in reconciliations),nonzero=sum(v is not None and v!=0 for v in reconciliations),
            formula='total = input + candidate output + thought tokens; absent tool-use prompt counts are not fabricated measured zero',
            cached_tokens='Subset of input; do not add to total.',startup_tokens='Excluded from experimental totals; one startup probe separately logged.'),
        conditions=conditions,tool_timings=tool_totals,startup=startup,additive_runtime_breakdown=additive,
        additive_reconciliation_error=sum(additive.values())-manifest['total_runtime_seconds'],
        worker_seconds=worker_total,agent_loop_seconds=loop_total,evaluator_seconds=evaluation_total,
        counterfactuals=counterfactuals,saved_warning_text=warnings,
        warning_interpretation='Actual deprecation/unexpected-request_timeout warning text is absent from saved artifacts; terminal-only claims remain user-reported. Proxy timeout=180 is not proof of the parent SDK effective deadline.',
        available_http_status_codes=dict(Counter(str(e.get('http_status')) for e in responses)),
        metric_overlap='session_setup, model/proxy initialization, individual tools and model time overlap agent_loop; bootstrap is part of worker residual; final reporting/retrospective analysis overlap controller residual. Do not add overlapping metrics.',
        limitations=['One ordered batch; heterogeneous A-F tasks, not six independent repeat trials.',
            'Fewer calls/tokens for failed or abstaining sessions do not demonstrate superior task-completion efficiency.',
            'No pre-optimization full batch was measured; source and timings support cost avoidance, not a causal speedup estimate.',
            'No observed 429 or transport failure does not establish unlimited throughput or future reliability.',
            'Inference between model-stage SDK duration and provider-only latency is limited: parent duration includes formatting/SDK/auth and broker logging.'])


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();collection=args.input.resolve()
    if not (collection/'experiment_manifest.json').exists():
        candidates=list(collection.rglob('experiment_manifest.json'))
        if len(candidates)!=1:raise ValueError('Expected exactly one study manifest')
        collection=candidates[0].parent
    args.output.mkdir(parents=True,exist_ok=True)
    data=audit(collection)
    (args.output/'performance_audit.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:data[k] for k in ('sessions','requests','manifest_wall_seconds','per_response_latency_seconds','additive_runtime_breakdown','counterfactuals')},indent=2))


if __name__=='__main__':main()
