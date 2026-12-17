#!/usr/bin/env python3
"""Generate independent full-agent workflow compositions in simulation only."""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time
import uuid
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.experiments.organize_experiment_i import export_paper
from src.agents.dye_demo.benchmark_v5 import runner as v5, execution
from src.agents.dye_demo.benchmark_v5.analysis import write_csv
from src.agents.dye_demo.benchmark_v5.runtime import system_prompt
from src.agents.dye_demo.benchmark_v5.standardized import fingerprint, write, model_client, quiet_known_schema_warning
from src.agents.dye_demo.component_ablation.standardized_support import Events
from src.agents.dye_demo.experiment_i import VERSION, design, i6
from src.agents.dye_demo.experiment_i.evaluation import assess, observations
from src.agents.dye_demo.experiment_i.operations import summarize
from src.agents.dye_demo.experiment_i import variants as i6v
from src.agents.dye_demo.experiment_i.variants import config as i6v_config, task as i6v_task

# The previous I6 (OT-2, CTAB route) stays runnable as I6_legacy on its original simulator (this interpreter).
# I6-A..I6-D are the Flex variant family; "I6" selects all four. Their offline runs are labelled reference_driver.
LEGACY = 'I6_legacy'
VARIANTS = i6v.VARIANT_NAMES
REFERENCE_DRIVER = 'reference_driver'


def objective(name):
    if name in VARIANTS:
        return i6v_task.objective(name)
    if name==LEGACY:
        return dict(i6.objective(), scenario=LEGACY)
    return design.objective(name)


def jobs(models, tasks, trials, reference=False):
    """Variant reference runs repeat per trial (seeded actors) under the reference_driver label; others unchanged."""
    selected = []
    for name in dict.fromkeys(tasks):
        variant = name in VARIANTS
        labels = [REFERENCE_DRIVER] if reference and variant else ['offline_reference'] if reference else models
        count = trials if variant or not reference else 1
        selected += [dict(experiment='I', scenario=name, model=model, condition='full', trial=n, sessions=1,
                          task=objective(name)) for model in dict.fromkeys(labels) for n in range(1, count+1)]
    return selected


def version_hash():
    files = [Path(__file__).resolve(), *Path(design.__file__).parent.glob('*.py'),
             v5.REPO/v5.settings()['instrument'], v5.ENTRY, *i6.SKILLS.values(),
             *Path(i6v.__file__).parent.glob('*.py'), *i6v_config.files()]
    return fingerprint([v5.implementation_hash(), {str(p.relative_to(v5.REPO)) if p.is_relative_to(v5.REPO) else p.name:
                                                   v5.sha_file(p) for p in files}])


def variant_artifacts(root, names):
    """Frozen inputs of the selected I6 variants: objectives, prompts and every data and skill file."""
    objectives = [i6v_task.objective(n) for n in names]
    write(root/'i6_variants_objectives.json', objectives)
    write(root/'i6_variants_requests.json', {t['scenario']:i6v_task.prompt(t) for t in objectives})
    write(root/'i6_variants_frozen.json', {str(p.relative_to(v5.REPO)):p.read_text(encoding='utf-8')
                                           for p in i6v_config.files()})


def design_artifacts(root, include_i6=False):
    space = design.design_space()
    write(root/'design_space.json', space)
    (root/'design_space.md').write_text(
        'Four distinguishable samples were each assigned one of three dilutions (2×, 3×, 6×), '
        'one or two 4 µL product layers, and either no overlay or one 4 µL overlay of 8 µM reporter. '
        f"These independent choices yield 12⁴ = {space['theoretical']:,} condition assignments. "
        f"Under the specified digital-twin constraints, {space['feasible']:,} are feasible. "
        f"{space['assumptions']} The count describes sample-specific assignments, independent of protocol source code. "
        'Six objectives illustrate workflow changes. Only I4 is a member of this restricted space. '
        'No exhaustive execution or human performance comparison was performed.\n', encoding='utf-8')
    tasks = [design.objective(t) for t in design.TASKS]
    objectives = tasks + ([objective(LEGACY)] if include_i6 else [])
    write(root/'objectives.json', objectives)
    write(root/'requests.json', {t['scenario']:(i6 if t['scenario']==LEGACY else design).prompt(t) for t in objectives})
    if include_i6:
        write(root/'i6_design_space.json',i6.design_space())
        write(root/'i6_frozen.json',dict(objective=objectives[-1],instrument=i6.hardware(),
            skills={k:p.read_text(encoding='utf-8') for k,p in i6.SKILLS.items()}))
    comparator = []
    for t in tasks:
        c = design.compile_reference(t)
        comparator.append(dict(task=t['scenario'], change=t['change'],
            frozen_I0_sufficient=t['scenario']=='I0', explicit_plan_compiles=c.ok,
            fixed_matrix_parameter_change=t['scenario'] in ('I1','I2'),
            GUI='Full synthesis and branch editor not identified in dye GUI control form',
            new_execution_logic_needed_for_explicit_plan=False, **design.counts([c.config])))
    write_csv(root/'conventional_comparison.csv', comparator)
    (root/'measurement_notes.md').write_text(
        'The fixed comparator replays I0. I1 and I2 retain the same screening grid but require recalculation. '
        'The general plan compiler accepts manually specified configurations for all six objectives. '
        'The dye GUI exposes shared dilution factors, drops and replicates (gui/app.py, _control_values). '
        'GUI coverage is a source inspection, not a timed usability test. No human effort or error reduction is inferred.\n\n'
        'Scientific comparisons use one reaction, preparation, position stack, control or drying requirement per slot. '
        'Unchanged outcomes are paired first within each sample, then remaining slots in intended order. '
        'Changes and preservation compare to the preceding intended task, never the preceding trial. '
        'A 1x staging aliquot is separate from product dilutions. Only required intermediates count toward requested preparations.\n\n'
        'Operation nodes count adds, mixes, pauses, prepared wells, individual drops and programmed waits. '
        'The V5 robotic_operations field counts compiler transfers and print destinations separately. '
        'Operation differences pair like kind and sample, exact matches first, then fewest differing fields. '
        'Pathways count distinct dilution chains, layer counts and reporter choices per sample, including retention. '
        'Branches count additional paths after the first per sample. Preparation edges are well-to-well draws. '
        'Generation time spans session start to the last successful protocol generation. '
        'When simulation is incomplete, operation counts can describe the last generated protocol. '
        'Only completed simulations supply scientific outcomes. '
        'Explicit validations exclude internal checks. Corrections count plan resubmissions. '
        'No-intervention completions require verified execution by the unassisted runner with unchanged source hashes. '
        'Unobserved outside work and the intervention needed to repair failures are unknown.\n'
        + ('I6 is independent. Its operation count includes transfer groups, individual drops, mixes, programmed waits, '
           'rack exchanges and abstract processing. Stage submission times measure planning tools, not chemistry. '
           'Only simulated coverage represents completed work.\n' if include_i6 else ''), encoding='utf-8')


@contextmanager
def warm_client(model, root):
    from src.agents.dye_demo.component_ablation.batch_runtime import SharedClient
    from src.agents.dye_demo.component_ablation.batch_transport import ModelBroker, AUTH_ENV
    identifier, location, _ = v5.MODELS[model]
    v5.apply_llm_overrides(identifier, location)
    previous = os.environ.get(AUTH_ENV)
    shared = SharedClient(model_client(180, 32768), dict(client_id=uuid.uuid4().hex))
    broker = ModelBroker(shared, root/('startup_'+model)/'broker')
    try:
        os.environ[AUTH_ENV] = broker.authkey.hex()
        yield broker
    finally:
        broker.close()
        if previous is None:
            os.environ.pop(AUTH_ENV, None)
        else:
            os.environ[AUTH_ENV] = previous


def offline_reference(spec, task):
    """Use the same public tools and simulator. No calls to a model."""
    start = time.perf_counter()
    folder = Path(spec['folder'])
    if spec.get('multistage'):
        from src.agents.dye_demo.experiment_i.stage_tools import StageTools
        from src.agents.dye_demo.experiment_i.i6_reference import reference
        tools = StageTools(spec,folder,Events(folder,spec['session_id']))
        prompt = tools.system_prompt()
        documents = reference(task,tools.initial)
    else:
        tools = execution.Tools(spec, folder, Events(folder, spec['session_id']))
        prompt = system_prompt(tools)
        documents = [design.reference(task)[0]]
    tools.bound()
    write(folder/'prompts.json', dict(system=prompt, user=spec['prompt'], delivered_to_model=False))
    submissions = [('set_experiment_plan', {'plan':json.dumps(doc)}) for doc in documents]
    for method, args in submissions+[
                         ('validate_current_configuration', {}), ('generate_protocol', {}),
                         ('simulate_protocol', {}), ('save_completed_experiment', {})]:
        answer = tools.invoke(method, getattr(tools, method), args)
        if not tools.calls[-1]['ok']:
            raise ValueError(f'{method}: {str(answer)[:1000]}')
    result = execution.tool_result(tools, spec, source='offline_reference')
    result['metrics']['total_runtime_seconds'] = time.perf_counter()-start
    return result


def reference_driver(spec, task):
    """I6 variants: the scripted reference driver on the public tools and pinned simulator. Tests and smoke runs only;
    its numbers are not agent results."""
    from src.agents.dye_demo.experiment_i.variants.tools import VariantTools
    from src.agents.dye_demo.experiment_i.variants.reference import run as drive
    start = time.perf_counter()
    folder = Path(spec['folder'])
    tools = VariantTools(spec, folder, Events(folder, spec['session_id']))
    tools.bound()
    write(folder/'prompts.json', dict(system=tools.system_prompt(), user=spec['prompt'], delivered_to_model=False))
    drive(tools, task)
    result = execution.tool_result(tools, spec, source=REFERENCE_DRIVER)
    result.update(model=REFERENCE_DRIVER, flex_simulator=tools.simulator_record)
    result['metrics']['total_runtime_seconds'] = time.perf_counter()-start
    return result


def variant_row(folder, job, result, checks, metrics_):
    row = dict(model=job['model'], experiment='I', scenario=job['scenario'], condition=job['condition'], trial=job['trial'],
               phase=1, status=checks['status'], outcome=checks.get('outcome'), source_type=result.get('source_type', 'agent'),
               attempted=result.get('attempted', True))
    row.update({k:v for k, v in metrics_.items() if not isinstance(v, (dict, list))})
    row.update({f'ops_{k}':v for k, v in (metrics_.get('ops_by_actor') or {}).items()})
    row.update(provenance_coverage=(metrics_.get('provenance') or {}).get('coverage'),
               failure_origin=result.get('failure_origin'), errors=len(checks.get('errors', [])), folder=str(folder))
    return row


def metrics(folder, job, result, checks, workflow, frozen):
    legacy = job['scenario'] not in ('I6', LEGACY)
    row = v5.status_row(job, 1, result if legacy else dict(result,builds=[]), checks, folder)
    calls = result.get('tool_calls', [])
    log = folder/'events.jsonl'
    generated = None
    if log.is_file():
        for line in log.read_text(encoding='utf-8').splitlines():
            event = json.loads(line)
            if event['type']=='tool_result' and event.get('name')=='generate_protocol' and event['ok']:
                generated = event['elapsed_seconds']
    live = job['model']!='offline_reference'
    unchanged = version_hash()==frozen
    autonomous = live and any(c['name']=='set_experiment_plan' and c['ok'] for c in calls)
    result_metrics = {k:v for k,v in checks.items() if not isinstance(v,(list,dict))}
    row.update(result_metrics)
    row.update(workflow)
    if not legacy:
        keys = []
        times = {}
        for c in calls:
            if c['name']=='set_experiment_plan' and c['ok']:
                key = json.loads(c['arguments']['plan'])['key']
                keys.append(key)
                times[key] = times.get(key,0)+c['seconds']
        row['correction_attempts'] = sum(c['name']=='set_experiment_plan' for c in calls)-len(set(keys))
        row['segment_count'] = len(set(keys))
        write(folder/'segment_submission_seconds.json',times)
    if not result.get('builds'):
        row['reactions'] = None
    row.update(workflow_generation_seconds=generated, validation_attempts=sum(c['name']=='validate_current_configuration' for c in calls),
        validation_errors=sum(c['name']=='validate_current_configuration' and not c['ok'] for c in calls),
        unintended_modification_count=checks['unrequested_count'],
        response_format_error_count=len(result.get('response_format_errors', [])) if live else None,
        api_retries=result.get('metrics',{}).get('api_retries'),
        provider_error=result.get('failure_origin') in ('provider','transport','initialization') if live else None,
        failure_origin=result.get('failure_origin'), independently_generated=autonomous if live else None,
        frozen_code_unchanged=unchanged, manual_configuration_used=False if live else None,
        developer_intervention_required=False if autonomous and unchanged and checks['status']=='PASS' else None,
        no_intervention_completion=bool(autonomous and unchanged and checks['status']=='PASS') if live else None)
    return row


def workflow_summary(folder, task, result, graph):
    """Use generated-only evidence for descriptive operation counts, never to award a pass."""
    builds = result.get('builds') or []
    basis = 'simulated'
    if builds:
        cfg = builds[0]['config']
    else:
        from yaml import safe_load
        configs = [p for p in (folder/'agent_tool_builds').glob('build_*/config.yaml')
                   if p.with_name('protocol.py').is_file()]
        if not configs:
            return dict(operations_basis='unavailable')
        latest = max(configs, key=lambda p:int(p.parent.name.split('_')[-1]))
        cfg = safe_load(latest.read_text(encoding='utf-8'))
        graph.update(observations(cfg,task)[1])
        basis = 'generated_only'
    return dict(operations_basis=basis, **summarize(task,cfg,graph))


def collect_variant(root, job, manifest, broker=None, init_error=None):
    """One I6-A..D session on the pinned Flex simulator; the actual opentrons version and apiLevel go in every record."""
    from src.agents.dye_demo.experiment_i.variants.evaluation import assess as assess_variant
    task, name, model = job['task'], job['scenario'], job['model']
    trial = root/'experiment_I'/model/'full'/name/f"trial_{job['trial']:03d}"
    folder = trial/'session_1'
    trial.mkdir(parents=True)
    cfg = i6v_config.hardware(name)
    (trial/'initial_instrument.yaml').write_text(yaml.safe_dump(cfg, sort_keys=False), encoding='utf-8')
    lab = execution.Laboratory(trial, Events(trial, 'initialization'), cfg)
    write(trial/'initial_state.json', lab.read())
    flex = manifest['flex_simulator']
    source = REFERENCE_DRIVER if model==REFERENCE_DRIVER else 'agent'
    spec = execution.spec_for(trial, folder, task, simulator=flex['python'], trial=job['trial'], prompt=i6v_task.prompt(task),
        experiment_id=f"I/{model}/{name}/{job['trial']}", execution_mode='persistent' if broker else 'cold')
    spec.update(i6_variant=name, operator_fault=manifest.get('operator_fault'), source_type=source, flex_simulator=flex)
    write(folder/'session_started.json', dict(timestamp=datetime.now().astimezone().isoformat(), flex_simulator=flex))
    result = None
    try:
        if init_error:
            raise RuntimeError(init_error)
        write(folder/'session_spec.json', spec)
        if model==REFERENCE_DRIVER:
            result = reference_driver(spec, task)
        else:
            spec['broker_address'] = broker.address
            result = v5.launch(spec)
        result.update(source_type=source, flex_simulator=flex)
        write(folder/'results.json', result)
        checks, measured = assess_variant(result, task, folder)
        write(folder/'variant_metrics.json', dict(measured, flex_simulator=flex, source_type=source))
        row = variant_row(folder, job, result, checks, measured)
    except Exception as exc:
        reason = 'initialization' if init_error else 'assessment' if result else 'worker'
        errors = [f'{type(exc).__name__}: {exc}']
        checks = dict(status='INCONCLUSIVE', outcome=reason+'_error', errors=errors)
        if result is None:
            result = dict(attempted=not init_error, metrics={}, errors=errors, failure_origin=reason, source_type=source,
                          flex_simulator=flex)
            write(folder/'results.json', result)
        row = variant_row(folder, job, result, checks, {})
        row['provider_error'] = bool(init_error)
    row.update(opentrons_version=flex['opentrons_version'], api_level=flex['api_level'])
    write(folder/'evaluation.json', dict(checks, flex_simulator=flex, source_type=source))
    write(trial/'trial_outcome.json', dict(rows=[row], complete=True))
    print(f"{model} {name} trial {job['trial']}  {row['status']} ({row['outcome']})", flush=True)
    return row


def collect(root, job, manifest, broker=None, init_error=None):
    task = job['task']
    name, model = task['scenario'], job['model']
    if name in VARIANTS:
        return collect_variant(root, job, manifest, broker, init_error)
    trial = root/'experiment_I'/model/'full'/name/f"trial_{job['trial']:03d}"
    folder = trial/'session_1'
    trial.mkdir(parents=True)
    multi = name==LEGACY
    if multi:
        cfg = i6.hardware()
        (trial/'initial_instrument.yaml').write_text(yaml.safe_dump(cfg),encoding='utf-8')
        lab = execution.Laboratory(trial,Events(trial,'initialization'),cfg)
    else:
        lab = execution.initialize(trial,task)
    write(trial/'initial_state.json', lab.read())
    spec = execution.spec_for(trial,folder,task,trial=job['trial'],prompt=(i6 if multi else design).prompt(task),
        experiment_id=f"I/{model}/{name}/{job['trial']}", execution_mode='persistent' if broker else 'cold')
    if multi:
        spec['multistage'] = True
    write(folder/'session_started.json', dict(timestamp=datetime.now().astimezone().isoformat()))
    result = None
    try:
        if init_error:
            raise RuntimeError(init_error)
        if model=='offline_reference':
            write(folder/'session_spec.json',spec)
            result = offline_reference(spec,task)
        else:
            spec['broker_address'] = broker.address
            result = v5.launch(spec)
        write(folder/'results.json',result)
        if multi:
            from src.agents.dye_demo.experiment_i.i6_evaluation import assess as assess_stages
            checks,graph,workflow = assess_stages(result,task,trial)
            for key in ('products','processes','edges','paper'):
                write(folder/(key+'.json'),graph[key])
            write(folder/'stages.json',checks['stages'])
        else:
            checks, graph = assess(result, task, trial)
            workflow = workflow_summary(folder,task,result,graph)
        write(folder/'workflow.json', dict(graph=graph, counts=workflow))
        row = metrics(folder, job, result, checks, workflow, manifest['implementation_hash'])
    except Exception as exc:
        # A local runtime/assessment problem cannot block the next independent objective.
        reason = 'initialization' if init_error else 'assessment' if result else 'worker'
        errors = [f'{type(exc).__name__}: {exc}']
        checks = dict(status='INCONCLUSIVE', outcome=reason+'_error', errors=errors)
        if result is None:
            result = dict(attempted=not init_error, metrics={}, errors=errors, failure_origin=reason,
                          source_type='offline_reference' if model=='offline_reference' else 'agent')
            write(folder/'results.json',result)
        row = v5.status_row(job,1,dict(result,builds=[]) if multi else result,checks,folder)
        row['provider_error'] = bool(init_error)
    write(folder/'evaluation.json', checks)
    write(trial/'trial_outcome.json', dict(rows=[row],complete=True))
    print(f"{model} {name} trial {job['trial']}  {row['status']} ({row['outcome']})", flush=True)
    return row


def main(argv=None):
    quiet_known_schema_warning()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', '--sweep-models', nargs='+', choices=[*v5.MODELS, 'all'], default=design.MODELS,
                        help='Run named models or all nine. Defaults to Hydrogen and Gemini 3.8 Flash.')
    parser.add_argument('--tasks', nargs='+', choices=[*design.TASKS,'I6',*VARIANTS,LEGACY,'all'], default=design.TASKS,
                        help='Default I0-I5. I6 selects the Flex variants I6-A..I6-D; I6_legacy is the previous OT-2 I6; '
                             'all runs I0-I5, I6_legacy and I6-A..I6-D.')
    parser.add_argument('--trials', type=int, default=1,
                        help='Agent trials per task. I6 variant reference_driver runs also repeat per trial (seeded actors).')
    parser.add_argument('--output', type=Path, default=v5.REPO/'r/experiment_i')
    parser.add_argument('--flex-simulator-python', type=Path,
                        help=f"opentrons {i6v_config.registry()['simulator']['opentrons_version']} interpreter for I6-A..I6-D "
                             f"(overrides ${i6v_config.registry()['simulator']['env_var']}). "
                             "Otherwise use the active Python, then the configured Conda fallback.")
    parser.add_argument('--operator-fault', choices=['low_volume', 'missing_field', 'partial'],
                        help='Testing only: inject one simulated-operator fault into the first I6-D hand-off.')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--dry-run', action='store_true')
    modes.add_argument('--validate-references', action='store_true')
    args = parser.parse_args(argv)
    args.models = v5.selected_models(parser, args.models)
    if 'all' in args.tasks:
        if len(args.tasks)!=1:
            parser.error("Use --tasks all alone.")
        args.tasks = (*design.TASKS, LEGACY, *VARIANTS)
    args.tasks = tuple(dict.fromkeys(n for t in args.tasks for n in (VARIANTS if t=='I6' else (t,))))
    include_i6 = LEGACY in args.tasks
    variant_tasks = [t for t in args.tasks if t in VARIANTS]
    others = len(variant_tasks) < len(args.tasks)
    version = '+'.join(([i6.VERSION if include_i6 else VERSION] if others else []) + ([i6v.VERSION] if variant_tasks else []))
    if args.trials<1:
        parser.error('At least one trial required.')
    reference = args.validate_references
    selected = jobs(args.models, args.tasks, args.trials, reference)
    pin = i6v_config.registry()['simulator']
    if args.dry_run:
        print(json.dumps(dict(version=version, planned_sessions=len(selected), condition='full', trials=args.trials,
            models=list(dict.fromkeys(j['model'] for j in selected)), tasks=list(args.tasks), execution_mode='persistent',
            flex_simulator_pin=dict(opentrons_version=pin['opentrons_version'], api_level=str(i6v_config.deck()['api_level']))
            if variant_tasks else None, llm_calls=0, physical_status='NOT RUN'), indent=2))
        return 0
    flex = None
    if variant_tasks:
        try:
            flex = i6v_config.flex_simulator(str(args.flex_simulator_python) if args.flex_simulator_python else None)
        except i6v_config.SimulatorMismatch as exc:
            parser.error(str(exc))
    if not reference:
        from src.core.config import Config
        if Config.get_llm_provider()!='vertexai':
            parser.error('Use WORK Vertex AI for agent runs or --validate-references for offline simulation.')
    collection = args.output.resolve()/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    root = collection/'debug'
    root.mkdir(parents=True)
    print('Collection:', collection, flush=True)
    print('Debug and live progress:', root, flush=True)
    if flex:
        print(f"I6 variants simulator: opentrons {flex['opentrons_version']}, apiLevel {flex['api_level']} ({flex['python']})",
              flush=True)
    manifest = dict(version=version,environment=v5.environment(),implementation_hash=version_hash(),
        mode='offline_reference' if reference else 'agent', jobs=selected, planned_sessions=len(selected),
        model_routes={m:list(v5.MODELS[m][:2]) for m in args.models} if not reference else {},
        flex_simulator=flex, operator_fault=args.operator_fault,
        source_types=sorted({REFERENCE_DRIVER if j['model']==REFERENCE_DRIVER else 'offline_reference'
                             if j['model']=='offline_reference' else 'agent' for j in selected}),
        physical_status='NOT RUN', started_at=datetime.now().astimezone().isoformat())
    write(root/'run_manifest.json',manifest)
    design_artifacts(root,include_i6)
    if variant_tasks:
        variant_artifacts(root, variant_tasks)
    rows = []
    for model in dict.fromkeys(j['model'] for j in selected):
        with ExitStack() as stack:
            broker = error = None
            if not reference:
                try:
                    broker = stack.enter_context(warm_client(model,root))
                except Exception as exc:
                    error = str(exc)
            for job in selected:
                if job['model']!=model:
                    continue
                rows.append(collect(root,job,manifest,broker,error))
                write_csv(root/'benchmark_summary.csv',rows)
                manifest['counts'] = dict(recorded=len(rows), **{k:sum(r['status']==k for r in rows)
                                                               for k in ('PASS','FAIL','INCONCLUSIVE')})
                write(root/'run_manifest.json',manifest)
    manifest['finished_at'] = datetime.now().astimezone().isoformat()
    write(root/'run_manifest.json',manifest)
    print('Experiment I saved:', root)
    try:
        export_paper(root, collection/'paper')
    except (OSError, ValueError, KeyError) as exc:
        print(f'Paper export failed: {exc}. Retry with python scripts/experiments/organize_experiment_i.py "{collection}"',
              file=sys.stderr)
        return 1
    print('Paper data:', collection/'paper')
    return int(any(r['status']!='PASS' for r in rows))


if __name__=='__main__':
    raise SystemExit(main())
