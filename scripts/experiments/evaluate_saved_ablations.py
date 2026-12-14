#!/usr/bin/env python3
"""Independently re-evaluate saved ablations, without agents, cloud calls or simulation."""
from pathlib import Path
import argparse
import json
import sys

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection',nargs='?',type=Path,help='Directory containing experiment_manifest.json')
    parser.add_argument('--all',action='store_true',help='Evaluate all unique saved collections in the supplied roots')
    parser.add_argument('--roots',nargs='+',type=Path,default=[REPO/'r',REPO/'ablation_results_generalized',REPO/'ablation_results_standardized',REPO/'ablation_results',REPO/'ablation_results_claude'])
    parser.add_argument('--policy',type=Path,help='Centralized evaluation tolerance policy YAML')
    parser.add_argument('--output',type=Path,help='Single-collection evaluation destination')
    parser.add_argument('--comparison-output',type=Path,default=REPO/'r/analysis/semantic_evaluation_20261214',help='Cross-collection comparison destination')
    args=parser.parse_args(argv)
    if not args.collection and not args.all:parser.error('Provide a collection or --all')
    if args.all and (args.collection or args.output):parser.error('--all cannot be combined with a single collection/output')
    from src.agents.dye_demo.component_ablation.evaluation_framework import evaluate_collection,write_csv,write_json
    selected={};duplicates=[]
    paths=[args.collection/'experiment_manifest.json'] if args.collection else [p for root in args.roots if root.exists() for p in root.rglob('experiment_manifest.json')]
    for path in paths:
        manifest=json.loads(path.read_text(encoding='utf-8'))
        key=(manifest.get('run_id',path.parent.name),manifest.get('model'),manifest.get('study'))
        if key in selected:
            duplicates.append(dict(run_id=key[0],source=str(path.parent),canonical=str(selected[key])))
            continue
        selected[key]=path.parent
    comparisons=[];failures=[];metadata=[]
    for folder in selected.values():
        print(f'[evaluation] {folder}',flush=True)
        try:
            result=evaluate_collection(folder,policy_path=args.policy,output=args.output)
            comparisons.extend(result['comparisons']);metadata.append(dict(source=str(folder),observed=result['observed_sessions'],statuses=result['statuses']))
            print(f"  {result['observed_sessions']} observed: {result['statuses']}",flush=True)
        except Exception as exc:
            failures.append(dict(source=str(folder),status='NOT_EVALUATED',reason=f'{type(exc).__name__}: {exc}'))
            print(f'  NOT_EVALUATED: {type(exc).__name__}: {exc}',flush=True)
    pilots=[]
    if args.all:
        from src.agents.dye_demo.component_ablation.evaluation_legacy import evaluate_legacy_archive
        for root in args.roots:
            if (root/'manifest.json').exists() and not (root/'experiment_manifest.json').exists():
                print(f'[legacy evidence review] {root}',flush=True)
                pilots.extend(evaluate_legacy_archive(root,args.policy))
    dest=args.comparison_output;dest.mkdir(parents=True,exist_ok=True)
    write_csv(dest/'original_vs_updated.csv',comparisons)
    write_csv(dest/'legacy_pilot_review.csv',pilots)
    write_json(dest/'collections.json',dict(collections=metadata,duplicates=duplicates,not_evaluated=failures,legacy_pilot_sessions=len(pilots),agent_runs=0,llm_calls=0,simulations=0))
    lines=['# Original versus updated saved-run evaluation','',f'Unique collections evaluated: {len(metadata)}. Duplicate copies excluded: {len(duplicates)}. Collections needing evidence review: {len(failures)}.','',
           '| Model | Experiment | Condition | Part | Original | Updated | Reason |','|---|---|---|---|---|---|---|']
    for row in comparisons:
        if row['updated_result']=='NOT_ATTEMPTED':continue
        lines.append('| '+' | '.join(str(row.get(k,'' )).replace('|','/').replace('\n',' ') for k in ('model','experiment','condition','part','original_result','updated_result','reason_for_change'))+' |')
    (dest/'COMPARISON_REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(f'Comparison: {dest}',flush=True)
    return 1 if failures else 0


if __name__=='__main__':raise SystemExit(main())
