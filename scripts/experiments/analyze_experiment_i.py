#!/usr/bin/env python3
"""Render Experiment I from a finished collection. No model, worker or simulator is started."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.agents.dye_demo.benchmark_v5.analysis import read_rows, write_csv

plt.rcParams.update({'svg.fonttype':'none', 'font.family':'DejaVu Sans', 'font.size':10})
INK, MUTED, TEAL, BLUE, RED = '#142F43', '#436274', '#08665D', '#235B9E', '#9D412B'
PALE, GREEN, SKY, ROSE = '#EDF2F5', '#D9F1E7', '#E0EDFF', '#FCE6DC'


def page(letter, title, height=5):
    fig, ax = plt.subplots(figsize=(12, height))
    fig.subplots_adjust(0.035, 0.025, 0.965, 0.98)
    ax.set(xlim=(0,12), ylim=(height,0))
    ax.axis('off')
    ax.text(0,.34,letter,color=TEAL,size=17,weight='bold',va='center')
    ax.text(.46,.34,title,color=INK,size=16,weight='bold',va='center')
    return ax


def cell(ax, x, y, w, h, label, fill=PALE, color=INK, size=10, bold=False):
    ax.add_patch(Rectangle((x,y),w,h,fc=fill,ec='none'))
    ax.text(x+w/2, y+h/2, label, ha='center', va='center', color=color,
            weight='bold' if bold else 'normal', size=size, linespacing=1.35)


def save(ax, out, name):
    for fmt in ('png','svg'):
        ax.figure.savefig(out/(name+'.'+fmt), dpi=250, facecolor='white')
    plt.close(ax.figure)


def design_figures(out, space, tasks):
    ax = page('A', 'Independent sample choices define a restricted design space', 4.6)
    for i,(heading, options) in enumerate([
            ('3  Dilutions','2×    ·    3×    ·    6×'), ('2  Layer counts','1 or 2 layers of 4 µL'),
            ('2  Reporter options','None or 4 µL of 8 µM R6G')]):
        x = 4.13*i
        cell(ax,x,.83,3.72,.45,heading,SKY,BLUE,11,True)
        cell(ax,x,1.28,3.72,.62,options)
        if i<2:
            ax.text(x+3.92,1.4,'×',ha='center',va='center',size=17,color=MUTED)
    n = space['choices_per_sample']
    for i,s in enumerate(space['samples']):
        cell(ax,2.05*i,2.25,1.75,.9,f'{s}\n{n} choices',GREEN,TEAL,11,True)
        if i<3:
            ax.text(2.05*i+1.90,2.7,'×',ha='center',va='center',color=TEAL,size=14)
    cell(ax,8.26,2.25,3.72,.9,f"{n}⁴ = {space['theoretical']:,} assignments\n{space['feasible']:,} feasible in the twin",INK,'white',11,True)
    ax.text(0,3.68,f'{len(tasks)} workflow objectives   /   Only I4 fits this restricted space.',color=INK,weight='bold',size=11)
    ax.text(0,4.14,'The count describes assignments to four distinct samples. It excludes chemistry changes, serial paths and replicates.',color=MUTED)
    save(ax,out,'A_design_space')

    ax = page('B','How a scientific objective becomes a workflow',4.7)
    lines = [
        ('Fixed protocol','Existing I0 recipe','Replay prescribed steps','Original screen'),
        ('Configured protocol','User selects quantities,\nbranches and dependencies','Compile an explicit plan','I0–I5 expressible'),
        ('Full agent','Researcher describes\nscientific outcomes','Agent composes a plan\nwith shared operations','Validate and simulate\nin the digital twin')]
    for i,(heading,*items) in enumerate(lines):
        y = .9+i
        ax.text(0,y+.4,heading,va='center',color=INK,weight='bold',size=10)
        for j,label in enumerate(items):
            x = 2.43+3.31*j
            cell(ax,x,y,2.95,.8,label,[PALE,SKY,GREEN][i],[INK,BLUE,TEAL][i])
            if j<2:
                ax.text(x+3.13,y+.4,'→',ha='center',va='center',color=MUTED,size=14)
    ax.text(0,4.22,'Conceptual comparison. Configuration support is checked by compilation. Human effort and error rates were not measured.',color=MUTED)
    save(ax,out,'B_workflow_generation')

    ax = page('C','How the requested paths change after synthesis',7.05)
    keys = [('Baseline or retained',PALE,INK),('Modified',SKY,BLUE),('Removed',ROSE,RED),('Added or restored',GREEN,TEAL)]
    for i,(label,bg,fg) in enumerate(keys):
        cell(ax,i*3,.72,2.93,.38,label,bg,fg,9,True)
    for j,sample in enumerate(space['samples']):
        ax.text(2.39+2.74*j,1.46,sample,ha='center',weight='bold',color=INK)
    previous = None
    for i,t in enumerate(tasks):
        y = 1.65+i*.75
        ax.text(.12,y+.34,t['scenario'],size=12,weight='bold',color=INK,va='center')
        for j,sample in enumerate(space['samples']):
            spots = t['spots_factor_layers_reporter_uM'][sample]
            ag = t['silver_nmol'][j]
            old = previous['spots_factor_layers_reporter_uM'][sample] if previous else spots
            key = 0
            if not spots:
                label, key = 'Retain product\nNo downstream steps', 2
            elif len(spots)==4:
                label = f"Ag {ag} nmol   →   {spots[0][0]}× / {spots[-1][0]}×\n2 L   →   {spots[0][2]} or {spots[1][2]} µM"
                key = int(bool(previous and (ag!=previous['silver_nmol'][j] or spots!=old)))
            else:
                def path(spot):
                    f,l,r = spot
                    source = 'Undiluted' if f==1 else f'{f}×'
                    end = f'{r} µM' if r else 'no overlay'
                    return f'{source} → {l} L → {end}'
                if sample in t['via']:
                    label, key = f"{t['via'][sample]}× → {path(spots[0])}\n{len(spots)} replicate spots", 3
                else:
                    label = '\n'.join(path(s) for s in spots)
                    key = 3 if not old or len(spots)>len(old) else int(spots!=old)
            cell(ax,1.06+j*2.74,y,2.67,.68,label,*keys[key][1:],size=9)
        previous = t
    ax.text(0,6.46,'L = 4 µL product layer. Each matrix pairs both dilutions with both reporters. I1 silver amounts persist through I5.',color=MUTED)
    ax.text(0,6.79,'I4 removes the 2 µM screen. I5 adds a second D02 path and a required 3× precursor for D03. Controls are omitted here.',color=MUTED)
    save(ax,out,'C_progression')


SCIENCE = [('Reactions','reactions'), ('Product\npreps','product_preparations'),
           ('Reporter\npreps','reporter_preparations'), ('Product\nspots','printed_conditions'),
           ('Controls','controls'), ('Requested\nchanges','modifications'), ('Preserved','unchanged')]
COMPUTE = [('LLM calls','llm_calls'), ('Tokens','total_tokens'), ('Generation\nseconds','workflow_generation_seconds'),
           ('Validation\nattempts','validation_attempts'), ('Operations','generated_operations'),
           ('Unaided\ncompletion','no_intervention_completion')]


def performance(out, rows, scientific):
    """One row per session, with within-column bars for measured computing requirements."""
    columns = SCIENCE if scientific else COMPUTE
    letter, title = ('D','Scientific outcomes by session') if scientific else ('E','Computational requirements and unaided completions')
    names = list(dict.fromkeys(r['model'] for r in rows))
    height = 2.15+.4*len(rows)+.52*len(names)
    ax = page(letter, title, height)
    start = 2.38
    width = (12-start)/len(columns)
    ax.text(.08,1.04,'Task  /  trial',va='center',weight='bold',size=9,color=INK)
    if scientific:
        cell(ax,1.04,.78,1.3,.52,'Overall',INK,'white',9,True)
    for j,(label,key) in enumerate(columns):
        cell(ax,start+width*j,.78,width-.04,.52,label,INK,'white',9,True)
    tops = {k:max([r.get(k) or 0 for r in rows]+[1]) for _,k in COMPUTE}
    y = 1.37
    for name in names:
        subset = [r for r in rows if r['model']==name]
        passed = sum(r['status']=='PASS' for r in subset)
        unaided = sum(r.get('no_intervention_completion') is True for r in subset)
        label = f'{passed}/{len(subset)} complete' if scientific else f'{unaided}/{len(subset)} completed without intervention'
        ax.text(.08,y+.28,name+'     /     '+label,color=TEAL,weight='bold',va='center')
        y += .52
        for r in subset:
            ax.text(.08,y+.18,f"{r['scenario']}  /  {int(r['trial'])}",va='center',color=INK,weight='bold',size=9)
            if scientific:
                bg,fg = {'PASS':(GREEN,TEAL),'FAIL':(ROSE,RED)}.get(r['status'],(PALE,MUTED))
                cell(ax,1.04,y,1.3,.36,r['status'],bg,fg,8,True)
            for j,(_,k) in enumerate(columns):
                x = start+j*width
                if scientific:
                    a,b = r.get(k+'_correct'),r.get(k+'_requested')
                    if not b or a is None:
                        cell(ax,x,y,width-.04,.36,'—',PALE,MUTED)
                    else:
                        cell(ax,x,y,width-.04,.36,f'{a:g}/{b:g}',GREEN if a==b else ROSE,TEAL if a==b else RED)
                else:
                    v = r.get(k)
                    cell(ax,x,y,width-.04,.36,'')
                    if v is not None:
                        ax.add_patch(Rectangle((x,y),(width-.04)*v/tops[k],.36,fc=GREEN if isinstance(v,bool) else SKY,ec='none'))
                    value = '—' if v is None else str(int(v)) if isinstance(v,bool) else f'{v:,.1f}' if k.endswith('seconds') else f'{v:,.0f}'
                    ax.text(x+(width-.04)/2,y+.18,value,ha='center',va='center',color=INK,size=9)
            y += .4
    note = ('Cells show achieved / requested outcomes. Changes and preservation use the previous intended objective. — = inapplicable or unknown.'
            if scientific else 'Bars use separate column scales. Generation spans session start to successful protocol creation. — = unavailable.')
    ax.text(.04,y+.36,note,color=MUTED,size=9)
    save(ax,out,'D_scientific_performance' if scientific else 'E_computational_requirements')


def tables(root, out, rows, agent):
    comparison = {r['task']:r for r in read_rows(root/'conventional_comparison.csv')}
    scientific, composition, computing, totals = [], [], [], []
    for r in rows:
        key = dict(model=r['model'],task=r['scenario'],trial=int(r['trial']),status=r['status'])
        counts = {k+s:r.get(k+s) for _,k in SCIENCE for s in ('_correct','_requested')}
        scientific.append(dict(**key,**counts,unrequested=r.get('unrequested_count'),
                               simulation_success=r.get('simulation_success'),outcome=r['outcome']))
        cols = ['operations_basis','generated_operations','distinct_operation_types','sample_pathways','operation_branches',
                'preparation_dependencies','added_operations','removed_operations','modified_operation_parameters',
                'staging_wells','unprinted_intermediates']
        composition.append(dict(**key,**{k:r.get(k) for k in cols}))
        if agent:
            cols = [k for _,k in COMPUTE]+['input_tokens','output_tokens','reasoning_tokens','tool_calls',
                'correction_attempts','simulator_seconds','total_runtime_seconds','computational_budget_exhausted',
                'provider_error','independently_generated','developer_intervention_required','frozen_code_unchanged']
            computing.append(dict(**key,**{k:r.get(k) for k in cols}))
    for model in dict.fromkeys(r['model'] for r in rows):
        group = [r for r in rows if r['model']==model]
        totals.append(dict(model=model,sessions=len(group),**{s:sum(r['status']==s for r in group)
            for s in ('PASS','FAIL','INCONCLUSIVE')},unaided_completions=sum(
            r.get('no_intervention_completion') is True for r in group) if agent else None))
        if agent:
            for task, record in comparison.items():
                statuses = [r['status'] for r in group if r['scenario']==task]
                record[model+'_observed'] = ', '.join(statuses) if statuses else 'not collected'
    write_csv(out/'workflow_comparison.csv',list(comparison.values()))
    write_csv(out/'scientific_outcomes.csv',scientific)
    write_csv(out/'operation_changes.csv',composition)
    write_csv(out/'completion.csv',totals)
    if agent:
        write_csv(out/'computational_requirements.csv',computing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection',type=Path,help='Timestamp folder or, with --latest, its parent.')
    parser.add_argument('--latest',action='store_true',help='Select the newest Experiment I collection.')
    args = parser.parse_args()
    root = args.collection.resolve()
    if args.latest:
        collections = sorted(p for p in root.iterdir()
                             if (p/'paper'/'run_manifest.json').is_file() or (p/'run_manifest.json').is_file())
        if not collections:
            parser.error('No collections here.')
        root = collections[-1]
    if (root/'paper'/'run_manifest.json').is_file():
        root = root/'paper'
    def read(name):
        return json.loads((root/name).read_text(encoding='utf-8'))
    manifest = read('run_manifest.json')
    if not manifest.get('finished_at') or not manifest['version'].startswith('nanodrop-I-'):
        parser.error('Select a finished Experiment I collection.')
    rows = read_rows(root/'benchmark_summary.csv')
    if len(rows)!=manifest['planned_sessions']:
        parser.error('Incomplete session table.')
    agent = manifest['mode']=='agent'
    out = root/'analysis'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out.mkdir(parents=True)
    tables(root,out,rows,agent)
    design_figures(out,read('design_space.json'),read('objectives.json'))
    if agent:
        performance(out,rows,True)
        performance(out,rows,False)
    else:
        print('Offline references only. Agent figures D and E require a WORK collection.')
    print('Tables and figures:',out)


if __name__=='__main__':
    main()
