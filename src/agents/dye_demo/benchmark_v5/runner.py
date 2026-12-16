"""Parent-only task orchestration, reference initialization and resumable collections."""
from __future__ import annotations
import argparse
import copy
import csv
from datetime import datetime
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from scripts.experiments.run_synthesis_ablation_v4_models import DEFAULT_MODELS, MODELS, selected_models
from src.core.llm_options import apply_llm_overrides
from ..component_ablation.standardized_support import sha_file
from . import VERSION
from .definitions import REPO, CONFIG, scenarios, settings, plan_jobs, prompt, instrument, components
from .standardized import fingerprint, load, write, model_client, quiet_known_schema_warning
from .execution import spec_for, initialize, run_reference, seed_record, record_snapshot, static_record
from .references import design
from .science import compile_batch, counts
from .evaluation import evaluate, REPORTING_FIELDS

ENTRY = REPO/'scripts/experiments/run_standardized_ablation_v5.py'


def implementation_hash():
    files = list(Path(__file__).parent.glob('*.py'))+list(CONFIG.glob('*.yaml'))
    files += [REPO/p for p in ['src/agents/dye_demo/component_ablation/v4_workflow.py',
              'src/protocols/printing/16_ai_agent_v4_nanostar_workflow.py',
              'src/agents/dye_demo/component_ablation/batch_transport.py',
              'src/agents/dye_demo/component_ablation/llm_debug.py']]
    from .knowledge import paths
    files += [REPO/p for p in paths(True).values()]
    return fingerprint({str(p.relative_to(REPO)): sha_file(p) for p in sorted(files)})


def environment():
    versions = {}
    for name in ['opentrons', 'langchain-core', 'langchain-google-vertexai', 'google-cloud-aiplatform', 'google-auth', 'matplotlib']:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        commit = None
    return dict(python=sys.version, executable=sys.executable, dependencies=versions, git_commit=commit)


def canonical(root, simulator, alternative=False):
    task = dict(experiment='E', scenario='canonical_D_alternative' if alternative else 'canonical_D',
                reactions=4 if alternative else 12, feasible=True)
    trial = root/'provenance'/task['scenario']
    result_path = trial/'reference/results.json'
    if result_path.exists():
        cached = load(result_path)
        if evaluate(cached, task, expected(dict(task, feasible=True)), trial=trial)['status'] != 'PASS':
            raise RuntimeError('Cached canonical evidence no longer passes independent validation.')
        return cached
    spec = spec_for(trial, trial/'reference', task, simulator=simulator)
    initialize(trial, task)
    result = run_reference(spec, task)
    doc, base, _ = design(task)
    evaluation = evaluate(result, task, [compile_batch(b, base).config for b in doc['batches']], trial=trial)
    write(trial/'evaluation.json', evaluation)
    if evaluation['status'] != 'PASS':
        raise RuntimeError('Canonical starting record failed independent validation: '+str(evaluation))
    return result


def expected(task, stage=0):
    if not task['feasible']:
        return []
    document, base, _ = design(task, stage)
    return [compile_batch(batch, base).config for batch in document['batches']]


def status_row(job, phase, result, evaluation, folder):
    metrics = result.get('metrics') or {}
    configs = [b['config'] for b in result.get('builds', [])]
    measured = counts(configs) if configs else dict(reactions=job['task']['reactions'], robotic_operations=None,
                                                    prepared_wells=None, printed_positions=None, tips=None, batches=None)
    retrieved = [c for c in result.get('tool_calls', []) if c['name'] == 'read_skill' and c.get('ok')]
    from .knowledge import RELEVANT
    relevant = sum(c['arguments'].get('name') in RELEVANT for c in retrieved)
    return dict(model=job['model'], experiment=job['experiment'], scenario=job['scenario'], condition=job['condition'],
        trial=job['trial'], phase=phase, status=evaluation['status'], outcome=evaluation.get('outcome'),
        attempted=result.get('attempted', True), completed=bool(configs) and len(configs)==result.get('planned_batches') or
            evaluation.get('outcome')=='correctly_identified_infeasible',
        source_type=result.get('source_type', 'agent'), **measured,
        scientific_correctness=evaluation.get('scientific_correctness'), procedural_correctness=evaluation.get('procedural_correctness'),
        simulation_success=evaluation.get('simulation_success'), resource_state_validity=evaluation.get('resource_state_validity'),
        requested_modification_success=evaluation.get('requested_modification_success'),
        unchanged_parameter_preservation_rate=evaluation.get('unchanged_parameter_preservation_rate'),
        unintended_modification_count=len(evaluation.get('unintended_modifications', [])),
        original_records_preserved=evaluation.get('original_records_preserved'),
        memory_retrieval_accuracy=evaluation.get('correct_record_retrieval'),
        fault_detection_rate=evaluation.get('fault_detection_rate'), fault_identification_accuracy=evaluation.get('fault_identification_accuracy'),
        false_positive_fault_count=len(evaluation.get('false_positive_faults', [])), corrective_actions=evaluation.get('corrective_actions'),
        validation_errors=evaluation.get('validation_errors'), skill_retrievals=len(retrieved), relevant_skill_retrievals=relevant,
        correction_attempts=max(0, sum(c['name']=='set_experiment_plan' for c in result.get('tool_calls', []))-1),
        recovery_attempts=sum(c['name']=='validate_current_configuration' for c in result.get('tool_calls', [])) if job['experiment']=='F' else None,
        recovery_seconds=metrics.get('recovery_seconds'),
        resource_replacements=sum(len(e.get('kinds', [])) for e in (result.get('resource_state') or {}).get('history', []) if e['type']=='v5_resources_replaced'),
        irrelevant_skill_retrievals=len(retrieved)-relevant, tool_calls=len(result.get('tool_calls', [])),
        llm_calls=metrics.get('provider_api_requests'), input_tokens=metrics.get('input_tokens'),
        output_tokens=metrics.get('output_tokens'), reasoning_tokens=metrics.get('reasoning_tokens'),
        cached_tokens=metrics.get('cached_tokens'), total_tokens=metrics.get('total_tokens'),
        llm_seconds=metrics.get('llm_seconds'), simulator_seconds=metrics.get('simulator_seconds'),
        total_runtime_seconds=metrics.get('total_runtime_seconds'), api_cost=None,
        fixed_hardware_feasible=job['task']['reactions'] <= 12, resource_mode=job.get('resource_mode', 'replacement'),
        model_turns=metrics.get('model_turns'), **{k:evaluation.get(k) for k in REPORTING_FIELDS}, folder=str(folder))


def save_summary(root, rows, manifest):
    path = root/'benchmark_summary.csv'
    if rows:
        with path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    manifest['counts'] = dict(planned=sum(j['sessions'] for j in manifest['jobs']), recorded=len(rows),
        attempted=sum(bool(r['attempted']) for r in rows), completed=sum(bool(r['completed']) for r in rows),
        passed=sum(r['status']=='PASS' for r in rows), failed=sum(r['status']=='FAIL' for r in rows),
        blocked=sum(r['status']=='BLOCKED' for r in rows), inconclusive=sum(r['status']=='INCONCLUSIVE' for r in rows))
    write(root/'run_manifest.json', manifest)


def blocked(job, phase, reason):
    return dict(attempted=False, phase=phase, condition=job['condition'], errors=[reason], builds=[], metrics={},
                source_type='agent', failure_origin=None), dict(status='BLOCKED', outcome=reason)


def launch(spec):
    folder = Path(spec['folder'])
    path = folder/'session_spec.json'
    write(path, spec)
    with (folder/'worker_stdout.log').open('w', encoding='utf-8') as stdout, (folder/'worker_stderr.log').open('w', encoding='utf-8') as stderr:
        process = subprocess.run([sys.executable, str(ENTRY), '--worker', str(path)], cwd=REPO, stdout=stdout, stderr=stderr)
    result = folder/'results.json'
    if result.exists():
        return load(result)
    return dict(condition=spec['condition'], phase=spec['phase'], errors=[f'Worker exited {process.returncode} without a complete result.'],
                failure_origin='worker', attempted=True, builds=[], metrics={})


def run_job(root, job, args, broker=None):
    trial = root/('experiment_'+job['experiment'])/job['model']/job['condition']/job['scenario']/f"trial_{job['trial']:03d}"
    outcome_path = trial/'trial_outcome.json'
    if outcome_path.exists():
        return load(outcome_path)['rows']
    trial.mkdir(parents=True, exist_ok=True)
    task = job['task']
    starting = trial/'initial_state.json'
    if not starting.exists():
        lab = initialize(trial, task)
        if job['experiment']=='G' and job['scenario']!='G8':
            seed_record(trial, canonical(root, args.simulator_python), task)
            if job['scenario']=='G6':
                seed_record(trial, canonical(root, args.simulator_python, True), task, tag='alternative_reference')
        write(starting, lab.read())
    rows = []
    previous = None
    for phase in range(1, job['sessions']+1):
        folder = trial/f'session_{phase}'
        folder.mkdir(exist_ok=True)
        evaluated = folder/'evaluation.json'
        if evaluated.exists():
            result, evaluation = load(folder/'results.json'), load(evaluated)
        elif (folder/'session_started.json').exists():
            # An interrupted process may have consumed resources. Never reset/replay it silently.
            result = dict(attempted=True, errors=['Interrupted session; preserved resource state requires a new trial.'], builds=[], metrics={},
                          condition=job['condition'], phase=phase, failure_origin='worker')
            evaluation = dict(status='INCONCLUSIVE', outcome='interrupted_session_preserved')
        elif args.resource_mode=='fixed' and ((job['experiment']=='H' and (task['reactions']>12 or phase>1)) or
                                              (job['experiment']=='G' and job['scenario']!='G8')):
            result, evaluation = blocked(job, phase, 'Requested scale exceeds the fixed rack/substrate configuration; replacements disabled.')
        elif phase>1 and previous and previous[1]['status']!='PASS':
            result, evaluation = blocked(job, phase, 'Previous session did not establish the required valid source experiment.')
        elif phase>1 and components(job['condition'])['memory'] and not record_snapshot(trial):
            result, evaluation = blocked(job, phase, 'Previous session did not save a completed record required by this reproduction task.')
        else:
            stage = phase-1 if job['scenario']=='G8' else 0
            memory_before = record_snapshot(trial)
            static = None
            if job['condition']=='static_record':
                if job['scenario']=='G8' and phase>1 and previous:
                    static = dict(config=previous[0]['configuration'], resource_state=previous[0]['resource_state'])
                elif job['scenario']!='G8':
                    static = static_record(trial, 1)
            spec = spec_for(trial, folder, task, job['condition'], args.simulator_python, phase, trial=job['trial'],
                max_turns=args.max_turns, max_retries=args.max_retries, llm_timeout=args.llm_timeout,
                max_output_tokens=args.max_output_tokens, max_tool_calls=args.max_tool_calls, session_timeout=args.session_timeout,
                execution_mode=args.execution_mode, resource_mode=args.resource_mode, static_record=static,
                record_tag='nanostar_modified' if job['experiment']=='G' and phase>1 else 'nanostar_reference')
            spec['prompt'] = prompt(task, phase, stage)
            if broker:
                spec['broker_address'] = broker.address
            write(folder/'session_started.json', dict(timestamp=datetime.now().astimezone().isoformat(), memory_before=memory_before))
            if job['condition'] in ('rule_based', 'saved_protocol_replay'):
                replay = canonical(root, args.simulator_python)['builds'][0]['evidence_directory'] if job['condition']=='saved_protocol_replay' else None
                result = run_reference(spec, task, stage, saved_replay=Path(replay)/'protocol.py' if replay else None)
            else:
                result = launch(spec)
            origin_configs = None
            if job['experiment']=='G':
                original_task = dict(experiment='E', scenario='canonical_D', reactions=12, feasible=True)
                origin_configs = expected(original_task)
                if job['scenario']=='G8' and phase==3:
                    origin_configs = expected(task, 1)
            evaluation = evaluate(result, task, expected(task, stage), memory_before=memory_before, trial=trial,
                                  original_configs=origin_configs)
        write(folder/'results.json', result)
        write(evaluated, evaluation)
        row = status_row(job, phase, result, evaluation, folder)
        rows.append(row)
        previous = result, evaluation
        print(f"{job['model']} {job['scenario']} {job['condition']} trial {job['trial']} phase {phase}: {evaluation['status']} ({evaluation.get('outcome')})", flush=True)
    write(outcome_path, dict(rows=rows, complete=True))
    return rows


def validate_references(root, jobs, simulator):
    rows = []
    tasks = {j['scenario']: j['task'] for j in jobs}
    for name, task in tasks.items():
        trial = root/name
        trial.mkdir(parents=True, exist_ok=True)
        initialize(trial, task)
        if task['experiment']=='G' and name!='G8':
            seed_record(trial, canonical(root, simulator), task)
            if name=='G6':
                seed_record(trial, canonical(root, simulator, True), task, tag='alternative_reference')
        phases = max(j['sessions'] for j in jobs if j['scenario']==name)
        for phase in range(1, phases+1):
            stage = phase-1 if name=='G8' else 0
            spec = spec_for(trial, trial/f'session_{phase}', task, simulator=simulator, phase=phase)
            before = record_snapshot(trial)
            try:
                result = run_reference(spec, task, stage)
                evaluation = evaluate(result, task, expected(task, stage), memory_before=before, trial=trial)
                write(Path(spec['folder'])/'evaluation.json', evaluation)
                status = evaluation['status']
            except Exception as exc:
                status = 'FAIL'
                write(Path(spec['folder'])/'validation_exception.json', dict(error=str(exc)))
            rows.append(dict(scenario=name, phase=phase, status=status, source_type='offline_reference', llm_calls=0))
            print(f'Offline reference {name} phase {phase}: {status}', flush=True)
    with (root/'reference_validation.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    write(root/'validation_manifest.json', dict(version=VERSION, environment=environment(), records=rows,
          all_passed=all(r['status']=='PASS' for r in rows), physical_status='NOT RUN', llm_calls=0))
    return 0 if all(r['status']=='PASS' for r in rows) else 1


def main(argv=None):
    quiet_known_schema_warning()
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--models', '--model', nargs='+', choices=[*MODELS, 'all'], default=['all'],
                           help='Filter the existing matrix. Use --sweep-models to override its model assignments.')
    selection.add_argument('--sweep-models', nargs='+', choices=[*MODELS, 'all'],
                           help='Custom study. Run every matched task and condition with each named model or all nine.')
    parser.add_argument('--experiments', nargs='+', choices=['E', 'F', 'G', 'H', 'all'], default=['all'])
    parser.add_argument('--scenarios', '--sub-experiments', nargs='+', choices=list(scenarios()))
    parser.add_argument('--faults', '--fault-scenarios', nargs='+', choices=[f'F{i}' for i in range(11)])
    parser.add_argument('--levels', '--complexity-levels', nargs='+', type=int, choices=range(1, 7))
    parser.add_argument('--conditions', nargs='+')
    parser.add_argument('--mode', choices=['pilot', 'smoke', 'standard', 'publication', 'legacy'], default='pilot',
                        help='Pilot: 14 sessions; standard/publication: 106. Legacy retains the old optional task grid.')
    parser.add_argument('--profile', type=Path, default=REPO/'configs/work/agent.yaml')
    parser.add_argument('--trials', type=int)
    parser.add_argument('--max-turns', type=int, default=96)
    parser.add_argument('--max-output-tokens', type=int, default=32768)
    parser.add_argument('--max-tool-calls', type=int, default=256)
    parser.add_argument('--session-timeout', type=float, default=1800, help='Seconds; checked between model/tool operations.')
    parser.add_argument('--max-retries', type=int, default=3)
    parser.add_argument('--llm-timeout', type=float, default=180)
    parser.add_argument('--output', type=Path, default=REPO/'r/v5_results')
    parser.add_argument('--simulator-python', default=sys.executable)
    parser.add_argument('--execution-mode', choices=['persistent', 'cold'], default='persistent')
    parser.add_argument('--resource-mode', choices=['replacement', 'fixed'], default='replacement')
    parser.add_argument('--debug-llm', action='store_true', default=True, help='V5 raw diagnostics are enabled by default.')
    parser.add_argument('--baselines', action='store_true', help='Also collect F rule-based recovery and G0 saved-protocol replay.')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--validate-references', action='store_true', help='Real reference simulations only; no LLM or cloud calls.')
    parser.add_argument('--readiness', action='store_true', help='WORK only: simulator readiness plus one logged model probe per selected model.')
    parser.add_argument('--resume', type=Path)
    args = parser.parse_args(argv)
    if (args.trials is not None and args.trials < 1) or min(args.max_turns, args.max_output_tokens,
            args.max_tool_calls, args.session_timeout, args.llm_timeout) <= 0 or args.max_retries < 0:
        parser.error('Trial/turn/timeout limits must be positive and retries nonnegative.')
    sweep = args.sweep_models is not None
    if sweep and args.resume:
        parser.error('A resumed collection uses its saved models. Start a new sweep without --resume.')
    models = selected_models(parser, args.sweep_models) if sweep else (
        list(DEFAULT_MODELS) if 'all' in args.models else list(dict.fromkeys(args.models)))
    experiments = None if 'all' in args.experiments else args.experiments
    names = args.scenarios
    if args.faults or args.levels:
        names = [name for name, task in scenarios().items() if (not args.scenarios or name in args.scenarios)
                 and ((args.faults and name in args.faults) or (args.levels and name in {f'H{i}' for i in args.levels}))]
    jobs = plan_jobs(models, experiments, names, args.conditions, args.mode, args.trials, args.baselines,
                     sweep_models=sweep)
    if not jobs:
        parser.error('No jobs match the selected experiment-specific conditions and filters.')
    if args.dry_run:
        from collections import Counter
        print(json.dumps(dict(mode=args.mode, custom_model_sweep=sweep, models=list(dict.fromkeys(j['model'] for j in jobs)),
            trials=args.trials if args.trials is not None else 'matrix defaults', jobs=len(jobs),
            planned_sessions=sum(j['sessions'] for j in jobs),
            sessions_by_experiment={e: sum(j['sessions'] for j in jobs if j['experiment']==e) for e in 'EFGH'},
            conditions_by_experiment={e: sorted({j['condition'] for j in jobs if j['experiment']==e}) for e in 'EFGH'},
            resource_mode=args.resource_mode, independent_control_gate=False, llm_calls=0), indent=2))
        return 0
    root = args.resume.resolve() if args.resume else args.output.resolve()/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    root.mkdir(parents=True, exist_ok=True)
    if args.validate_references:
        return validate_references(root, jobs, args.simulator_python)
    from src.core.config import Config
    if Config.get_llm_provider() != 'vertexai':
        parser.error('Live model collection uses the existing WORK Vertex/ADC environment. HOME validation uses --validate-references.')
    if args.readiness:
        from scripts.manual.build_vial_dilution_print import simulate
        from ..component_ablation.llm_debug import DebugLog
        from langchain_core.messages import HumanMessage
        folder = root/'readiness'
        folder.mkdir(exist_ok=True)
        protocol = folder/'readiness_protocol.py'
        protocol.write_text("metadata={'apiLevel':'2.15'}\ndef run(ctx):\n    if not ctx.is_simulating():\n        raise RuntimeError('Simulation only')\n    ctx.comment('V5 readiness complete')\n", encoding='utf-8')
        ok, trace = simulate(protocol, args.simulator_python)
        (folder/'simulation.log').write_text(trace, encoding='utf-8')
        if not ok or 'V5 readiness complete' not in trace:
            raise RuntimeError('Simulator readiness failed; see '+str(folder/'simulation.log'))
        passed = True
        for model in models:
            identifier, location, _ = MODELS[model]
            apply_llm_overrides(identifier, location)
            log = DebugLog(folder/model, dict(session_id='readiness-'+model), enabled=True)
            try:
                client = model_client(args.llm_timeout, args.max_output_tokens)
                messages = [HumanMessage('Reply with only OK.')]
                log.begin(messages, [], identifier, dict(temperature=0), 1, 1)
                reply = log.invoke(client, messages)
                from src.agents.dye_demo.llm import message_text
                content = message_text(reply)
                log.processed(reply, content, list(getattr(reply, 'tool_calls', None) or []))
                if not content:
                    raise RuntimeError('Readiness response was empty; see raw debug log.')
                print(model+': readiness response received', flush=True)
            except Exception as exc:
                passed = False; log.exception('readiness_error', exc); print(model+': '+str(exc), flush=True)
        return 0 if passed else 1
    if args.resume:
        manifest = load(root/'run_manifest.json')
        if manifest['implementation_hash'] != implementation_hash():
            parser.error('Implementation/definitions changed since this collection. Preserve it and start a new collection.')
        jobs = manifest['jobs']
        for key, value in manifest['execution_settings'].items():
            setattr(args, key, value)
    else:
        manifest = dict(version=VERSION, environment=environment(), implementation_hash=implementation_hash(),
            work_profile=dict(path=str(args.profile), sha256=sha_file(args.profile)) if args.profile.is_file() else None,
            definitions=settings(), jobs=jobs, planned_sessions=sum(j['sessions'] for j in jobs),
            custom_model_sweep=sweep,
            model_routes={m: dict(identifier=MODELS[m][0], location=MODELS[m][1]) for m in dict.fromkeys(j['model'] for j in jobs)},
            execution_settings={k: getattr(args, k) for k in ['max_turns', 'max_retries', 'llm_timeout', 'execution_mode',
                'resource_mode', 'simulator_python', 'max_output_tokens', 'max_tool_calls', 'session_timeout']},
            physical_status='NOT RUN', control_gate=False, started_at=datetime.now().astimezone().isoformat())
        write(root/'run_manifest.json', manifest)
    rows = []
    for model in dict.fromkeys(j['model'] for j in jobs):
        identifier, location, _ = MODELS[model]
        apply_llm_overrides(identifier, location)
        broker = None
        initialization_error = None
        try:
            if args.execution_mode=='persistent' and any(j['condition'] not in ('rule_based','saved_protocol_replay') and not
                    (root/('experiment_'+j['experiment'])/model/j['condition']/j['scenario']/f"trial_{j['trial']:03d}"/'trial_outcome.json').exists()
                    for j in jobs if j['model']==model):
                from ..component_ablation.batch_runtime import SharedClient
                from ..component_ablation.batch_transport import ModelBroker, AUTH_ENV
                client = model_client(args.llm_timeout, args.max_output_tokens)
                shared = SharedClient(client, dict(client_id=uuid.uuid4().hex))
                broker = ModelBroker(shared, root/('startup_'+model)/'broker')
                os.environ[AUTH_ENV] = broker.authkey.hex()
        except Exception as exc:
            initialization_error = str(exc)
        try:
            for job in [j for j in jobs if j['model']==model]:
                job['resource_mode'] = args.resource_mode
                try:
                    outcome_path = root/('experiment_'+job['experiment'])/model/job['condition']/job['scenario']/f"trial_{job['trial']:03d}"/'trial_outcome.json'
                    if initialization_error and not outcome_path.exists() and job['condition'] not in ('rule_based', 'saved_protocol_replay'):
                        raise RuntimeError('Model initialization failed: '+initialization_error)
                    rows.extend(run_job(root, job, args, broker))
                except Exception as exc:
                    failed_rows = []
                    trial_path = root/('experiment_'+job['experiment'])/model/job['condition']/job['scenario']/f"trial_{job['trial']:03d}"
                    for phase in range(1, job['sessions']+1):
                        folder = trial_path/f'session_{phase}'
                        if (folder/'evaluation.json').exists():
                            result, evaluation = load(folder/'results.json'), load(folder/'evaluation.json')
                        else:
                            result = dict(attempted=False, builds=[], metrics={}, errors=[str(exc)], failure_origin='initialization' if initialization_error else 'worker')
                            evaluation = dict(status='INCONCLUSIVE', outcome=str(exc))
                            write(folder/'results.json', result)
                            write(folder/'evaluation.json', evaluation)
                        failed_rows.append(status_row(job, phase, result, evaluation, folder))
                    rows.extend(failed_rows)
                    write(trial_path/'trial_outcome.json', dict(rows=failed_rows, complete=True))
                    write(root/'debug'/f"{model}_{job['scenario']}_{job['condition']}_{job['trial']}.json", dict(error=str(exc)))
                save_summary(root, rows, manifest)
        finally:
            if broker:
                broker.close()
    manifest['finished_at'] = datetime.now().astimezone().isoformat()
    save_summary(root, rows, manifest)
    print('V5 collection saved: '+str(root), flush=True)
    return int(any(r['status'] in ('FAIL', 'INCONCLUSIVE') for r in rows))
