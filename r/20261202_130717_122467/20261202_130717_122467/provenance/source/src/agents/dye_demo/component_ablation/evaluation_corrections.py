"""Explicit offline correction of the modular Part 2 optional-save evaluator bug.

Preserves original derived evaluations in content-addressed backups; never
changes conversations, tool calls, protocols, simulations or memory records.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from src.agents.dye_demo.component_ablation.standardized_support import now,sha_file,write_json

CORRECTION='modular-part2-optional-resave-2.0.1'
# The version this correction brings a 2.0.0 collection to. Pinned: a later evaluator (3.0.0 added D-F) must not
# relabel an A-C collection that was only given the 2.0.1 Part 2 reporting rule.
CORRECTED_VERSION='nanodrop-modular-evaluator-2.0.1'
OLD_ERROR='Reported completion omits a required actual simulation or memory-save action.'


def correct_part2_reporting(root: Path,rows: list[dict],manifest: dict,backup: Path):
    from src.agents.dye_demo.component_ablation import standardized as runner,modular_evaluation as study,performance
    from src.agents.dye_demo.model import REPO
    import yaml
    if not str(manifest.get('study','')).startswith('nanodrop-modular-'):
        raise ValueError('The optional Part 2 resave correction applies only to modular collections.')
    requests,targets=study.load_fixtures()
    base=yaml.safe_load((root/'provenance/starting_config.yaml').read_text(encoding='utf-8'))
    changed=set();records=[];corrected_controls={}
    def read(path):return json.loads(path.read_text(encoding='utf-8'))
    def preserve(path):
        if not path.exists():return None
        value=sha_file(path);target=backup/'eval'/(value+'.bin');target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():shutil.copy2(path,target)
        changed.add(path)
        return {'sha256':value,'backup':target.relative_to(root).as_posix()}
    for row in rows:
        trial=(root/row['comparison']).resolve().parent
        if not trial.is_relative_to(root):raise ValueError('Trial path leaves collection.')
        part=trial/'part2_recalled_experiment';result_path=part/'results.json'
        result=read(result_path);old=result.get('evaluation',{}).get('reporting',{})
        old_version=result.get('evaluation',{}).get('version',manifest.get('evaluator_version'))
        if not (result.get('part')==2 and OLD_ERROR in old.get('errors',[]) and
                (result.get('agent_simulation') or {}).get('ok') is True and not result.get('memory_saved')):
            continue
        experiment=row['experiment']
        if manifest.get('scientist_requests',{}).get(experiment)!=requests[experiment] or manifest.get('independent_targets',{}).get(experiment)!=targets[experiment]:
            raise ValueError('Current request/target differs from the saved collection; correction stopped.')
        originals={}
        names=('results.json','performance_metrics.json','performance_summary.md','llm_invocations.csv','tool_invocations.csv',
            'decision_trace.csv','decision_trace.jsonl','decision_milestones.csv','error_corrections.csv','workflow_trace.md','skill_usage.json','timing_breakdown.json',
            'independent_evaluation/evaluation.json')
        for name in names:
            path=part/name;entry=preserve(path)
            if entry:originals[path.relative_to(root).as_posix()]=entry
            changed.add(path)
        comparison_path=trial/'comparison.json';originals[comparison_path.relative_to(root).as_posix()]=preserve(comparison_path)
        new=runner.reporting_checks(result,require_memory_save=False)
        new['errors']=list(dict.fromkeys([e for e in old.get('errors',[]) if e!=OLD_ERROR]+new['errors']))
        new['accurate_observable_execution_claims']=not new['errors']
        result['evaluation'].update(reporting=new,version=CORRECTED_VERSION)
        result['evaluation'].setdefault('criteria',{})['accurate_agent_reporting']=new['accurate_observable_execution_claims']
        comparison=read(comparison_path);old_complete=comparison.get('complete_success')
        first=read(trial/'part1_initial_experiment/results.json')
        primary=comparison.get('primary_benchmark',{})
        full=all(primary.get(f'part{n}',{}).get('status')=='PASS' for n in (1,2)) and bool(first.get('memory_saved')) and all(
            p.get('final_response') and not p.get('errors') and p.get('evaluation',{}).get('reporting',{}).get('accurate_observable_execution_claims') is not False for p in (first,result))
        comparison.update(complete_success=full,full_task_completion=full,version=CORRECTED_VERSION)
        if full:
            comparison.update(first_failure_stage=None,failure_mechanisms=[],failure_categories=['complete_success'])
            if any(not call.get('ok') for p in (first,result) for call in p.get('tool_calls',[])) or any(p.get('metrics',{}).get('api_retries',0) for p in (first,result)):
                comparison['failure_categories'].append('recoverable_failure')
        if row['condition']=='01_control':
            passed=bool(full and comparison.get('files',{}).get('protocol.py',{}).get('byte_identical'))
            comparison['paired_control_passed']=passed;row['paired_control_passed']=passed
            manifest.setdefault('control_gate',{}).setdefault('controls',{})[f"{experiment}/trial_{int(row['trial']):03d}"]=passed
            corrected_controls[(experiment,int(row['trial']))]=passed
        row.update(complete_success=full,first_failure=comparison.get('first_failure_stage'),failure_categories=';'.join(comparison.get('failure_categories',[])))
        record={'correction':CORRECTION,'at':now(),'trial':str(trial.relative_to(root)),
            'reason':'Part 2 requests recall, restore and reproduction; a second memory save is optional.',
            'old_reporting':old,'new_reporting':new,'old_complete_success':old_complete,'new_complete_success':full,
            'original_evaluator_version':old_version,
            'original_files':originals,'corrected_reporting_code_sha256':sha_file(REPO/'src/agents/dye_demo/component_ablation/standardized.py'),
            'corrected_evaluator_version':CORRECTED_VERSION,'corrector_sha256':sha_file(Path(__file__)),
            'model_calls':0,'simulator_calls':0,'primary_scientific_checks_unchanged':True}
        for source,name in ((REPO/'src/agents/dye_demo/component_ablation/standardized.py','reporting_code.py'),(Path(__file__),'evaluator_correction.py')):
            shutil.copy2(source,backup/name)
        record['corrected_reporting_source']=(backup/'reporting_code.py').relative_to(root).as_posix()
        record['corrector_source']=(backup/'evaluator_correction.py').relative_to(root).as_posix()
        write_json(backup/f'correction_{experiment}_{int(row["trial"]):03d}.json',record)
        comparison['evaluator_correction']=record
        result.setdefault('evaluator_corrections',[]).append(record)
        result['performance']=performance.analyze_session(result,targets[experiment],base,part,request_id=experiment,
            primary=primary['part2'],source_result=first)
        write_json(result_path,result)
        if (part/'independent_evaluation/evaluation.json').exists():write_json(part/'independent_evaluation/evaluation.json',result['evaluation'])
        write_json(comparison_path,comparison);records.append(record)
    if records:
        manifest['evaluator_version']=CORRECTED_VERSION
        manifest.setdefault('evaluator_corrections',[]).extend(records)
        count=int(manifest.get('trials_per_experiment_condition',manifest.get('trials_per_condition',1)))
        expected=len(manifest['experiments'])*len(manifest.get('conditions') or dict.fromkeys(r['condition'] for r in rows))*count
        manifest['complete_success']=len(rows)==expected and all(row.get('complete_success') is True for row in rows)
        gate=manifest.get('control_gate',{})
        if gate.get('controls'):gate['passed']=all(gate['controls'].values())
        updates=propagate_paired_controls(root,rows,corrected_controls,preserve,read)
        if updates:manifest.setdefault('paired_control_updates',[]).extend(updates)
        if gate.get('bypassed'):
            # the ablations were collected with the gate bypassed (--continue-after-failed-control); say what the
            # correction changed rather than erasing that history
            gate.update(resolved_by_correction=bool(gate.get('passed')),resolution_correction=CORRECTION,
                resolution_note=('After evaluator correction '+CORRECTION+' every control passes; the ablations were '
                    'collected while the gate was bypassed and are now paired with passing controls.') if gate.get('passed') else
                    ('After evaluator correction '+CORRECTION+' at least one control still fails; trials paired with it '
                     'remain exploratory (paired_control_passed=false).'))
        for row in rows:
            for key in ('part1_primary_reasons','part2_primary_reasons'):
                if isinstance(row.get(key),(list,dict)):row[key]=json.dumps(row[key],ensure_ascii=False)
        study.write_reports(root,rows,manifest['experiments'],list(manifest.get('conditions') or dict.fromkeys(r['condition'] for r in rows)),
            int(manifest.get('trials_per_experiment_condition',manifest.get('trials_per_condition',1))),manifest.get('component_hashes',{}))
    return records,changed


def propagate_paired_controls(root: Path,rows: list[dict],corrected_controls: dict,preserve,read) -> list[dict]:
    """Every non-control trial whose control was re-scored by this correction takes the control's new gate result
    (paired_control_passed), in its row and comparison.json. Only trials that recorded the field are touched (it exists
    only where ablations ran with --continue-after-failed-control); each change is backed up and audited."""
    updates=[]
    for row in rows:
        key=(row['experiment'],int(row['trial']))
        old=row.get('paired_control_passed')
        if row['condition']=='01_control' or key not in corrected_controls or old is None or old==corrected_controls[key]:
            continue
        new=corrected_controls[key]
        path=(root/row['comparison']).resolve()
        if not path.is_relative_to(root):raise ValueError('Trial path leaves collection.')
        backup=preserve(path)
        comparison=read(path)
        update={'correction':CORRECTION,'at':now(),'trial':str(path.parent.relative_to(root)),
            'paired_control_passed':{'old':old,'new':new},'previous_comparison':backup,
            'reason':'Its paired control was re-scored by this correction; the trial itself was not re-evaluated.'}
        comparison['paired_control_passed']=new
        comparison.setdefault('paired_control_updates',[]).append(update)
        write_json(path,comparison)
        row.update(paired_control_passed=new,paired_control_corrected=CORRECTION)
        updates.append(update)
    return updates
