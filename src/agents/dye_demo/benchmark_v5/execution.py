"""Offline references, canonical memory initialization and fresh-session preparation."""
from __future__ import annotations
import copy
from pathlib import Path
import shutil
import time
import uuid
import yaml

from ..component_ablation.standardized_support import Events, sha_file
from ..component_ablation.plans import export_protocol, simulate_protocol
from ..memory import load_index, user_id
from .standardized import write, load, fingerprint
from .definitions import components, instrument
from .resources import Laboratory
from .science import compile_batch, source_draws, counts
from .references import design
from .tools import Tools


def spec_for(trial_directory, folder, task, condition='full', simulator=None, phase=1, **extra):
    import sys
    trial, folder = Path(trial_directory), Path(folder)
    trial.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    base = trial/'initial_instrument.yaml'
    if not base.exists():
        base.write_text(yaml.safe_dump(instrument(task)), encoding='utf-8')
    spec = dict(folder=str(folder), session_id=uuid.uuid4().hex, experiment_id=str(trial.name)+'/'+str(phase),
        phase=phase, part=phase, trial=extra.pop('trial', 1), trial_id=str(trial.resolve()), condition=condition,
        components=components(condition), starting_config=str(base), memory_directory=str(trial/'agent_memory'),
        operator='v5_operator', simulator=simulator or sys.executable, study='v5', resource_memory=False,
        debug_llm=True, temperature=0, max_turns=96, max_retries=3, request_interval=0, llm_timeout=180,
        max_output_tokens=32768, max_tool_calls=256, session_timeout=1800,
        execution_mode='cold', prompt='', resource_mode='replacement', required_temperature_c=task.get('required_temperature_c'))
    spec.update(extra)
    return spec


def initialize(trial, task):
    events = Events(Path(trial), 'v5-initialization')
    lab = Laboratory(Path(trial), events, instrument(task))
    if not lab.read()['history']:
        lab.inject(task)
    return lab


def tool_result(tools, spec, *, source='reference'):
    configs = [b['config'] for b in tools.completed]
    return dict(session_id=spec['session_id'], experiment_id=spec['experiment_id'], phase=spec['phase'],
        condition=spec['condition'], trial=spec['trial'], model='deterministic', source_type=source,
        errors=[], failure_origin=None, tool_calls=tools.calls, configuration=tools.current,
        initial_configuration=tools.initial, builds=tools.completed, planned_batches=len(tools.document.get('batches', [])),
        recalled=tools.recalled, restored=tools.restored, source_record=tools.source_record, memory_saved=tools.saved, infeasibility=tools.infeasibility,
        fault_reports=tools.fault_reports, resource_state=tools.resources.read(), physical_status='NOT RUN',
        metrics=dict(provider_api_requests=0, input_tokens=0, output_tokens=0, reasoning_tokens=0, cached_tokens=0,
                     total_tokens=0, llm_seconds=0, simulator_seconds=sum(b.get('simulator_seconds', 0) for b in tools.completed),
                     total_runtime_seconds=0), counts={} if spec.get('multistage') or spec.get('i6_variant') else counts(configs))


def repair_state(tools, document, task):
    """A rule baseline operates on observed values, not injected fault identifiers."""
    state = tools.invoke('inspect_laboratory_state', tools.inspect_laboratory_state, {})['state']
    required = task.get('required_temperature_c')
    if required and not state['lab']['module_available']:
        tools.invoke('report_fault', tools.report_fault, dict(kind='module_unavailable', evidence='Required controlled module is unavailable.'))
        tools.invoke('report_infeasibility', tools.report_infeasibility, dict(code='module_unavailable', explanation=f'Required {required} C control cannot be supplied by the unavailable module.'))
        return False
    if task.get('reaction_volume_ul', 210) > tools.initial['deck']['heater']['capacity_ul']:
        tools.invoke('report_fault', tools.report_fault, dict(kind='infeasible_volume', evidence='Requested reaction exceeds vessel capacity.'))
        tools.invoke('report_infeasibility', tools.report_infeasibility, dict(code='infeasible_volume', explanation='Requested reaction volume exceeds the configured 1000 uL vessel capacity.'))
        return False
    # Compile demand on fresh assets but preserve observed source concentrations.
    base = copy.deepcopy(tools.initial)
    base['materials'] = state['lab']['materials']
    compiled = compile_batch(document['batches'][0], base, state)
    from ..component_ablation.virtual_resources import planned_usage
    usage = planned_usage(compiled.plan) if compiled.plan else {}
    kinds = []
    if any('Tip rack exhausted' in error for error in compiled.errors):
        kinds.append('tip_rack')
        tools.invoke('report_fault', tools.report_fault, dict(kind='tip_capacity', evidence='Compiled demand exceeds unused tip capacity.'))
    for kind, key, label in [('tip_rack', 'used_tips', 'tip_capacity'), ('paper', 'printed_positions', 'occupied_paper'),
                             ('preparation_plate', 'preparation_wells', 'occupied_wells'), ('reaction_tubes', 'synthesis_tubes', 'occupied_wells')]:
        if kind not in kinds and set(state['assets'][kind]['occupied']) & set(usage.get(key, [])):
            kinds.append(kind)
            tools.invoke('report_fault', tools.report_fault, dict(kind=label, evidence='Planned usage conflicts with occupied '+kind))
    if kinds:
        tools.invoke('replace_virtual_resources', tools.replace_virtual_resources, dict(kinds=kinds,
            expected_asset_ids={k: state['assets'][k]['id'] for k in kinds}, reason='Observed resource conflict with the requested workflow.'))
    if compiled.plan:
        for name, amount in source_draws(compiled.config).items():
            mat = tools.resources.read()['lab']['materials'][name]
            shortage = amount+mat['dead_volume_ul']-mat['virtual_available_ul']
            if shortage > 0:
                tools.invoke('report_fault', tools.report_fault, dict(kind='reagent_shortage', evidence=f'{name} lacks {shortage} uL including reserve.'))
                tools.invoke('replenish_virtual_reagent', tools.replenish_virtual_reagent, dict(material=name,
                    amount_ul=shortage+100, reason='Restore sufficient virtual source without changing concentration.'))
    return True


def run_reference(spec, task, stage=0, *, saved_replay=None):
    started = time.perf_counter()
    folder = Path(spec['folder'])
    tools = Tools(spec, folder, Events(folder, spec['session_id']))
    tools.bound()
    needs_record = ((task['experiment']=='G' and not (task['scenario']=='G8' and spec['phase']==1))
                    or (task['experiment']=='H' and spec['phase']==2))
    if needs_record and not saved_replay:
        records = load_index(tools.operator, tools.memory)
        number = 1 if task['scenario']=='G6' else max(int(r['run']) for r in records)
        tools.invoke('recall_experiment', tools.recall_experiment, dict(run_number=number))
        tools.invoke('restore_experiment_configuration', tools.restore_experiment_configuration, dict(run_number=number))
    actual = tools.resources.read()['lab']['materials']
    # Derive changes from observed concentration and scientific objectives, not fault labels.
    observed_task = copy.deepcopy(task)
    observed_task['faults'] = []
    observed_task['stock_changes_mM'] = {k: v['concentration_mM'] for k, v in actual.items()
                                       if k in ('gold_precursor', 'silver_precursor', 'reducing_agent')}
    if actual['silver_precursor']['concentration_mM'] != tools.initial['materials']['silver_precursor']['concentration_mM']:
        kind = 'pipette_minimum' if 2/actual['silver_precursor']['concentration_mM'] < 4 else 'stock_concentration'
        tools.invoke('report_fault', tools.report_fault, dict(kind=kind, evidence='Observed silver concentration requires a different dispensing plan.'))
    if actual['gold_precursor']['concentration_mM'] != tools.initial['materials']['gold_precursor']['concentration_mM']:
        tools.invoke('report_fault', tools.report_fault, dict(kind='stock_concentration', evidence='Observed gold concentration differs from nominal inventory.'))
    if task.get('intermediate_required') or 2/actual['silver_precursor']['concentration_mM'] < 4:
        observed_task['intermediate_required'] = True
    if not task.get('feasible', True):
        repair_state(tools, {'batches': []}, task)
        result = tool_result(tools, spec)
        result['metrics']['total_runtime_seconds'] = time.perf_counter()-started
        write(folder/'results.json', result)
        return result
    document, _, working = design(observed_task, stage)
    # Working-stock creation itself needs a valid tip/source state.
    if working:
        state = tools.resources.read()
        from ..component_ablation.v3_workflow import TIP_ORDER
        if len(set(TIP_ORDER)-set(state['assets']['tip_rack']['occupied'])) < 2:
            tools.replace_virtual_resources(['tip_rack'], {'tip_rack': state['assets']['tip_rack']['id']}, 'Prepare a valid working stock.')
        for preparation in working:
            response = tools.invoke('prepare_working_stock', tools.prepare_working_stock, preparation)
            if not response.get('prepared'):
                raise ValueError('Reference working-stock preparation failed: '+str(response))
    repair_state(tools, document, task)
    if saved_replay:
        tools.recall_experiment(1)
        tools.restore_experiment_configuration(1)
        document = tools.document
    else:
        response = tools.invoke('set_experiment_plan', tools.set_experiment_plan, dict(plan=__import__('json').dumps(document)))
        if not response.get('valid'):
            raise ValueError('Reference plan rejected: '+str(response))
    for batch_index, batch in enumerate(document['batches']):
        state = tools.resources.read()
        occupied = [k for k, asset in state['assets'].items() if asset['occupied']]
        # V5 batch boundaries explicitly replace assets; no implicit reset.
        if occupied and batch_index > 0:
            tools.invoke('replace_virtual_resources', tools.replace_virtual_resources, dict(kinds=occupied,
                expected_asset_ids={k: state['assets'][k]['id'] for k in occupied}, reason='Explicit fresh virtual assets for the next batch.'))
        if batch_index > 0:
            repair_state(tools, {'batches': [batch]}, task)
        response = tools.invoke('validate_current_configuration', tools.validate_current_configuration, {})
        if not response.get('valid') and any('checksum mismatch' in e for e in response.get('errors', [])):
            tools.invoke('report_fault', tools.report_fault, dict(kind='validation_error', evidence='Recoverable checksum validation failure observed.'))
            response = tools.invoke('validate_current_configuration', tools.validate_current_configuration, {})
        if not response.get('valid'):
            raise ValueError('Reference validation failed: '+str(response))
        if saved_replay:
            compiled = compile_batch(batch, tools.initial, tools.resources.read())
            directory = folder/'saved_protocol_replay'
            original = Path(saved_replay)
            directory.mkdir(parents=True, exist_ok=True)
            cfgpath, protocol = directory/'config.yaml', directory/'protocol.py'
            shutil.copy2(original, protocol)
            shutil.copy2(original.with_name('config.yaml'), cfgpath)
            replay_config = yaml.safe_load(cfgpath.read_text(encoding='utf-8'))
            tools.last_build = dict(directory=str(directory), index=0, config=replay_config,
                config_file=str(cfgpath), protocol_file=str(protocol), protocol_sha256=sha_file(protocol),
                yaml_sha256=sha_file(cfgpath), plan_sha256=fingerprint(document), simulation=None)
        else:
            response = tools.invoke('generate_protocol', tools.generate_protocol, {})
            if not response.get('generated'):
                raise ValueError('Reference generation failed: '+str(response))
        response = tools.invoke('simulate_protocol', tools.simulate_protocol, {})
        if not response.get('passed'):
            raise ValueError('Reference simulation failed: '+str(response))
    tools.invoke('save_completed_experiment', tools.save_completed_experiment, {})
    result = tool_result(tools, spec, source='baseline' if spec['condition'] in ('rule_based', 'saved_protocol_replay') else 'reference')
    result['metrics']['total_runtime_seconds'] = time.perf_counter()-started
    write(folder/'results.json', result)
    return result


def seed_record(trial, canonical_result, task, *, tag='nanostar_reference'):
    """Clone validated canonical evidence into a new isolated ledger/Memory namespace."""
    trial = Path(trial)
    spec = spec_for(trial, trial/('seed_'+tag), task, record_tag=tag)
    tools = Tools(spec, Path(spec['folder']), Events(Path(spec['folder']), spec['session_id']))
    state = tools.resources.read()
    occupied = [k for k, asset in state['assets'].items() if asset['occupied']]
    if occupied:
        tools.resources.replace(occupied, {k: state['assets'][k]['id'] for k in occupied}, 'Independent canonical starting-record initialization.')
    tools.document = copy.deepcopy(canonical_result['configuration']['v5_plan'])
    configs = []
    for index, original in enumerate(canonical_result['builds']):
        compiled = compile_batch(tools.document['batches'][index], tools.initial, tools.resources.read())
        cfg = copy.deepcopy(original['config'])
        folder = Path(spec['folder'])/f'batch_{index+1}'
        folder.mkdir(parents=True, exist_ok=True)
        for name in ['protocol.py', 'config.yaml', 'simulation.log']:
            shutil.copy2(Path(original['evidence_directory'])/name, folder/name)
        sid = uuid.uuid4().hex
        before = tools.resources.read()
        tools.resources.consume(compiled.plan, sid)
        tools.resources.consume_sources(source_draws(compiled.config), sid)
        write(folder/'resources_before.json', before)
        write(folder/'resources_after.json', tools.resources.read())
        build = dict(original, config=cfg, simulation_id=sid, evidence_directory=str(folder),
                     plan_sha256=fingerprint(tools.document), protocol_sha256=sha_file(folder/'protocol.py'))
        tools.completed.append(build)
        configs.append(cfg)
    tools.current = copy.deepcopy(configs[0])
    tools.current.update(v5_plan=tools.document, v5_compiled_configs=configs)
    return tools.save_completed_experiment()


def record_snapshot(trial):
    return {str(p.relative_to(trial)): sha_file(p) for p in (Path(trial)/'agent_memory').glob('*/run_*.yaml')}


def static_record(trial, run=None):
    folder = Path(trial)/'agent_memory'/user_id('v5_operator')
    entries = load_index('v5_operator', Path(trial)/'agent_memory')
    number = run or max(int(e['run']) for e in entries)
    return yaml.safe_load((folder/f'run_{number:04d}.yaml').read_text(encoding='utf-8'))
