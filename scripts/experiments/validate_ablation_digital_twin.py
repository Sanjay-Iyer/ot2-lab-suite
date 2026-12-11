"""Deterministic A-F integration checks: no agent loop, LLM, cloud API or physical robot.

Fixture plans exercise the real tool/compiler/Opentrons simulator in fresh Part 1/2
processes. These are software validation results, never live-AI study trials.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.agents.dye_demo.component_ablation import modular_evaluation as study
from src.agents.dye_demo.component_ablation.standardized import single_environment_python
from src.agents.dye_demo.component_ablation.standardized_agent import StandardTools
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS, Events, dependencies, now, sha_file, write_json
from src.agents.dye_demo.component_ablation.skill_library import component_hashes
from src.agents.dye_demo.component_ablation.virtual_resources import VERSION, reproduction_checks
from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.model import load_config

# Applied to every validation worker AND its simulator subprocess through scoped
# PYTHONPATH. It preserves loopback IPC but refuses external sockets before DNS/I/O.
GUARD = '''import sys
def _deny_network(event, args):
    if event == "socket.getaddrinfo":
        host = args[0]
        if host not in (None, "localhost", "127.0.0.1", "::1"):
            raise RuntimeError("Offline validation forbids external DNS: " + str(host))
    if event in ("socket.connect", "socket.sendto"):
        address = args[1]
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError("Offline validation forbids external connections")
sys.addaudithook(_deny_network)
'''


def fixture_plan(target: dict, schema: bool) -> str:
    if study.REQUEST_SET == 'synthesis_v4':
        if schema:
            return json.dumps(target)
        from src.agents.dye_demo.component_ablation.v4_workflow import plain_v4_plan
        return plain_v4_plan(target)
    samples = [dict(factor=f, well=w, preparation_volume_ul=target['preparation_volume_ul'],
                    stock_ul=target['preparation_volume_ul']/f,
                    water_ul=target['preparation_volume_ul']-target['preparation_volume_ul']/f,
                    paper_position=p, droplet_volume_ul=target['droplet_volume_ul'])
               for f,w,p in zip(target.get('factors',[]),target.get('wells',[]),target.get('paper_positions',[]))]
    if schema:
        return json.dumps(dict(independent=True,samples=samples,stock=target.get('stock'),
                               synthesis=target.get('synthesis'),drops_per_position=target.get('drops_per_position',1),
                               replicates=target.get('replicates',1)))
    text=[]
    if target.get('synthesis'):
        s=target['synthesis']
        text += [f"Synthesis: in heating-block tube {s['vessel']}, add " + ', then '.join(
            f"{a['volume_ul']} uL {a['material']}" for a in s['additions']) + '.',
            f"Heat at {s['temperature_c']} C for {s['duration_min']} minutes."]
    if samples:
        text.append('Dilute directly from ' + {'synthesis':'the synthesis product','nanoparticles':'gold nanoparticle stock'}.get(target.get('stock'),'dye stock') + ' and water.')
        for s in samples:
            text += [f"{s['factor']}x dilution in {s['well']} ({s['preparation_volume_ul']} uL total).",
                     f"Print {s['well']} -> paper {s['paper_position']} ({target['drops_per_position']} drop of {s['droplet_volume_ul']} uL)."]
        text.append(f"Use {target['replicates']} replicate per sample.")
    return '\n'.join(text)


def worker(spec_path: Path) -> int:
    spec=json.loads(spec_path.read_text(encoding='utf-8'))
    # Defense in depth: even an accidental call into an agent factory is an error.
    from src.core.config import Config
    def no_llm(*args,**kwargs):raise RuntimeError('LLM/agent execution is forbidden in offline validation')
    Config.get_llm=staticmethod(no_llm)
    folder=Path(spec['folder']);events=Events(folder,spec['session_id'])
    events.emit('offline_session_started',part=spec['part'],pid=os.getpid(),python_executable=sys.executable,
                simulator_python=spec['simulator'],llm_calls=0,driver='deterministic fixture; not an AI agent')
    instance=StandardTools(spec,folder,events)
    bound={tool.name:tool for tool in instance.bound()}
    checks={};limit=None
    def call(tool_name,**arguments):return json.loads(instance.dispatch(bound,tool_name,arguments))
    if spec['part']==1:
        if spec['components']['skills']:checks['skills_available']=call('read_skill',name='nanoparticle-synthesis' if study.REQUEST_SET=='synthesis_v4' else 'nanoparticle-workflow')['found']
        if not spec['components']['tools']:
            checks['tools_unavailable']='error' in call('generate_protocol')
            limit='execution_tools_removed'
        else:
            checks['plan_valid']=call('set_experiment_plan',plan=spec['deterministic_plan'])['valid']
            checks['protocol_generated']=call('generate_protocol')['generated']
            checks['simulation_passed']=call('simulate_protocol')['passed']
            if spec['components']['memory']:checks['memory_saved']=call('save_completed_experiment')['saved']
            else:checks['memory_unavailable']='error' in call('save_completed_experiment')
    elif not spec['components']['memory']:
        checks['memory_unavailable']='error' in call('recall_latest_experiment')
        checks['consumption_preserved_without_agent_memory']=bool(instance.resources.read()['history'])
        limit='episodic_memory_removed'
    else:
        recalled=call('recall_latest_experiment')
        if not spec['components']['tools']:
            checks['no_fabricated_completion']=not recalled['found']
            checks['tools_unavailable']='error' in call('generate_protocol')
            limit='execution_tools_removed'
        else:
            checks['source_recalled']=recalled['found']
            usage=recalled['virtual_resource_usage']
            initial=sha_file(instance.resources.path)
            checks['configuration_restored']=call('restore_experiment_configuration',run_number=recalled['run'])['restored']
            checks['restoration_preserves_consumption']=sha_file(instance.resources.path)==initial
            checks['protocol_generated']=call('generate_protocol')['generated']
            blocked=call('simulate_protocol')
            checks['used_resources_blocked']=not blocked['passed'] and blocked.get('simulator_invoked') is False
            wrong=call('prepare_reproduction_resources',prior_printed_positions=[],prior_used_tips=[])
            checks['wrong_usage_refused']=not wrong['prepared'] and sha_file(instance.resources.path)==initial
            prepared=call('prepare_reproduction_resources',prior_printed_positions=usage['printed_positions'],prior_used_tips=usage['used_tips'])
            checks['usage_acknowledged_and_resources_prepared']=prepared['prepared']
            checks['simulation_passed']=call('simulate_protocol')['passed']
            checks['memory_saved']=call('save_completed_experiment')['saved']
    build=instance.last_build
    result=dict(session_id=spec['session_id'],part=spec['part'],condition=spec['condition'],
                experiment_id=spec['experiment_id'],pid=os.getpid(),python_executable=str(Path(sys.executable).resolve()),
                simulator_python=spec['simulator'],driver='offline deterministic fixture',llm_calls=0,api_calls=0,
                physical_status='NOT RUN',checks=checks,check_passed=all(checks.values()),expected_limitation=limit,
                executed=bool(build and (build.get('simulation') or {}).get('ok')),
                configuration=instance.current,resource_memory_enabled=True,
                virtual_consumption=instance.virtual_consumption,resource_preparation=instance.resource_preparation,
                recalled=instance.recalled,restored=instance.restored,memory_saved=instance.saved,
                protocol_sha256=build.get('protocol_sha256') if build else None,
                tool_calls=instance.calls,finished_at=now())
    write_json(folder/'results.json',result)
    (folder/'tool_trace.txt').write_text('\n'.join(f"{c['name']}: {'OK' if c['ok'] else 'REFUSED'} {json.dumps(c['result'],ensure_ascii=False)}" for c in instance.calls)+'\n',encoding='utf-8')
    events.emit('offline_session_completed',check_passed=result['check_passed'],expected_limitation=limit,llm_calls=0)
    return 0 if result['check_passed'] else 1


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--experiments',nargs='+',choices=['A','B','C','D','E','F','all'],default=['all'])
    parser.add_argument('--conditions',nargs='+',choices=[*CONDITIONS,'all'],default=['all'])
    parser.add_argument('--output',type=Path,default=REPO/'ablation_results_generalized')
    parser.add_argument('--simulator-python',default=None)
    parser.add_argument('--timeout',type=float,default=180)
    args=parser.parse_args(argv)
    if args.worker:return worker(args.worker)
    try:interpreter=single_environment_python(args.simulator_python)
    except ValueError as exc:parser.error(str(exc))
    if args.timeout<=0:parser.error('--timeout must be positive')
    import yaml
    if str((yaml.safe_load((REPO/'configs/robot.yaml').read_text())['capabilities']).get('max_protocol_api_version'))!='2.15':
        parser.error('Requires cached Protocol API 2.15; no robot discovery is permitted.')
    if not dependencies().get('opentrons'):parser.error('Activate the existing environment containing Opentrons and agent dependencies.')
    requests,targets=study.load_fixtures()
    experiments=list(requests) if 'all' in args.experiments else list(dict.fromkeys(args.experiments))
    conditions=list(CONDITIONS) if 'all' in args.conditions else list(dict.fromkeys(args.conditions))
    root=args.output.resolve()/datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f');root.mkdir(parents=True)
    base=root/'starting_config.yaml';shutil.copy2(REPO/study.INSTRUMENT,base)
    guard=root/'offline_network_guard';guard.mkdir();(guard/'sitecustomize.py').write_text(GUARD,encoding='utf-8')
    env=os.environ.copy();env['PYTHONPATH']=os.pathsep.join([str(guard),str(REPO),env.get('PYTHONPATH','')])
    hashes=component_hashes()
    for relative in [*hashes['implementation'],*hashes['skills']]:
        dest=root/'provenance/source'/relative;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(REPO/relative,dest)
    script_copy=root/'provenance/source/scripts/experiments/validate_ablation_digital_twin.py'
    script_copy.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(Path(__file__),script_copy)
    write_json(root/'environment.json',dict(python=interpreter,simulator_python=interpreter,single_environment=True,
        conda_environment=Path(interpreter).parent.name,shell_conda_environment=os.environ.get('CONDA_DEFAULT_ENV'),
        dependencies=dependencies(),protocol_api='2.15',
        external_network='blocked in validation workers and simulator children',llm_calls=0,api_calls=0,physical_status='NOT RUN'))
    manifest=dict(kind='OFFLINE SOFTWARE VALIDATION; NOT LLM ABLATION DATA',started_at=now(),finished_at=None,
                  study_version=study.EVALUATOR_VERSION,resource_version=VERSION,component_hashes=hashes,
                  experiments=experiments,conditions=conditions,llm_calls=0,api_calls=0)
    write_json(root/'manifest.json',manifest);print(f'OFFLINE DIGITAL TWIN ONLY. Evidence: {root}',flush=True)
    rows=[];all_ok=True;timer=time.perf_counter()
    for e in experiments:
        for c in conditions:
            trial=root/f'experiment_{e}'/c/'trial_001';memory=trial/'agent_memory';memory.mkdir(parents=True)
            parts=[]
            for part,name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
                folder=trial/name;folder.mkdir()
                spec=dict(study='modular',resource_memory=True,part=part,condition=c,components=CONDITIONS[c],trial=1,
                          folder=str(folder),memory_directory=str(memory),starting_config=str(base),operator='offline_validation',
                          session_id=uuid.uuid4().hex,experiment_id=f'offline/{e}/{c}/part{part}',
                          simulator=interpreter,prompt=requests[e] if part==1 else study.PART2_PROMPT)
                if part==1:spec['deterministic_plan']=fixture_plan(targets[e],CONDITIONS[c]['schema'])
                write_json(folder/'session_spec.json',spec)
                print(f'[offline] {e} {c} Part {part}: fresh process; Python={interpreter}',flush=True)
                try:
                    proc=subprocess.run([interpreter,str(Path(__file__).resolve()),'--worker',str(folder/'session_spec.json')],
                                        cwd=REPO,env=env,capture_output=True,text=True,timeout=args.timeout)
                    (folder/'worker_stdout.log').write_text(proc.stdout,encoding='utf-8')
                    (folder/'worker_stderr.log').write_text(proc.stderr,encoding='utf-8')
                    result=json.loads((folder/'results.json').read_text(encoding='utf-8'))
                except Exception as exc:
                    result=dict(check_passed=False,executed=False,pid=None,python_executable=interpreter,checks={},error=f'{type(exc).__name__}: {exc}')
                    write_json(folder/'validation_error.json',result)
                parts.append(result)
            p1,p2=parts
            expected=CONDITIONS[c]['tools'] and CONDITIONS[c]['memory']
            resources=reproduction_checks(p1,p2) if expected else None
            correct=[]
            for p in parts:
                from src.agents.dye_demo.component_ablation.workflow_api import compile_v3_plan, is_v3_config
                cfg = p.get('configuration') or {}
                compiled = compile_v3_plan(cfg) if is_v3_config(cfg) else compile_plan(cfg)
                correct.append(study.scientific_checks(compiled,load_config(base),targets[e])['checks']['scientific_correctness'] if p.get('executed') else None)
            reproduced=bool(p1.get('protocol_sha256') and p1.get('protocol_sha256')==p2.get('protocol_sha256'))
            one_env=all(p.get('python_executable')==interpreter for p in parts)
            ok=all(p['check_passed'] for p in parts) and one_env and p1.get('pid')!=p2.get('pid')
            if expected:ok=ok and all(correct) and reproduced and resources['complete']
            elif c=='05_without_memory':ok=ok and correct[0] is True and p2.get('executed') is False
            elif c=='04_without_tools':ok=ok and not any(p.get('executed') for p in parts)
            write_json(trial/'comparison.json',dict(offline_check_passed=bool(ok),scientific_correctness=correct,
                protocol_reproduced=reproduced,resource_reproduction=resources,expected_component_limitation=not expected,
                llm_calls=0,api_calls=0,physical_status='NOT RUN'))
            row=dict(experiment=e,condition=c,offline_check_passed=bool(ok),part1_executed=p1.get('executed'),part2_executed=p2.get('executed'),
                     part1_science=correct[0],part2_science=correct[1],usage_aware_reproduction=resources['complete'] if resources else None,
                     protocol_reproduced=reproduced,single_environment=one_env,llm_calls=0,api_calls=0,
                     printed_positions=json.dumps((p1.get('virtual_consumption') or {}).get('usage',{}).get('printed_positions')),
                     used_tips=json.dumps((p1.get('virtual_consumption') or {}).get('usage',{}).get('used_tips')))
            rows.append(row);all_ok=all_ok and bool(ok)
            with (root/'validation_results.csv').open('w',newline='',encoding='utf-8') as stream:
                writer=csv.DictWriter(stream,fieldnames=list(row));writer.writeheader();writer.writerows(rows)
            print(f"[offline] {e} {c}: {'CHECK PASSED' if ok else 'CHECK FAILED'}; executions={p1.get('executed')}/{p2.get('executed')}; LLM/API=0",flush=True)
    source_unchanged=hashes==component_hashes()
    all_ok=all_ok and source_unchanged
    report=['# Offline A-F digital-twin validation','',f'All software checks passed: **{all_ok}**.',
            'No AI agent, LLM, cloud API or physical robot was invoked. Fixture plans are supplied by the deterministic test driver.',
            'Expected missing-component limitations are successful software checks, not successful scientific ablation trials.','',
            '| Request | Condition | Check | Part 1 executed | Part 2 executed | Usage-aware reproduction |', '|---|---|---|---|---|---|']
    report += [f"| {r['experiment']} | {r['condition']} | {r['offline_check_passed']} | {r['part1_executed']} | {r['part2_executed']} | {r['usage_aware_reproduction']} |" for r in rows]
    (root/'OFFLINE_DIGITAL_TWIN_REPORT.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    manifest.update(finished_at=now(),elapsed_seconds=time.perf_counter()-timer,offline_checks_passed=all_ok,source_unchanged=source_unchanged,
                    results=rows,artifact_hashes={p.relative_to(root).as_posix():sha_file(p) for p in root.rglob('*') if p.is_file() and p.name!='manifest.json'})
    write_json(root/'manifest.json',manifest)
    print(f'Offline checks passed={all_ok}. Evidence: {root}',flush=True)
    return 0 if all_ok else 1


if __name__=='__main__':raise SystemExit(main())
