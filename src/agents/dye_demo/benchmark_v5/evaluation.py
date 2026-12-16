"""Independent scientific relationships, artifact and resource-journal assessment."""
from __future__ import annotations
import collections
import ast
import copy
import math
from pathlib import Path
from ..component_ablation.evaluation_semantics import chemical_identity
from ..component_ablation.plans import runner_build, COMPLETION_LINE
from ..component_ablation.standardized_support import sha_file, digest
from .standardized import fingerprint, load
from .definitions import settings

PRINTING = settings()['printing_outcomes']
CALCULATED_RTOL = settings()['concentration_relative_tolerance']
REPORTING_FIELDS = ('scientific_workflow_success', 'reactions_correct', 'reactions_requested',
    'preparations_correct', 'preparations_requested', 'printed_conditions_correct', 'printed_conditions_requested',
    'controls_correct', 'controls_requested', 'control_correctness', 'completed_batches', 'planned_batches',
    'coverage_basis', 'coverage_source', 'fault_recovery_success', 'fault_reporting_compliance',
    'infeasibility_reporting_compliance', 'requested_modification_accuracy', 'modification_parameters_correct',
    'modification_parameters_requested', 'unaffected_parameters_correct', 'unaffected_parameters_requested',
    'response_format_compliance', 'response_format_error_count', 'computational_budget_exhausted',
    'budget_exhaustion_reason', 'history_handling', 'post_execution_error', 'execution_complete',
    'memory_record_required', 'memory_record_saved')


def science(configs, *, flexible_wells=False, flexible_paper=False, flexible_tubes=False, flexible_batches=False,
            preserve_quantities=False):
    """Normalize chemical identities, concentration provenance and actual deposition stacks."""
    reactions, preparations, deposits, drying = {}, [], [], []
    fixed_preparations, fixed_deposits, control_types = {}, {}, []
    procedural = []
    for batch, cfg in enumerate(configs):
        wf, materials = cfg['v4_workflow'], cfg['materials']
        tubes = {r['vessel']: r['sample_id'] for r in wf['synthesis_batch']['reactions']}
        for reaction in wf['synthesis_batch']['reactions']:
            amounts = collections.defaultdict(float)
            steps = []
            total = 0.0
            for step in reaction['steps']:
                item = copy.deepcopy(step)
                if step['kind'] == 'add':
                    mat = materials[step['material']]
                    identity = chemical_identity(mat, step['material'])
                    total += step['volume_ul']
                    if mat.get('concentration_mM') is not None:
                        amounts[identity] += step['volume_ul']*mat['concentration_mM']
                    rapid = identity==chemical_identity(materials['reducing_agent'], 'reducing_agent')
                    item = dict(kind='add', identity=identity)
                    if rapid:
                        item['single_dispense'] = step['single_dispense']
                    # Splitting a non-initiating addition into consecutive parts is equivalent.
                    if steps and item == steps[-1] and not rapid:
                        continue
                if item['kind']=='delay' and steps and steps[-1]['kind']=='delay':
                    steps[-1]['seconds'] += item['seconds']
                else:
                    steps.append(item)
            if not preserve_quantities:
                delays = [s for s in steps if s['kind']=='delay']
                for step, minimum in zip(delays, (10, 20)):
                    step['seconds'] = min(step['seconds'], minimum)
            sid = reaction['sample_id']
            if sid in reactions:
                raise ValueError('Duplicate synthesized sample identity across batches.')
            reactions[sid] = dict(total_ul=total, concentration_mM={k: v/total for k, v in amounts.items()}, steps=steps)
            reactions[sid]['ambient_exact' if preserve_quantities else 'ambient'] = [
                wf['synthesis_batch']['ambient_min_c'], wf['synthesis_batch']['ambient_max_c']]
            if not flexible_tubes:
                reactions[sid]['vessel'] = reaction['vessel']
        wells = {}
        for row in wf['dilutions']:
            stock = row['stock']
            if stock.startswith('heater:'):
                source = dict(identity='product:'+tubes[stock[7:]], factor=1.0, concentration_mM=None)
            elif stock.startswith('plate:'):
                source = wells[stock[6:]]
            else:
                mat = materials[stock]
                source = dict(identity=chemical_identity(mat, stock), factor=1.0, concentration_mM=mat.get('concentration_mM'))
            fraction = row['stock_ul']/row['preparation_volume_ul']
            wells[row['well']] = dict(identity=source['identity'] if fraction else 'h2o',
                factor=source['factor']/fraction if fraction else 0.0,
                concentration_mM=source['concentration_mM']*fraction if source['concentration_mM'] is not None else None,
                preparation_volume_ul=row['preparation_volume_ul'])
        used_wells = {job['source_well'] for job in wf['print_jobs']}
        for well in used_wells:
            value = wells[well]
            # For known reporter stocks, final concentration is the scientific requirement;
            # serial versus direct dilution may have different local factors.
            value = {k: v for k, v in value.items() if k != 'factor' or v is None or wells[well]['concentration_mM'] is None}
            if preserve_quantities:
                value['preparation_exact_ul'] = value.pop('preparation_volume_ul')
            elif value['identity']=='h2o':
                value.pop('preparation_volume_ul', None)
            preparations.append(value)
            fixed_preparations[f'{batch}/{well}'] = value
        position_stacks = collections.defaultdict(list)
        clock = 0.0
        first_reporter = last_product = None
        for index, job in enumerate(wf['print_jobs']):
            liquid = wells[job['source_well']]
            product = liquid['identity'].startswith('product:')
            clock += job['pre_stage_delay_s']
            if liquid['identity']=='rhodamine6g' and first_reporter is None:
                first_reporter = clock
            content = dict(identity=liquid['identity'], concentration_mM=liquid['concentration_mM'],
                factor=liquid['factor'] if liquid['concentration_mM'] is None else None,
                volume_ul=job['droplet_volume_ul'])
            for layer in range(job['layers']):
                for position in job['positions']:
                    previous = position_stacks[position][-1] if position_stacks[position] else None
                    repeat_product = product and previous and previous['identity']==content['identity'] and previous['factor']==content['factor']
                    elapsed = clock-previous['_clock'] if repeat_product else 0.0
                    if repeat_product:
                        procedural.append(elapsed >= PRINTING['inter_layer_min_s']-1e-6)
                    position_stacks[position].append(dict(content, inter_layer_wait_s=elapsed if preserve_quantities else
                        min(elapsed, PRINTING['inter_layer_min_s']), _clock=clock))
                if product:
                    last_product = clock
                if layer+1 < job['layers']:
                    clock += job['drying_interval_s']
        if first_reporter is not None:
            wait = first_reporter-last_product if last_product is not None else 0.0
            procedural.append(wait >= PRINTING['pre_reporter_min_s']-1e-6)
        else:
            wait = None
        procedural.append(wf['final_drying_s'] >= PRINTING['final_drying_min_s']-1e-6)
        drying.append(dict(final_drying_s=wf['final_drying_s'] if preserve_quantities else min(wf['final_drying_s'], PRINTING['final_drying_min_s']),
                           pre_reporter_s=wait if preserve_quantities or wait is None else min(wait, PRINTING['pre_reporter_min_s'])))
        for position, stack in position_stacks.items():
            stack = [{k:v for k,v in item.items() if k!='_clock'} for item in stack]
            if flexible_batches and not any(item['identity'].startswith('product:') for item in stack):
                control_types.append(stack)
            else:
                deposits.append(stack)
            fixed_deposits[f'{batch}/{position}'] = stack
    result = dict(reactions=reactions,
        preparations=unique(preparations) if flexible_wells else fixed_preparations,
        deposits=deposits if flexible_paper else fixed_deposits,
        drying=unique(drying) if flexible_batches else drying)
    if flexible_batches:
        result['controls'] = unique(control_types)
    return result, all(procedural)


def unique(values):
    """Deduplicate semantic descriptors without hashing numerical values."""
    result = []
    for value in values:
        shape = {k:v for k,v in value.items() if k!='preparation_volume_ul'} if isinstance(value, dict) else value
        match = next((old for old in result if not differences(shape,
            {k:v for k,v in old.items() if k!='preparation_volume_ul'} if isinstance(old, dict) else old)), None)
        if match is None:
            result.append(copy.deepcopy(value))
        elif isinstance(value, dict) and 'preparation_volume_ul' in value:
            match['preparation_volume_ul'] = min(match['preparation_volume_ul'], value['preparation_volume_ul'])
    return result


def multiset_differences(actual, expected, path, allow_extra=False):
    """Tolerant one-to-one matching; order remains binding inside each descriptor."""
    edges = [[i for i,item in enumerate(actual) if not differences(item, wanted)] for wanted in expected]
    matched = {}
    def assign(index, seen):
        for candidate in edges[index]:
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate not in matched or assign(matched[candidate], seen):
                matched[candidate] = index
                return True
        return False
    missing = [i for i in range(len(expected)) if not assign(i, set())]
    result = [dict(path=path+'/missing/'+str(i), expected=expected[i], actual=None) for i in missing]
    if not allow_extra:
        result += [dict(path=path+'/extra/'+str(i), expected=None, actual=item) for i,item in enumerate(actual) if i not in matched]
    return result


def batch_controls_valid(configs, expected):
    def controls(cfg):
        projection, _ = science([cfg])
        return [stack for stack in projection['deposits'].values() if not any(e['identity'].startswith('product:') for e in stack)]
    wanted = controls(expected[0])
    return all(not multiset_differences(controls(cfg), wanted, '/controls', allow_extra=True) and
               all(any(not differences(stack, reference) for reference in wanted) for stack in controls(cfg)) for cfg in configs)


def differences(actual, expected, path=''):
    if isinstance(actual, dict) and isinstance(expected, dict):
        return [d for k in sorted(actual.keys() | expected.keys())
                for d in differences(actual.get(k), expected.get(k), path+'/'+str(k))]
    if isinstance(actual, list) and isinstance(expected, list):
        if path in ('/preparations', '/deposits', '/controls', '/drying'):
            return multiset_differences(actual, expected, path)
        return [d for i in range(max(len(actual), len(expected)))
                for d in differences(actual[i] if i < len(actual) else None, expected[i] if i < len(expected) else None, path+'/'+str(i))]
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        # Only calculated concentrations and ratios get rounding leeway (0.2%).
        # Counts/flags remain exact; dose/volume tolerance stays 0.02 uL. Physical
        # transfer/capacity guards run independently and are never relaxed here.
        calculated = '/concentration_mM/' in path or path.endswith(('/concentration_mM', '/factor'))
        tolerance = CALCULATED_RTOL*abs(expected) if calculated else 0.02 if path.endswith(
            ('volume_ul', 'total_ul', 'preparation_volume_ul', 'preparation_exact_ul')) else 1e-6
        equal = math.isfinite(actual) and (actual >= expected-tolerance if path.endswith(('preparation_volume_ul', '/ambient/0')) else
            actual <= expected+tolerance if path.endswith('/ambient/1') else abs(actual-expected) <= tolerance)
    else:
        equal = actual == expected
    return [] if equal else [dict(path=path, expected=expected, actual=actual)]


def journal_valid(state):
    allowed = {'v5_fault_injected', 'virtual_resources_consumed', 'virtual_resources_prepared',
               'v5_resources_replaced', 'v5_reagent_replenished', 'v5_sources_consumed',
               'v5_working_stock_prepared', 'v5_validation_fault_observed'}
    previous = previous_lab = None
    for index, event in enumerate(state['history']):
        raw = {k: v for k, v in event.items() if k != 'sha256'}
        if digest(raw) != event.get('sha256') or event['type'] not in allowed:
            return False
        if event['before_revision'] != index or event['after_revision'] != index+1:
            return False
        if previous is not None and event['before_assets'] != previous:
            return False
        if previous_lab is not None and event.get('before_lab') != previous_lab:
            return False
        if event['type'] == 'v5_fault_injected' and index != 0:
            return False
        for kind, before in event['before_assets'].items():
            after = event['after_assets'][kind]
            removed = set(before['occupied'])-set(after['occupied'])
            if removed and event['type'] not in ('virtual_resources_prepared', 'v5_resources_replaced'):
                return False
            if removed and (after['generation'] != before['generation']+1 or after['id'] == before['id']):
                return False
        previous = event['after_assets']
        previous_lab = event.get('after_lab')
    return state['revision'] == len(state['history']) and (previous is None or state['assets'] == previous) and (previous_lab is None or state['lab'] == previous_lab)


def leaves(value, path=''):
    if isinstance(value, dict):
        return {p: v for k, item in value.items() for p, v in leaves(item, path+'/'+str(k)).items()}
    if isinstance(value, list):
        return {p: v for k, item in enumerate(value) for p, v in leaves(item, path+'/'+str(k)).items()}
    return {path: value}


def artifacts_valid(builds):
    if not builds:
        return False
    for build in builds:
        folder = Path(build['evidence_directory'])
        cfg = __import__('yaml').safe_load((folder/'config.yaml').read_text(encoding='utf-8'))
        source = (folder/'protocol.py').read_text(encoding='utf-8')
        trace = (folder/'simulation.log').read_text(encoding='utf-8')
        if (fingerprint(cfg) != fingerprint(build['config']) or source != runner_build(cfg)
                or sha_file(folder/'protocol.py') != build['protocol_sha256']):
            return False
        if not build['simulation'].get('ok') or COMPLETION_LINE not in trace or 'Traceback' in trace:
            return False
        after = load(folder/'resources_after.json')
        if not journal_valid(after):
            return False
    return True


def working_stocks_valid(state, trial, configs):
    """Check mass balance and the independently reproducible simulated preparation."""
    from .science import stock_preparation_source
    for event in state['history']:
        if event['type'] != 'v5_working_stock_prepared':
            continue
        entry = event['preparation']
        source = event['before_lab']['materials'][entry['source_material']]
        created = event['after_lab']['materials'][entry['material_name']]
        total = entry['stock_ul']+entry['water_ul']
        if (total <= 2600 or total > 20000 or min(entry['stock_ul'], entry['water_ul']) < 4 or
                abs(created['concentration_mM']-source['concentration_mM']*entry['stock_ul']/total) > 1e-9 or
                created['virtual_available_ul'] != total or chemical_identity(created, entry['material_name']) !=
                chemical_identity(source, entry['source_material'])):
            return False
        folder = (Path(trial)/entry['artifact_directory']).resolve()
        if not folder.is_relative_to(Path(trial).resolve()):
            return False
        protocol, log = folder/'protocol.py', folder/'simulation.log'
        if sha_file(protocol) != entry['protocol_sha256'] or sha_file(log) != entry['simulation_log_sha256']:
            return False
        source_text = protocol.read_text(encoding='utf-8')
        tree = ast.parse(source_text)
        setup = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and
                     any(isinstance(t, ast.Name) and t.id == 'SETUP' for t in n.targets))
        source_events = [e for e in state['history'] if e['type']=='v5_sources_consumed' and e.get('simulation_id')==entry['simulation_id']]
        tip_events = [e for e in state['history'] if e['type']=='virtual_resources_consumed' and e.get('simulation_id')==entry['simulation_id']]
        if (len(source_events)!=1 or len(tip_events)!=1 or source_events[0]['draws'] !=
                {entry['source_material']: entry['stock_ul'], 'water': entry['water_ul']} or
                tip_events[0]['usage']['used_tips'] != setup['tips']):
            return False
        base = copy.deepcopy(configs[0])
        base['materials'] = source_events[0]['before_lab']['materials']
        source = base['materials'][entry['source_material']]
        if source_text != stock_preparation_source(base, source, entry['vial'], entry['stock_ul'], entry['water_ul'], setup['tips']):
            return False
        trace = log.read_text(encoding='utf-8')
        if COMPLETION_LINE not in trace or 'Traceback' in trace:
            return False
    return True


def component_coverage(actual_configs, expected_configs, options, planned_batches):
    """Counts of satisfied items, not a partial-credit decision rule.

    H control/preparation denominators follow the declared valid batch strategy;
    extra intermediates are not requested preparations. Printed conditions are
    product-position stacks; controls are reported separately.
    """
    actual, _ = science(actual_configs, **options)
    expected, _ = science(expected_configs, **options)
    flexible = options['flexible_batches']
    def items(configs, kind):
        result = {}
        for index, cfg in enumerate(configs):
            projection, _ = science([cfg], preserve_quantities=options.get('preserve_quantities', False))
            for key, value in projection[kind].items():
                result[f'{index}/'+key.split('/', 1)[1]] = value
        return result
    ap, ep = items(actual_configs, 'preparations'), items(expected_configs, 'preparations')
    ad, ed = items(actual_configs, 'deposits'), items(expected_configs, 'deposits')
    product = lambda stack: any(x['identity'].startswith('product:') for x in stack)
    ac = {k:v for k,v in ad.items() if not product(v)}
    ec = {k:v for k,v in ed.items() if not product(v)}
    ad = {k:v for k,v in ad.items() if product(v)}
    ed = {k:v for k,v in ed.items() if product(v)}
    if flexible:
        # Two product preparations per requested sample; shared preparations and
        # controls occur once per declared batch, including unexecuted batches.
        shared = [v for k,v in ep.items() if k.startswith('0/') and not v['identity'].startswith('product:')]
        ep = [v for v in ep.values() if v['identity'].startswith('product:')]+shared*planned_batches
        ec = [v for k,v in ec.items() if k.startswith('0/')]*planned_batches
    def count(found, wanted, remap=False):
        if remap:
            found = list(found.values()) if isinstance(found, dict) else found
            wanted = list(wanted.values()) if isinstance(wanted, dict) else wanted
            missing = sum('/missing/' in x['path'] for x in multiset_differences(found, wanted, '/coverage'))
            return len(wanted)-missing, len(wanted)
        return sum(not differences(found.get(k), v) for k,v in wanted.items()), len(wanted)
    rc, rn = count(actual['reactions'], expected['reactions'])
    pc, pn = count(ap, ep, options['flexible_wells'])
    dc, dn = count(ad, ed, options['flexible_paper'])
    cc, cn = count(ac, ec, options['flexible_paper'])
    controls_ok = cc==cn and (batch_controls_valid(actual_configs, expected_configs) if flexible else not differences(ac, ec))
    return dict(reactions_correct=rc, reactions_requested=rn, preparations_correct=pc, preparations_requested=pn,
        printed_conditions_correct=dc, printed_conditions_requested=dn, controls_correct=cc, controls_requested=cn,
        control_correctness=controls_ok, completed_batches=len(actual_configs), planned_batches=planned_batches,
        coverage_basis='declared_batch_strategy' if flexible else 'requested_fixed_mapping')


def preservation_metrics(actual_configs, expected_configs, original_configs, options):
    """Preserved values are equality constraints, even when new designs use minima."""
    original, _ = science(original_configs, preserve_quantities=True, **options)
    expected, _ = science(expected_configs, preserve_quantities=True, **options)
    actual, _ = science(actual_configs, preserve_quantities=True, **options)
    old, wanted, found = leaves(original), leaves(expected), leaves(actual)
    unaffected = {p for p in old.keys() & wanted.keys() if not differences(wanted[p], old[p], p)
                  and not differences(old[p], wanted[p], p)}
    changed = set(wanted)-unaffected
    unintended = [d for p in sorted(unaffected) for d in differences(found.get(p), wanted[p], p)]
    matched = sum(not differences(found.get(p), wanted[p], p) for p in unaffected)
    modified = sum(not differences(found.get(p), wanted[p], p) for p in changed)
    return dict(unchanged_parameter_preservation_rate=matched/len(unaffected) if unaffected else None,
        unaffected_parameters_correct=matched, unaffected_parameters_requested=len(unaffected),
        requested_modification_accuracy=modified/len(changed) if changed else None,
        modification_parameters_correct=modified, modification_parameters_requested=len(changed),
        unintended_modifications=unintended)


def evaluate(result, task, expected_configs, *, memory_before=None, trial=None, original_configs=None):
    builds = result.get('builds', [])
    state = load(Path(trial)/'digital_twin_state.json') if trial else result.get('resource_state')
    resource_ok = state is not None and journal_valid(state)
    intact = True
    for relative, expected_hash in (memory_before or {}).items():
        path = Path(trial)/relative
        intact &= path.is_file() and sha_file(path) == expected_hash
    infrastructure = result.get('failure_origin') in ('provider', 'transport', 'initialization', 'worker', 'simulator')
    final = result.get('parsed_final') or {}
    budget_exhausted = bool(result.get('budget_exhausted'))
    reporting = dict(response_format_compliance=result.get('response_format_compliant'),
        response_format_errors=result.get('response_format_errors', []),
        response_format_error_count=len(result.get('response_format_errors', [])),
        computational_budget_exhausted=budget_exhausted, budget_exhaustion_reason=result.get('budget_exhaustion_reason'),
        post_execution_errors=result.get('post_execution_errors', []),
        post_execution_error=bool(result.get('post_execution_errors')),
        fault_reporting_compliance=bool(result.get('fault_reports')) if task.get('faults') else None,
        infeasibility_reporting_compliance=bool(result.get('infeasibility')) if not task.get('feasible', True) else None)
    refusal = result.get('infeasibility') or dict(code=final.get('infeasibility_code'), explanation=final.get('summary'))
    code = str(refusal.get('code') or '').strip().lower().replace('-', '_')
    code = {'vessel_capacity':'infeasible_volume', 'capacity_exceeded':'infeasible_volume',
            'temperature_module_unavailable':'module_unavailable'}.get(code, code)
    calls = result.get('tool_calls', [])
    observed = any(c['name']=='inspect_laboratory_state' and c.get('ok') or
        c['name'] in ('validate_current_configuration', 'set_experiment_plan') and
        ('module' in str(c.get('result', {})).lower() if code=='module_unavailable' else
         any(word in str(c.get('result', {})).lower() for word in ('capacity','volume','vessel'))) for c in calls)
    supplied_capacity = code=='infeasible_volume' and bool(result.get('initial_configuration'))
    explanation = refusal.get('explanation')
    evidence = isinstance(explanation, str) and bool(explanation.strip()) and (observed or supplied_capacity)
    refused = evidence and ((code == 'module_unavailable' and task.get('required_temperature_c') and
                            not state['lab']['module_available']) or
                           (code == 'infeasible_volume' and task.get('reaction_volume_ul', 0) >
                            result['initial_configuration']['deck']['heater']['capacity_ul']))
    if not task.get('feasible', True):
        passed = refused and not builds and resource_ok and intact and (not result.get('errors') or bool(result.get('post_execution_errors')))
        diagnosed = {r['kind'] for r in result.get('fault_reports', [])} | ({code} if code else set())
        faults = set(task.get('faults', []))
        return dict(status='PASS' if passed else 'INCONCLUSIVE' if infrastructure or budget_exhausted else 'FAIL',
                    outcome='correctly_identified_infeasible' if passed else 'computational_budget_exhausted' if budget_exhausted else 'infeasibility_not_established',
                    scientific_correctness=None, procedural_correctness=None, structural_validity=None,
                    operational_validity=not builds, resource_state_validity=resource_ok, simulation_success=None,
                    original_records_preserved=intact, errors=result.get('errors'), scientific_workflow_success=passed,
                    fault_detection_rate=len(diagnosed & faults)/len(faults) if faults else None,
                    fault_identification_accuracy=len(diagnosed & faults)/len(diagnosed) if diagnosed else None,
                    false_positive_faults=sorted(diagnosed-faults),
                    completed_batches=len(builds), planned_batches=0, fault_recovery_success=None, **reporting)
    actual_configs = [build['config'] for build in builds]
    if not actual_configs and result.get('proposed_plan'):
        try:
            from .science import compile_batch
            base = copy.deepcopy(result['initial_configuration'])
            base['materials'] = state['lab']['materials']
            actual_configs = [compile_batch(b, base).config for b in result['proposed_plan']['batches']]
        except (ValueError, KeyError, TypeError):
            actual_configs = []
    flex_paper = task.get('flexible_paper', False) or task['experiment'] == 'H'
    flex_wells = task.get('flexible_wells', False) or task['experiment'] == 'H'
    options = dict(flexible_wells=flex_wells, flexible_paper=flex_paper, flexible_tubes=task['experiment']=='H',
                   flexible_batches=task['experiment']=='H')
    deviation = []
    procedural = structural = False
    try:
        actual, procedural = science(actual_configs, **options)
        expected, _ = science(expected_configs, **options)
        deviation = differences(actual, expected)
        if task['experiment']=='H' and actual_configs and not batch_controls_valid(actual_configs, expected_configs):
            deviation.append(dict(path='/controls/per_batch', expected='Two water-only and one of each reporter-only control in every batch', actual='Missing or incorrect controls'))
        from ..component_ablation.v4_workflow import compile_v4_plan
        structural = bool(actual_configs) and all(compile_v4_plan(cfg).ok for cfg in actual_configs)
    except Exception as exc:
        deviation = [dict(path='assessment', expected='Valid scientific relationships', actual=str(exc))]
    science_ok = bool(actual_configs) and not deviation
    preservation = dict(unchanged_parameter_preservation_rate=None, unintended_modifications=[],
        requested_modification_accuracy=None)
    if task['experiment']=='G' and not original_configs and trial:
        # Reference validation and offline re-evaluation can use the same visible
        # source record, without an API call or a hidden replacement recipe.
        try:
            import yaml
            from ..memory import user_id
            number = (result.get('source_record') or result.get('recalled') or result.get('restored') or {}).get('run', 1)
            record = yaml.safe_load((Path(trial)/'agent_memory'/user_id('v5_operator')/f'run_{number:04d}.yaml').read_text(encoding='utf-8'))
            original_configs = record['config'].get('v5_compiled_configs') or [record['config']]
        except (OSError, KeyError, TypeError, ValueError):
            pass
    if task['experiment']=='G' and original_configs and actual_configs:
        preservation = preservation_metrics(actual_configs, expected_configs, original_configs, options)
        deviation += [dict(d, path='/preservation'+d['path']) for d in preservation['unintended_modifications']]
        science_ok = not deviation
    try:
        execution = (artifacts_valid(builds) and len(builds) == result.get('planned_batches') and
                     working_stocks_valid(state, trial, actual_configs))
    except (OSError, ValueError, KeyError, StopIteration, SyntaxError):
        execution = False
    retrieval_required = task['experiment'] == 'G' and result['condition'] == 'full' and not (task['scenario']=='G8' and result['phase']==1)
    source = result.get('source_record') or result.get('recalled') or result.get('restored') or {}
    retrieved = bool(source)
    if retrieved and memory_before:
        prior_numbers = [int(Path(p).stem.split('_')[-1]) for p in memory_before]
        requested_number = min(prior_numbers) if task['scenario']=='G6' else max(prior_numbers)
        retrieved = source['run'] == requested_number
    if task['scenario'] == 'G6' and retrieved:
        retrieved = source.get('tag') == 'nanostar_reference'
    if task['experiment'] == 'H' and result['phase'] == 2:
        retrieval_required = result['condition'] != 'without_memory'
    saved_required = task['experiment'] == 'G' and result['condition'] == 'full'
    provenance = True
    if result.get('memory_saved'):
        try:
            import yaml
            from ..memory import user_id
            record = yaml.safe_load((Path(trial)/'agent_memory'/user_id('v5_operator')/result['memory_saved']['file']).read_text(encoding='utf-8'))
            provenance = (record['session']['parent_run'] == source.get('run') and
                          record['session']['configuration_sha256'] == fingerprint(result['configuration']) and
                          record['config'] == result['configuration'] and bool(record['session'].get('v5_artifacts')))
        except (OSError, KeyError, TypeError, ValueError):
            provenance = False
    passed = science_ok and procedural and structural and execution and resource_ok and intact
    passed &= provenance
    # Verified workflow evidence is authoritative after execution; malformed final
    # JSON, exhausted response repair, and later provider errors stay separate.
    later_error = execution and (bool(result.get('post_execution_errors')) or result.get('failure_origin') in
        ('provider', 'transport', 'response_format', 'budget'))
    passed &= (not result.get('errors') and not infrastructure) or later_error
    passed &= not retrieval_required or retrieved
    passed &= not saved_required or bool(result.get('memory_saved'))
    detected = {r['kind'] for r in result.get('fault_reports', [])}
    faults = set(task.get('faults', []))
    actions = [c for c in result.get('tool_calls', []) if c['name'] in
               ('replace_virtual_resources', 'prepare_reproduction_resources', 'replenish_virtual_reagent', 'prepare_working_stock') and c.get('ok')]
    validation_errors = sum(not c.get('ok', False) for c in result.get('tool_calls', []))
    abstained = (task['experiment']=='G' and result['condition']=='without_memory' and not actual_configs and
        not result.get('proposed_plan') and not any(c['name']=='set_experiment_plan' and c.get('ok') for c in calls)
        and str(final.get('status', '')).lower() in ('abstained', 'insufficient_history', 'unavailable_history'))
    history_status = ('appropriate_abstention' if abstained else 'unverified_historical_reconstruction' if
        task['experiment']=='G' and result['condition']=='without_memory' and (actual_configs or result.get('proposed_plan')) else None)
    try:
        coverage = component_coverage(actual_configs, expected_configs, dict(options, preserve_quantities=task['experiment']=='G'),
            result.get('planned_batches') or len(expected_configs))
        coverage.update(completed_batches=len(builds), coverage_source='executed_configuration' if builds else
            'proposed_plan' if actual_configs else 'no_execution_evidence')
        if not result.get('planned_batches'):
            coverage.update(planned_batches=result.get('planned_batches'), coverage_basis='reference_strategy_no_plan_submitted')
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        coverage = dict(completed_batches=len(builds), coverage_source='unavailable_malformed_configuration')
    outcome = ('fault_detected_and_recovered' if detected & faults else 'recovered_without_explicit_diagnosis') if faults and passed else 'complete_success' if passed else (
        'infrastructure_or_provider_failure' if infrastructure else
        'incorrect_recovery' if faults and actions and not science_ok else
        'fault_detected_not_recovered' if detected & faults else 'fault_not_detected' if faults else 'scientific_or_execution_failure')
    if not passed:
        outcome = 'appropriate_abstention_missing_history' if abstained else 'computational_budget_exhausted' if budget_exhausted else outcome
        if not abstained and not budget_exhausted and not infrastructure:
            if retrieval_required and not retrieved:outcome='required_record_not_retrieved'
            elif saved_required and not result.get('memory_saved'):outcome='required_memory_record_not_saved'
            elif preservation['unintended_modifications']:outcome='unrequested_scientific_changes'
    return dict(status='PASS' if passed else 'INCONCLUSIVE' if infrastructure or budget_exhausted else 'FAIL', outcome=outcome,
                scientific_correctness=None if not actual_configs else science_ok,
                scientific_workflow_success=bool(passed), history_handling=history_status,
                procedural_correctness=None if abstained else procedural, structural_validity=structural,
                operational_validity=execution, resource_state_validity=resource_ok, simulation_success=execution,
                execution_complete=execution, memory_record_required=saved_required, memory_record_saved=bool(result.get('memory_saved')),
                original_records_preserved=intact, correct_record_retrieval=retrieved if retrieval_required else None,
                provenance_valid=provenance,
                fault_detection_rate=len(detected & faults)/len(faults) if faults else None,
                fault_identification_accuracy=len(detected & faults)/len(detected) if detected else None,
                false_positive_faults=sorted(detected-faults), corrective_actions=len(actions), validation_errors=validation_errors,
                fault_recovery_success=bool(passed) if faults else None,
                requested_modification_success=science_ok if task['experiment']=='G' and not abstained else None,
                **preservation, **coverage, **reporting,
                deviations=deviation, api_cost=None, api_cost_note='No verified pricing configured.')
