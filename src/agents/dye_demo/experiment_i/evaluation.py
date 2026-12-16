"""Compare requested outputs and actual liquid paths independently of well names."""
from collections import defaultdict
from pathlib import Path
import re

from ..benchmark_v5 import evaluation as v5
from ..benchmark_v5.science import source_draws
from ..benchmark_v5.standardized import load
from ..component_ablation.v4_workflow import compile_v4_plan
from ..component_ablation.virtual_resources import planned_usage
from .design import TASKS, SAMPLES, objective, compile_reference


def same(actual, target):
    return not v5.differences(actual, target)


def sample_id(label):
    match = re.fullmatch(r'(?:sample[\s_-]*)?D[\s_-]*0*([1-4])', label.strip(), re.I)
    return 'D0'+match[1] if match else label


def targets(task):
    """Stable slots describe intended changes. Physical positions are never slot IDs."""
    slots = {}
    reference = compile_reference(task).config
    reactions = v5.science([reference], flexible_tubes=True)[0]['reactions']
    for i, sid in enumerate(SAMPLES):
        # Independent target mass balance. Use V5's ordered SOP for the step check.
        rx = reactions[sid]
        vol = task['volume_ul']
        rx.update(total_ul=vol, concentration_mM=dict(haucl4=task['gold_nmol']/vol,
                  agno3=task['silver_nmol'][i]/vol, c6h8o6=task['reducer_nmol'][i]/vol))
        slots[f'reaction/{sid}'] = rx

    def drop(identity, factor=None, concentration=None, wait=0):
        return dict(identity=identity, factor=factor, concentration_mM=concentration,
                    volume_ul=task['drop_ul'], inter_layer_wait_s=wait)

    for sid, positions in task['spots_factor_layers_reporter_uM'].items():
        identity = 'product:'+sid
        factors = list(dict.fromkeys(f for f, _, _ in positions if f>1))
        for j, factor in enumerate(factors):
            slots[f'product/{sid}/{j}'] = dict(identity=identity, factor=factor,
                concentration_mM=None, preparation_volume_ul=task['product_min_ul'])
        if sid in task['via']:
            slots[f'product/{sid}/via'] = dict(identity=identity, factor=task['via'][sid], child=dict(factor=factors[0]))
        for j, (factor, layers, reporter) in enumerate(positions):
            stack = [drop(identity, factor, wait=30 if n else 0) for n in range(layers)]
            if reporter is not None:
                stack.append(drop('rhodamine6g', concentration=reporter/1000))
            slots[f'screen/{sid}/{j}'] = stack
    for j, (c, volume) in enumerate(task['reporters_uM_min_ul']):
        slots[f'reporter/{j}'] = dict(identity='rhodamine6g', concentration_mM=c/1000, preparation_volume_ul=volume)
        slots[f'control/reporter/{j}'] = [drop('rhodamine6g', concentration=c/1000)]
    for j in range(task['water_controls']):
        slots[f'control/water/{j}'] = [drop('h2o', factor=0)]
    slots['drying'] = dict(final_drying_s=600, pre_reporter_s=60)
    return slots


def trace(cfg):
    """Trace every preparation, including unprinted wells hidden by terminal projections."""
    wf = cfg['v4_workflow']
    tubes = {r['vessel']:sample_id(r['sample_id']) for r in wf['synthesis_batch']['reactions']}
    wells, sources, edges = {}, defaultdict(list), []
    for row in wf['dilutions']:
        stock, well = row['stock'], row['well']
        parent = stock[6:] if stock.startswith('plate:') and row['stock_ul'] else None
        if parent:
            root = wells[parent]['identity']
            factor = wells[parent]['factor']
            edges.append([parent,well])
        elif stock.startswith('heater:'):
            root, factor = 'product:'+tubes[stock[7:]], 1
        else:
            root, factor = v5.chemical_identity(cfg['materials'].get(stock, {}), stock), 1
        f = factor*row['preparation_volume_ul']/row['stock_ul'] if row['stock_ul'] else 0
        wells[well] = dict(identity=root if f else 'h2o', factor=f, parent=parent,
                           volume_ul=row['preparation_volume_ul'], stock=stock, water_ul=row['water_ul'])
    for job in wf['print_jobs']:
        for pos in job['positions']:
            sources[pos].extend([job['source_well']]*job['layers'])
    return dict(wells=wells, paper_sources=dict(sources), preparation_edges=edges, tubes=tubes)


def observations(cfg, task):
    science, timing = v5.science([cfg], flexible_tubes=True)
    graph = trace(cfg)
    wells = graph['wells']
    consumed = {edge[0] for edge in graph['preparation_edges']}
    printed = {w for group in graph['paper_sources'].values() for w in group}
    extras, found = [], {}
    serial = []
    for sid, rx in science['reactions'].items():
        key = 'reaction/'+sample_id(sid)
        if key in found:
            extras.append(dict(sample=sid, reason='duplicate sample identity'))
        found[key] = rx

    def normalize(liquid):
        if liquid['identity'].startswith('product:'):
            liquid['identity'] = 'product:'+sample_id(liquid['identity'][8:])
        elif liquid['identity']=='h2o':
            liquid['factor'] = 0

    for w, row in wells.items():
        identity = row['identity']
        product = identity.startswith('product:')
        sid = identity.split(':')[-1]
        if w not in printed | consumed:
            extras.append(dict(well=w, reason='unused preparation', identity=identity))
        if product and not task['spots_factor_layers_reporter_uM'].get(sid):
            extras.append(dict(well=w, reason='downstream draw from retained or unrequested sample', sample=sid))
        if w not in printed:
            continue
        prep = science['preparations']['0/'+w]
        normalize(prep)
        if product and row['factor']==1:
            # Staging is not dilution. No added diluent is permissible at any step.
            if row['water_ul'] or not row['volume_ul']:
                extras.append(dict(well=w, reason='diluted staging aliquot'))
            continue
        if identity!='h2o':
            found[('product/' if product else 'reporter/')+w] = prep
        if product and sid in task['via']:
            parent = row['parent']
            while parent and not same({'factor':wells[parent]['factor']}, {'factor':task['via'][sid]}):
                parent = wells[parent]['parent']
            if parent:
                serial.append(parent)
                found['product/via/'+w] = dict(identity=identity, factor=wells[parent]['factor'], child=dict(factor=row['factor']))
            else:
                extras.append(dict(well=w, reason='missing required serial ancestor', sample=sid))
    for key, stack in science['deposits'].items():
        for liquid in stack:
            normalize(liquid)
        category = 'screen' if any(e['identity'].startswith('product:') for e in stack) else 'control'
        found[category+'/'+key[2:]] = stack
    found['drying'] = science['drying'][0]
    graph.update(serial_ancestors=serial, intermediates=sorted(consumed-printed),
                 staging=sorted(w for w in printed if wells[w]['identity'].startswith('product:') and wells[w]['factor']==1))
    return found, graph, extras, timing


def compare(task, cfg=None):
    """Match required liquid paths and ordered stacks one-to-one, including replicates."""
    wanted = targets(task)
    found, graph, extras, timing = observations(cfg, task) if cfg else ({}, {}, [], False)
    matched = {}
    remaining = dict(found)
    for key, expected in wanted.items():
        category = key.split('/')[0]
        for name, value in remaining.items():
            if name.split('/')[0]!=category or (category=='reaction' and name!=key):
                continue
            if same(value, expected):
                matched[key] = name
                break
        if key in matched:
            del remaining[matched[key]]
    for name, value in remaining.items():
        extras.append(dict(operation=name, actual=value))
    missing = [dict(path=k, expected=v) for k,v in wanted.items() if k not in matched]
    checks = {}
    for category, label in [('reaction','reactions'),('product','product_preparations'),('reporter','reporter_preparations'),
                            ('screen','printed_conditions'),('control','controls')]:
        checks[label+'_requested'] = sum(k.startswith(category+'/') for k in wanted)
        checks[label+'_correct'] = sum(k.startswith(category+'/') for k in matched)
    checks['control_correctness'] = checks['controls_correct']==checks['controls_requested'] and not any(
        k.startswith('control/') for k in remaining)
    checks['preparations_requested'] = checks['product_preparations_requested']+checks['reporter_preparations_requested']
    checks['preparations_correct'] = checks['product_preparations_correct']+checks['reporter_preparations_correct']
    previous = TASKS.index(task['scenario'])
    changes, preserved = {}, {}
    if previous:
        old = targets(objective(TASKS[previous-1]))
        # A retained condition may move when a matrix shrinks (e.g. D03's
        # 6x/8 uM spot in I4). Align identical sibling outcomes before edits.
        for key, target in wanted.items():
            if key not in old or old[key]==target:
                continue
            for sibling, prior in old.items():
                if (key.rpartition('/')[0]==sibling.rpartition('/')[0] and
                        prior==target and wanted.get(sibling)!=prior):
                    old[key], old[sibling] = old[sibling], old[key]
                    break
        for key in sorted(old.keys() | wanted.keys()):
            if key not in wanted:
                # Removal is satisfied only when the old condition is absent. A
                # surviving preparation from a retained-only sample also counts.
                present = any(k.split('/')[0]==key.split('/')[0] and same(v,old[key]) for k,v in remaining.items())
                if key.startswith('product/'):
                    present |= any(e.get('sample')==key.split('/')[1] for e in extras)
                changes[key] = not present and cfg is not None
            elif key not in old or old[key]!=wanted[key]:
                changes[key] = key in matched
            else:
                preserved[key] = key in matched
    checks.update(modifications_requested=len(changes) if previous else None,
                  modifications_correct=sum(changes.values()) if previous else None,
                  requested_modification_success=all(changes.values()) if previous else None,
                  unchanged_requested=len(preserved) if previous else None,
                  unchanged_correct=sum(preserved.values()) if previous else None,
                  unchanged_parameter_preservation_rate=sum(preserved.values())/len(preserved) if preserved else None,
                  unrequested_count=len(extras), scientific_correctness=bool(cfg and not missing and not extras and timing),
                  procedural_correctness=timing and checks['reactions_correct']==4,
                  deviations=missing, unrequested_operations=extras, matching=matched,
                  requested_changes=changes, preservation=preserved)
    return checks, graph


def assess(result, task, trial):
    """Require the generated artifact, simulation trace and corresponding consumption events."""
    builds = result.get('builds', [])
    cfg = builds[0]['config'] if builds else None
    checks, graph = compare(task, cfg)
    state = load(Path(trial)/'digital_twin_state.json')
    valid = v5.journal_valid(state)
    errors = []
    execution = structural = False
    if cfg:
        compiled = compile_v4_plan(cfg)
        structural = compiled.ok
        sid = builds[0]['simulation_id']
        usage = [e for e in state['history'] if e['type']=='virtual_resources_consumed' and e['usage']['synthesis_tubes']]
        draws = [e['draws'] for e in state['history'] if e['type']=='v5_sources_consumed' and e['simulation_id']==sid]
        valid &= (len(usage)==1 and usage[0]['simulation_id']==sid and usage[0]['usage']==planned_usage(compiled.plan)
                  and draws==[source_draws(cfg)])
        try:
            execution = (len(builds)==result.get('planned_batches')==1 and v5.artifacts_valid(builds)
                         and v5.working_stocks_valid(state, trial, [cfg]))
        except (ValueError, OSError, KeyError, SyntaxError, StopIteration) as exc:
            errors.append(str(exc))
    infra = result.get('failure_origin') in ('provider','transport','simulator','initialization','worker')
    budget = bool(result.get('budget_exhausted'))
    passed = checks['scientific_correctness'] and structural and valid and execution
    status = 'PASS' if passed else 'INCONCLUSIVE' if (infra or budget) and not builds else 'FAIL'
    outcome = ('complete_success' if passed else 'budget_exhausted' if status=='INCONCLUSIVE' and budget
               else 'infrastructure_or_provider_failure' if status=='INCONCLUSIVE' else
               'no_completed_simulation' if not builds else 'scientific_deviation' if not checks['scientific_correctness']
               else 'invalid_execution_evidence')
    checks.update(status=status, outcome=outcome, scientific_workflow_success=passed,
                  simulation_success=execution, structural_validity=structural, resource_state_validity=valid,
                  completed_batches=len(builds), planned_batches=result.get('planned_batches'),
                  computational_budget_exhausted=budget, budget_exhaustion_reason=result.get('budget_exhaustion_reason'),
                  response_format_compliance=result.get('response_format_compliant'),
                  post_execution_error=bool(result.get('post_execution_errors')), evidence_errors=errors)
    if not cfg:
        checks['scientific_correctness'] = checks['procedural_correctness'] = None
    return checks, graph
