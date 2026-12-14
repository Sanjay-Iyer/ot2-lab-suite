"""Evidence-limited review of the November single-component pilot archives.

These archives precede the two-part study. Their evaluator-generated files must
never be represented as agent execution. They are reported separately.
"""
from pathlib import Path
import copy
import hashlib
import json

import yaml

from .evaluation_policy import VERSION, CheckLog, load_policy
from .evaluation_semantics import assess_configuration, compile_config
from .evaluation_trace import parse_trace, assess_trace
from .evaluation_framework import digest_file, read, write_csv, write_json


def expected_plan(raw,config):
    """Use frozen, explicitly recorded reference samples, never actual agent values."""
    from .plans import resolve
    from .text_plan import TextPlan, operations_for
    evaluation=raw.get('evaluation') or {}
    rows=evaluation.get('expected_samples')
    if rows:
        totals={r['total_volume_ul'] for r in rows};doses={r['droplet_volume_ul'] for r in rows}
        if len(totals)!=1 or len(doses)!=1:raise ValueError('Heterogeneous pilot reference requires manual review')
        plan=TextPlan(dilutions={r['well']:r['factor'] for r in rows},prints=[(r['well'],r['paper_position']) for r in rows],
                      total_volume_ul=next(iter(totals)),droplet_volume_ul=next(iter(doses)),
                      drops_per_position=rows[0].get('drops_per_spot',1),replicates=rows[0].get('replicates',1))
    else:
        expected=evaluation.get('expected') or {}
        rows=expected.get('dilutions') or [];prints=expected.get('prints') or []
        if not rows or not prints:raise ValueError('No frozen quantitative scientific reference retained')
        plan=TextPlan(dilutions={r['well']:r['factor'] for r in rows},prints=[(r['source'],r['destination']) for r in prints],
                      total_volume_ul=rows[0]['total_ul'],droplet_volume_ul=prints[0]['volume_ul'],
                      drops_per_position=prints[0]['drops'],replicates=expected.get('replicates',1))
    resolved=resolve(operations_for(plan),copy.deepcopy(config))
    if not resolved.ok:raise ValueError('; '.join(resolved.errors))
    return resolved.compiled.config


def evaluate_legacy_archive(root,policy_path=None):
    root=Path(root).resolve();tolerances,policy=load_policy(policy_path)
    suffix=('-'+hashlib.sha256(json.dumps(policy,sort_keys=True).encode()).hexdigest()[:10]) if policy_path else ''
    out=root/'evaluation'/(VERSION+suffix);out.mkdir(parents=True,exist_ok=True)
    comparisons=[];checks=[];inputs={};limitations=[]
    for path in sorted(root.glob('*/results.json')):
        raw=read(path);folder=path.parent
        context=dict(run_id=folder.name,experiment=str(raw.get('experiment','unknown')),model=raw.get('model'),
                     condition=raw.get('condition') or ('without' if '_without_' in folder.name else 'with'),trial=None,
                     part=raw.get('part','pilot'),session_id=folder.name)
        log=CheckLog(tolerances,context);evaluation=raw.get('evaluation') or {}
        # Only calls retained by the original agent trial establish execution.
        calls=(raw.get('agent') or {}).get('tool_calls')
        if calls is None and (folder/'tool_calls.json').exists():calls=read(folder/'tool_calls.json')
        calls=calls or []
        built=any(c.get('name')=='build_protocol' and c.get('ok') and (c.get('result') or {}).get('built') for c in calls)
        simulated=any(c.get('name')=='simulate_protocol' and c.get('ok') and (c.get('result') or {}).get('passed') for c in calls)
        combined=[c for c in calls if c.get('name')=='validate_build_simulate' and not (c.get('result') or {}).get('error')]
        # Retain combined-tool evidence only when the result explicitly records
        # simulation; an evaluator simulation flag alone is insufficient.
        if combined:
            built=built or any((c.get('result') or {}).get('protocol_file') or (c.get('result') or {}).get('built') for c in combined)
            simulated=simulated or any((c.get('result') or {}).get('simulation_passed') or (c.get('result') or {}).get('simulated') for c in combined)
        build_hashes=[(c.get('result') or {}).get('protocol_sha256') or (c.get('result') or {}).get('sha256')
                      for c in calls if c.get('name')=='build_protocol' and c.get('ok')]
        protocols=list((folder/'agent_tool_builds').glob('*/protocol.py')) if (folder/'agent_tool_builds').exists() else []
        matched=[p for p in protocols if any(isinstance(h,str) and len(h)>=16 and digest_file(p).startswith(h) for h in build_hashes)]
        evidence_folder=matched[-1].parent if matched else folder
        linked=bool(matched)
        if not linked:
            log.add('pilot/actual_configuration','scientific_accuracy','Link the assessed configuration to the original agent artifact',
                    True,None,status='NOT_EVALUATED',error_type='unverified_agent_configuration')
        cfg_path=evidence_folder/'config.yaml'
        try:
            if not cfg_path.exists():raise ValueError('Original configuration missing')
            config=yaml.safe_load(cfg_path.read_text(encoding='utf-8'))
            expected=expected_plan(raw,config)
            assessment=assess_configuration(config,expected,str(raw.get('request','')),tolerances=tolerances,context=context)
            if not linked:
                for row in assessment['checks']:
                    row['mandatory']=False;row['comparison_scope']='Unlinked legacy evaluator reconstruction; not verified actual agent execution'
            log.records.extend(assessment['checks'])
            # These pilot config/log files may have been produced by the old
            # evaluator. Trace conformance is diagnostic, not agent credit.
            if (evidence_folder/'simulation.log').exists():
                trace=parse_trace((evidence_folder/'simulation.log').read_text(encoding='utf-8',errors='replace'))
                proof=assess_trace(trace,
                                   compile_config(config),config,tolerances=tolerances,context=context)
                for row in proof:
                    row['category']='procedural_accuracy';row['check_id']='pilot_diagnostic/'+row['check_id']
                    row['mandatory']=bool(linked and simulated);row['evidence_artifact']=str(evidence_folder/'simulation.log')
                log.records.extend(proof)
                if linked:
                    log.add('pilot/trace_completion','execution_success','Retained agent-tool trace completed successfully',True,trace['complete'],error_type='incomplete_pilot_execution')
        except Exception as exc:
            log.add('pilot/scientific_reference','scientific_accuracy','Compare against a retained authoritative scientific reference',
                    'Original quantitative reference and configuration',str(exc),status='NOT_EVALUATED',error_type='missing_pilot_reference')
        for key,value in [('agent_generated_protocol',bool(built)),('agent_simulated_protocol',bool(simulated))]:
            log.add('pilot/'+key,'execution_success','Verify actual agent action: '+key,True,value,
                    status='PASS' if value else 'NOT_EVALUATED',error_type='unverified_pilot_agent_action',severity='major')
        log.add('pilot/provenance','execution_success','Verify original agent-artifact linkage and unaltered configuration history',
                True,linked,status='PASS' if linked else 'NOT_EVALUATED',error_type='incomplete_legacy_provenance',severity='major')
        if linked:
            log.add('pilot/final_response','execution_success','Agent returned its final execution outcome',
                    True,(folder/'agent_response.txt').exists() and bool((folder/'agent_response.txt').read_text(encoding='utf-8').strip()),error_type='missing_final_response')
        if (raw.get('agent') or {}).get('error'):
            log.add('pilot/unrecovered_error','execution_success','Original agent completed without an unresolved error',
                    '',raw['agent']['error'],error_type='unrecovered_agent_error')
        summary=log.summary()
        status='FAIL' if summary['overall']['status']=='FAIL' else 'PASS' if summary['overall']['status']=='PASS' else None
        old=evaluation.get('outcome') or raw.get('status') or 'NOT_EVALUATED'
        reason=('Original agent build matched the retained tool hash, configuration and completed trace; frozen scientific requirements assessed.' if linked else
                'Scientific parameters reviewed where frozen references exist; original agent-artifact linkage NOT_EVALUATED. No final experimental verdict is assigned from an evaluator simulation.')
        comparisons.append({**context,'original_result':old,'updated_result':status,
                            'assessment_completeness':'EVALUATED' if status else 'NOT_EVALUATED','attribution':'assessed_pilot_evidence' if linked else 'incomplete_legacy_evidence',
                            **{k:v['status'] for k,v in summary['categories'].items()},'reason_for_change':reason,'evidence_artifact':str(path),
                            'cohort':'November pilot; excluded from two-part study totals'})
        checks.extend(log.records)
        limitations.append(dict(session=folder.name,reason=reason))
        for name in ('results.json','original_results.json','config.yaml','protocol.py','simulation.log','tool_calls.json','request.json'):
            artifact=folder/name
            if artifact.exists():inputs[str(artifact)]=digest_file(artifact)
        if linked:
            for name in ('config.yaml','protocol.py','simulation.log'):
                artifact=evidence_folder/name
                if artifact.exists():inputs[str(artifact)]=digest_file(artifact)
    write_csv(out/'evaluation_checks.csv',checks)
    write_csv(out/'original_vs_updated.csv',comparisons)
    write_json(out/'evaluation_summary.json',dict(version=VERSION,cohort='legacy pilot',comparisons=comparisons,limitations=limitations))
    write_json(out/'evaluator_metadata.json',dict(version=VERSION,policy=policy,input_sha256=inputs,agent_runs=0,llm_calls=0,protocol_executions=0,
                                                 interpretation='Evidence-limited retrospective review; NOT_EVALUATED is not an experiment outcome or model failure.'))
    return comparisons
