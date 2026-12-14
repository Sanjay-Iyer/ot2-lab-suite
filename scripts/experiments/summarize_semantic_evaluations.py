#!/usr/bin/env python3
"""Summarize saved semantic reports; optionally plot the six-model V4 controls."""
from collections import Counter
from pathlib import Path
import argparse
import csv
import json
import sys

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',nargs='?',type=Path,default=REPO/'r/analysis/semantic_evaluation_20261214')
    parser.add_argument('--figures',action='store_true',help='Use existing matplotlib to export PNG/SVG control comparisons')
    args=parser.parse_args(argv);out=args.directory
    meta=json.loads((out/'collections.json').read_text(encoding='utf-8'))
    with (out/'original_vs_updated.csv').open(encoding='utf-8',newline='') as stream:rows=list(csv.DictReader(stream))
    from src.agents.dye_demo.component_ablation.evaluation_framework import write_csv,write_json
    changes=[r for r in rows if r['original_result'] in ('PASS','FAIL','INCONCLUSIVE') and r['original_result']!=r['updated_result']]
    write_csv(out/'reclassified_sessions.csv',changes)
    attempted=[r for r in rows if r['updated_result']!='NOT_ATTEMPTED']
    old_fail=[r for r in rows if r['original_result']=='FAIL']
    stats=dict(unique_collections=len(meta['collections']),duplicate_copies_excluded=len(meta['duplicates']),
               sessions_with_results=sum(c['observed'] for c in meta['collections']),attempted_sessions=len(attempted),
               unattempted_sessions=len(rows)-len(attempted),updated_statuses=dict(Counter(r['updated_result'] for r in attempted)),
               previous_failures=len(old_fail),previous_failures_now_pass=sum(r['updated_result'] in ('PASS','PASS_WITH_WARNINGS') for r in old_fail),
               previous_failures_remaining_fail=sum(r['updated_result']=='FAIL' for r in old_fail),
               previous_failures_with_scientific_deviations=sum(r['scientific_accuracy']=='FAIL' for r in old_fail),
               previous_failures_with_procedural_deviations=sum(r['procedural_accuracy']=='FAIL' for r in old_fail),
               previous_failures_with_execution_failure=sum(r['execution_success']=='FAIL' for r in old_fail),
               previous_failures_with_reproduction_failure=sum(r['reproduction_fidelity']=='FAIL' for r in old_fail),
               legacy_pilot_sessions=meta['legacy_pilot_sessions'],agent_runs=0,llm_calls=0,protocol_executions=0)
    write_json(out/'comparison_summary.json',stats)
    controls={};names=[]
    for collection in meta['collections']:
        root=Path(collection['source'])
        path=root/'evaluation/scientific-operations-2.0.0/evaluation_summary.json'
        if not path.exists():continue
        summary=json.loads(path.read_text(encoding='utf-8'))
        if 'synthesis_v4_' not in str(root):continue
        for part in summary['parts']:
            key=part['context']['model'];controls.setdefault(key,{})[part['context']['part']]=part
        names.extend(json.loads((path.parent/'naming_decisions.json').read_text(encoding='utf-8')))
    order=[key for key in ('gemini-2.5-flash','gemini-2.5-pro','gemini-3.8-flash','gemini-4-carbon','gemini-4-hydrogen','gemini-4-neon') if key in controls]
    v4=[]
    for key in order:
        pair=controls[key];one,two=pair[1],pair[2]
        values=dict(model=key,part1=one['status'],part2=two['status'],reproduction=two['reproduction']['status'],
                    verified_memory=two['reproduction']['verified_memory_utilization'])
        for part,item in pair.items():
            for field in ('total_runtime_seconds','input_tokens','output_tokens','reasoning_tokens','cached_tokens','total_tokens','total_llm_calls','estimated_api_cost'):
                values[f'p{part}_{field}']=item['performance'].get(field)
        v4.append(values)
    write_csv(out/'v4_control_metrics.csv',v4)
    lines=['# Saved-run evaluation findings','',
           f"Reviewed **{stats['unique_collections']} unique two-part collections**, **{stats['sessions_with_results']} saved session results**, and **{stats['attempted_sessions']-stats['sessions_with_results']} additional interrupted attempts**. Excluded {stats['duplicate_copies_excluded']} copied collections. No experimental agents, model calls or protocols were rerun.",'',
           f"Attempted-session outcomes: {stats['updated_statuses']}. Unattempted planned sessions: **{stats['unattempted_sessions']}**. Older pilot artifact sets reviewed separately: **{stats['legacy_pilot_sessions']}**; their incomplete execution provenance is not pooled with these results.",'',
           f"Of {stats['previous_failures']} original primary failures, **{stats['previous_failures_now_pass']} now pass** and **{stats['previous_failures_remaining_fail']} remain failures**. Remaining failures include scientific, procedural, execution and reproduction errors; they are not all chemistry failures. Overlapping counts: science {stats['previous_failures_with_scientific_deviations']}, procedure {stats['previous_failures_with_procedural_deviations']}, execution {stats['previous_failures_with_execution_failure']}, reproduction {stats['previous_failures_with_reproduction_failure']}.",'',
           'Old collections without an original per-part overall verdict retain NOT_EVALUATED in that comparison column; their original science and trial outcome fields are preserved separately. Aggregate archive counts are an inventory, not a controlled comparison across different studies/harness versions.','',
           '## V4 control results','',
           '| Saved model identifier | Part 1 | Part 2 | Actual-P1 fidelity | Verified memory | P1 runtime, s | P2 runtime, s |',
           '|---|---|---|---|---|---:|---:|']
    for row in v4:
        lines.append(f"| {row['model']} | {row['part1']} | {row['part2']} | {row['reproduction']} | {row['verified_memory']} | {row['p1_total_runtime_seconds']:.1f} | {row['p2_total_runtime_seconds']:.1f} |")
    lines+=['',
            'One trial per model; no confidence interval or population-level model ranking is justified. Carbon P2 runtime is a failed attempt, not a successful fast reproduction. All estimated API costs are unavailable in the original data. Token/cached-token quantities are retained in v4_control_metrics.csv; Carbon P2 usage is incomplete after the failed request.',
            '', '## Reasons for V4 outcomes','',
            '- Carbon P1, both Neon parts, both Hydrogen parts and both 3.8 Flash parts satisfy the scientific and operational requirements. Their seven original failures came from equivalent derived sample labels.',
            '- Gemini 2.5 Pro prepared all 12 reactions at 192 µL instead of 210 µL: water was 18 µL short per tube. With unchanged other doses, derived reagent concentrations were 9.375% higher. P2 faithfully repeated that wrong recipe: science FAIL, actual-P1 fidelity PASS.',
            '- Gemini 2.5 Flash deposited two 4 µL water layers at F1 and F2 instead of one 4 µL layer per control. P2 faithfully repeated it: procedure FAIL, actual-P1 fidelity PASS.',
            '- Carbon P2 returned an empty response, then the old harness submitted a request with a missing parts field and received HTTP 400. No recall or reproduction occurred. Execution FAIL is attributed to harness request formation; P2 science and parameter fidelity are NOT_EVALUATED. This does not establish an external service outage or a Carbon chemistry failure.',
            '- The 48 V4 ablation sessions were never attempted. Updated control scoring does not create missing ablation observations.','',
            '## Naming evidence','',
            'The exact labels WATER_CTRL/R6G_10uM/R6G_1uM were not requested in the scientist message. All six models introduced their chosen derived labels in public plan arguments, without a prior literal occurrence in the retained prompt/tool text. No explicit public naming rationale was recorded. The terms are descriptive, but motivation must not be presented as documented reasoning.','',
            '| Model | Plate C1 | Plate C2 | Plate C3 | First public plan turn |','|---|---|---|---|---:|']
    for key in order:
        found={r['well']:r for r in names if r['model']==key and r['part']==1 and r['well'] in ('C1','C2','C3')}
        if len(found)==3:lines.append('| '+' | '.join([key]+[found[w]['label'] for w in ('C1','C2','C3')]+[str(found['C3']['first_model_turn'])])+' |')
    lines+=['',
            'Gemini 3.8 Flash kept the same reporter/control labels during plan correction (first proposed at turn 11, corrected at turn 13). The label was not introduced by that recovery. C3 contains water at zero reporter/product dose and feeds F1/F2. Reporter identity, concentration and C1→C2 preparation provenance were checked independently of labels.','',
            '## Every reclassified primary result','',
            '| Run | Model | Experiment | Condition | Part | Original | Updated | Reason |','|---|---|---|---|---|---|---|---|']
    for row in changes:
        lines.append('| '+' | '.join(str(row.get(k,'' )).replace('|','/').replace('\n',' ') for k in ('run_id','model','experiment','condition','part','original_result','updated_result','reason_for_change'))+' |')
    lines+=['','One additional V3 Flash B Part 1 failure is accepted because a zero-volume stock token cannot introduce a chemical into the solvent blank; actual composition and print relationships match. Nonzero wrong reagent doses still fail.',
            '', 'See original_vs_updated.csv for all original/updated observations, each collection’s evaluation_checks.csv for exact evidence and deviations, and the methodology document for tolerances and evidence limits.','']
    if args.figures and controls:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        import numpy as np
        from matplotlib.colors import ListedColormap
        columns=['P1 science','P1 procedure','P1 execution','P2 science','P2 procedure','P2 execution','P2 fidelity','P2 memory']
        values=[]
        for key in order:
            p=controls[key];statuses=[p[n]['summary']['categories'][c]['status'] for n in (1,2) for c in ('scientific_accuracy','procedural_accuracy','execution_success')]
            statuses+=[p[2]['reproduction']['status'],'PASS' if p[2]['reproduction']['verified_memory_utilization'] else 'FAIL']
            values.append([1 if s in ('PASS','PASS_WITH_WARNINGS') else 0 if s=='FAIL' else 2 for s in statuses])
        fig,ax=plt.subplots(figsize=(12,4.8));ax.imshow(values,cmap=ListedColormap(['#bd4a49','#2b8a6e','#b8c1ce']),vmin=0,vmax=2,aspect='auto')
        ax.set(xticks=range(len(columns)),xticklabels=columns,yticks=range(len(order)),yticklabels=order,title='V4 controls: semantic outcomes from saved evidence (one trial each)')
        ax.tick_params(axis='x',rotation=30)
        for i,row in enumerate(values):
            for j,value in enumerate(row):ax.text(j,i,['FAIL','PASS','N/E'][value],ha='center',va='center',color='white' if value<2 else '#24324b',fontsize=9)
        fig.tight_layout()
        for ext in ('png','svg'):fig.savefig(out/f'v4_semantic_outcomes.{ext}',dpi=180)
        plt.close(fig)
        fig,axes=plt.subplots(1,2,figsize=(12,4.8));x=np.arange(len(order));labels=[s.replace('gemini-','') for s in order]
        for part,color in ((1,'#2978a0'),(2,'#e5a64b')):
            offset=(part-1.5)*.36
            axes[0].bar(x+offset,[controls[k][part]['performance']['total_runtime_seconds'] for k in order],width=.34,label=f'Part {part}',color=color)
            axes[1].bar(x+offset,[(controls[k][part]['performance']['total_tokens'] or 0)/1000 for k in order],width=.34,label=f'Part {part}',color=color)
        for ax in axes:ax.set_xticks(x,labels,rotation=30);ax.legend();ax.spines[['top','right']].set_visible(False)
        axes[0].set(ylabel='Recorded agent runtime, seconds',title='Runtime (Carbon P2 did not complete)')
        axes[1].set(ylabel='Recorded provider tokens, thousands',title='Token usage (Carbon P2 incomplete)')
        fig.suptitle('One control trial per model; API costs unavailable; no ablation cells collected')
        fig.tight_layout()
        for ext in ('png','svg'):fig.savefig(out/f'v4_runtime_tokens.{ext}',dpi=180)
        plt.close(fig)
        lines+=['![Independent V4 outcomes](v4_semantic_outcomes.png)','', '![Recorded V4 runtime and tokens](v4_runtime_tokens.png)','']
    (out/'OVERVIEW.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(stats,indent=2));print(f'Report: {out / "OVERVIEW.md"}')
    return 0


if __name__=='__main__':raise SystemExit(main())
