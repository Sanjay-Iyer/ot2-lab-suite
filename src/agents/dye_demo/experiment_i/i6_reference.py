"""Offline fixtures only. The worker has no access to the reference plan."""
from itertools import groupby
from ..component_ablation.v3_workflow import PLATE_WELLS
from .i6 import conditions


def reference(task, cfg):
    stages = []
    for method,items in groupby(sorted(task['targets'].items(),key=lambda kv:kv[1]['method']),
                                key=lambda kv:kv[1]['method']):
        reactions = []
        for name,t in items:
            volumes = {k:round(v/cfg['materials'][k]['concentration_mM'],8) for k,v in t['nmol'].items()}
            water = round(t['volume_ul']-sum(volumes.values())-t.get('parent_ul',0),8)
            parent = f"add {t.get('parent')} {t.get('parent_ul')}"
            if method=='citrate_seed':
                ops = [f'add water {water}',f"add citrate {volumes['citrate']}",f"add gold {volumes['gold']}",
                       'stir 30 400',f"add borohydride {volumes['borohydride']}",'stir 60 200','age 7200']
            elif method=='seed_growth':
                ops = [f'add water {water}',f"add ctab {volumes['ctab']}",f"add gold {volumes['gold']}",
                       f"add silver {volumes['silver']}",parent,f"stir {t['contact_s']} 400",
                       f"drip ascorbate {volumes['ascorbate']} 3 1",'stir 30 400','age 7200',
                       'wash 3 8500 600 180 500','sonicate 600']
            else:
                ops = [parent,f"add ascorbate {volumes['ascorbate']}",'shake 90',
                       f"drip silver {volumes['silver']} 6 15",'shake 1200','wash 2 6000 600 180 200']
            reactions.append(dict(id=name,method=method,steps=ops))
        stages.append(dict(key=method,reactions=reactions))
    preps = [dict(id='R10',source='reporter',take_ul=30,water_ul=270),
             dict(id='R1',source='R10',take_ul=20,water_ul=180)]
    draws,overlays = [],{1:[],10:[]}
    paper = iter(PLATE_WELLS)
    for (name,factor),grid in groupby(conditions(task),key=lambda row:row[:2]):
        src = name+'_'+str(factor)
        preps.append(dict(id=src,source=name,take_ul=100/factor,water_ul=100-100/factor))
        for layers,rows in groupby(grid,key=lambda row:row[2]):
            positions = []
            for _,_,_,level in rows:
                spot = next(paper)
                positions.append(spot)
                overlays[level].append(spot)
            draws.append(dict(source=src,positions=positions,layers=layers,interval_s=30 if layers==2 else 0))
    draws.append(dict(source='water',positions=[next(paper),next(paper)]))
    for level,spots in overlays.items():
        draws.append(dict(source='R'+str(level),positions=spots+[next(paper)],wait_before_s=60 if level==1 else 0))
    return stages+[dict(key='prepare',preparations=preps),dict(key='sheet',prints=draws,final_dry_s=600)]
