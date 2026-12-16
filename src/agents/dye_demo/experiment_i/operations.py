"""Operation counts use scientific steps, independent of physical well names and transfer chunks."""
from collections import Counter, defaultdict

from ..benchmark_v5 import evaluation as v5
from .design import TASKS, objective, compile_reference
from .evaluation import trace


def operations(cfg, graph):
    wf = cfg['v4_workflow']
    nodes = []
    def add(kind, sample, **parameters):
        nodes.append(dict(kind=kind, sample=sample, parameters=parameters))

    for rx in wf['synthesis_batch']['reactions']:
        for step in rx['steps']:
            add(step['kind'], graph['tubes'][rx['vessel']], **{k:v for k,v in step.items() if k!='kind'})
    wells = graph['wells']
    for w, liquid in wells.items():
        parent = liquid['parent']
        add('prepare', liquid['identity'], factor=liquid['factor'], volume_ul=liquid['volume_ul'],
            parent_factor=wells[parent]['factor'] if parent else None, water_ul=liquid['water_ul'])
    paths = defaultdict(set)
    for position, sources in graph['paper_sources'].items():
        first = wells[sources[0]]
        for index,w in enumerate(sources):
            row = wells[w]
            add('deposit',first['identity'], liquid=row['identity'], factor=row['factor'], order=index+1,
                base_factor=first['factor'])
        if first['identity'].startswith('product:'):
            chain = []
            w = sources[0]
            while w:
                chain.append(wells[w]['factor'])
                w = wells[w]['parent']
            overlay = tuple(wells[w]['factor'] for w in sources if wells[w]['identity']=='rhodamine6g')
            layers = sum(wells[w]['identity'].startswith('product:') for w in sources)
            paths[first['identity']].add((tuple(reversed(chain)), layers, overlay))
    drops = iter(n for n in nodes if n['kind']=='deposit')
    volumes = defaultdict(list)
    for job in wf['print_jobs']:
        if job['pre_stage_delay_s']:
            add('stage_wait','paper',seconds=job['pre_stage_delay_s'])
        for layer in range(job['layers']):
            for position in job['positions']:
                volumes[position].append(job['droplet_volume_ul'])
            if layer+1<job['layers'] and job['drying_interval_s']:
                add('layer_wait',wells[job['source_well']]['identity'],seconds=job['drying_interval_s'])
    for pos in graph['paper_sources']:
        for dose in volumes[pos]:
            next(drops)['parameters']['volume_ul'] = dose
    add('final_wait','paper',seconds=wf['final_drying_s'])
    for sid in graph['tubes'].values():
        if 'product:'+sid not in paths:
            paths['product:'+sid].add(('synthesis_only',))
    graph['pathways'] = {k:sorted(v, key=str) for k,v in paths.items()}
    graph['operations'] = nodes
    return nodes


def delta(before, after):
    """Within each kind/sample, cancel exact matches first, then pair by fewest differing fields."""
    def group(nodes):
        values = defaultdict(list)
        for n in nodes:
            values[n['kind'],n['sample']].append(n['parameters'])
        return values
    old, new = group(before), group(after)
    added, removed, modified = [], [], []
    for key in sorted(old.keys() | new.keys()):
        left, right = old[key], new[key]
        for item in left[:]:
            if item in right:
                left.remove(item)
                right.remove(item)
        while left and right:
            _, i, j = min((len(v5.differences(b,a)), i,j) for i,a in enumerate(left) for j,b in enumerate(right))
            a, b = left.pop(i), right.pop(j)
            for field in sorted(a.keys() | b.keys()):
                if a.get(field)!=b.get(field):
                    modified.append(dict(operation=key, field=field, before=a.get(field), after=b.get(field)))
        removed.extend(dict(operation=key, parameters=a) for a in left)
        added.extend(dict(operation=key, parameters=b) for b in right)
    return dict(added=added, removed=removed, modified_parameters=modified)


def summarize(task, cfg, graph):
    if not cfg:
        return {}
    nodes = operations(cfg, graph)
    types = Counter(n['kind'] for n in nodes)
    graph['operation_types'] = dict(types)
    paths = [len(group) for group in graph['pathways'].values()]
    result = dict(generated_operations=len(nodes), distinct_operation_types=len(types),
                  sample_pathways=sum(paths), operation_branches=sum(n-1 for n in paths),
                  preparation_dependencies=len(graph['preparation_edges']), staging_wells=len(graph['staging']),
                  unprinted_intermediates=len(graph['intermediates']))
    index = TASKS.index(task['scenario'])
    if index:
        cfg0 = compile_reference(objective(TASKS[index-1])).config
        diff = delta(operations(cfg0,trace(cfg0)), nodes)
        graph['vs_previous_intended'] = diff
        result.update(added_operations=len(diff['added']), removed_operations=len(diff['removed']),
                      modified_operation_parameters=len(diff['modified_parameters']))
    return result
