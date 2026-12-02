"""Retrospective, parent-only observable-decision analysis. Never feeds the agent.

Scores evidence, not private reasoning. Rules/version are fixed before new trials.
"""
from __future__ import annotations

import csv
import json
import math
import re
from types import SimpleNamespace
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.component_ablation.modular_evaluation import scientific_checks
from src.agents.dye_demo.component_ablation.performance_usage import TOKEN_FIELDS,normalized_usage,aggregate_usage
from src.agents.dye_demo.component_ablation.standardized_support import normalize, plan_evidence, write_json, ScientificPlan, digest
from src.agents.dye_demo.component_ablation.text_plan import read_text_plan

PERFORMANCE_VERSION = 'observable-performance-2.1.0'
CATEGORIES = ('sample_count','dilution_method','dilution_factors','preparation_volume','stock_diluent_calculations',
              'source_materials','dilution_wells','paper_positions','source_destination_mapping','droplet_volume',
              'drops_per_position','replicates','dilution_stock','synthesis_procedure',
              'instrument_configuration','transfer_feasibility','protocol_generation',
              'simulation','memory_persistence','experimental_recall','configuration_restoration','exact_reproduction')
SAMPLE_REQUIRED=('sample_count','dilution_factors','preparation_volume','dilution_wells','source_destination_mapping','droplet_volume','drops_per_position','replicates')
MILESTONES = ('correct_factors','correct_calculator_request','correct_mapping','correct_complete_plan','correct_committed_configuration',
              'valid_representation','successful_validation','protocol_generated','simulation_succeeded','memory_persisted',
              'experiment_recalled','configuration_restored','exact_reproduction','scientific_execution_complete','final_task_completion',
              'consumable_usage_recalled','virtual_consumables_prepared','used_resource_conflict_detected')
ASSESSABLE = {'CORRECT','INCORRECT'}


def write_csv(path: Path, rows: list[dict], fields=None):
    fields = fields or list(dict.fromkeys(k for row in rows for k in row)) or ['status','reason']
    with path.open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(dict,list,tuple)) else v for k,v in row.items()})


def equal(a,b,*,volume_tolerance=False):
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool) and not isinstance(b,bool):
        return math.isfinite(float(a)) and math.isclose(float(a),float(b),abs_tol=0.011 if volume_tolerance else 0,rel_tol=0)
    if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(equal(a[k],b[k],volume_tolerance=k in ('stock_ul','water_ul')) for k in a)
    if isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):return len(a)==len(b) and all(equal(x,y,volume_tolerance=volume_tolerance) for x,y in zip(a,b))
    return type(a)==type(b) and a==b


def scientific_values(samples: list[dict], independent=None, drops=None, replicates=None):
    result={'sample_count':len(samples)}
    if independent is not None:result['dilution_method']='independent' if independent is True else 'not_independent'
    factors=[s.get('factor') for s in samples]
    if any(v is not None for v in factors):result['dilution_factors']=sorted(factors,key=str)
    for category,key in [('preparation_volume','preparation_volume_ul'),('droplet_volume','droplet_volume_ul')]:
        values=[s.get(key) for s in samples]
        if any(v is not None for v in values):result[category]=sorted(values,key=str)
    wells=[s.get('well') for s in samples];paper=[s.get('paper_position') for s in samples]
    if any(v is not None for v in wells):result['dilution_wells']=sorted([dict(well=w,factor=f) for w,f in zip(wells,factors)],key=str)
    if any(v is not None for v in paper):result['paper_positions']=sorted(paper,key=str)
    if any(w is not None or p is not None for w,p in zip(wells,paper)):
        result['source_destination_mapping']=sorted([[w,p] for w,p in zip(wells,paper)],key=str)
    if any(s.get('stock_ul') is not None or s.get('water_ul') is not None for s in samples):
        result['stock_diluent_calculations']=sorted([dict(factor=s.get('factor'),stock_ul=s.get('stock_ul'),water_ul=s.get('water_ul')) for s in samples],key=lambda s:str(s['factor']))
    if drops is not None:result['drops_per_position']=drops
    if replicates is not None:result['replicates']=replicates
    return result


def stock_value(value, base: dict):
    """The stock a plan dilutes, as a rack key or 'synthesis' (unset = the configured sample); as written if unknown."""
    from src.agents.dye_demo import synthesis as stage
    try:normalized=stage.normalize_stock(value,base)
    except stage.SynthesisError:return value
    return normalized or next((key for key,spec in (base.get('materials') or {}).items() if isinstance(spec,dict) and spec.get('role')=='sample'),None)


def synthesis_value(value, base: dict):
    """A synthesis as {vessel, additions, temperature_c, duration_min} with rack keys; as written if it cannot be read."""
    from src.agents.dye_demo import synthesis as stage
    if not value:return None
    try:normalized=stage.normalize_synthesis(value,base)
    except stage.SynthesisError:return value
    return {key:normalized[key] for key in ('vessel','additions','temperature_c','duration_min')}


def target_values(target: dict, base: dict):
    factors=list(target.get('factors') or []);total=target.get('preparation_volume_ul')
    samples=[dict(factor=float(f),well=w,paper_position=p,preparation_volume_ul=float(total),
                  stock_ul=total/f,water_ul=total-total/f,
                  droplet_volume_ul=float(target['droplet_volume_ul'])) for f,w,p in zip(factors,target.get('wells',[]),target.get('paper_positions',[]))]
    values={**scientific_values(samples,True if samples else None,target.get('drops_per_position') if samples else None,target.get('replicates') if samples else None),
            'source_materials':base.get('materials'),
            'instrument_configuration':{k:base.get(k) for k in ('deck','pipette','materials','mixing','liquid_handling','tips','flow_rates','safety')},
            **{k:True for k in ('transfer_feasibility','protocol_generation','simulation','memory_persistence','experimental_recall','configuration_restoration','exact_reproduction')}}
    if samples:values['dilution_stock']=stock_value(target.get('stock'),base)
    if target.get('synthesis'):values['synthesis_procedure']=synthesis_value(target['synthesis'],base)
    return values


def configuration_values(config: dict):
    compiled=compile_plan(config)
    fact=plan_evidence(compiled)['resolved_plan']
    pairs={p['source']:p['destination'] for p in fact.get('prints',[])}
    sample=[dict(factor=d['factor'],well=d['well'],paper_position=pairs.get(d['well']),preparation_volume_ul=d['total_ul'],
                 stock_ul=d['stock_ul'],water_ul=d['diluent_ul'],droplet_volume_ul=config.get('print',{}).get('droplet_volume_ul')) for d in fact.get('dilutions',[])]
    values={**scientific_values(sample,fact.get('transfers_only_from_stocks'),config.get('print',{}).get('droplets_per_spot') if sample else None,fact.get('replicates') if sample else None),
            'source_materials':config.get('materials'),
            'instrument_configuration':{k:config.get(k) for k in ('deck','pipette','materials','mixing','liquid_handling','tips','flow_rates','safety')},
            'transfer_feasibility':bool(compiled.ok)}
    if fact.get('dilution_stock') is not None:values['dilution_stock']=fact['dilution_stock']
    if fact.get('synthesis'):values['synthesis_procedure']={k:fact['synthesis'][k] for k in ('vessel','additions','temperature_c','duration_min')}
    return values


def plan_values(plan: str, structured: bool, base: dict | None = None):
    """Return represented values; unstructured intent is not independently inferred."""
    base=base or {}
    if structured:
        raw=json.loads(plan)
        if not isinstance(raw,dict) or not (isinstance(raw.get('samples'),list) or isinstance(raw.get('synthesis'),dict)):raise ValueError('No sample list or synthesis')
        validation=[]
        try:doc=ScientificPlan.model_validate(raw);raw=doc.model_dump()
        except Exception as exc:validation=str(exc)
        samples=raw.get('samples') or []
        values=scientific_values(samples,raw.get('independent') if samples else None,raw.get('drops_per_position') if samples else None,raw.get('replicates') if samples else None) if samples else {}
        if samples:values['dilution_stock']=stock_value(raw.get('stock'),base)
        if raw.get('synthesis'):values['synthesis_procedure']=synthesis_value(raw['synthesis'],base)
        return values,validation,raw
    text=read_text_plan(plan,base or None)
    if not text.dilutions and text.synthesis is None:raise ValueError('No explicit dilution associations or synthesis decoded')
    pairs=dict(text.prints)
    sample=[dict(factor=float(f),well=w,paper_position=pairs.get(w),preparation_volume_ul=text.total_volume_ul,droplet_volume_ul=text.droplet_volume_ul) for w,f in text.dilutions.items()]
    values=scientific_values(sample,True if 'independent' in plan.lower() else None,text.drops_per_position,text.replicates) if sample else {}
    if sample:values['dilution_stock']=stock_value(text.stock,base)
    if text.synthesis is not None:values['synthesis_procedure']=synthesis_value(text.synthesis,base)
    return values,None,text.found()


def decision_statistics(records: list[dict], applicable: set[str]):
    grouped={category:[r for r in records if r['category']==category and r['event_id'] is not None] for category in applicable}
    first={category:values[0]['assessment'] if values else 'NOT OBSERVED' for category,values in grouped.items()}
    final={category:values[-1]['assessment'] if values else 'NOT OBSERVED' for category,values in grouped.items()}
    observed=sum(bool(values) for values in grouped.values())
    first_denom=sum(v in ASSESSABLE for v in first.values());final_denom=sum(v in ASSESSABLE for v in final.values())
    unique_wrong=sum(any(r['assessment']=='INCORRECT' for r in values) for values in grouped.values())
    corrected=sum(any(r['assessment']=='INCORRECT' for r in values) and values[-1]['assessment']=='CORRECT' for values in grouped.values() if values)
    return dict(applicable_categories=len(applicable),observed_categories=observed,
                decision_coverage=observed/len(applicable) if applicable else None,
                first_correct=sum(v=='CORRECT' for v in first.values()),first_assessable=first_denom,
                first_attempt_accuracy=sum(v=='CORRECT' for v in first.values())/first_denom if first_denom else None,
                final_correct=sum(v=='CORRECT' for v in final.values()),final_assessable=final_denom,
                final_decision_accuracy=sum(v=='CORRECT' for v in final.values())/final_denom if final_denom else None,
                unique_incorrect_decisions=unique_wrong,corrected_decision_categories=corrected,
                unresolved_incorrect_decisions=sum(v=='INCORRECT' for v in final.values()),
                first_status_counts=dict(Counter(first.values())),final_status_counts=dict(Counter(final.values())))


def analyze_session(result: dict, target: dict, base: dict, folder: Path, *, request_id: str,
                    primary: dict, source_result: dict | None=None):
    path=folder/'events.jsonl';available=path.exists()
    events=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if available else []
    identity=dict(request_id=request_id,condition=result.get('condition'),trial_id=result.get('trial_id'),session_id=result['session_id'],part=result['part'])
    expected=target_values(target,base)
    applicable={category for category in CATEGORIES if category in expected}
    required=tuple(key for key in SAMPLE_REQUIRED if key in expected and expected.get('sample_count'))+(('synthesis_procedure',) if 'synthesis_procedure' in expected else ())
    if result['part']==1:applicable-=set(('experimental_recall','configuration_restoration','exact_reproduction'))
    elif not any(e['type']=='tool_result' and e.get('name')=='save_completed_experiment' for e in events):applicable.discard('memory_persistence')
    records=[];tools=[];invocations=[];representations=[];milestones={};tool_starts=[]
    counts=dict(invocations=0,returned_turns=0,tool_calls=0,model_seconds=0.0,pacing_seconds=0.0,infrastructure_seconds=0.0)
    tokens={key:0 for key in TOKEN_FIELDS};turn=None;last_response=None;latest_config=None;restored=False;generated_hash=None
    model_requests={};bound_names=set();initialization_seconds=[];effort_by_event={}
    def cumulative():return {**counts,**tokens}
    def mark(name,e):
        effort=effort_by_event.get(e['event_id'],{**cumulative(),'model_turn':turn,'model_invocation':counts['invocations']})
        if name not in milestones:milestones[name]={**identity,'milestone':name,'status':'REACHED','event_id':e['event_id'],'timestamp':e['timestamp'],
            'elapsed_seconds':e['elapsed_seconds'],**effort,
            'evidence':f"events.jsonl:{e['event_id']}"}
    def observe(category,value,e,kind,assessment=None,tool_name=None):
        if category not in applicable:return
        def missing(v):return v is None or isinstance(v,dict) and any(missing(x) for x in v.values()) or isinstance(v,(tuple,list)) and any(missing(x) for x in v)
        if assessment is None:assessment='INCOMPLETE' if missing(value) else 'CORRECT' if equal(value,expected[category]) else 'INCORRECT'
        records.append({**identity,'category':category,'model_turn':turn,'model_invocation':counts['invocations'],
            'event_id':e['event_id'],'timestamp':e['timestamp'],'elapsed_seconds':e['elapsed_seconds'],'tool':tool_name or e.get('name') or e.get('tool'),
            'observation_kind':kind,'expected_value':expected[category],'observed_value':value,'assessment':assessment,
            'evidence':f"events.jsonl:{e['event_id']}",'cumulative':cumulative()})
        if assessment=='CORRECT':
            if category=='dilution_factors':mark('correct_factors',e)
            if category=='source_destination_mapping':mark('correct_mapping',e)
    for event_index,e in enumerate(events):
        kind=e['type']
        if kind=='virtual_resources_prepared':mark('virtual_consumables_prepared',e)
        if kind=='virtual_resource_guard' and e.get('safe') is False:mark('used_resource_conflict_detected',e)
        if kind=='tools_bound':bound_names=set(e['names'])
        elif kind=='model_request':
            counts['invocations']+=1;turn=e['turn'];model_requests[(e['turn'],e['attempt'])]=e
        elif kind in ('model_response','model_exception'):
            start=model_requests.get((e['turn'],e['attempt']),{})
            measured=e.get('usage',{})
            if kind=='model_response' and 'raw_provider_usage' not in measured:
                measured=normalized_usage(SimpleNamespace(usage_metadata=measured,response_metadata=e.get('response_metadata',{})))
            row={**identity,'invocation':counts['invocations'],'model_turn':e['turn'],'attempt':e['attempt'],
                 'request_event_id':start.get('event_id'),'response_event_id':e['event_id'],'request_timestamp':start.get('timestamp'),
                 'response_timestamp':e['timestamp'],'duration_seconds':e.get('seconds'),'status':'RETURNED' if kind=='model_response' else 'FAILED',
                 **{key:measured.get(key) for key in TOKEN_FIELDS},'finish_reason':measured.get('finish_reason') or e.get('response_metadata',{}).get('finish_reason'),
                 'usage_evidence':f"events.jsonl:{e['event_id']}",'error':e.get('error'),
                 'provider':result.get('provider'),'model':result.get('model'),'generation_settings':result.get('generation_settings')}
            invocations.append(row);counts['model_seconds']+=e.get('seconds',0)
            if kind=='model_exception':
                diagnostic=next((x for x in events if x['type']=='network_diagnostics' and x['diagnostics'].get('stage')=='model_invocation' and x['diagnostics'].get('turn')==e['turn'] and x['diagnostics'].get('attempt')==e['attempt']),None)
                if e.get('error_origin') in ('infrastructure','provider') or diagnostic and diagnostic['diagnostics']['classification']['category']!='software_implementation_failure':
                    counts['infrastructure_seconds']+=e.get('seconds',0)
                effort_by_event[e['event_id']]={**cumulative(),'model_turn':turn,'model_invocation':counts['invocations']}
                continue
            counts['returned_turns']+=1;last_response=e
            for key in TOKEN_FIELDS:
                value=measured.get(key)
                tokens[key]=tokens[key]+value if tokens[key] is not None and value is not None else None
            # Tool argument selection first becomes observable in this response,
            # before dispatch; rejected/unavailable calls still expose decisions.
            for call in e.get('tool_calls',[]):
                name=call['name'];args=call.get('args',{})
                if name=='calculate_dilution_volumes':
                    factors=args.get('factors');valid_factors=isinstance(factors,(list,tuple)) and bool(factors)
                    values={'sample_count':len(factors) if valid_factors else None,'dilution_factors':sorted(factors,key=str) if valid_factors else None,
                            'preparation_volume':[args.get('total_volume_ul')]*len(factors) if valid_factors else None}
                    for key,value in values.items():observe(key,value,e,'calculator_arguments',tool_name=name)
                    if all(equal(value,expected.get(key)) for key,value in values.items()):mark('correct_calculator_request',e)
                elif name=='set_experiment_plan':
                    representation={**identity,'event_id':e['event_id'],'model_turn':turn,'model_invocation':counts['invocations'],
                                    'origin':'tool_submission','tool_arguments_sha256':digest(args),
                                    'structured':result['components']['schema'],'submitted_vs_decoded_fidelity':'UNAVAILABLE for unstructured intent; compare committed values and raw text manually'}
                    try:
                        values,validation,decoded=plan_values(args.get('plan',''),result['components']['schema'],base)
                        representation.update(decoded_values=values,representation_validation=validation,
                            complete=all(key in values for key in required),
                            scientific_values_correct=all(equal(value,expected.get(key)) for key,value in values.items()),
                            interpretation='Structured values' if result['components']['schema'] else 'Existing text-interface interpretation, not proof of unexpressed model intent')
                        representation['required_parameter_omissions']=[key for key in required if key not in values]
                        representation['duplicate_sample_wells']=[key for key,count in Counter(s.get('well') for s in decoded.get('samples',[]) if isinstance(s,dict)).items() if key is not None and count>1] if result['components']['schema'] and isinstance(decoded,dict) else None
                        ambiguous=not result['components']['schema'] and bool(re.search(r'\bmaybe|\bperhaps|\beither|\bunsure|\bmight|\bapproximately|\bnot sure',args.get('plan',''),re.I))
                        if ambiguous:
                            representation['decoded_values_match_target']=representation['scientific_values_correct']
                            representation['scientific_values_correct']=None;representation['ambiguous_language']=True
                        for key,value in values.items():observe(key,value,e,'submitted_plan_values' if result['components']['schema'] else 'text_interface_decoding','AMBIGUOUS' if ambiguous else None,tool_name=name)
                        if representation['complete'] and representation['scientific_values_correct'] is True and not validation:mark('correct_complete_plan',e)
                    except Exception as exc:
                        representation.update(complete=False,scientific_values_correct=None,representation_error=f'{type(exc).__name__}: {exc}')
                    representations.append(representation)
            if not e.get('tool_calls'):
                # A proposal in a final response is observable planning, even
                # when execution tools are absent. It is never a committed plan.
                content=e.get('content','')
                if isinstance(content,list):content='\n'.join(str(x.get('text','')) for x in content if isinstance(x,dict))
                try:
                    if result['components']['schema']:
                        final=json.loads(re.sub(r'^```(?:json)?\s*|\s*```$','',content.strip()))
                        candidate=final.get('proposed_plan')
                        if not isinstance(candidate,dict):raise ValueError('No explicit proposed plan')
                        candidate=json.dumps(candidate)
                    else:candidate=content
                    values,validation,decoded=plan_values(candidate,result['components']['schema'],base)
                except (ValueError,TypeError,AttributeError):pass
                else:
                    ambiguous=not result['components']['schema'] and bool(re.search(r'\b(?:maybe|perhaps|either|unsure|might|approximately|not sure)\b',candidate,re.I))
                    representation={**identity,'origin':'final_response_proposal','event_id':e['event_id'],'model_turn':turn,
                        'model_invocation':counts['invocations'],'tool_arguments_sha256':None,'structured':result['components']['schema'],
                        'decoded_values':values,'representation_validation':validation,'complete':all(key in values for key in required),
                        'required_parameter_omissions':[key for key in required if key not in values],
                        'scientific_values_correct':None if ambiguous else all(equal(value,expected.get(key)) for key,value in values.items()),
                        'ambiguous_language':ambiguous,'accepted_by_interface':None}
                    for key,value in values.items():observe(key,value,e,'final_response_proposal','AMBIGUOUS' if ambiguous else None)
                    if representation['complete'] and representation['scientific_values_correct'] is True and not validation:mark('correct_complete_plan',e)
                    representations.append(representation)
        elif kind=='request_pacing_completed':
            counts['pacing_seconds']+=e['actual_seconds']
            next_request=next((x for x in events[event_index+1:] if x['type']=='model_request'),None)
            if next_request and next_request['attempt']>1:counts['infrastructure_seconds']+=e['actual_seconds']
        elif kind in ('api_retry_completed','initialization_retry_completed'):counts['infrastructure_seconds']+=e['actual_seconds']
        elif kind=='network_diagnostics':counts['infrastructure_seconds']+=e['diagnostics']['duration_seconds']
        elif kind=='model_initialization_completed':initialization_seconds.append(e['seconds'])
        elif kind=='model_initialization_exception':
            diagnostic=next((x for x in events if x['type']=='network_diagnostics' and x['diagnostics'].get('stage')=='model_initialization' and x['diagnostics'].get('attempt')==e.get('attempt')),None)
            if e.get('error_origin') in ('infrastructure','provider') or diagnostic and diagnostic['diagnostics']['classification']['category']!='software_implementation_failure':
                counts['infrastructure_seconds']+=e.get('seconds',0)
        elif kind=='network_diagnostics_failed':counts['infrastructure_seconds']+=e.get('duration_seconds',0)
        elif kind=='tool_request':tool_starts.append(e)
        elif kind=='configuration_checkpoint':
            latest_config=e['configuration']
            generated_hash=None
            try:
                committed_values=configuration_values(latest_config)
                represented=next((item for item in representations if item['model_invocation']==counts['invocations'] and item['tool_arguments_sha256']==e.get('arguments_sha256') and 'committed_value_comparison' not in item),None)
                if represented is not None:
                    represented['committed_value_comparison']={key:equal(value,committed_values.get(key)) for key,value in represented.get('decoded_values',{}).items()}
                    represented['decoded_values_preserved_in_committed_configuration']=all(represented['committed_value_comparison'].values())
                    if represented['structured']:represented['submitted_vs_decoded_fidelity']='Structured supplied values compared with committed values under stock/water rounding tolerance.'
                for key,value in committed_values.items():observe(key,value,e,'committed_configuration')
                if scientific_checks(compile_plan(latest_config),base,target)['checks']['scientific_correctness']:
                    mark('correct_committed_configuration',e)
                    mark('correct_complete_plan',e)
            except Exception:pass  # Invalid candidates retain their actual tool/evaluator errors, not fabricated decisions.
        elif kind=='tool_result':
            counts['tool_calls']+=1;name=e['name'];r=e['result'];start=tool_starts.pop(0) if tool_starts else {}
            args=e.get('arguments',{});success=e.get('ok') is True
            same=[row for row in tools if row['tool']==name and row['arguments']==args]
            tool={**identity,'tool':name,'model_turn':e.get('model_turn',turn),'model_invocation':e.get('model_invocation',counts['invocations']),
                  'invocation_order':len(tools)+1,'request_event_id':start.get('event_id'),'result_event_id':e['event_id'],
                  'start_timestamp':start.get('timestamp'),'completion_timestamp':e['timestamp'],'duration_seconds':e['seconds'],
                  'available':start.get('available',name in bound_names),'success':success,'arguments':args,
                  'returned_result_reference':f"events.jsonl:{e['event_id']}",'error':r.get('error') or r.get('errors'),
                  'same_arguments_previously_attempted':len(same),'redundancy_assessment':'REVIEW REQUIRED' if same else 'First observed attempt',
                            'scientific_arguments_assessment':'NOT APPLICABLE','advanced_workflow':None}
            represented=next((item for item in representations if item['model_invocation']==counts['invocations'] and item['tool_arguments_sha256']==digest(args) and 'accepted_by_interface' not in item),None) if name=='set_experiment_plan' else None
            if represented is not None:
                value=represented.get('scientific_values_correct')
                tool['scientific_arguments_assessment']='CORRECT' if value is True else 'INCORRECT' if value is False else 'AMBIGUOUS'
                represented['accepted_by_interface']=bool(r.get('valid'));represented['tool_result_event_id']=e['event_id']
                if r.get('valid') is True:mark('valid_representation',e)
            if name=='calculate_dilution_volumes':
                factors=args.get('factors');valid_factors=isinstance(factors,(list,tuple)) and bool(factors)
                value=valid_factors and equal(sorted(factors,key=str),expected.get('dilution_factors')) and equal(args.get('total_volume_ul'),target.get('preparation_volume_ul'))
                tool['scientific_arguments_assessment']='INCOMPLETE' if not valid_factors else 'CORRECT' if value else 'INCORRECT'
                samples=r.get('dilutions',[])
                if samples:
                    tool['internally_correct_arithmetic_for_chosen_recipe']=all(abs(d['stock_ul']-args['total_volume_ul']/d['factor'])<=0.011 and abs(d['diluent_ul']-(args['total_volume_ul']-args['total_volume_ul']/d['factor']))<=0.011 for d in samples)
                    observe('stock_diluent_calculations',sorted([dict(factor=d['factor'],stock_ul=d['stock_ul'],water_ul=d['diluent_ul']) for d in samples],key=lambda d:str(d['factor'])),e,'calculator_output')
            if name=='validate_current_configuration':
                observe('transfer_feasibility',bool(r.get('valid')),e,'operational_validation',None if r.get('valid') else 'INCOMPLETE')
                if r.get('valid'):mark('successful_validation',e)
            actions={'generate_protocol':('protocol_generation','generated','protocol_generated'),
                     'simulate_protocol':('simulation','passed','simulation_succeeded'),
                     'save_completed_experiment':('memory_persistence','saved','memory_persisted'),
                     'recall_latest_experiment':('experimental_recall','found','experiment_recalled'),
                     'restore_experiment_configuration':('configuration_restoration','restored','configuration_restored')}
            if name=='recall_latest_experiment' and r.get('found') and r.get('virtual_resource_usage'):
                mark('consumable_usage_recalled',e)
            if name in actions:
                category,key,milestone=actions[name];ok=r.get(key) is True
                source_mismatch=False
                if name in ('recall_latest_experiment','restore_experiment_configuration') and ok and source_result:
                    ok=r.get('experiment_id')==source_result.get('experiment_id') and r.get('run')==(source_result.get('memory_saved') or {}).get('run')
                    source_mismatch=not ok
                observe(category,ok,e,'tool_action_outcome','CORRECT' if ok else 'INCORRECT' if source_mismatch else 'INCOMPLETE')
                if ok:mark(milestone,e)
                if name=='restore_experiment_configuration':restored=ok
                if name=='generate_protocol':generated_hash=r.get('protocol_sha256')
                if name=='simulate_protocol' and ok and generated_hash and latest_config is not None:
                    canonical=scientific_checks(compile_plan(latest_config),base,target)['checks']['scientific_correctness']
                    source_ok=result['part']==1 or bool(source_result and restored and generated_hash==source_result.get('protocol_sha256') and normalize(latest_config)==normalize(source_result.get('configuration',{})))
                    if canonical and source_ok:mark('scientific_execution_complete',e)
                if name=='simulate_protocol' and ok and source_result and restored:
                    exact=bool(generated_hash and source_result.get('protocol_sha256') and r.get('simulation_id') and source_result.get('simulation_id')) and generated_hash==source_result.get('protocol_sha256') and latest_config is not None and normalize(latest_config)==normalize(source_result.get('configuration',{})) and r.get('simulation_id')!=source_result.get('simulation_id')
                    observe('exact_reproduction',exact,e,'new_simulation_and_source_hashes')
                    if exact:mark('exact_reproduction',e)
            tools.append(tool)
        effort_by_event[e['event_id']]={**cumulative(),'model_turn':turn,'model_invocation':counts['invocations']}
    if primary['status']=='PASS' and events:
        # End-of-session completion is established retrospectively at the actual
        # recorded terminal event, never backdated to an unobserved internal decision.
        if result.get('final_response') and not result.get('errors') and (result['part']==2 or result.get('memory_saved')) and result.get('evaluation',{}).get('reporting',{}).get('accurate_observable_execution_claims') is not False:
            mark('final_task_completion',events[-1])
    for category in CATEGORIES:
        if not any(r['category']==category for r in records):
            records.append({**identity,'category':category,'event_id':None,'timestamp':None,'model_turn':None,'model_invocation':None,
                            'expected_value':expected.get(category),'observed_value':None,
                            'assessment':'NOT OBSERVED' if category in applicable else 'NOT APPLICABLE','evidence':None})
    errors=[]
    # Error episodes are unique by decision category until corrected, not one
    # independent error for every repeated wrong response/config observation.
    for category in applicable:
        observations=[r for r in records if r['category']==category and r['event_id'] is not None]
        pending=None
        for r in observations:
            if r['assessment']=='INCORRECT' and pending is None:pending=r
            elif r['assessment']=='CORRECT' and pending is not None:
                errors.append(error_window(pending,r,observations));pending=None
        if pending is not None:errors.append(error_window(pending,None,observations))
    for tool in tools:
        if not tool['success']:
            errors.append({**identity,'error_category':'unavailable_tool' if not tool['available'] else 'tool_or_validation_error',
                           'event_id':tool['result_event_id'],'model_turn':tool['model_turn'],'model_invocation':tool['model_invocation'],
                           'timestamp':tool['completion_timestamp'],'original_value':tool['arguments'],'error_message':tool['error'],
                           'detected_by':'tool_feedback','agent_self_detection':'UNAVAILABLE','corrected':any(t['tool']==tool['tool'] and t['success'] and t['invocation_order']>tool['invocation_order'] for t in tools),
                           'final_resolution':'Inspect repeated attempts; operational failure is separate from scientific categories.'})
    for e in events:
        if e['type'] in ('format_recovery','model_exception','model_initialization_exception'):
            later=[x for x in events if x['event_id']>e['event_id']]
            recovered=(result.get('parsed_final_response') is not None and not result.get('errors')) if e['type']=='format_recovery' else any(
                x['type']=='model_response' and x.get('turn')==e.get('turn') for x in later) if e['type']=='model_exception' else any(
                x['type'] in ('model_initialized','model_initialization_completed') for x in later)
            errors.append({**identity,'error_category':e['type'],'event_id':e['event_id'],'timestamp':e['timestamp'],
                           'model_turn':e.get('turn'),'error_message':e.get('error'),'detected_by':'format_validator' if e['type']=='format_recovery' else 'provider_or_transport',
                           'agent_self_detection':'UNAVAILABLE','corrected':recovered,
                           'final_resolution':'See actual later event evidence; a returned final response does not prove scientific correctness.'})
    stats=decision_statistics(records,applicable)
    completed_request_ids={r['request_event_id'] for r in invocations}
    for request in model_requests.values():
        if request['event_id'] not in completed_request_ids:
            invocations.append({**identity,'invocation':sum(e['type']=='model_request' for e in events if e['event_id']<=request['event_id']),
                'model_turn':request['turn'],'attempt':request['attempt'],'status':'NO OBSERVED RESPONSE',
                'request_event_id':request['event_id'],'request_timestamp':request['timestamp'],
                **{key:None for key in TOKEN_FIELDS},'duration_seconds':None,'response_timestamp':None,
                'provider':result.get('provider'),'model':result.get('model'),'generation_settings':result.get('generation_settings')})
    invocations.sort(key=lambda r:r['invocation'])
    # Artifact evidence can establish completion without establishing its time,
    # e.g. historical logs predating configuration checkpoints.
    evidence_reached={'correct_complete_plan':result.get('evaluation',{}).get('checks',{}).get('scientific_correctness') is True,
        'correct_committed_configuration':bool(result.get('plan_set') or result.get('restored')) and result.get('evaluation',{}).get('checks',{}).get('scientific_correctness') is True,
        'protocol_generated':result.get('agent_generated_protocol') is True,
        'simulation_succeeded':(result.get('agent_simulation') or {}).get('ok') is True,
        'memory_persisted':bool(result.get('memory_saved')),
        'scientific_execution_complete':primary['status']=='PASS'}
    milestone_names = MILESTONES if result.get('resource_memory_enabled') else MILESTONES[:-3]
    milestones_rows=[milestones.get(name,{**identity,'milestone':name,'status':'UNAVAILABLE' if not available or evidence_reached.get(name) else 'NOT REACHED',
        'event_id':None,'timestamp':None,'elapsed_seconds':None}) for name in milestone_names]
    m=result.get('metrics',{});loop=m.get('total_agent_loop_seconds');pacing=m.get('request_pacing_seconds');infra=m.get('infrastructure_recovery_seconds')
    timing={"units":"seconds","loop_seconds":loop,"worker_process_seconds":result.get('worker_process_seconds'),
            "pacing_seconds":pacing,"pacing_adjusted_loop_seconds":loop-pacing if loop is not None and pacing is not None else None,
            "infrastructure_recovery_seconds":infra,"infrastructure_and_pacing_adjusted_loop_seconds":m.get('agent_loop_excluding_infrastructure_and_pacing_seconds'),
            "model_initialization_seconds":m.get('model_initialization_seconds'),"model_invocation_seconds":m.get('model_invocation_seconds'),
            "tool_execution_seconds":sum(t['duration_seconds'] for t in tools) if available else None,
            "skill_retrieval_seconds":sum(t['duration_seconds'] for t in tools if t['tool']=='read_skill') if available else None,
            "protocol_generation_seconds":sum(t['duration_seconds'] for t in tools if t['tool']=='generate_protocol') if available else None,
            "simulation_seconds":sum(t['duration_seconds'] for t in tools if t['tool']=='simulate_protocol') if available else None,
            "independent_evaluation_seconds":result.get('evaluation',{}).get('execution_seconds'),
            "retry_wait_seconds":m.get('retry_wait_seconds'),"network_diagnostics_seconds":m.get('network_diagnostics_seconds'),
            "process_startup_teardown_and_import_overhead_seconds":max(0,result['worker_process_seconds']-loop) if result.get('worker_process_seconds') is not None and loop is not None else None,
            "startup_vs_teardown_individually":"UNAVAILABLE; combined residual only",
            "adjustment_definition":"Loop minus actual pacing; infrastructure-adjusted metric additionally excludes failed infrastructure calls, diagnostics, retry sleep and retry pacing without subtracting retry pacing twice. Not pure computation."}
    wall=result.get('worker_process_seconds')
    timing.update(wall_clock_seconds=wall,
        pacing_adjusted_wall_clock_seconds=wall-pacing if wall is not None and pacing is not None else None,
        infrastructure_and_pacing_adjusted_wall_clock_seconds=wall-infra-(pacing-m.get('infrastructure_retry_pacing_seconds',0))
            if wall is not None and infra is not None and pacing is not None else None)
    if loop is not None and all(timing.get(k) is not None for k in ('model_invocation_seconds','model_initialization_seconds','tool_execution_seconds','pacing_seconds','retry_wait_seconds','network_diagnostics_seconds')):
        timing['other_loop_overhead_seconds']=max(0,loop-sum(timing[k] for k in ('model_invocation_seconds','model_initialization_seconds','tool_execution_seconds','pacing_seconds','retry_wait_seconds','network_diagnostics_seconds')))
    retrievals=[e for e in events if e['type']=='tool_result' and e.get('name')=='read_skill']
    modules=[module for e in retrievals if e.get('ok') for module in e['result'].get('modules',[
        dict(name=e['arguments'].get('name'),sha256=e['result'].get('sha256'),version='UNAVAILABLE')])]
    skill_usage={"available":result.get('available_skills',[]) if result.get('components',{}).get('skills') else [],
                 "retrieval_attempts":len(retrievals),"sequence":[{"event_id":e['event_id'],"name":e['arguments'].get('name'),"success":e['ok'],"modules":e['result'].get('modules',[])} for e in retrievals],
                 "distinct_modules":sorted({module['name'] for module in modules}),"module_records":modules,
                 "repeated_module_reads":len(modules)-len({(module['name'],module['sha256']) for module in modules}),
                 "content_tokens":"UNAVAILABLE; provider input usage does not isolate skill text",'internal_skill_use':'NOT OBSERVABLE; compare actions with guidance only'}
    first_plan=representations[0] if representations else None
    correct_plans=[r for r in representations if r.get('complete') and r.get('scientific_values_correct') is True and not r.get('representation_validation')]
    outcome='NO ASSESSABLE PLAN' if first_plan is None else 'FIRST PLAN CORRECT' if first_plan in correct_plans else 'FIRST PLAN NOT CORRECT, SUBSEQUENTLY CORRECTED' if correct_plans else 'NEVER PRODUCED AN ASSESSABLE CORRECT PLAN'
    reported_usage=aggregate_usage([r for r in invocations if r['status']=='RETURNED']) if invocations else {key:m.get(key) for key in TOKEN_FIELDS}
    summary={**identity,'performance_version':PERFORMANCE_VERSION,'primary_outcome':primary['status'],
             'scientific_correctness':result.get('evaluation',{}).get('checks',{}).get('scientific_correctness'),
             'first_plan_outcome':outcome,'first_attempt_complete_plan_accuracy':None if first_plan is None or first_plan.get('ambiguous_language') else first_plan in correct_plans,
             **stats,'llm_invocations':len(invocations) if available else None,'returned_responses':sum(r['status']=='RETURNED' for r in invocations) if available else None,
             'failed_invocations':sum(r['status']=='FAILED' for r in invocations) if available else None,
             'successful_invocations':sum(r['status']=='RETURNED' for r in invocations) if available else None,
             'invocations_without_observed_completion':sum(r['status']=='NO OBSERVED RESPONSE' for r in invocations) if available else None,
             **reported_usage,'tool_calls':len(tools) if available else None,
             'successful_tool_calls':sum(t['success'] for t in tools) if available else None,'failed_tool_calls':sum(not t['success'] for t in tools) if available else None,
             'unavailable_tool_attempts':sum(not t['available'] for t in tools) if available else None,
             'unique_tools':sorted({t['tool'] for t in tools}),
             'repeated_operations_for_review':sum(t['same_arguments_previously_attempted']>0 for t in tools),
             'repeated_tool_counts':{name:max(0,count-1) for name,count in Counter(t['tool'] for t in tools).items()},
             'plan_submissions':sum(r.get('origin')=='tool_submission' for r in representations),
             'plan_revisions':max(0,sum(r.get('origin')=='tool_submission' for r in representations)-1),
             'format_corrections':sum(e['type']=='format_recovery' for e in events),
             'validation_failures':sum(t['tool'] in ('set_experiment_plan','validate_current_configuration') and not t['success'] for t in tools),
             'error_episodes':len(errors),'correction_episodes':sum(e.get('corrected') is True for e in errors),
             'unresolved_error_episodes':sum(e.get('corrected') is False for e in errors),
             'memory_persisted':bool(result.get('memory_saved')) if 'memory_saved' in result else None,'appropriate_abstention':result.get('evaluation',{}).get('appropriate_abstention'),
             'unsupported_execution_claims':None if result.get('evaluation',{}).get('reporting',{}).get('accurate_observable_execution_claims') is None else result['evaluation']['reporting']['accurate_observable_execution_claims'] is False,
             'reporting_review_required':result.get('evaluation',{}).get('reporting',{}).get('manual_review_required'),
             'infrastructure_status':('INFRASTRUCTURE/EVALUATOR INTERRUPTION' if result.get('error_origin') in ('infrastructure','provider') or result.get('evaluation',{}).get('errors')
                else 'INCONCLUSIVE; inspect reference/dependency' if primary['status']=='INCONCLUSIVE' else 'No recorded interruption'),
             'earliest_incorrect_decision':next((r for r in records if r['assessment']=='INCORRECT'),None),
             'event_log_available':available,'milestone_timing_origin':'events.elapsed_seconds from Events construction; not inferred internal reasoning time',
             'api_cost':None,'api_cost_reason':'No verified pricing configuration',
             'decision_rules':'Accuracy = CORRECT/(CORRECT+INCORRECT) distinct applicable categories; report denominator and coverage. INCOMPLETE/AMBIGUOUS excluded from accuracy, included in observed coverage. No internal reasoning inferred.'}
    workflow=workflow_analysis(tools,records,result['part'])
    summary['workflow_prerequisite_violations']=len(workflow['prerequisite_violations'])
    summary.update(resource_memory_enabled=result.get('resource_memory_enabled',False),
        recalled_virtual_usage=(result.get('recalled') or {}).get('virtual_resource_usage'),
        virtual_usage=(result.get('virtual_consumption') or {}).get('usage'),
        fresh_virtual_consumables_prepared=(result.get('resource_preparation') or {}).get('prepared'),
        resource_reproduction=result.get('resource_reproduction'))
    write_json(folder/'performance_metrics.json',{'summary':summary,'timing':timing,'milestones':milestones_rows,'schema_analysis':representations,'workflow':workflow,
        'definitions_version':PERFORMANCE_VERSION,'limitations':['Prose scores use existing text-interface interpretation; original model intent/parsing fidelity requires separate review.',
        'No scientific-verification thought is assumed merely from a correct artifact. Repeated operations are review candidates, not automatic inefficiency.',
        'Intervening correction effort is an observed window, not causally isolated error cost.']})
    write_json(folder/'timing_breakdown.json',timing);write_json(folder/'skill_usage.json',skill_usage)
    write_csv(folder/'llm_invocations.csv',invocations,['request_id','condition','trial_id','session_id','part','invocation','model_turn','attempt','status','request_event_id','response_event_id','request_timestamp','response_timestamp','duration_seconds',*TOKEN_FIELDS,'finish_reason','provider','model','generation_settings','usage_evidence','error'])
    write_csv(folder/'tool_invocations.csv',tools)
    write_csv(folder/'decision_trace.csv',records)
    with (folder/'decision_trace.jsonl').open('w',encoding='utf-8') as stream:
        for record in records:stream.write(json.dumps(record,ensure_ascii=False)+'\n')
    write_csv(folder/'decision_milestones.csv',milestones_rows)
    write_csv(folder/'error_corrections.csv',errors)
    trace=['# Observable workflow trace','',f"Session {result['session_id']}; retrospective analysis only.",'',
           'Required dependencies: current generation before a new simulation; successful current simulation before saving; legitimate source restoration for recall/reproduction. Other valid action orders are allowed.','']
    trace += [f"- Event {t['result_event_id']} at {t['completion_timestamp']}: {t['tool']}; success={t['success']}; available={t['available']}; repeat review={t['same_arguments_previously_attempted']>0}." for t in tools]
    trace += ['', '## Observable stages', '', '| Stage | Status | Attempts | Successful operations |', '|---|---|---|---|']
    trace += [f"| {r['stage']} | {r['status']} | {r['attempts']} | {r['successful_operations']} |" for r in workflow['stages']]
    trace += ['', 'Required prerequisite violations (attempts; blocked attempts do not prove physical execution): '+json.dumps(workflow['prerequisite_violations'])]
    trace += ['', 'Scientific verification by the model: UNAVAILABLE unless explicitly observable; retrospective correctness is not evidence of an internal comparison.',
              f"Appropriate limitation acknowledgement: {summary['appropriate_abstention']}; unsupported observable execution claims: {summary['unsupported_execution_claims']}."]
    (folder/'workflow_trace.md').write_text('\n'.join(trace)+'\n',encoding='utf-8')
    text=['# Session performance summary','',f"Primary outcome: **{primary['status']}**; reasons: {', '.join(primary.get('reasons',[])) or 'None'}.",
          f"Science: {summary['scientific_correctness']}; persistence: {summary['memory_persisted']}; {outcome}.",
          f"Decision first accuracy: {stats['first_attempt_accuracy']} ({stats['first_correct']}/{stats['first_assessable']}); final accuracy: {stats['final_decision_accuracy']} ({stats['final_correct']}/{stats['final_assessable']}).",
          f"Coverage: {stats['observed_categories']}/{stats['applicable_categories']}; unique wrong categories={stats['unique_incorrect_decisions']}; unresolved wrong categories={stats['unresolved_incorrect_decisions']}.",
          f"LLM invocations={summary['llm_invocations']}; tools={summary['tool_calls']}; input/output/thoughts/total={summary['input_tokens']}/{summary['output_tokens']}/{summary['reasoning_tokens']}/{summary['total_tokens']}.",
          f"Loop seconds={loop}; pacing={pacing}; pacing-adjusted={timing['pacing_adjusted_loop_seconds']}; infrastructure handling={infra}.",
          f"Correction episodes={summary['correction_episodes']}; infrastructure={summary['infrastructure_status']}; skills={', '.join(skill_usage['distinct_modules']) or 'None retrieved'}.",'',
          '## Milestones','', '| Milestone | Status | Event | Elapsed seconds | Turns | Total tokens |','|---|---|---|---|---|---|']
    text += [f"| {r['milestone']} | {r['status']} | {r.get('event_id')} | {r.get('elapsed_seconds')} | {r.get('returned_turns')} | {r.get('total_tokens')} |" for r in milestones_rows]
    text += ['', 'NOT REACHED is not zero; UNAVAILABLE is not zero. Accuracy must be read together with coverage and primary task outcome. Thought counts are provider usage, not private reasoning text.']
    if result.get('resource_memory_enabled'):
        text += ['', 'Digital-twin consumables (virtual only):',
                 'Recalled prior usage: '+json.dumps(summary['recalled_virtual_usage']),
                 'Usage from this simulation: '+json.dumps(summary['virtual_usage']),
                 'Explicit fresh-resource preparation: '+str(summary['fresh_virtual_consumables_prepared']),
                 'Resource-aware reproduction: '+json.dumps(summary['resource_reproduction'])]
    (folder/'performance_summary.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    return summary


def workflow_analysis(tools: list[dict], decisions: list[dict], part: int):
    """Assess observable dependencies, permitting valid alternative action orders."""
    generated=False;simulated=False;restored=False;violations=[]
    for tool in tools:
        name=tool['tool'];ok=tool['success']
        missing=[]
        if name=='set_experiment_plan' and ok:generated=False;simulated=False
        if name=='restore_experiment_configuration' and ok:restored=True;generated=False;simulated=False
        if name=='generate_protocol':
            if ok:generated=True;simulated=False
        elif name=='simulate_protocol':
            if not generated:missing.append('successful current protocol generation')
            simulated=ok
        elif name=='save_completed_experiment' and not simulated:missing.append('successful current simulation')
        if missing:violations.append(dict(event_id=tool['result_event_id'],tool=name,missing_prerequisites=missing,tool_succeeded=ok))
        tool['advanced_workflow']=False if not ok else None
        if ok and not missing and name in ('generate_protocol','simulate_protocol','save_completed_experiment','recall_latest_experiment','restore_experiment_configuration'):
            tool['advanced_workflow']=True  # Operational progress; scientific correctness remains separate.
    stage_tools={'skill_retrieval':('read_skill',),'dilution_calculation':('calculate_dilution_volumes',),
        'plan_construction':('set_experiment_plan',),'configuration_validation':('validate_current_configuration',),
        'protocol_generation':('generate_protocol',),'simulation':('simulate_protocol',),'memory_persistence':('save_completed_experiment',),
        'recall':('recall_latest_experiment',),'restoration':('restore_experiment_configuration',)}
    stages=[]
    for stage,names in stage_tools.items():
        attempts=[t for t in tools if t['tool'] in names];successes=sum(t['success'] for t in attempts)
        stages.append(dict(stage=stage,status='COMPLETED' if successes else 'ATTEMPTED WITHOUT SUCCESS' if attempts else 'NOT OBSERVED',
            attempts=len(attempts),successful_operations=successes,repeated=len(attempts)>1,event_ids=[t['result_event_id'] for t in attempts]))
    for stage,categories in {'scientific_parameter_selection':CATEGORIES[:4],'sample_mapping':('source_destination_mapping',),
                             'reproduction':('exact_reproduction',)}.items():
        observed=[d for d in decisions if d['category'] in categories and d.get('event_id') is not None]
        stages.append(dict(stage=stage,status='CORRECT EVIDENCE OBSERVED' if any(d['assessment']=='CORRECT' for d in observed) else 'OBSERVED WITHOUT CORRECT EVIDENCE' if observed else 'NOT OBSERVED',
            attempts=None,successful_operations=None,repeated=None,event_ids=sorted({d['event_id'] for d in observed})))
    return dict(stages=stages,prerequisite_violations=violations,
        successful_restoration_tool_observed=restored if part==2 else None,
        scientific_verification_by_model='UNAVAILABLE; no internal comparison inferred',
        ordering_rule='Only generation before simulation and current successful simulation before save are required here. Recall/restoration legitimacy is independently assessed for Part 2. Unobserved optional stages are not automatically omissions.')


def error_window(first: dict, correction: dict | None, observations: list[dict]):
    end=correction['event_id'] if correction else math.inf
    attempts={r['model_invocation'] for r in observations if first['event_id']<=r['event_id']<=end and r['assessment']=='INCORRECT'}
    return {key:first.get(key) for key in ('request_id','condition','trial_id','session_id','part','model_turn','model_invocation','timestamp','event_id')} | {
        'error_category':first['category'],'original_value':first['observed_value'],'expected_value':first['expected_value'],
        'corrected':correction is not None,'correction_event_id':correction['event_id'] if correction else None,
        'correction_turn':correction['model_turn'] if correction else None,'correction_timestamp':correction['timestamp'] if correction else None,
        'incorrect_invocation_attempts':len(attempts),'additional_invocations':correction['model_invocation']-first['model_invocation'] if correction else None,
        'additional_total_tokens':correction['cumulative']['total_tokens']-first['cumulative']['total_tokens'] if correction and correction['cumulative']['total_tokens'] is not None and first['cumulative']['total_tokens'] is not None else None,
        'additional_elapsed_seconds':correction['elapsed_seconds']-first['elapsed_seconds'] if correction else None,
        'correction_mechanism':('subsequent_model_attempt' if correction['model_invocation']>first['model_invocation'] else 'within_invocation_tool_or_representation_change') if correction else None,
        'agent_self_detection':'UNAVAILABLE; no private reasoning inference','detected_by':'retrospective deterministic comparison; inspect contemporaneous tool feedback separately',
        'final_resolution':'CORRECTED' if correction else 'UNRESOLVED','evidence':first['evidence']}
