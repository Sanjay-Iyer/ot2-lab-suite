"""Saved-evidence study summaries, portable XLSX export and descriptive figures.

No model invocations or scientific feedback. Heavy exports run after collection.
"""
from __future__ import annotations
import csv
import json
import math
import statistics
import textwrap
import traceback
from collections import defaultdict
from pathlib import Path
from typing import Any

from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.component_ablation.performance import write_csv
from src.agents.dye_demo.component_ablation.performance_usage import TOKEN_FIELDS
from src.agents.dye_demo.component_ablation.standardized_support import write_json, scrub

CONDITIONS=('01_control','02_without_schema','03_without_skills','04_without_tools','05_without_memory')
COLORS=('#245b80','#ce843b','#279285','#8a949d','#865ca6')
NAMES=('Control','No schema','No skills','No tools','No memory')
DEFINITIONS='docs/ai_dye_demo/MODULAR_METRIC_DEFINITIONS.md'


def read_json(path):return json.loads(path.read_text(encoding='utf-8'))


def read_csv(path: Path):
    if not path.exists():return []
    rows=list(csv.DictReader(path.open(encoding='utf-8',newline='')))
    for row in rows:
        for key,value in row.items():
            if value=='':row[key]=None
            elif key.endswith('_id') or key in ('condition','request_id','trial_id','session_id'):continue
            elif value in ('True','False'):row[key]=value=='True'
            else:
                try:
                    parsed=json.loads(value)
                    if isinstance(parsed,(dict,list,int,float,bool)):row[key]=parsed
                except (ValueError,TypeError):pass
    return rows


def descriptive(values):
    values=[v for v in values if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)]
    return dict(n=len(values),mean=statistics.mean(values) if values else None,median=statistics.median(values) if values else None,
                minimum=min(values) if values else None,maximum=max(values) if values else None,
                sample_standard_deviation=statistics.stdev(values) if len(values)>1 else None)


def markdown_table(title,rows,columns):
    def cell(value):
        if value is None:return 'UNAVAILABLE'
        if isinstance(value,float):return f'{value:.4f}'
        if isinstance(value,(list,dict)):return json.dumps(value,ensure_ascii=False).replace('|','\\|')
        return str(value).replace('|','\\|').replace('\n','; ')
    return '\n'.join([f'## {title}','', '| '+' | '.join(columns)+' |','|'+'---|'*len(columns),
        *['| '+' | '.join(cell(row.get(key)) for key in columns)+' |' for row in rows]])+'\n'


def collect(root: Path, trial_rows: list[dict]):
    tables={key:[] for key in ('sessions','llm','tools','decisions','milestones','errors','skills','schema','timing','reuse','infrastructure')}
    for trial in trial_rows:
        parent=(root/trial['comparison']).parent
        for part,name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
            folder=parent/name
            if not (folder/'performance_metrics.json').exists():continue
            data=read_json(folder/'performance_metrics.json');summary=data['summary'];summary['session_path']=folder.relative_to(root).as_posix()
            timing=data['timing'];milestones=data['milestones'];m={r['milestone']:r for r in milestones}
            result=read_json(folder/'results.json');usage=read_json(folder/'skill_usage.json')
            row={**summary,**{key:timing.get(key) for key in ('wall_clock_seconds','pacing_adjusted_wall_clock_seconds','loop_seconds','pacing_seconds',
                 'model_initialization_seconds','model_invocation_seconds','tool_execution_seconds','infrastructure_recovery_seconds')},
                 'time_to_correct_plan_seconds':m['correct_complete_plan'].get('elapsed_seconds'),
                 'turns_to_correct_plan':m['correct_complete_plan'].get('returned_turns'),
                 'tokens_to_correct_plan':m['correct_complete_plan'].get('total_tokens'),
                 'correct_plan_milestone':m['correct_complete_plan']['status'],
                 'simulation_success':bool((result.get('agent_simulation') or {}).get('ok')) if 'agent_simulation' in result else None,
                 'independent_simulation_success':result.get('evaluation',{}).get('independent_simulation',{}).get('ok') if isinstance(result.get('evaluation',{}).get('independent_simulation'),dict) else None,
                 'skill_count':len(usage['distinct_modules']),'skill_names':usage['distinct_modules'],
                 'api_retries':result.get('metrics',{}).get('api_retries'),'initialization_retries':result.get('metrics',{}).get('initialization_retries'),
                 'network_diagnostics_seconds':result.get('metrics',{}).get('network_diagnostics_seconds'),
                 'retry_wait_seconds':result.get('metrics',{}).get('retry_wait_seconds'),
                 'failure_reasons':trial.get(f'part{part}_primary_reasons'),
                 'row_type':'SESSION'}
            # Full nested earliest-error/unique-tool records remain in JSON; concise
            # workbook rows refer to their event rather than duplicating raw text.
            row['earliest_incorrect_decision_event']=(row.pop('earliest_incorrect_decision',None) or {}).get('event_id')
            tables['sessions'].append(row)
            identity={key:summary[key] for key in ('request_id','condition','trial_id','session_id','part')}
            identity['session_path']=row['session_path']
            for key,filename in [('llm','llm_invocations.csv'),('tools','tool_invocations.csv'),('decisions','decision_trace.csv'),('milestones','decision_milestones.csv'),('errors','error_corrections.csv')]:
                tables[key]+=[{**identity,**record,'session_path':row['session_path']} for record in read_csv(folder/filename)]
            tables['schema'] += [{**identity,**record,'session_path':row['session_path']} for record in data['schema_analysis']]
            tables['timing'].append({**identity,**timing})
            tables['skills'].append({**identity,'available_skills':usage['available'],'retrieval_attempts':usage['retrieval_attempts'],
                'distinct_module_count':len(usage['distinct_modules']),'distinct_modules':usage['distinct_modules'],'repeated_module_reads':usage['repeated_module_reads'],
                'content_tokens':None,'content_tokens_unavailable_reason':usage['content_tokens']})
            tables['infrastructure'].append({**identity,**{key:row.get(key) for key in ('infrastructure_status','api_retries','initialization_retries',
                'network_diagnostics_seconds','retry_wait_seconds','infrastructure_recovery_seconds')},'native_transport_requests':result.get('metrics',{}).get('native_transport_requests')})
            common=read_json(root/'experiment_manifest.json').get('component_hashes',{})
            actual=result.get('component_hashes')
            tables['reuse'].append({**identity,'matches_collection_component_hashes':actual==common if actual is not None else None,
                'component_hashes':actual,'experiment_specific_code_modifications':0 if actual==common else None,
                'experiment_specific_skill_modifications':0 if actual==common else None,'experiment_specific_schema_modifications':0 if actual==common else None,
                'experiment_specific_tool_modifications':0 if actual==common else None,'experiment_specific_harness_modifications':0 if actual==common else None,
                'experiment_specific_protocol_generator_modifications':0 if actual==common else None})
    return tables


def relative_comparisons(sessions):
    keys=('llm_invocations',*TOKEN_FIELDS,'tool_calls','model_invocation_seconds','wall_clock_seconds','pacing_adjusted_wall_clock_seconds',
          'first_attempt_accuracy','final_decision_accuracy','decision_coverage','time_to_correct_plan_seconds')
    rows=[]
    for row in sessions:
        if row['condition']=='01_control':continue
        control=next((r for r in sessions if r['condition']=='01_control' and r['request_id']==row['request_id'] and r['part']==row['part'] and r['trial_id'].split('/')[-1]==row['trial_id'].split('/')[-1]),None)
        for key in keys:
            a=row.get(key);b=control.get(key) if control else None
            valid=control is not None and control['primary_outcome']=='PASS' and isinstance(a,(int,float)) and isinstance(b,(int,float))
            rows.append({**{k:row.get(k) for k in ('request_id','condition','part','trial_id','session_id')},'metric':key,'observed':a,'control':b,
                'absolute_difference':a-b if valid else None,'percentage_difference':100*(a-b)/b if valid and b!=0 else None,
                'comparison_scope':'BOTH SUCCESSFUL' if control and row['primary_outcome']==control['primary_outcome']=='PASS' else 'INCOMPLETE/INCONCLUSIVE TASK; workload only',
                'reference_validated':control['primary_outcome']=='PASS' if control else False})
    return rows


def condition_totals(sessions):
    rows=[]
    additive=('llm_invocations','returned_responses','failed_invocations',*TOKEN_FIELDS,'tool_calls','successful_tool_calls','failed_tool_calls',
              'wall_clock_seconds','pacing_adjusted_wall_clock_seconds','model_invocation_seconds','tool_execution_seconds','pacing_seconds',
              'infrastructure_recovery_seconds','unique_incorrect_decisions','corrected_decision_categories','unresolved_incorrect_decisions')
    for condition in CONDITIONS:
        sample=[r for r in sessions if r['condition']==condition]
        if not sample:continue
        row=dict(condition=condition,row_type='CONDITION TOTAL',request_id='ALL REQUESTS',part='BOTH',observed_sessions=len(sample))
        for key in additive:
            values=[r.get(key) for r in sample]
            row[key]=sum(values) if all(v is not None for v in values) else None
        rows.append(row)
    return rows


def runtime_totals(root: Path,trials: list[dict]):
    """Sum disjoint active trial windows; do not include gaps between requests."""
    measured=[{**row,'seconds':read_json(root/row['comparison']).get('trial_timing',{}).get('total_runtime_seconds')} for row in trials]
    rows=[]
    for scope,key in [('EXPERIMENT','experiment'),('CONDITION','condition')]:
        for name in dict.fromkeys(r[key] for r in measured):
            values=[r['seconds'] for r in measured if r[key]==name];known=[v for v in values if v is not None]
            rows.append(dict(scope=scope,name=name,attempted_trials=len(values),measured_trials=len(known),
                active_trial_runtime_seconds=sum(known) if known and len(known)==len(values) else None,
                boundary='Sum of recorded two-part trial windows, including evaluation/analysis; excludes inter-trial gaps and final collection reporting.'))
    return rows


def write_workbook(path: Path, sheets: list[tuple[str,list[dict]]]):
    """Portable Python product export, usable on WORK without Codex desktop tools."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment,Font,PatternFill
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.utils import get_column_letter
    wb=Workbook();wb.remove(wb.active)
    for name,rows in sheets:
        ws=wb.create_sheet(name)
        columns=list(dict.fromkeys(key for row in rows for key in row)) or ['status','reason']
        ws.append(columns)
        for row in rows:
            cells=[]
            for key in columns:
                value=row.get(key)
                if value is None:value='UNAVAILABLE'
                elif isinstance(value,(dict,list,tuple)):value=json.dumps(value,ensure_ascii=False,separators=(',',':'))
                elif isinstance(value,str) and value.startswith('='):value="'"+value
                if isinstance(value,str) and len(value)>600:
                    source={'Component Reuse':'COMPONENT_REUSE.csv','Tool Usage':row.get('session_path','')+'/tool_invocations.csv',
                            'LLM Usage':row.get('session_path','')+'/llm_invocations.csv',
                            'Schema Analysis':row.get('session_path','')+'/performance_metrics.json',
                            'Skill Usage':row.get('session_path','')+'/skill_usage.json',
                            'Errors and Corrections':row.get('session_path','')+'/error_corrections.csv',
                            'Decision Accuracy':row.get('session_path','')+'/performance_metrics.json',
                            'Decision Milestones':'DECISION_MILESTONES.csv',
                            'Timing Breakdown':row.get('session_path','')+'/timing_breakdown.json',
                            'Infrastructure':row.get('session_path','')+'/results.json'}.get(name,'STUDY_METRICS.json')
                    value=f"Detailed {key}: {source}; session={row.get('session_id','collection')}; event={row.get('event_id',row.get('result_event_id','not applicable'))}."
                cells.append(value)
            ws.append(cells)
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions;ws.sheet_view.showGridLines=False
        for cell in ws[1]:
            cell.font=Font(name='Calibri',size=11,bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='245B80')
            cell.alignment=Alignment(wrap_text=True,vertical='center')
        for index,key in enumerate(columns,1):
            values=[str(ws.cell(row,index).value or '') for row in range(1,ws.max_row+1)]
            width=min(64,max(16,len(key)*.85+3,min(58,max(map(len,values),default=0))))
            if key in ('session_id','trial_id','session_path'):width=52
            if name in ('Study Overview','Metric Definitions'):width=44 if index==1 else 110
            ws.column_dimensions[get_column_letter(index)].width=width
            fmt='0.0%' if any(word in key for word in ('accuracy','coverage','success_rate')) and 'count' not in key and 'outcome' not in key else '0.000' if key.endswith('_seconds') else '#,##0'
            for row in range(2,ws.max_row+1):
                cell=ws.cell(row,index);cell.font=Font(name='Calibri',size=10,color='213647')
                cell.alignment=Alignment(vertical='top',wrap_text=True)
                if isinstance(cell.value,(int,float)) and not isinstance(cell.value,bool):cell.number_format=fmt
                if row%2==0:cell.fill=PatternFill('solid',fgColor='EEF3F6')
            for value,color in [('PASS','D4EADF'),('FAIL','F2D8D5'),('INCONCLUSIVE','FFF0CA'),('NOT RUN','E5E9ED')]:
                ws.conditional_formatting.add(f'{get_column_letter(index)}2:{get_column_letter(index)}{max(2,ws.max_row)}',
                    CellIsRule(operator='equal',formula=['"'+value+'"'],fill=PatternFill('solid',fgColor=color)))
        for row in range(1,ws.max_row+1):
            lines=max((sum(max(1,len(textwrap.wrap(line,width=max(10,int(ws.column_dimensions[cell.column_letter].width*.8)))))
                           for line in str(cell.value or '').split('\n')) for cell in ws[row]),default=1)
            ws.row_dimensions[row].height=min(409,max(30,lines*15+10))
    wb.save(path)


def export_study(root: Path, trials: list[dict], experiments: list[str], *, make_figures=False):
    tables=collect(root,trials);sessions=tables['sessions']
    reference_file=root/'control_reference.json'
    references=read_json(reference_file).get('reference_sessions',[]) if reference_file.exists() else []
    relative=relative_comparisons(sessions+references)
    totals=condition_totals(sessions);runtimes=runtime_totals(root,trials);manifest=read_json(root/'experiment_manifest.json')
    for row in totals:row['active_trial_runtime_seconds']=next((r['active_trial_runtime_seconds'] for r in runtimes if r['scope']=='CONDITION' and r['name']==row['condition']),None)
    label=manifest.get('data_classification','Observed autonomous sessions; see original evidence')
    statistics_rows=[]
    for condition in CONDITIONS:
        for part in (1,2):
            sample=[r for r in sessions if r['condition']==condition and r['part']==part]
            for metric in ('llm_invocations',*TOKEN_FIELDS,'tool_calls','wall_clock_seconds','pacing_adjusted_wall_clock_seconds',
                           'first_attempt_accuracy','final_decision_accuracy','decision_coverage','time_to_correct_plan_seconds'):
                statistics_rows.append(dict(condition=condition,part=part,metric=metric,**descriptive(r.get(metric) for r in sample),
                    interpretation='Descriptive across heterogeneous requests and observed replicates; not identical repetitions or statistical significance.'))
    summary={'data_classification':label,'performance_version':'observable-performance-2.0.0','session_count':len(sessions),'trial_count':len(trials),
             'experiments':experiments,'sessions':sessions,'condition_totals':totals,'runtime_totals':runtimes,'descriptive_statistics':statistics_rows,
             'reference_sessions':references,'reference_session_count':len(references),
             'figure_generation':{'requested':bool(make_figures),'status':'PENDING' if make_figures else 'NOT_REQUESTED'},
             'control_relative_comparisons':relative,'collection_runtime_seconds':manifest.get('total_runtime_seconds'),
             'limitations':['Incomplete-task costs are not successful-task efficiency.','Unavailable metrics are not zero.',
                'Accuracy denominators and decision coverage must be read together.','Different scientific requests are not identical independent repetitions.']}
    write_json(root/'STUDY_METRICS.json',summary);write_csv(root/'STUDY_METRICS.csv',sessions+totals)
    write_csv(root/'DECISION_MILESTONES.csv',tables['milestones']);write_csv(root/'COMPONENT_REUSE.csv',tables['reuse'])
    write_csv(root/'CONTROL_RELATIVE.csv',relative);write_csv(root/'DESCRIPTIVE_STATISTICS.csv',statistics_rows)
    write_csv(root/'RUNTIME_TOTALS.csv',runtimes)
    primary=read_csv(root/'primary_results.csv')
    sections=['# Generalized NanoDrop study summary','',label,'',
              'Primary scientific execution is separate from persistence. INCONCLUSIVE is not a scientific/architectural failure. NOT RUN means no data were collected.','',
              f"Previously collected control sessions referenced: {len(references)}. These are excluded from new-session counts, condition totals, statistics and figures. Their saved costs are used only for paired comparisons; see control_reference.json.",'',
              markdown_table('Table 1 — Primary scientific outcomes',primary,list(primary[0]) if primary else ['condition']),
              markdown_table('Table 2 — Computational performance',sessions,['request_id','condition','trial_id','session_id','part','llm_invocations','input_tokens','output_tokens','reasoning_tokens','total_tokens','tool_calls','model_invocation_seconds','wall_clock_seconds','pacing_adjusted_wall_clock_seconds']),
              markdown_table('Table 3 — Observable decision performance',sessions,['request_id','condition','trial_id','session_id','part','first_attempt_accuracy','final_decision_accuracy','decision_coverage','time_to_correct_plan_seconds','turns_to_correct_plan','tokens_to_correct_plan','correct_plan_milestone','unique_incorrect_decisions','correction_episodes','unresolved_incorrect_decisions']),
              markdown_table('Table 4 — Procedural reliability',sessions,['request_id','condition','trial_id','session_id','part','validation_failures','failed_tool_calls','plan_revisions','repeated_operations_for_review','simulation_success','appropriate_abstention','unsupported_execution_claims']),
              markdown_table('Table 5 — Modularity and component reuse',tables['reuse'],['request_id','condition','trial_id','session_id','part','matches_collection_component_hashes','experiment_specific_code_modifications','experiment_specific_skill_modifications','experiment_specific_schema_modifications','experiment_specific_tool_modifications','experiment_specific_harness_modifications','experiment_specific_protocol_generator_modifications']),
              markdown_table('Table 6 — Control-relative comparisons',relative,['request_id','condition','trial_id','session_id','part','metric','observed','control','absolute_difference','percentage_difference','comparison_scope']),
              markdown_table('Table 7 — Earliest observed failures',sessions,['request_id','condition','trial_id','session_id','part','primary_outcome','earliest_incorrect_decision_event','failure_reasons','correct_plan_milestone','first_plan_outcome']),
              'A repeated operation is a review candidate, not automatically wasted effort. Raw messages/results remain in session events; all checkpoints reference event IDs.\n']
    (root/'STUDY_SUMMARY.md').write_text('\n'.join(sections),encoding='utf-8')
    definition=(REPO/DEFINITIONS).read_text(encoding='utf-8')
    (root/'METRIC_DEFINITIONS.md').write_text(definition,encoding='utf-8')
    definition_rows=[]
    for line in definition.splitlines():
        if line.startswith('| ') and not line.startswith('| Metric '):
            cells=[c.strip() for c in line.split('|')[1:-1]]
            if cells and not all(set(c)<=set('-: ') for c in cells):definition_rows.append(dict(metric=cells[0],definition='; '.join(cells[1:])))
    overview=[dict(metric='Data classification',value=label),dict(metric='Observed sessions',value=len(sessions)),dict(metric='Observed two-part trials',value=len(trials)),
              dict(metric='Previously collected control sessions referenced',value=len(references)),
              dict(metric='Scientific requests',value=', '.join(experiments)),dict(metric='Scope',value='Descriptive study; simulation only'),
              dict(metric='Missing values',value='UNAVAILABLE, NOT REACHED or NOT APPLICABLE; never fabricated zero'),
              dict(metric='Refresh',value='Static evidence export, regenerated by the runner; not an editable calculation model')]
    sheets=[('Study Overview',overview),('PASS-FAIL Matrix',primary)]
    for experiment in experiments:
        subset=[r for r in sessions if r['request_id']==experiment]
        folder=root/f'experiment_{experiment}';folder.mkdir(exist_ok=True)
        write_json(folder/'experiment_metrics.json',dict(data_classification=label,sessions=subset,
            runtime=next((r for r in runtimes if r['scope']=='EXPERIMENT' and r['name']==experiment),None),
            control_relative=[r for r in relative if r['request_id']==experiment]))
        write_csv(folder/'experiment_metrics.csv',subset)
        compare=[r for r in trials if r['experiment']==experiment]
        write_csv(folder/'ablation_comparison.csv',compare)
        (folder/'experiment_summary.md').write_text('# Experiment '+experiment+'\n\n'+label+'\n\n'+markdown_table('Session results',subset,
            ['condition','trial_id','session_id','part','primary_outcome','scientific_correctness','first_plan_outcome','first_attempt_accuracy','decision_coverage','llm_invocations','total_tokens','wall_clock_seconds']),encoding='utf-8')
        (folder/'ablation_comparison.md').write_text(markdown_table('Control-relative workload and outcomes',[r for r in relative if r['request_id']==experiment],
            ['condition','trial_id','session_id','part','metric','observed','control','absolute_difference','percentage_difference','comparison_scope']),encoding='utf-8')
        sheets.append((f'Experiment {experiment}',subset))
    # Keep all requested experiment sheets visible even for a selected subset.
    from src.agents.dye_demo.component_ablation.modular_evaluation import load_fixtures
    for experiment in load_fixtures()[0]:
        if experiment not in experiments:sheets.append((f'Experiment {experiment}',[dict(status='NOT RUN',reason='Not selected')]))
    sheets += [('Session Metrics',sessions+totals+references),('LLM Usage',tables['llm']),('Tool Usage',tables['tools']),
               ('Decision Accuracy',[{k:r.get(k) for k in ('request_id','condition','trial_id','session_id','part','first_correct','first_assessable','first_attempt_accuracy','final_correct','final_assessable','final_decision_accuracy','observed_categories','applicable_categories','decision_coverage','unique_incorrect_decisions','corrected_decision_categories','unresolved_incorrect_decisions','first_status_counts','final_status_counts')} for r in sessions]),
               ('Decision Milestones',tables['milestones']),('Errors and Corrections',tables['errors']),('Skill Usage',tables['skills']),
               ('Schema Analysis',tables['schema']),('Timing Breakdown',tables['timing']),('Component Reuse',tables['reuse']),
               ('Infrastructure',tables['infrastructure']),('Metric Definitions',definition_rows)]
    write_workbook(root/'STUDY_RESULTS.xlsx',sheets)
    if make_figures:
        try:
            write_figures(root,tables,experiments,label)
            summary['figure_generation']['status']='COMPLETED'
        except Exception as exc:
            summary['figure_generation'].update(status='FAILED',error=scrub(f'{type(exc).__name__}: {exc}'))
            (root/'figure_generation_error.txt').write_text(scrub(traceback.format_exc()),encoding='utf-8')
            print('[reporting] Optional figures failed; data reports are saved. See figure_generation_error.txt.',flush=True)
    write_json(root/'STUDY_METRICS.json',summary)
    with (root/'STUDY_SUMMARY.md').open('a',encoding='utf-8') as stream:
        stream.write('\nFigure generation: '+summary['figure_generation']['status']+'. Optional reporting; scientific outcomes are unchanged.\n')
    return summary


def write_figures(root: Path,tables: dict,experiments: list[str],label: str):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import ListedColormap
    folder=root/'figures';folder.mkdir(exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','savefig.dpi':300})
    sessions=tables['sessions'];data_rows=[];manifest=[]
    def save(fig,name,caption):
        fig.text(.01,.005,('OFFLINE SYNTHETIC TRACE — NOT LLM RESULTS. ' if 'SYNTHETIC' in label.upper() else '')+caption,fontsize=7,ha='left',va='bottom',wrap=True)
        fig.tight_layout(rect=(0,.055,1,.96))
        for extension in ('png','svg'):fig.savefig(folder/(name+'.'+extension),bbox_inches='tight',dpi=300)
        plt.close(fig);manifest.append(dict(file=name,caption=caption))
    def grouped(number,title,field,units):
        fig,axes=plt.subplots(1,len(experiments),figsize=(max(5,4.2*len(experiments)),4.3),squeeze=False)
        for experiment,ax in zip(experiments,axes[0]):
            for index,condition in enumerate(CONDITIONS):
                for part,offset in ((1,-.18),(2,.18)):
                    sample=[r for r in sessions if r['request_id']==experiment and r['condition']==condition and r['part']==part]
                    values=[r.get(field) for r in sample if isinstance(r.get(field),(int,float)) and not isinstance(r.get(field),bool)]
                    value=statistics.mean(values) if values else None
                    incomplete=any(r['primary_outcome']!='PASS' for r in sample)
                    bar=ax.bar(index+offset,value if value is not None else 0,width=.34,color=COLORS[index],alpha=1 if part==1 else .55,hatch='//' if incomplete else None)
                    if value is None:ax.text(index+offset,.02,'N/A',rotation=90,ha='center',va='bottom',transform=ax.get_xaxis_transform(),fontsize=6)
                    data_rows.append(dict(figure=number,experiment=experiment,condition=condition,part=part,metric=field,n=len(values),mean=value,incomplete_task=incomplete))
            ax.set_xticks(range(5),NAMES,rotation=28,ha='right');ax.set(title=f'Experiment {experiment}',ylabel=units)
        fig.suptitle(title,fontsize=13)
        save(fig,f'figure_{number:02d}_{field}', 'Opaque=Part 1; translucent=Part 2. Hatched bars include incomplete/inconclusive tasks; lower cost does not establish better successful-task efficiency. N/A=unavailable/not reached. Replicates: mean of available values; n in figure_data.csv.')
    fig,ax=plt.subplots(figsize=(10,4.3));columns=[(e,p) for e in experiments for p in (1,2)]
    matrix=np.full((5,len(columns)),np.nan)
    for i,c in enumerate(CONDITIONS):
        for k,(e,p) in enumerate(columns):
            sample=[r for r in sessions if r['condition']==c and r['request_id']==e and r['part']==p]
            assessed=[r for r in sample if r['primary_outcome'] in ('PASS','FAIL')]
            passed=sum(r['primary_outcome']=='PASS' for r in assessed)
            if assessed:matrix[i,k]=passed/len(assessed)
            ax.text(k,i,f'{passed}/{len(assessed)}' if assessed else 'N/A',ha='center',va='center',fontsize=10)
    ax.imshow(matrix,vmin=0,vmax=1,cmap=ListedColormap(['#f2d8d5','#d4eadf']),aspect='auto')
    ax.set_xticks(range(len(columns)),[f'{e} P{p}' for e,p in columns]);ax.set_yticks(range(5),NAMES);ax.set_title('Scientific execution and legitimate reproduction: PASS / assessed')
    save(fig,'figure_01_scientific_success','INCONCLUSIVE excluded from assessed denominator; not counted as architectural failure. Part 1 persistence is separate. N/A includes not run/no assessable outcomes.')
    # Booleans are converted explicitly for first-plan accuracy plotting.
    for r in sessions:r['_first_plan_numeric']=float(r['first_attempt_complete_plan_accuracy']) if r.get('first_attempt_complete_plan_accuracy') is not None else None
    grouped(2,'First-attempt complete plan accuracy','_first_plan_numeric','Fraction correct')
    fig,axes=plt.subplots(1,2,figsize=(10,4.5))
    for part,ax in enumerate(axes,1):
        for c,color,name in zip(CONDITIONS,COLORS,NAMES):
            points=[r for r in sessions if r['part']==part and r['condition']==c and r.get('final_decision_accuracy') is not None]
            ax.scatter([r['final_decision_accuracy'] for r in points],[r['decision_coverage'] for r in points],label=name,color=color,s=45,alpha=.8)
        ax.set(xlim=(-.03,1.03),ylim=(-.03,1.03),xlabel='Final assessable decision accuracy',ylabel='Decision coverage',title=f'Part {part}')
    axes[1].legend(fontsize=7,loc='lower left');save(fig,'figure_03_decision_accuracy_coverage','One point per observed session with assessable decisions; overlapping points are retained. Read accuracy with coverage and task status. No inferred internal reasoning.')
    for number,title,field,units in [(4,'Observable LLM invocations','llm_invocations','Calls'),(5,'Provider total token consumption','total_tokens','Tokens'),
        (6,'Provider-reported reasoning/thought consumption','reasoning_tokens','Tokens'),(7,'Attempted tool calls','tool_calls','Calls'),
        (8,'Time to first correct complete represented plan','time_to_correct_plan_seconds','Event elapsed seconds'),
        (9,'Returned turns to first correct complete plan','turns_to_correct_plan','Returned turns'),
        (10,'Tokens to first correct complete plan','tokens_to_correct_plan','Cumulative provider total tokens')]:grouped(number,title,field,units)
    fig,axes=plt.subplots(1,2,figsize=(11,4.5))
    for ax,field,title in zip(axes,('unique_incorrect_decisions','correction_episodes'),('Unique incorrect decision categories','Observed correction episodes')):
        for i,(c,color) in enumerate(zip(CONDITIONS,COLORS)):
            values=[r[field] for r in sessions if r['condition']==c]
            ax.bar(i,statistics.mean(values) if values else 0,color=color)
            if not values:ax.text(i,0,'N/A',ha='center')
        ax.set_xticks(range(5),NAMES,rotation=25,ha='right');ax.set_title(title);ax.set_ylabel('Mean per observed session')
    save(fig,'figure_11_errors_corrections','Descriptive across heterogeneous requests and parts; not identical repetitions. Error categories and correction episodes are different counts; coverage/primary outcomes are reported separately.')
    fig,axes=plt.subplots(1,len(experiments),figsize=(4.2*len(experiments),4.4),squeeze=False)
    for e,ax in zip(experiments,axes[0]):
        for i,(c,color) in enumerate(zip(CONDITIONS,COLORS)):
            sample=[r for r in sessions if r['request_id']==e and r['condition']==c]
            for key,offset,alpha in [('wall_clock_seconds',-.18,1),('pacing_adjusted_wall_clock_seconds',.18,.5)]:
                vals=[r[key] for r in sample if r.get(key) is not None]
                ax.bar(i+offset,statistics.mean(vals) if vals else 0,width=.34,color=color,alpha=alpha,hatch='//' if any(r['primary_outcome']!='PASS' for r in sample) else None)
                if not vals:ax.text(i+offset,0,'N/A',rotation=90,fontsize=6)
        ax.set_xticks(range(5),NAMES,rotation=28,ha='right');ax.set(title=f'Experiment {e}',ylabel='Mean session wall seconds')
    save(fig,'figure_12_wall_vs_adjusted','Opaque=worker wall time; translucent=wall minus actual request pacing. Parts pooled descriptively within each request; incomplete tasks hatched. Adjusted time is not pure computation.')
    fig,ax=plt.subplots(figsize=(10,4.8));bottom=np.zeros(5)
    decomposition_fields=('pacing_seconds','model_invocation_seconds','tool_execution_seconds','model_initialization_seconds','loop_seconds')
    complete={c:[r for r in sessions if r['condition']==c and all(r.get(k) is not None for k in decomposition_fields)] for c in CONDITIONS}
    for field,color,labeltext in [('pacing_seconds','#a8b3bd','Pacing'),('model_invocation_seconds','#245b80','Model invocation'),
                                  ('tool_execution_seconds','#279285','Tools'),('model_initialization_seconds','#d3a342','Model initialization')]:
        values=[statistics.mean(r[field] for r in complete[c]) if complete[c] else np.nan for c in CONDITIONS]
        ax.bar(range(5),values,bottom=bottom,label=labeltext,color=color);bottom+=values
        data_rows += [dict(figure=13,condition=c,metric=field,n=len(complete[c]),mean=value if math.isfinite(value) else None) for c,value in zip(CONDITIONS,values)]
    residual=[]
    for i,c in enumerate(CONDITIONS):
        vals=[r['loop_seconds'] for r in complete[c]]
        residual.append(max(0,statistics.mean(vals)-bottom[i]) if vals else np.nan)
        if not vals:ax.text(i,.02,'N/A',transform=ax.get_xaxis_transform(),ha='center')
    ax.bar(range(5),residual,bottom=bottom,label='Residual loop overhead',color='#c9b7cd')
    ax.set_xticks(range(5),NAMES);ax.set_ylabel('Mean observed agent-loop seconds');ax.legend(fontsize=7,ncol=3)
    save(fig,'figure_13_timing_decomposition','Complete-case session means only, with n in figure_data.csv; N/A means no complete timing observation. Model/init include failed-call time; diagnostics/retry waits are in residual and separately quantified in JSON. Process/evaluator time is outside the loop.')
    skills=sorted({name for r in sessions for name in r['skill_names']})
    fig,ax=plt.subplots(figsize=(8,max(3,len(skills)*.45)))
    matrix=np.array([[sum(name in r['skill_names'] for r in sessions if r['request_id']==e) for e in experiments] for name in skills]) if skills else np.zeros((1,len(experiments)))
    ax.imshow(matrix,cmap='Blues',aspect='auto');ax.set_xticks(range(len(experiments)),experiments);ax.set_yticks(range(len(skills) or 1),skills or ['None retrieved'])
    for i in range(matrix.shape[0]):
        for k in range(matrix.shape[1]):ax.text(k,i,str(int(matrix[i,k])),ha='center',va='center')
    ax.set_title('Actual skill-module reuse across scientific requests');save(fig,'figure_14_skill_reuse','Cells count sessions retrieving each unchanged module, including dependencies returned in a composed call. Retrieval does not prove internal use. No-skills arms contribute no retrievals.')
    fig,ax=plt.subplots(figsize=(8,3.5));groups=('Skills','Schemas','Tools / harness / generator')
    baseline=read_json(root/'experiment_manifest.json').get('component_hashes',{})
    matrix=np.full((len(experiments),len(groups)),np.nan)
    for i,e in enumerate(experiments):
        values=[r['component_hashes'] for r in tables['reuse'] if r['request_id']==e]
        if values and all(v is not None for v in values):
            matrix[i,0]=float(all(v.get('skills')==baseline.get('skills') for v in values))
            matrix[i,1]=float(all(v.get('plan_schema')==baseline.get('plan_schema') and v.get('response_schema')==baseline.get('response_schema') for v in values))
            matrix[i,2]=float(all(v.get('implementation')==baseline.get('implementation') for v in values))
    ax.imshow(matrix,vmin=0,vmax=1,cmap=ListedColormap(['#f2d8d5','#d4eadf']),aspect='auto');ax.set_xticks(range(3),groups);ax.set_yticks(range(len(experiments)),experiments)
    for i in range(len(experiments)):
        for k in range(3):ax.text(k,i,'MATCH' if matrix[i,k]==1 else 'CHANGED' if matrix[i,k]==0 else 'UNKNOWN',ha='center',va='center')
    ax.set_title('Recorded component hashes versus collection baseline');save(fig,'figure_15_component_reuse','A MATCH verifies selected implementation/schema/skill hashes, not an entire environment. Exact per-session hashes and modification fields are in COMPONENT_REUSE.csv.')
    fig,ax=plt.subplots(figsize=(12,max(4,len(sessions)*.28)))
    for index,r in enumerate(sessions):
        data=[row for row in tables['milestones'] if row.get('session_id')==r['session_id'] and row.get('status')=='REACHED']
        ax.scatter([row['elapsed_seconds'] for row in data],[index]*len(data),color=COLORS[CONDITIONS.index(r['condition'])],s=14)
    ax.set_yticks(range(len(sessions)),[f"{r['request_id']} {r['condition']} {r['trial_id'].rsplit('/',1)[-1]} P{r['part']}" for r in sessions],fontsize=6)
    ax.set(xlabel='Recorded milestone event elapsed seconds',title='Observable decision and workflow milestones');ax.invert_yaxis()
    save(fig,'figure_16_observable_timeline','Each point is a reached, event-linked milestone. Unreached/unavailable milestones are explicitly listed in DECISION_MILESTONES.csv, not plotted at zero. Event elapsed origin differs from worker process origin.')
    write_json(folder/'figure_manifest.json',manifest);write_csv(folder/'figure_data.csv',data_rows)
