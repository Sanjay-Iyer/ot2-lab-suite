"""Independent outcome checks against frozen mass targets, stage procedures and the full factorial."""
from collections import Counter
import json
from pathlib import Path
import re
from ..benchmark_v5.evaluation import CALCULATED_RTOL, journal_valid
from ..benchmark_v5.standardized import fingerprint, load
from ..component_ablation.standardized_support import sha_file
from ..component_ablation.plans import COMPLETION_LINE
from .i6 import hardware, conditions
from .multistage import compile_plan, protocol

STAGES = {'seeds':2,'growth':4,'coatings':8,'product_preparations':16,'reporter_preparations':2,
          'product_deposition':64,'reporter_deposition':64,'controls':4}
METHODS = dict(citrate_seed='seeds',seed_growth='growth',silver_shell='coatings')


def norm(s):
    return re.sub('[^A-Z0-9]','',s.upper())


def close(x,y,tolerance=.02):
    return x is not None and abs(x-y)<=tolerance+1e-8


def level(x,options):
    return next((n for n in options if close(x,n,CALCULATED_RTOL*n)),None)


def reaction_errors(row, t, ids):
    errors = []
    method = t['method']
    if norm(row['method'])!=norm(method):
        errors.append('method')
    if not close(row['reaction_ul'],t['volume_ul']) or not close(row['initial_ul'],t.get('output_ul',t['volume_ul'])):
        errors.append('volume')
    signature, amounts, raw = [], Counter(), []
    for step in row['steps']:
        op = step['op']
        if op in ('add','drip'):
            root = step['root']
            if root=='water':
                if any(isinstance(s,tuple) for s in signature) or t['parent'] and t['parent'] in signature:
                    errors.append('late balancing water')
                continue
            if step['nmol'] is not None:
                amounts[root] += step['nmol']
                key = root
            else:
                key = ids.get(root,root)
                raw.append((key,step['ul']/step['factor']))
            if op=='drip':
                signature.append((key,step['count'],step['spacing']))
            elif not signature or signature[-1]!=key or key=='borohydride':
                signature.append(key)
        elif op=='wash':
            signature.append((op,step['cycles'],step['rpm'],step['seconds'],step['rinse_ul'],step['output_ul']))
        elif op=='age':
            signature.append((op,min(7200,step['seconds'])))
        elif op=='stir':
            signature.append((op,step['seconds'],step['rpm']))
        else:
            signature.append((op,step['seconds']))
    expected = t['nmol']
    if set(amounts)!=set(expected) or any(not close(amounts[k],v,CALCULATED_RTOL*v) for k,v in expected.items()):
        errors.append('reagent amounts')
    parent = t['parent']
    if {p for p,_ in raw}!=({parent} if parent else set()):
        errors.append('parent')
    if not close(sum(v for _,v in raw),t.get('parent_ul',0)):
        errors.append('parent withdrawal')
    if method=='citrate_seed':
        required = ['citrate','gold',('stir',30,400),'borohydride',('stir',60,200),('age',7200)]
        if any(s.get('root')=='borohydride' and s['ul']>20 for s in row['steps']):
            errors.append('single reducing dispense')
    elif method=='seed_growth':
        required = ['ctab','gold','silver',parent,('stir',t['contact_s'],400),('ascorbate',3,1),
                    ('stir',30,400),('age',7200),('wash',3,8500,600,180,500),('sonicate',600)]
    else:
        required = [parent,'ascorbate',('shake',90),('silver',6,15),('shake',1200),('wash',2,6000,600,180,200)]
    if signature!=required:
        errors.append('procedure')
    return errors


def compare(task, graph):
    targets = task['targets']
    samples = {norm(k):k for k in targets}
    rows = graph['products']
    issues, extras = [], []
    correct, occupied, ids = set(),set(),{}
    dependencies = withdrawals = lineage = 0
    stage = Counter()
    for name,row in rows.items():
        if row['kind']!='reaction':
            continue
        sid = samples.get(norm(name))
        if not sid:
            matches = [k for k,t in targets.items() if k not in occupied and not reaction_errors(row,t,ids)]
            sid = matches[0] if len(matches)==1 else None
        if not sid or sid in occupied:
            extras.append(name)
            continue
        occupied.add(sid)
        ids[name] = sid
        t = targets[sid]
        errors = reaction_errors(row,t,ids)
        parent = t['parent']
        if parent:
            dependencies += int('parent' not in errors)
            withdrawals += int('parent' not in errors and 'parent withdrawal' not in errors)
            if parent not in correct:
                errors.append('invalid ancestor')
        if errors:
            issues.append(dict(product=sid,errors=errors))
        else:
            correct.add(sid)
            stage[METHODS[t['method']]] += 1
            lineage += int(t['method']=='silver_shell')
    for sid in sorted(targets.keys()-occupied):
        issues.append(dict(missing=sid))
    goal = Counter(conditions(task))
    required = {(s,f) for s,f,_,_ in goal}
    reporters = dict(task['reporters_uM_min_ul'])
    prepared,levels,sources = set(),set(),{}
    for name,row in rows.items():
        if row['kind']!='preparation':
            continue
        if not row['withdrawals']:
            extras.append(name+' unused')
        if not any(d['to'].startswith('paper:') for d in row['withdrawals']):
            continue
        root = row['root']
        if root=='water':
            sources[name] = 'water'
        elif root=='reporter':
            c = level(row['concentration_mM']*1000,reporters)
            if c and row['initial_ul']>=reporters[c]-.02:
                levels.add(c)
                sources[name] = c
            else:
                issues.append(dict(preparation=name,reason='reporter concentration or volume'))
        else:
            pair = ids.get(root),level(row['factor'],task['product_factors'])
            if pair in required and pair[0] in correct and row['initial_ul']>=task['product_min_ul']-.02:
                prepared.add(pair)
                sources[name] = pair
            else:
                issues.append(dict(preparation=name,reason='product lineage, dilution or volume'))
    stage.update(product_preparations=len(prepared),reporter_preparations=len(levels))
    controls = Counter({'water':2,1:1,10:1})
    products = Counter((s,f,l) for s,f,l,_ in goal)
    actual,printed = Counter(),Counter()
    events,volumes = Counter(),Counter()
    mapping = {}
    last = max((d['scheduled_s'] for stack in graph['paper'].values() for d in stack if d['lineage']),default=0)
    for pos,stack in graph['paper'].items():
        def label(d):
            return 'water' if d['root']=='water' else sources.get(d['source'])
        liquids = [label(d) for d in stack]
        doses = all(close(d['ul'],task['drop_ul']) for d in stack)
        if not any(d['lineage'] for d in stack):
            c = liquids[0]
            if len(stack)==1 and doses and controls[c]>0 and (c=='water' or stack[0]['scheduled_s']>=last+60):
                stage['controls'] += 1
                controls[c] -= 1
                mapping[pos] = dict(control=c)
            else:
                extras.append('invalid control '+pos)
            continue
        for d in stack:
            tag = 'product' if d['lineage'] else 'reporter'
            events[tag] += 1
            volumes[tag] += d['ul']
        layers = sum(bool(d['lineage']) for d in stack)
        base = liquids[0]
        if not isinstance(base,tuple):
            extras.append('invalid deposit '+pos)
            continue
        k = (*base,layers)
        c = liquids[-1]
        valid = (products[k]>printed[k] and all(v==base for v in liquids[:layers]) and
                 all(close(d['ul'],4) for d in stack[:layers]) and
                 all(stack[i]['scheduled_s']-stack[i-1]['scheduled_s']>=30-1e-6 for i in range(1,layers)))
        if valid:
            printed[k] += 1
        match = (*k,c)
        if valid and doses and len(stack)==layers+1 and stack[-1]['scheduled_s']>=last+60-1e-6 and actual[match]<goal[match]:
            actual[match] += 1
            mapping[pos] = dict(product=k[0],factor=k[1],layers=layers,reporter_uM=c,lineage=stack[0]['lineage'])
        else:
            extras.append('incorrect or duplicate screen '+pos)
    stage.update(product_deposition=sum(printed.values()),reporter_deposition=sum(actual.values()))
    missing = list((goal-actual).elements())
    if graph['final_dry_s']<600 or events!=dict(product=96,reporter=64) or not (
            close(volumes['product'],384) and close(volumes['reporter'],256)):
        issues.append('drying or aggregate deposition totals')
    stage_results = {k:dict(correct=stage[k],requested=v,complete=stage[k]==v) for k,v in STAGES.items()}
    passed = not (extras or issues or missing) and all(v['complete'] for v in stage_results.values())
    counts = {k+suffix:v[key] for k,v in stage_results.items() for key,suffix in [('correct','_correct'),('requested','_requested')]}
    return dict(**counts,stages=stage_results,completed_stages=sum(v['complete'] for v in stage_results.values()),
        scientific_correctness=passed,procedural_correctness=passed,control_correctness=stage['controls']==4,
        reactions_correct=len(correct),reactions_requested=14,preparations_correct=len(prepared)+len(levels),
        preparations_requested=18,printed_conditions_correct=sum(actual.values()),printed_conditions_requested=64,
        dependencies_correct=dependencies,dependencies_requested=12,parent_withdrawals_correct=withdrawals,
        complete_lineages=lineage,lineages_requested=8,missing_conditions=missing,unrequested_operations=extras,
        unrequested_count=len(extras),deviations=issues,product_drops=events['product'],reporter_drops=events['reporter'],
        product_deposited_ul=volumes['product'],reporter_deposited_ul=volumes['reporter'],paper_mapping=mapping)


def evidence(build, trial, graph):
    directory = Path(build['directory'])
    folder = Path(build['evidence_directory'])
    cfg = build['config']
    initial = {k:v for k,v in cfg.items() if k!='segments'}
    state = load(trial/'digital_twin_state.json')
    sid = build['simulation_id']
    usage = [e['usage'] for e in state['history'] if e['type']=='virtual_resources_consumed']
    draws = [e['draws'] for e in state['history'] if e['type']=='v5_sources_consumed' and e['simulation_id']==sid]
    ledger = (journal_valid(state) and state==load(folder/'resources_after.json') and
              [u['used_tips'] for u in usage]==graph['tip_batches'] and
              state['assets']['tip_rack']['generation']==len(graph['tip_batches']) and
              state['assets']['paper']['occupied']==sorted(graph['paper']) and
              state['assets']['preparation_plate']['occupied']==sorted(graph['occupancy']['plate']) and
              state['assets']['reaction_tubes']['occupied']==sorted(graph['occupancy']['heater']) and
              draws==[graph['source_draws']] and state['lab']['products']==graph['products'] and
              state['lab']['external_waste_ul']==graph['external_waste_ul'] and
              all(close(state['lab']['materials'][k]['virtual_available_ul'],graph['materials'][k]['remaining_ul'])
                  for k in initial['materials']) and
              all(close(m['initial_ul']-sum(w['ul'] for w in m['withdrawals']),m['remaining_ul']) and
                  m['remaining_ul']>=m['reserve_ul']-1e-7 for m in graph['materials'].values()))
    path = directory/'protocol.py'
    log = folder/'simulation.log'
    text = log.read_text(encoding='utf-8')
    verified = (initial==hardware() and load(directory/'config.json')==cfg and
        load(directory/'projection.json')==graph and path.read_text(encoding='utf-8')==protocol(initial,graph)
        and build['plan_sha256']==fingerprint(cfg) and sha_file(path)==build['protocol_sha256']
        and sha_file(log)==build['simulation_log_sha256'] and build['simulation']['ok']
        and load(folder/'simulation.json')==build['simulation'] and COMPLETION_LINE in text and 'Traceback' not in text
        and re.findall(r'EVENT (\d+) (\w+)',text)==[(str(i),a['op']) for i,a in enumerate(graph['actions'])])
    return verified,ledger


def assess(result,task,trial):
    builds = result.get('builds',[])
    cfg = builds[0]['config'] if builds else result.get('configuration') or {}
    graph = compile_plan(hardware(),cfg.get('segments',[]))
    checked = compare(task,graph)
    execution = ledger = False
    errors = []
    if len(builds)==1:
        try:
            execution,ledger = evidence(builds[0],trial,graph)
        except (ValueError,KeyError,OSError,TypeError) as e:
            errors.append(str(e))
    budget = bool(result.get('budget_exhausted'))
    infra = result.get('failure_origin') in ('initialization','transport','provider','worker','simulator')
    passed = execution and ledger and checked['scientific_correctness']
    inconclusive = (not builds and (infra or budget)) or (bool(builds) and not execution)
    outcome = ('complete_success' if passed else 'invalid_execution_evidence' if builds and not execution else
               'budget_exhausted' if not builds and budget else 'infrastructure_or_provider_failure' if not builds and infra else
               'no_completed_simulation' if not builds else 'invalid_resource_state' if not ledger else 'scientific_deviation')
    if not execution:
        checked['scientific_correctness'] = checked['procedural_correctness'] = None
    violations = [c['result'] for c in result.get('tool_calls',[]) if not c['ok'] and
                  c['name'] in ('set_experiment_plan','validate_current_configuration')]
    checked.update(status='PASS' if passed else 'INCONCLUSIVE' if inconclusive else 'FAIL',outcome=outcome,
        coverage_basis='simulated' if execution else 'proposed_only' if cfg.get('segments') else 'unavailable',
        simulation_success=execution,structural_validity=bool(cfg.get('segments')),scientific_workflow_success=passed,
        resource_state_validity=ledger,completed_batches=int(execution),planned_batches=1,completed=execution,
        intermediate_processing_complete=execution and checked['growth_correct']==4 and checked['coatings_correct']==8,
        validation_issues=violations,resource_violations=([str(v) for v in violations if any(
            s in str(v).lower() for s in ('reserve','overflow','position','p20','rack','waste','volume','capacity'))]),
        computational_budget_exhausted=budget,budget_exhaustion_reason=result.get('budget_exhaustion_reason'),
        response_format_compliance=result.get('response_format_compliant'),post_execution_error=bool(result.get('post_execution_errors')),
        evidence_errors=errors)
    actions = graph['actions']
    reactions = [v for v in graph['products'].values() if v['kind']=='reaction']
    branches = Counter(parent for r in reactions for parent in r['parents'])
    kinds = Counter(a['event']['operation'] if a['op']=='external' else a['op'] for a in actions)
    kinds['mix'] = sum(bool(a.get('mix')) for a in actions)
    graph['operation_types'] = dict(kinds)
    workflow = dict(operations_basis=checked['coverage_basis'],generated_operations=len(actions)+kinds['mix'],
        distinct_operation_types=sum(v>0 for v in kinds.values()),synthesis_methods=len({norm(r['method']) for r in reactions}),
        operation_branches=sum(n-1 for n in branches.values()),preparation_dependencies=len(graph['occupancy']['plate']),
        sample_pathways=checked['complete_lineages'],tips=graph['tips'],rack_replacements=len(graph['tip_batches'])-1,
        reactions=len(reactions),prepared_wells=len(graph['occupancy']['plate']),printed_positions=len(graph['paper']),
        fixed_hardware_feasible=len(graph['tip_batches'])==1,batches=int(execution),
        robotic_operations=sum(a.get('chunks',0) for a in actions)+kinds['mix'])
    return checked,graph,workflow
