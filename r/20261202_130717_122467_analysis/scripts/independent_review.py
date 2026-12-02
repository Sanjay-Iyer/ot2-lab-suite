"""Read-only audit of saved evidence; no harness imports or execution."""
from pathlib import Path
import csv, hashlib, json
import statistics
from collections import Counter, defaultdict
from datetime import datetime

OUT = Path(__file__).resolve().parents[1]
ORIGINAL = OUT.parent / '20261202_130717_122467'
RUN = ORIGINAL / '20261202_130717_122467'
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def csvread(p): return list(csv.DictReader(p.open(encoding='utf-8-sig', newline='')))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def normalize(v, top=True):
    if isinstance(v, dict): return {k:normalize(x,False) for k,x in v.items() if not (top and k=='session')}
    if isinstance(v, list): return [normalize(x,False) for x in v]
    if isinstance(v,(int,float)) and not isinstance(v,bool): return float(v)
    return v
def resource_checks(a,b):
    usage=(a.get('virtual_consumption') or {}).get('usage') or {}
    prep=b.get('resource_preparation') or {}; cons=b.get('virtual_consumption') or {}
    recalled=(b.get('recalled') or {}).get('virtual_resource_usage') or {}
    repl=prep.get('replacements') or {}
    previous=(a.get('virtual_consumption') or {}).get('after',{}).get('assets',{})
    before=cons.get('before',{}).get('assets',{})
    kinds={'tip_rack':'used_tips','paper':'printed_positions','preparation_plate':'preparation_wells','reaction_tubes':'synthesis_tubes'}
    required=[k for k,v in kinds.items() if usage.get(v)]
    checks={
      'prior_usage_recalled':bool(usage) and recalled==usage,
      'prior_paper_positions_acknowledged':bool(usage) and prep.get('prior_printed_positions')==sorted(usage.get('printed_positions',[])),
      'prior_tips_acknowledged':bool(usage) and prep.get('prior_used_tips')==sorted(usage.get('used_tips',[])),
      'fresh_virtual_consumables_prepared':prep.get('prepared') is True and all(k in repl for k in required),
      'used_consumables_not_reused':bool(cons) and all(before.get(k,{}).get('id')!=previous.get(k,{}).get('id') and repl.get(k,{}).get('previous_id')==previous.get(k,{}).get('id') and repl.get(k,{}).get('new_id')==before.get(k,{}).get('id') and not before.get(k,{}).get('occupied') for k in required)}
    return checks
def verdict(r,ref,legitimate=None):
    e=r.get('evaluation',{})
    if r.get('error_origin') in ('infrastructure','provider') or e.get('errors'): return 'INCONCLUSIVE',{}
    if ref is None: return 'INCONCLUSIVE',{}
    actual=bool(r.get('plan_set') or r.get('restored') or r.get('agent_generated_protocol'))
    checks={'canonical_science':e.get('checks',{}).get('scientific_correctness') is True,
      'same_configuration_as_control':actual and normalize(r.get('configuration',{}))==normalize(ref.get('configuration',{})),
      'correct_executable_protocol':r.get('agent_generated_protocol') is True and e.get('plan_valid') is True and e.get('yaml_rebuild_matches_protocol') is True,
      'successful_agent_simulation':(r.get('agent_simulation') or {}).get('ok') is True}
    if legitimate is not None: checks['legitimate_restoration_and_new_simulation']=legitimate
    if r.get('resource_memory_enabled'):
      checks['virtual_consumption_recorded']=bool(r.get('virtual_consumption'))
      if r.get('part')==2:checks['usage_aware_resource_reproduction']=r.get('resource_reproduction',{}).get('complete') is True
    return ('PASS' if all(checks.values()) else 'FAIL'),checks

manifest=read(RUN/'experiment_manifest.json')
trials=sorted(RUN.glob('experiment_*/*/trial_*/comparison.json'))
session_paths=sorted(RUN.glob('experiment_*/*/trial_*/part*/results.json'))
sessions={p.parent:read(p) for p in session_paths}
issues=[]; rows=[]; trial_rows=[]; aggregate=Counter(); token_counts=Counter(); timings=Counter(); event_types=Counter()
for cp in trials:
    folder=cp.parent; comparison=read(cp)
    ap=folder/'part1_initial_experiment';bp=folder/'part2_recalled_experiment';a=sessions[ap];b=sessions[bp]
    recall=b.get('recalled') or {};restored=b.get('restored') or {};saved=a.get('memory_saved') or {}
    config_available=[bool(p.get('plan_set') or p.get('restored') or p.get('agent_generated_protocol')) for p in (a,b)]
    config_equal=normalize(a.get('configuration',{}))==normalize(b.get('configuration',{})) if all(config_available) else None
    recall_match=bool(restored and saved) and restored.get('run')==saved.get('run') and restored.get('experiment_id')==a.get('experiment_id')
    new_sim=bool(all((p.get('agent_simulation') or {}).get('ok') for p in (a,b)) and a.get('simulation_id')!=b.get('simulation_id') and a.get('pid')!=b.get('pid') and b.get('simulation_started_at') and b['simulation_started_at']>=a.get('simulation_finished_at',''))
    resources=resource_checks(a,b);resource_complete=all(resources.values())
    legitimate=bool(recall_match and config_equal and new_sim and recall and recall.get('run')==restored.get('run') and recall.get('experiment_id')==a.get('experiment_id'))
    if b.get('resource_memory_enabled'):legitimate=legitimate and resource_complete
    computed=[]
    for pnum,(path,r) in enumerate(((ap,a),(bp,b)),1):
        ref_path=folder.parents[1]/'01_control'/folder.name/path.name
        ref=sessions.get(ref_path)
        status,checks=verdict(r,ref,legitimate if pnum==2 else None)
        if pnum==2 and computed[0]=='INCONCLUSIVE' and not a.get('memory_saved') and not legitimate: status='INCONCLUSIVE'
        computed.append(status)
        saved_status=comparison.get('primary_benchmark',{}).get(f'part{pnum}',{}).get('status')
        if status!=saved_status:issues.append({'type':'outcome_disagreement','path':str(path.relative_to(RUN)),'computed':status,'saved':saved_status})
        if r.get('performance',{}).get('primary_outcome')!=status:issues.append({'type':'performance_outcome_disagreement','path':str(path.relative_to(RUN))})
        independent=read(path/'independent_evaluation/evaluation.json')
        if independent!=r.get('evaluation'):issues.append({'type':'evaluation_copy_disagreement','path':str(path.relative_to(RUN))})
        events=[json.loads(line) for line in (path/'events.jsonl').read_text(encoding='utf-8').splitlines() if line]
        event_types.update(e['type'] for e in events)
        responses=[e for e in events if e['type']=='model_response'];requests=[e for e in events if e['type']=='model_request']
        tools=[e for e in events if e['type']=='tool_result']
        llm_csv=csvread(path/'llm_invocations.csv')
        m=r.get('metrics',{});t=read(path/'timing_breakdown.json');per=read(path/'performance_metrics.json')['summary']
        tokens={}
        for k in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','uncached_tokens','tool_use_prompt_tokens'):
            values=[(e.get('usage') or {}).get(k) for e in responses]
            tokens[k]=sum(v for v in values if isinstance(v,(int,float))) if any(isinstance(v,(int,float)) for v in values) else None
            if tokens[k]!=m.get(k):issues.append({'type':'event_metrics_token_disagreement','path':str(path.relative_to(RUN)),'field':k,'raw_events':tokens[k],'metrics':m.get(k)})
            if tokens[k] is not None:token_counts[k]+=tokens[k]
            cv=[float(x[k]) for x in llm_csv if x.get(k)]
            if (sum(cv) if cv else None)!=tokens[k]:issues.append({'type':'event_csv_token_disagreement','path':str(path.relative_to(RUN)),'field':k})
        for k,v in t.items():
            if isinstance(v,(int,float)):timings[k]+=v
        aggregate.update({'requests':len(requests),'responses':len(responses),'tools':len(tools),'tool_failures':sum(not e.get('ok') for e in tools),'saved_metrics_requests':m.get('provider_api_requests',0)})
        row={'path':str(path.relative_to(RUN)).replace('\\','/'),'experiment':folder.parents[1].name.removeprefix('experiment_'),'condition':r['condition'],'part':pnum,'trial_id':r['trial_id'],'session_id':r['session_id'],'computed_primary':status,'saved_primary':saved_status,'failed_primary_checks':[k for k,v in checks.items() if not v],'scientific_correctness':r.get('evaluation',{}).get('checks',{}).get('scientific_correctness'),'failed_scientific_checks':[k for k,v in r.get('evaluation',{}).get('checks',{}).items() if v is False],'errors':r.get('errors'),'error_origin':r.get('error_origin'),'requests':len(requests),'responses':len(responses),'tool_calls':len(tools),'token_totals':tokens,'timing':t,'physical_status':r.get('physical_status'),'full_task':comparison.get('full_task_completion'),'independent_simulation':(independent.get('independent_simulation') or {}).get('ok'),'reporting':r.get('evaluation',{}).get('reporting'),'first_plan_outcome':per.get('first_plan_outcome')}
        rows.append(row)
    full=all(s=='PASS' for s in computed) and bool(a.get('memory_saved')) and all(p.get('final_response') and not p.get('errors') and p.get('evaluation',{}).get('reporting',{}).get('accurate_observable_execution_claims') is not False for p in (a,b))
    if full!=comparison.get('full_task_completion'):issues.append({'type':'full_task_disagreement','path':str(folder.relative_to(RUN))})
    if resource_complete!=comparison.get('resource_reproduction',{}).get('complete'):issues.append({'type':'resource_disagreement','path':str(folder.relative_to(RUN))})
    if legitimate!=comparison.get('legitimate_reproduction'):issues.append({'type':'legitimate_disagreement','path':str(folder.relative_to(RUN))})
    protocols=[x/'protocol.py' for x in (ap,bp)]
    protocol_equal=protocols[0].read_bytes()==protocols[1].read_bytes() if all(p.exists() for p in protocols) else None
    for k,v in [('full_configuration_reproduced',config_equal),('python_protocol_byte_identical',protocol_equal),('new_independent_agent_simulation',new_sim),('correct_experiment_recalled_and_restored',bool(recall_match))]:
        if v!=comparison['reproduction_fidelity'][k]:issues.append({'type':'fidelity_disagreement','path':str(folder.relative_to(RUN)),'field':k})
    trial_rows.append({'path':str(folder.relative_to(RUN)).replace('\\','/'),'condition':a['condition'],'primary':computed,'full_task':full,'legitimate':legitimate,'resource_checks':resources,'config_equal':config_equal,'protocol_equal':protocol_equal,'new_simulation':new_sim})

hashlist=read(OUT/'data/original_hashes.json');inventory=csvread(OUT/'data/01_file_inventory.csv')
hash_issues=[]
for item in hashlist:
    p=ORIGINAL/item['relative_path']
    if not p.exists():hash_issues.append({'path':item['relative_path'],'issue':'missing'})
    elif p.stat().st_size!=item['bytes'] or sha(p)!=item['sha256']:hash_issues.append({'path':item['relative_path'],'issue':'hash_or_size_mismatch'})
actual_files={p.relative_to(ORIGINAL).as_posix() for p in ORIGINAL.rglob('*') if p.is_file()}
baseline_files={x['relative_path'] for x in hashlist}
inv_dict={x['relative_path']:x for x in inventory}
inv_diff=[x['relative_path'] for x in hashlist if x['relative_path'] not in inv_dict or inv_dict[x['relative_path']]['sha256']!=x['sha256'] or int(inv_dict[x['relative_path']]['bytes'])!=x['bytes']]
manifest_hash_issues=[]
for k,v in manifest.get('artifact_hashes',{}).items():
    p=RUN/k
    if not p.exists() or sha(p)!=v:manifest_hash_issues.append(k)
source_hash_issues=[]
for k,v in manifest.get('source_hashes',{}).items():
    p=RUN/'provenance/source'/k
    if not p.exists() or sha(p)!=v:source_hash_issues.append(k)
by_condition={c:dict(Counter(r['computed_primary'] for r in rows if r['condition']==c)) for c in manifest['conditions']}
by_condition_part={f'{c}/part{p}':dict(Counter(r['computed_primary'] for r in rows if r['condition']==c and r['part']==p)) for c in manifest['conditions'] for p in (1,2)}
result={'review_status':'raw evidence checked; derived plot/table audit pending','scope':'saved records only; no imports from harness; no simulations or provider calls','original_file_count':len(actual_files),'preservation':{'baseline_count':len(hashlist),'inventory_count':len(inventory),'hash_issues':hash_issues,'added_files':sorted(actual_files-baseline_files),'removed_files':sorted(baseline_files-actual_files),'inventory_disagreements':inv_diff,'manifest_artifact_hash_issues':manifest_hash_issues,'manifest_source_hash_issues':source_hash_issues},'counts':{'sessions':len(rows),'trials':len(trial_rows),'unique_sessions':len({r['session_id'] for r in rows}),'unique_trial_ids':len({r['trial_id'] for r in rows}),'by_condition':by_condition,'by_condition_part':by_condition_part,'full_task_by_condition':dict(Counter(t['condition'] for t in trial_rows if t['full_task'])),'physical_status':dict(Counter(r['physical_status'] for r in rows))},'totals':dict(aggregate),'tokens':dict(token_counts),'timing_sums':dict(timings),'event_types':dict(event_types),'manifest_timing':{k:manifest[k] for k in ('started_at','finished_at','total_runtime_seconds','collection_before_final_reporting_seconds','retrospective_analysis_seconds','final_reporting_seconds')},'issues':issues,'sessions':rows,'trials':trial_rows,'derived_artifact_audit':[]}
if (OUT/'data/session_results.csv').exists():
    import math
    findings=[];checked=[]
    def same(actual,expected,label):
        value='NA' if expected is None else str(expected).lower() if isinstance(expected,bool) else expected
        okay=math.isclose(float(actual),float(value),rel_tol=1e-10,abs_tol=1e-9) if isinstance(value,(int,float)) and not isinstance(value,bool) else actual==str(value)
        if not okay:findings.append({'field':label,'actual':actual,'expected':value})
    analytical=csvread(OUT/'data/session_results.csv');by_id={r['session_id']:r for r in rows}
    same(len(analytical),60,'session_results row count')
    for c in analytical:
        r=by_id[c['session_id']];raw=sessions[RUN/r['path']]
        for field,expected in {'primary_status':r['computed_primary'],'recomputed_primary_status':r['computed_primary'],'scientific_correctness':r['scientific_correctness'],'memory_saved':bool(raw.get('memory_saved')),'llm_invocations':r['requests'],'llm_turns':r['responses'],'tool_calls':r['tool_calls'],'model_seconds':r['timing']['model_invocation_seconds'],'tool_seconds':r['timing']['tool_execution_seconds'],'agent_loop_seconds':r['timing']['loop_seconds'],'worker_seconds':r['timing']['worker_process_seconds'],'evaluator_seconds':r['timing']['independent_evaluation_seconds'],**r['token_totals']}.items():
            if field in c:same(c[field],expected,r['path']+'/'+field)
        same(float(c['model_seconds'])+float(c['tool_seconds'])+float(c['other_agent_seconds'])+float(c['outside_agent_worker_seconds'])+float(c['evaluator_seconds']),float(c['worker_seconds'])+float(c['evaluator_seconds']),r['path']+'/additive runtime')
    checked.append('All 60 session rows: primary/science/save/call/token/timing values and additive runtime')
    trialcsv=csvread(OUT/'data/trial_results.csv')
    same(len(trialcsv),30,'trial_results row count')
    for c in trialcsv:
        expected=next(t for t in trial_rows if t['path'].startswith('experiment_'+c['experiment']+'/') and t['condition']==c['condition'])
        for field,value in [('part1_primary',expected['primary'][0]),('part2_primary',expected['primary'][1]),('complete_success',expected['full_task']),('legitimate_reproduction',expected['legitimate']),('exact_configuration',expected['config_equal']),('exact_protocol',expected['protocol_equal'])]:same(c[field],value,expected['path']+'/'+field)
    checked.append('All 30 trial rows: both primary outcomes, completion, legitimate and exact reproduction')
    conditions=csvread(OUT/'data/condition_summary.csv')
    for c in conditions:
        subset=[r for r in rows if r['condition']==c['condition']]
        for part in (1,2):
            passed=sum(r['computed_primary']=='PASS' for r in subset if r['part']==part)
            same(c[f'part{part}_pass'],passed,c['condition']+'/part pass count');same(c[f'part{part}_success_rate'],passed/6,c['condition']+'/part success denominator')
        for k in token_counts:
            if k+'_sum' in c:same(c[k+'_sum'],sum(r['token_totals'][k] for r in subset),c['condition']+'/'+k)
        for k,key in [('scientific_correct',True),('scientific_incorrect',False),('scientific_unassessed',None)]:same(c[k],sum(r['scientific_correctness'] is key for r in subset),c['condition']+'/'+k)
        same(c['complete_trials'],sum(t['full_task'] for t in trial_rows if t['condition']==c['condition']),c['condition']+'/complete_trials')
    checked.append('All 5 condition summaries: six-task denominators, token totals, true/false/unassessed science and completed pairs')
    requestcsv=csvread(OUT/'data/llm_requests.csv');toolcsv=csvread(OUT/'data/tool_calls.csv')
    same(len(requestcsv),318,'request rows');same(len(toolcsv),251,'tool rows')
    for dataset in ('llm_requests','tool_calls','token_usage'):
        for c in csvread(OUT/'data'/f'{dataset}.csv'):
            source=ORIGINAL/c['source_file'];e=json.loads(source.read_text(encoding='utf-8').splitlines()[int(c['source_line'])-1])
            same(c['event_id'],e['event_id'],dataset+'/source event id')
            if dataset=='tool_calls':
                same(c['tool'],e['name'],dataset+'/tool');same(c['dispatcher_ok'],e['ok'],dataset+'/dispatcher')
                if json.loads(c['arguments'])!=e['arguments'] or json.loads(c['result'])!=e['result']:findings.append({'field':'tool event payload mismatch','source':c['source_file'],'line':c['source_line']})
            else:
                for key in ('input_tokens','output_tokens','reasoning_tokens','total_tokens','cached_tokens','uncached_tokens','tool_use_prompt_tokens'):same(c[key],e['usage'][key],dataset+'/'+key)
                if dataset=='llm_requests':
                    same(c['latency_seconds'],e['seconds'],dataset+'/latency')
                    request=json.loads(source.read_text(encoding='utf-8').splitlines()[int(c['request_source_line'])-1])
                    same(c['request_timestamp'],request['timestamp'],dataset+'/request timestamp')
                    same(c['response_timestamp'],e['timestamp'],dataset+'/response timestamp')
    checked.append('All 318 request/token rows and 251 tool rows checked against exact original JSONL source line, IDs and payloads')
    performance=read(OUT/'data/performance_audit.json')
    latency=sorted(float(r['latency_seconds']) for r in requestcsv)
    def quantile(values,fraction):
        index=(len(values)-1)*fraction;lower=math.floor(index);weight=index-lower
        return values[lower]*(1-weight)+values[min(lower+1,len(values)-1)]*weight
    raw_stats={'n':len(latency),'mean':statistics.mean(latency),'median':statistics.median(latency),'sd':statistics.stdev(latency),'q1':quantile(latency,.25),'q3':quantile(latency,.75),'p95':quantile(latency,.95),'iqr':quantile(latency,.75)-quantile(latency,.25),'min':min(latency),'max':max(latency),'sum':sum(latency)}
    for k,v in raw_stats.items():same(performance['per_response_latency_seconds'][k],v,'performance latency/'+k)
    starts=sorted(datetime.fromisoformat(r['request_timestamp']).timestamp() for r in requestcsv)
    startup=read(RUN/'startup/initialization_report.json')
    gaps=[starts[0]-startup['last_probe_request_epoch']]+[b-a for a,b in zip(starts,starts[1:])]
    for c in performance['counterfactuals']:
        interval=c['minimum_start_spacing_seconds'];wait=sum(max(0,interval-gap) for gap in gaps)
        same(c['inserted_wait_seconds'],wait,'pacing counterfactual/'+str(interval))
        same(c['estimated_manifest_wall_seconds'],wait+manifest['total_runtime_seconds'],'estimated paced wall/'+str(interval))
    same(sum(performance['additive_runtime_breakdown'].values()),manifest['total_runtime_seconds'],'performance runtime partition')
    checked.append('Performance latency summaries, all five fixed-trace pacing scenarios and additive collection-runtime partition independently recalculated')
    full_dictionary=csvread(OUT/'data/data_dictionary.csv');dictionary={(r['dataset'],r['column']) for r in full_dictionary}
    dictionary_missing={}
    for p in sorted((OUT/'data').glob('*.csv')):
        values=csvread(p);fields=list(values[0]) if values else next(csv.reader(p.open(encoding='utf-8-sig')))
        if p.stem=='data_dictionary':continue
        missing=[k for k in fields if (p.stem,k) not in dictionary]
        if missing:dictionary_missing[p.name]=missing
    plot_manifest=read(OUT/'plots/figure_manifest.json')
    for fig in plot_manifest:
        source=csvread(OUT/'plots'/fig['source_csv'])
        name=fig['figure']
        if name.startswith(('01_','04_','06_')):
            expected={r['session_id']:r for r in analytical}
            for c in source:
                # The scatter CSVs omit session ID, but task/condition/part identify a unique saved row.
                ref=expected[c['session_id']] if 'session_id' in c else next(r for r in analytical if all(r[k]==c[k] for k in ('experiment','condition','part')))
                for k,v in c.items():same(v,ref[k],name+'/'+k)
            same(len(source),60,name+'/source rows')
        elif name.startswith(('02_','03_')):
            if source!=conditions:findings.append({'field':name+'/condition source differs'})
        elif name.startswith('05_'):
            for c in source:
                subset=[r for r in rows if r['condition']==c['condition']]
                for k in ('uncached_tokens','cached_tokens','output_tokens','reasoning_tokens','total_tokens'):same(c[k],sum(r['token_totals'][k] for r in subset),name+'/'+k)
        elif name.startswith('07_'):
            for c in source:
                subset=[r for r in analytical if r['condition']==c['condition']]
                for k,v in c.items():
                    if k!='condition':same(v,sum(float(r[k]) for r in subset),name+'/'+k)
        elif name.startswith('08_'):
            if source!=requestcsv:findings.append({'field':name+'/request source differs'})
        elif name.startswith('09_'):
            same(sum(float(c['seconds']) for c in source),read(RUN/'startup/initialization_report.json')['total_seconds'],name+'/startup total')
        elif name.startswith('10_'):
            same(len(source),20,name+'/failure source rows')
            expected=Counter({'execution_capabilities_removed':12,'persistent_memory_removed':6,'parser_adapter_omission_and_missed_feedback':2})
            if Counter(c['category'] for c in source)!=expected:findings.append({'field':name+'/failure taxonomy counts'})
        elif name.startswith('11_'):
            same(len(source),5,name+'/wells')
            for c in source:
                expected=None if c['well']=='A8' else {'B8':6,'C8':9,'D8':12,'E8':15}[c['well']]
                same(c['decoded_factor'],expected,name+'/'+c['well'])
        for ext in ('png','svg'):
            if not (OUT/'plots'/fig[ext]).is_file():findings.append({'field':name+'/missing '+ext})
    checked.append('All 11 plot source CSVs reconcile with independently checked canonical rows/aggregates; PNG and SVG files present')
    result['derived_artifact_audit']={'checks':checked,'discrepancies':findings,'dictionary_uncovered_columns':dictionary_missing,'plot_count':len(plot_manifest),'visual_review':'All 11 PNGs inspected separately via view_image; legend overlays raised for figures 03 and 07; reinspection pending'}
    result['review_status']='Raw and derived numeric/source audits complete; dictionary coverage and visual overlay follow-ups pending'
(OUT/'data/independent_review.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps({k:result[k] for k in ('counts','totals','tokens','timing_sums','issues','preservation','derived_artifact_audit')},indent=2))
