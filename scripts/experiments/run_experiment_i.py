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

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.agents.dye_demo.benchmark_v5 import runner as v5, execution
from src.agents.dye_demo.benchmark_v5.analysis import write_csv
from src.agents.dye_demo.benchmark_v5.runtime import system_prompt
from src.agents.dye_demo.benchmark_v5.standardized import fingerprint, write, model_client, quiet_known_schema_warning
from src.agents.dye_demo.component_ablation.standardized_support import Events
from src.agents.dye_demo.experiment_i import VERSION, design
from src.agents.dye_demo.experiment_i.evaluation import assess, observations
from src.agents.dye_demo.experiment_i.operations import summarize


def jobs(models, tasks, trials):
    return [dict(experiment='I', scenario=name, model=model, condition='full', trial=n, sessions=1,
                 task=design.objective(name)) for model in dict.fromkeys(models)
            for name in dict.fromkeys(tasks) for n in range(1, trials+1)]


def version_hash():
    files = [Path(__file__).resolve(), *Path(design.__file__).parent.glob('*.py'),
             v5.REPO/v5.settings()['instrument'], v5.ENTRY]
    return fingerprint([v5.implementation_hash(), {p.name:v5.sha_file(p) for p in files}])


def design_artifacts(root):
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
    write(root/'objectives.json', tasks)
    write(root/'requests.json', {t['scenario']:design.prompt(t) for t in tasks})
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
        'Unobserved outside work and the intervention needed to repair failures are unknown.\n', encoding='utf-8')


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
    tools = execution.Tools(spec, folder, Events(folder, spec['session_id']))
    tools.bound()
    write(folder/'prompts.json', dict(system=system_prompt(tools), user=spec['prompt'], delivered_to_model=False))
    document, _ = design.reference(task)
    for method, args in [('set_experiment_plan', {'plan':json.dumps(document)}),
                         ('validate_current_configuration', {}), ('generate_protocol', {}),
                         ('simulate_protocol', {}), ('save_completed_experiment', {})]:
        answer = tools.invoke(method, getattr(tools, method), args)
        if not tools.calls[-1]['ok']:
            raise ValueError(f'{method}: {str(answer)[:1000]}')
    result = execution.tool_result(tools, spec, source='offline_reference')
    result['metrics']['total_runtime_seconds'] = time.perf_counter()-start
    return result


def metrics(folder, job, result, checks, workflow, frozen):
    row = v5.status_row(job, 1, result, checks, folder)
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


def collect(root, job, manifest, broker=None, init_error=None):
    task = job['task']
    name, model = task['scenario'], job['model']
    trial = root/'experiment_I'/model/'full'/name/f"trial_{job['trial']:03d}"
    folder = trial/'session_1'
    trial.mkdir(parents=True)
    lab = execution.initialize(trial,task)
    write(trial/'initial_state.json', lab.read())
    spec = execution.spec_for(trial,folder,task,trial=job['trial'],prompt=design.prompt(task),
        experiment_id=f"I/{model}/{name}/{job['trial']}", execution_mode='persistent' if broker else 'cold')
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
        row = v5.status_row(job,1,result,checks,folder)
        row['provider_error'] = bool(init_error)
    write(folder/'evaluation.json', checks)
    write(trial/'trial_outcome.json', dict(rows=[row],complete=True))
    print(f"{model} {name} trial {job['trial']}  {row['status']} ({row['outcome']})", flush=True)
    return row


def main(argv=None):
    quiet_known_schema_warning()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', choices=list(v5.MODELS), default=design.MODELS)
    parser.add_argument('--tasks', nargs='+', choices=design.TASKS, default=design.TASKS)
    parser.add_argument('--trials', type=int, default=1)
    parser.add_argument('--output', type=Path, default=v5.REPO/'r/experiment_i')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--dry-run', action='store_true')
    modes.add_argument('--validate-references', action='store_true')
    args = parser.parse_args(argv)
    if args.trials<1:
        parser.error('At least one trial required.')
    reference = args.validate_references
    selected = jobs(['offline_reference'] if reference else args.models, args.tasks, 1 if reference else args.trials)
    if args.dry_run:
        print(json.dumps(dict(version=VERSION, planned_sessions=len(selected), condition='full', trials=args.trials,
            models=list(dict.fromkeys(args.models)), tasks=list(dict.fromkeys(args.tasks)), execution_mode='persistent',
            llm_calls=0, physical_status='NOT RUN'), indent=2))
        return 0
    if not reference:
        from src.core.config import Config
        if Config.get_llm_provider()!='vertexai':
            parser.error('Use WORK Vertex AI for agent runs or --validate-references for offline simulation.')
    root = args.output.resolve()/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    root.mkdir(parents=True)
    print('Collection:',root,flush=True)
    manifest = dict(version=VERSION,environment=v5.environment(),implementation_hash=version_hash(),
        mode='offline_reference' if reference else 'agent', jobs=selected, planned_sessions=len(selected),
        model_routes={m:list(v5.MODELS[m][:2]) for m in args.models} if not reference else {},
        physical_status='NOT RUN', started_at=datetime.now().astimezone().isoformat())
    write(root/'run_manifest.json',manifest)
    design_artifacts(root)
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
    print('Experiment I saved:',root)
    return int(any(r['status']!='PASS' for r in rows))


if __name__=='__main__':
    raise SystemExit(main())
