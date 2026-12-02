"""Exploratory figures; measured counts, no stochastic-replicate inference."""
from collections import Counter
from pathlib import Path
import json
import math

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch

from run_analysis import CONDITIONS,LABELS,COLORS,write_csv


def make_plots(data,conditions,startup,out):
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'figure.facecolor':'white','axes.facecolor':'white','svg.fonttype':'none','pdf.fonttype':42})
    plots=out/'plots';plots.mkdir(exist_ok=True);sessions=data['sessions'];captions=[]
    def export(fig,name,rows,caption,fields=None):
        fig.savefig(plots/(name+'.png'),dpi=200,bbox_inches='tight',facecolor='white')
        fig.savefig(plots/(name+'.svg'),bbox_inches='tight',facecolor='white')
        write_csv(plots/(name+'_source.csv'),rows,fields)
        captions.append((name,caption));plt.close(fig)
    def labels(ax):
        ax.set_xticks(range(5),['Control','Without\nschema','Without\nskills','Without\ntools','Without\nmemory'])
    def strip(ax,metric,ylabel,title):
        for j,condition in enumerate(CONDITIONS):
            for part,marker,offset in ((1,'o',-.12),(2,'^',.12)):
                values=[r[metric] for r in sessions if r['condition']==condition and r['part']==part and r[metric] is not None]
                if not values:continue
                xs=j+offset+np.linspace(-.06,.06,len(values))
                ax.scatter(xs,values,color=COLORS[j],marker=marker,s=30,edgecolors='white',linewidth=.5,zorder=3)
                ax.plot([j+offset-.08,j+offset+.08],[np.median(values)]*2,color='black',lw=1.8,zorder=4)
        labels(ax);ax.set_ylabel(ylabel);ax.set_title(title,loc='left',fontweight='bold');ax.grid(axis='y',alpha=.18)
        ax.plot([],[],marker='o',ls='',color='gray',label='Part 1, n=6 tasks')
        ax.plot([],[],marker='^',ls='',color='gray',label='Part 2, n=6 tasks')
        ax.legend(frameon=False,fontsize=8)

    # 1: all 60 primary classifications.
    matrix=np.empty((6,10))
    for i,e in enumerate('ABCDEF'):
        for j,c in enumerate(CONDITIONS):
            for part in (1,2):
                status=next(r['primary_status'] for r in sessions if (r['experiment'],r['condition'],r['part'])==(e,c,part))
                matrix[i,j*2+part-1]=1 if status=='PASS' else 0 if status=='FAIL' else .5
    fig,ax=plt.subplots(figsize=(12,4.5));ax.imshow(matrix,cmap=ListedColormap(['#D55E00','#999999','#009E73']),vmin=0,vmax=1,aspect='auto')
    for i in range(6):
        for j in range(10):ax.text(j,i,'PASS' if matrix[i,j]==1 else 'FAIL' if matrix[i,j]==0 else 'NA',ha='center',va='center',color='white',fontsize=9,fontweight='bold')
    ax.set_yticks(range(6),list('ABCDEF'));ax.set_ylabel('Experiment (one trial each)')
    ax.set_xticks(range(10),[f'{LABELS[j//2]}\nP{j%2+1}' for j in range(10)],rotation=35,ha='right')
    ax.set_title('Primary task outcome across all 60 sessions',loc='left',fontweight='bold')
    export(fig,'01_primary_outcome_heatmap',sessions,'Primary PASS/FAIL, six fixed tasks × five conditions × two parts (n=60 sessions). FAIL is task noncompletion, not necessarily scientific reasoning error or software failure.',
           ['experiment','condition','trial','part','primary_status','recomputed_primary_status','comparison_source'])

    fig,ax=plt.subplots(figsize=(9,4.5));x=np.arange(5)
    for part,offset,hatch in ((1,-.19,''),(2,.19,'//')):
        values=[r[f'part{part}_success_rate']*100 for r in conditions]
        ax.bar(x+offset,values,.36,color=COLORS,hatch=hatch,edgecolor='white' if not hatch else 'black',lw=.5,label=f'Part {part}')
        for j,value in enumerate(values):ax.text(j+offset,value+2,f"{conditions[j][f'part{part}_pass']}/6",ha='center',fontsize=9)
    labels(ax);ax.set_ylim(0,116);ax.set_ylabel('Primary success across six tasks (%)');ax.legend(frameon=False,ncol=2)
    ax.set_title('Part 1 execution and Part 2 reproduction',loc='left',fontweight='bold')
    export(fig,'02_success_rates',conditions,'Six heterogeneous tasks per condition/part, one trial each. Fractions summarize this task set, not repeated estimates of a stochastic success probability.')

    fig,(a,b)=plt.subplots(1,2,figsize=(13,4.5))
    correct=np.array([r['scientific_correct'] for r in conditions]);incorrect=np.array([r['scientific_incorrect'] for r in conditions]);unknown=np.array([r['scientific_unassessed'] for r in conditions])
    a.bar(x,correct,color='#009E73',label='Correct');a.bar(x,incorrect,bottom=correct,color='#D55E00',label='Incorrect')
    a.bar(x,unknown,bottom=correct+incorrect,color='#CCCCCC',hatch='//',label='Unassessed')
    labels(a);a.set_ylim(0,13);a.set_ylabel('Sessions (n=12 per condition)');a.set_title('a  Recorded scientific assessment',loc='left',pad=38);a.legend(frameon=False,fontsize=8,ncol=3,loc='lower left',bbox_to_anchor=(0,1.01))
    for k,(field,title) in enumerate((('agent_simulation_success','Agent simulation'),('protocol_generated','Agent protocol'),('memory_saved','Memory saved'))):
        b.bar(x+(k-1)*.24,[r[field] for r in conditions],.23,color=COLORS,hatch=['','//','..'][k],edgecolor='black',lw=.3,label=title)
    labels(b);b.set_ylabel('Recorded successes / 12 sessions');b.set_ylim(0,13);b.set_title('b  Execution and persistence',loc='left',pad=38);b.legend(frameon=False,fontsize=8,ncol=2,loc='lower left',bbox_to_anchor=(0,1.01))
    export(fig,'03_science_execution_persistence',conditions,'Saved evaluator science is true/false/unassessed; unassessed is not treated as wrong. Only F without-tools P1 has a final assessable plan, although all six P1 attempted plans can be independently checked. P2 re-saving is optional, so memory-save frequency is not primary success.')

    fig,ax=plt.subplots(figsize=(9,4.5));strip(ax,'llm_turns','Returned model turns per session','Agent decision-loop length')
    export(fig,'04_llm_turns',sessions,'Each dot is one task/part; horizontal ticks are medians within part. No inferential error bars. Turns and tool calls are not independent experimental replicates.',
           ['experiment','condition','part','llm_turns','primary_status','results_source'])

    fig,ax=plt.subplots(figsize=(10,4.8));bottom=np.zeros(5)
    fields=[('uncached_tokens_sum','Uncached input',''),('cached_tokens_sum','Cached input','//'),('output_tokens_sum','Candidate output','..'),('reasoning_tokens_sum','Provider thought tokens','xx')]
    tokenrows=[]
    for j,cond in enumerate(CONDITIONS):
        selected=[r for r in sessions if r['condition']==cond]
        tokenrows.append(dict(condition=cond,**{k:sum(r.get(k) or 0 for r in selected) for k in ('uncached_tokens','cached_tokens','output_tokens','reasoning_tokens','total_tokens')}))
    for key,label,hatch in fields:
        metric=key.removesuffix('_sum');values=np.array([r[metric] for r in tokenrows])/1000
        ax.bar(x,values,bottom=bottom,color=COLORS,hatch=hatch,edgecolor='black',lw=.4,label=label);bottom+=values
    labels(ax);ax.set_ylabel('Experimental tokens (thousands; 12 sessions/condition)');ax.legend(frameon=False,fontsize=8,ncol=2)
    ax.set_title('Input dominates total token consumption',loc='left',fontweight='bold')
    for j,total in enumerate(bottom):ax.text(j,total+5,f'{total:.1f}k',ha='center',fontsize=9)
    ax.set_ylim(0,max(bottom)*1.2)
    export(fig,'05_token_consumption',tokenrows,'Cached tokens are a subset of input and are shown as a partition, not added twice. Candidate output excludes separately reported thoughts. These are experimental-session tokens; the startup probe is separate. Lower usage in incomplete sessions is not superior task efficiency.')

    fig,ax=plt.subplots(figsize=(9,4.5));strip(ax,'tool_calls','Tool invocations per session','Tool usage, including refused attempts')
    export(fig,'06_tool_calls',sessions,'Tools condition removes execution/planning functions, not every read/memory function. Counts include attempted unavailable functions; inspect tool_calls.csv for dispatcher and domain outcomes.',
           ['experiment','condition','part','tool_calls','tool_rejections','primary_status','results_source'])

    components=[('model_seconds','Model + IPC','#0072B2'),('tool_seconds','Tools (includes agent simulations)','#009E73'),('other_agent_seconds','Other agent-loop overhead','#E69F00'),('outside_agent_worker_seconds','Worker imports/logging/other','#56B4E9'),('evaluator_seconds','Independent evaluation','#CC79A7')]
    runtime=[]
    for condition in CONDITIONS:
        subset=[r for r in sessions if r['condition']==condition]
        runtime.append(dict(condition=condition,**{key:sum(r[key] for r in subset) for key,_,_ in components}))
    fig,ax=plt.subplots(figsize=(10,4.8));bottom=np.zeros(5)
    for key,label,color in components:
        values=np.array([r[key] for r in runtime])/60
        ax.bar(x,values,bottom=bottom,color=color,label=label,edgecolor='white',lw=.4);bottom+=values
    labels(ax);ax.set_ylabel('Runtime (minutes / 12 sessions)');ax.set_title('Nonoverlapping session and evaluator runtime',loc='left',fontweight='bold',pad=54);ax.legend(frameon=False,fontsize=8,ncol=2,loc='lower left',bbox_to_anchor=(0,1.01))
    export(fig,'07_runtime_breakdown',runtime,'Additive partition of worker plus independent evaluator time. Agent simulation is a subset of tool time. Shared startup and controller/reporting residual are excluded rather than arbitrarily assigned to a condition. Failed/abstaining tasks often finish earlier.')

    fig,(a,b)=plt.subplots(1,2,figsize=(12,4.5));latencies=[]
    for j,condition in enumerate(CONDITIONS):
        values=np.array([r['latency_seconds'] for r in data['requests'] if r['condition']==condition and r.get('returned_response')])
        latencies.extend(values.tolist());bp=a.boxplot([values],positions=[j],widths=.55,patch_artist=True,showfliers=True)
        bp['boxes'][0].set_facecolor(COLORS[j]);a.text(j,values.max()+.3,f'n={len(values)}',ha='center',fontsize=8)
    labels(a);a.set_ylabel('Worker-observed request latency (s)');a.set_title('a  By condition',loc='left');a.set_ylim(0,max(latencies)*1.16)
    values=np.sort(latencies);b.plot(values,np.arange(1,len(values)+1)/len(values),color='#0072B2',lw=2)
    b.axhline(.95,color='gray',ls=':',lw=.8);b.set_xlabel('Request latency (s)');b.set_ylabel('Empirical cumulative fraction');b.set_title('b  All 318 returned requests',loc='left');b.grid(alpha=.15)
    export(fig,'08_llm_latency',data['requests'],'318 worker-observed invoke/response intervals include local IPC. Requests are nested in 60 sessions and are not independent task replicates. Successful SDK responses do not expose raw HTTP status; no request exception or retry was recorded.')

    labels_start=[];values=[];small=0
    for row in startup:
        if row['seconds']>=.5:labels_start.append(row['name'].replace('import:','Import '));values.append(row['seconds'])
        else:small+=row['seconds']
    labels_start.append('Other measured checks');values.append(small)
    report_total=data['manifest']['initialization']['startup_seconds']
    labels_start.append('Readiness bookkeeping residual');values.append(report_total-sum(values))
    fig,ax=plt.subplots(figsize=(10,5));y=np.arange(len(values));ax.barh(y,values,color=['#0072B2' if 'vertex' in n else '#009E73' if 'adc' in n else '#E69F00' if 'simulation' in n else '#999999' for n in labels_start])
    ax.set_yticks(y,labels_start);ax.invert_yaxis();ax.set_xlabel('Initialization duration (seconds)');ax.set_title(f'One recorded startup: {report_total/60:.2f} minutes',loc='left',fontweight='bold')
    for j,v in enumerate(values):ax.text(v+.5,j,f'{v:.2f}',va='center',fontsize=9)
    ax.set_xlim(0,max(values)*1.18)
    export(fig,'09_startup_timing',[dict(component=k,seconds=v) for k,v in zip(labels_start,values)],'One readiness run, not repeated startup measurements. Per-check durations plus bookkeeping reconcile to 202.313 s. The separately recorded entry-point bootstrap of 11.450 s is outside this readiness total and the manifest stopwatch.')

    taxonomy=Counter(r['category'] for r in data['failures']);names=list(taxonomy)
    readable={'parser_adapter_omission_and_missed_feedback':'Parser omission + missed feedback','execution_capabilities_removed':'Execution capability unavailable','persistent_memory_removed':'Prior episodic memory unavailable'}
    fig,ax=plt.subplots(figsize=(9,4));ys=np.arange(len(names));ax.barh(ys,[taxonomy[k] for k in names],color=['#E69F00' if 'parser' in k else '#D55E00' if 'execution' in k else '#CC79A7' for k in names])
    ax.set_yticks(ys,[readable.get(k,k) for k in names]);ax.invert_yaxis();ax.set_xlabel('Primary-failing sessions (disjoint analyst categories)');ax.set_title('Why 20 sessions did not meet the task endpoint',loc='left',fontweight='bold')
    for i,k in enumerate(names):ax.text(taxonomy[k]+.1,i,str(taxonomy[k]),va='center')
    ax.set_xlim(0,max(taxonomy.values())+2)
    export(fig,'10_failure_taxonomy',data['failures'],'Twenty primary-failing parts in 13 experiment-condition combinations. Categories summarize observed task failure, not counts of network exceptions. Schema C is confounded by deterministic text parsing; tools/memory limitations can coexist with correct reasoning or appropriate abstention.')

    # Additional informative plot: actual plan corruption despite correct submitted numbers.
    key=('C','02_without_schema',1,1);r=data['records'][key][1];target=data['manifest']['independent_targets']['C']
    resolved={d['well']:d['factor'] for d in r['evaluation']['resolved_plan'].get('dilutions',[])}
    rows=[dict(well=w,requested_factor=f,decoded_factor=resolved.get(w),printing_position=p) for w,f,p in zip(target['wells'],target['factors'],target['paper_positions'])]
    fig,ax=plt.subplots(figsize=(10,3.4));ax.axis('off')
    for i,row in enumerate(rows):
        ax.add_patch(plt.Rectangle((i*.19,.56),.17,.25,facecolor='#009E73',edgecolor='white'))
        ax.text(i*.19+.085,.685,f"{row['well']}\n{row['requested_factor']:g}x",ha='center',va='center',color='white',fontweight='bold')
        okay=row['decoded_factor'] is not None
        ax.add_patch(plt.Rectangle((i*.19,.13),.17,.25,facecolor='#009E73' if okay else '#D55E00',edgecolor='white'))
        ax.text(i*.19+.085,.255,f"{row['well']}\n"+(f"{row['decoded_factor']:g}x" if okay else 'OMITTED'),ha='center',va='center',color='white',fontweight='bold')
    ax.text(0,.92,'Submitted dilution plan: all five correct',fontsize=11,fontweight='bold')
    ax.text(0,.45,'Decoded configuration: first dilution lost; five prints retained',fontsize=11,fontweight='bold')
    ax.set_xlim(-.01,.96);ax.set_ylim(0,1)
    export(fig,'11_schema_C_parser_divergence',rows,'Experiment C without schema, Part 1: the first label "Dilution 1: 3x" is also read as ratio1:3 by the archived parser, leading to a factor/well multiplicity mismatch and omission of A8. The model submitted correct arithmetic; the accepted executable plan was wrong. No original evidence was repaired.')
    (plots/'CAPTIONS.md').write_text('# Exploratory figure captions\n\n'+ '\n\n'.join(f'## {name}\n\n{caption}' for name,caption in captions)+'\n',encoding='utf-8')
    (plots/'figure_manifest.json').write_text(json.dumps([dict(figure=name,caption=caption,png=name+'.png',svg=name+'.svg',source_csv=name+'_source.csv') for name,caption in captions],indent=2)+'\n',encoding='utf-8')
