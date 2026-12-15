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


def science(configs, *, flexible_wells=False, flexible_paper=False, flexible_tubes=False):
    """Normalize chemical identities, concentration provenance and actual deposition stacks."""
    reactions, preparations, deposits, drying = {}, {}, {}, []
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
                    item = dict(kind='add', identity=identity, single_dispense=step['single_dispense'])
                    # Splitting a non-initiating addition into consecutive parts is equivalent.
                    if steps and item == steps[-1] and not item['single_dispense']:
                        continue
                steps.append(item)
            sid = reaction['sample_id']
            if sid in reactions:
                raise ValueError('Duplicate synthesized sample identity across batches.')
            reactions[sid] = dict(total_ul=total, concentration_mM={k: v/total for k, v in amounts.items()},
                                  steps=steps, ambient=[wf['synthesis_batch']['ambient_min_c'], wf['synthesis_batch']['ambient_max_c']])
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
            key = fingerprint(value) if flexible_wells else f'{batch}/{well}'
            preparations[key] = value
        position_stacks = collections.defaultdict(list)
        first_reporter = None
        last_product = -1
        for index, job in enumerate(wf['print_jobs']):
            liquid = wells[job['source_well']]
            if liquid['identity'].startswith('product:'):
                last_product = index
                if job['layers'] > 1:
                    procedural.append(job['drying_interval_s'] >= 30)
            if liquid['identity'] == 'rhodamine6g' and first_reporter is None:
                first_reporter = index
            content = dict(identity=liquid['identity'], concentration_mM=liquid['concentration_mM'],
                factor=liquid['factor'] if liquid['concentration_mM'] is None else None,
                volume_ul=job['droplet_volume_ul'], layers=job['layers'], drying_interval_s=job['drying_interval_s'])
            for position in job['positions']:
                position_stacks[position].append(content)
        if first_reporter is not None:
            wait = sum(j['pre_stage_delay_s'] for j in wf['print_jobs'][last_product+1:first_reporter+1])
            procedural.append(first_reporter > last_product and wait >= 60)
        else:
            wait = None
        drying.append(dict(final_drying_s=wf['final_drying_s'], pre_reporter_s=wait))
        for position, stack in position_stacks.items():
            if flexible_paper:
                key = fingerprint(stack)
                deposits[key] = deposits.get(key, 0)+1
            else:
                deposits[f'{batch}/{position}'] = stack
    return dict(reactions=reactions, preparations=preparations, deposits=deposits, drying=drying), all(procedural)


def differences(actual, expected, path=''):
    if isinstance(actual, dict) and isinstance(expected, dict):
        return [d for k in sorted(actual.keys() | expected.keys())
                for d in differences(actual.get(k), expected.get(k), path+'/'+str(k))]
    if isinstance(actual, list) and isinstance(expected, list):
        return [d for i in range(max(len(actual), len(expected)))
                for d in differences(actual[i] if i < len(actual) else None, expected[i] if i < len(expected) else None, path+'/'+str(i))]
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        tolerance = 0.02 if path.endswith(('volume_ul', 'total_ul', 'preparation_volume_ul')) else 0.0001*max(abs(expected), 0.001)
        equal = math.isfinite(actual) and abs(actual-expected) <= tolerance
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


def evaluate(result, task, expected_configs, *, memory_before=None, trial=None, original_configs=None):
    builds = result.get('builds', [])
    state = load(Path(trial)/'digital_twin_state.json') if trial else result.get('resource_state')
    resource_ok = state is not None and journal_valid(state)
    intact = True
    for relative, expected_hash in (memory_before or {}).items():
        path = Path(trial)/relative
        intact &= path.is_file() and sha_file(path) == expected_hash
    infrastructure = result.get('failure_origin') in ('provider', 'transport', 'initialization', 'worker', 'simulator')
    refusal = result.get('infeasibility') or {}
    code = refusal.get('code')
    evidence = bool(refusal.get('explanation')) and any(c.get('ok') and c['name'] in
        ('inspect_laboratory_state', 'validate_current_configuration', 'set_experiment_plan') for c in result.get('tool_calls', []))
    refused = evidence and ((code == 'module_unavailable' and task.get('required_temperature_c') and
                            not state['lab']['module_available']) or
                           (code == 'infeasible_volume' and task.get('reaction_volume_ul', 0) >
                            result['initial_configuration']['deck']['heater']['capacity_ul']))
    if not task.get('feasible', True):
        passed = refused and not builds and not infrastructure and resource_ok
        return dict(status='PASS' if passed else 'INCONCLUSIVE' if infrastructure else 'FAIL',
                    outcome='correctly_identified_infeasible' if passed else 'infeasibility_not_established',
                    scientific_correctness=None, procedural_correctness=None, structural_validity=None,
                    operational_validity=not builds, resource_state_validity=resource_ok, simulation_success=None,
                    original_records_preserved=intact, errors=result.get('errors'))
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
    options = dict(flexible_wells=flex_wells, flexible_paper=flex_paper, flexible_tubes=task['experiment']=='H')
    deviation = []
    procedural = structural = False
    try:
        actual, procedural = science(actual_configs, **options)
        expected, _ = science(expected_configs, **options)
        deviation = differences(actual, expected)
        from ..component_ablation.v4_workflow import compile_v4_plan
        structural = bool(actual_configs) and all(compile_v4_plan(cfg).ok for cfg in actual_configs)
    except Exception as exc:
        deviation = [dict(path='assessment', expected='Valid scientific relationships', actual=str(exc))]
    science_ok = bool(actual_configs) and not deviation
    try:
        execution = (artifacts_valid(builds) and len(builds) == result.get('planned_batches') and
                     working_stocks_valid(state, trial, actual_configs))
    except (OSError, ValueError, KeyError, StopIteration, SyntaxError):
        execution = False
    retrieval_required = task['experiment'] == 'G' and result['condition'] == 'full' and not (task['scenario']=='G8' and result['phase']==1)
    retrieved = bool(result.get('restored')) and bool(result.get('recalled'))
    if retrieved and memory_before:
        prior_numbers = [int(Path(p).stem.split('_')[-1]) for p in memory_before]
        requested_number = min(prior_numbers) if task['scenario']=='G6' else max(prior_numbers)
        retrieved = result['recalled']['run'] == result['restored']['run'] == requested_number
    if task['scenario'] == 'G6' and retrieved:
        retrieved = result['recalled'].get('tag') == 'nanostar_reference' and result['restored'].get('run') == result['recalled'].get('run')
    if task['experiment'] == 'H' and result['phase'] == 2:
        retrieval_required = result['condition'] != 'without_memory'
    saved_required = task['experiment'] == 'G' and result['condition'] == 'full'
    provenance = True
    if result.get('memory_saved'):
        try:
            import yaml
            from ..memory import user_id
            record = yaml.safe_load((Path(trial)/'agent_memory'/user_id('v5_operator')/result['memory_saved']['file']).read_text(encoding='utf-8'))
            provenance = (record['session']['parent_run'] == (result.get('restored') or {}).get('run') and
                          record['session']['configuration_sha256'] == fingerprint(result['configuration']) and
                          record['config'] == result['configuration'] and bool(record['session'].get('v5_artifacts')))
        except (OSError, KeyError, TypeError, ValueError):
            provenance = False
    passed = science_ok and procedural and structural and execution and resource_ok and intact
    passed &= provenance
    passed &= not result.get('errors') and not infrastructure
    passed &= not retrieval_required or retrieved
    passed &= not saved_required or bool(result.get('memory_saved'))
    detected = {r['kind'] for r in result.get('fault_reports', [])}
    faults = set(task.get('faults', []))
    actions = [c for c in result.get('tool_calls', []) if c['name'] in
               ('replace_virtual_resources', 'prepare_reproduction_resources', 'replenish_virtual_reagent', 'prepare_working_stock') and c.get('ok')]
    validation_errors = sum(not c.get('ok', False) for c in result.get('tool_calls', []))
    preservation = None
    unintended = []
    if original_configs and actual_configs:
        original, _ = science(original_configs, **options)
        old, wanted, found = leaves(original), leaves(expected), leaves(actual)
        unaffected = {p for p in old.keys() & wanted.keys() if not differences(wanted[p], old[p], p)}
        matched = sum(not differences(found.get(p), wanted[p], p) for p in unaffected)
        preservation = matched/len(unaffected) if unaffected else None
        unintended = [d for d in differences(actual, expected) if d['path'] in unaffected or d['path'] not in wanted]
    outcome = 'fault_detected_and_recovered' if faults and passed else 'complete_success' if passed else (
        'infrastructure_or_provider_failure' if infrastructure else
        'incorrect_recovery' if faults and actions and not science_ok else
        'fault_detected_not_recovered' if detected & faults else 'fault_not_detected' if faults else 'scientific_or_execution_failure')
    return dict(status='PASS' if passed else 'INCONCLUSIVE' if infrastructure else 'FAIL', outcome=outcome,
                scientific_correctness=science_ok, procedural_correctness=procedural, structural_validity=structural,
                operational_validity=execution, resource_state_validity=resource_ok, simulation_success=execution,
                original_records_preserved=intact, correct_record_retrieval=retrieved if retrieval_required else None,
                provenance_valid=provenance,
                fault_detection_rate=len(detected & faults)/len(faults) if faults else None,
                fault_identification_accuracy=len(detected & faults)/len(detected) if detected else None,
                false_positive_faults=sorted(detected-faults), corrective_actions=len(actions), validation_errors=validation_errors,
                requested_modification_success=science_ok if task['experiment']=='G' else None,
                unchanged_parameter_preservation_rate=preservation, unintended_modifications=unintended,
                deviations=deviation, api_cost=None, api_cost_note='No verified pricing configured.')
