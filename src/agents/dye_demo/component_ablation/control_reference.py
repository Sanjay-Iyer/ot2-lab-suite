"""Parent-only validation of completed controls for separately launched ablations.

Never supplies a control artifact, conversation or memory store to an agent.
Reads the original evidence without modifying or re-running it.
"""
from __future__ import annotations

import json
import ast
from pathlib import Path

import yaml

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.component_ablation import modular_evaluation as study
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS, PART2_PROMPT, normalize, sha_file
from src.agents.dye_demo.model import REPO


def parent_reporting_differences(recorded: dict,current: dict,source: Path) -> dict:
    """Retain valid controls across post-session reporting-only updates.

    Agent, skills, schemas, compiler, tools, retry/pacing and performance rules
    still require exact hashes. Controller code outside main/output selection
    must be AST-identical, including worker launch and scientific evaluation.
    """
    if recorded==current:return {}
    if not isinstance(recorded,dict) or {k:v for k,v in recorded.items() if k!='implementation'}!={k:v for k,v in current.items() if k!='implementation'}:
        raise ValueError('Control reference: agent-facing component hashes differ.')
    old=recorded.get('implementation',{});new=current.get('implementation',{})
    allowed={'src/agents/dye_demo/component_ablation/'+name for name in ('standardized.py','performance_reporting.py','control_reference.py')}
    changed={key:{'recorded':old.get(key),'current':new.get(key)} for key in set(old)|set(new) if old.get(key)!=new.get(key)}
    if set(old)!=set(new) or not set(changed)<=allowed:
        raise ValueError('Control reference: scientific/agent implementation hashes differ; collect matching controls.')
    for relative,values in changed.items():
        snapshot=source/'provenance/source'/relative
        if not snapshot.is_file() or sha_file(snapshot)!=values['recorded']:
            raise ValueError('Control reference: original source snapshot missing or changed: '+relative)
        if relative.endswith('/standardized.py'):
            manifest_path=source/'experiment_manifest.json'
            corrections=json.loads(manifest_path.read_text(encoding='utf-8')).get('evaluator_corrections',[]) if manifest_path.exists() else []
            corrected=any(r.get('correction')=='modular-part2-optional-resave-2.0.1' and r.get('corrected_reporting_code_sha256')==values['current'] for r in corrections)
            def scientific_body(path):
                tree=ast.parse(path.read_text(encoding='utf-8-sig'))
                excluded={'main','collection_output_root'}|({'reporting_checks'} if corrected else set())
                tree.body=[node for node in tree.body if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) or node.name not in excluded]
                if corrected:
                    class ReportingKeyword(ast.NodeTransformer):
                        def visit_Call(self,node):
                            self.generic_visit(node)
                            if isinstance(node.func,ast.Name) and node.func.id=='reporting_checks':
                                node.keywords=[k for k in node.keywords if k.arg!='require_memory_save']
                            return node
                    tree=ReportingKeyword().visit(tree)
                return ast.dump(tree,include_attributes=False)
            if scientific_body(snapshot)!=scientific_body(REPO/relative):
                raise ValueError('Control reference: controller scientific/worker implementation changed.')
    return changed


def load_reference(source: Path, experiments: list[str], trials: int, *, base: dict,
                   requests: dict, targets: dict, hashes: dict, settings: dict):
    """Require matching evidence/settings before any new worker/model request."""
    source=source.resolve()
    def require(test,message):
        if not test:raise ValueError('Control reference: '+message)
    def read(path):return json.loads(path.read_text(encoding='utf-8'))
    manifest=read(source/'experiment_manifest.json')
    require(bool(manifest.get('finished_at')),'collection has not finished; wait for the control command to return.')
    require(manifest.get('physical_status')=='NOT RUN','expected simulation-only evidence.')
    from src.agents.dye_demo.component_ablation.virtual_resources import VERSION as resource_version
    require((manifest.get('resource_memory') or {}).get('version')==resource_version,
            'control predates consumable-aware memory; collect a new control.')
    parent_differences=parent_reporting_differences(manifest.get('component_hashes'),hashes,source)
    require(manifest.get('evaluator_version')==study.EVALUATOR_VERSION,'evaluator versions differ.')
    for key in ('provider','model','temperature','simulator_version','dependencies'):
        require(manifest.get(key)==settings[key],f'{key} differs from this invocation.')
    registry=manifest.get('artifact_hashes') or {}
    evidence_hashes={}
    def verify(path):
        relative=path.relative_to(source).as_posix()
        require(path.resolve().is_relative_to(source),f'path leaves collection: {relative}')
        require(path.is_file(),f'missing evidence: {relative}')
        value=sha_file(path)
        require(registry.get(relative)==value,f'missing or changed recorded hash: {relative}')
        evidence_hashes[relative]=value
    starting=source/'provenance/starting_config.yaml'
    verify(starting)
    require(normalize(yaml.safe_load(starting.read_text(encoding='utf-8')))==normalize(base),'starting instrument configuration differs.')
    parts_by_trial={};sessions=[]
    for experiment in experiments:
        require(manifest.get('scientist_requests',{}).get(experiment)==requests[experiment],f'{experiment}: scientist request differs (including renamed experiment IDs).')
        require(manifest.get('independent_targets',{}).get(experiment)==targets[experiment],f'{experiment}: scientific target differs.')
        for trial in range(1,trials+1):
            folder=source/f'experiment_{experiment}/01_control/trial_{trial:03d}'
            verify(folder/'comparison.json');comparison=read(folder/'comparison.json')
            require(comparison.get('complete_success') is True,f'{experiment} trial {trial}: control did not complete successfully.')
            require(comparison.get('legitimate_reproduction') is True,f'{experiment} trial {trial}: reproduction was not legitimate.')
            parts=[];protocol_hashes=[]
            for part,name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
                session=folder/name
                for filename in ('session_spec.json','results.json','events.jsonl','config.yaml','protocol.py','performance_metrics.json'):
                    verify(session/filename)
                result=read(session/'results.json');spec=read(session/'session_spec.json')
                require(result.get('condition')=='01_control' and result.get('part')==part and result.get('trial')==trial,
                        f'{experiment}: result identity mismatch.')
                require(result.get('components')==CONDITIONS['01_control'] and result.get('component_hashes')==manifest.get('component_hashes'),
                        f'{experiment}: control components differ.')
                require(spec.get('study')=='modular' and spec.get('components')==CONDITIONS['01_control'],f'{experiment}: session is not a modular control.')
                require(spec.get('resource_memory') is True and result.get('resource_memory_enabled') is True,
                        f'{experiment}: consumable-aware memory evidence is missing.')
                require(spec.get('prompt')==(requests[experiment] if part==1 else study.PART2_PROMPT),f'{experiment}: session prompt differs.')
                for key in ('temperature','max_turns','max_retries','request_interval','llm_timeout'):
                    require(spec.get(key)==settings[key],f'{experiment}: {key} differs; keep settings identical across conditions.')
                if 'execution_mode' in settings:
                    require(spec.get('execution_mode','subprocess')==settings['execution_mode'],f'{experiment}: execution mode differs; collect matching controls.')
                require(not result.get('errors'),f'{experiment}: control has unresolved session errors.')
                from .evaluation_semantics import compile_config
                cfg = result['configuration']
                compiled_ref = compile_config(cfg)
                checked=study.scientific_checks(compiled_ref,base,targets[experiment])
                require(checked['checks']['scientific_correctness'],f'{experiment}: control does not satisfy the current canonical target.')
                require(study.primary_verdict(result,result)['status']=='PASS',f'{experiment}: executable/simulation evidence is incomplete.')
                require(comparison.get('primary_benchmark',{}).get(f'part{part}',{}).get('status')=='PASS',f'{experiment}: saved primary control did not pass.')
                require(normalize(yaml.safe_load((session/'config.yaml').read_text(encoding='utf-8')))==normalize(result['configuration']),f'{experiment}: YAML/configuration mismatch.')
                protocol_hash=sha_file(session/'protocol.py');protocol_hashes.append(protocol_hash)
                require(protocol_hash==result.get('protocol_sha256'),f'{experiment}: protocol/result hash mismatch.')
                perf=read(session/'performance_metrics.json');summary=perf['summary'];milestones={r['milestone']:r for r in perf['milestones']}
                require(summary.get('primary_outcome')=='PASS' and summary.get('request_id')==experiment and
                        summary.get('condition')=='01_control' and summary.get('part')==part and
                        summary.get('session_id')==result['session_id'],f'{experiment}: performance identity/outcome mismatch.')
                sessions.append({**summary,**perf['timing'],'row_type':'REFERENCE CONTROL; previously collected',
                    'source_collection':str(source),'session_path':str(session),
                    'time_to_correct_plan_seconds':milestones['correct_complete_plan'].get('elapsed_seconds'),
                    'turns_to_correct_plan':milestones['correct_complete_plan'].get('returned_turns'),
                    'tokens_to_correct_plan':milestones['correct_complete_plan'].get('total_tokens')})
                parts.append(result)
            # Hashes above establish provenance of each original artifact. They
            # do not require equivalent experiments to share an implementation.
            from .evaluation_semantics import assess_configuration
            from .evaluation_trace import parse_trace, assess_trace
            from .evaluation_semantics import compile_config
            equivalent=assess_configuration(parts[1]['configuration'],parts[0]['configuration'],requests[experiment],reproduction=True)
            require(equivalent['passed'],f'{experiment}: meaningful Part 1 parameters were not reproduced.')
            for part,name in zip(parts,('part1_initial_experiment','part2_recalled_experiment')):
                trace_path=folder/name/'simulation.log';verify(trace_path)
                trace=parse_trace(trace_path.read_text(encoding='utf-8',errors='replace'))
                proof=assess_trace(trace,compile_config(part['configuration']),part['configuration'],request=requests[experiment])
                require(trace['complete'] and all(r['status']=='PASS' for r in proof if r['mandatory']),
                        f'{experiment}: executed operations do not verify the generated configuration.')
            from src.agents.dye_demo.component_ablation.virtual_resources import reproduction_checks
            require(reproduction_checks(*parts)['complete'],f'{experiment}: prior paper/tip history or fresh virtual resources not verified.')
            fidelity=comparison.get('reproduction_fidelity',{})
            require(fidelity.get('new_independent_agent_simulation') is True,f'{experiment}: no independent Part 2 simulation.')
            require(parts[0].get('memory_saved') and parts[1].get('recalled') and parts[1].get('restored'),f'{experiment}: source memory evidence is incomplete.')
            require(parts[1]['restored'].get('experiment_id')==parts[0]['experiment_id'] and
                    parts[1]['recalled'].get('experiment_id')==parts[0]['experiment_id'] and
                    parts[1]['restored'].get('run')==parts[1]['recalled'].get('run')==parts[0]['memory_saved'].get('run'),
                    f'{experiment}: wrong restored source.')
            parts_by_trial[(experiment,trial)]=parts
    capsule={'source_collection':str(source),'source_manifest_sha256':sha_file(source/'experiment_manifest.json'),
        'parent_reporting_hash_differences':parent_differences,
        'source_run_id':manifest.get('run_id'),'validated':True,'validation_settings':settings,
        'verified_evidence_hashes':evidence_hashes,'reference_sessions':sessions,
        'experimental_information_supplied_to_agent':False,'memory_reused_by_agent':False,
        'interpretation':'Historical controls are references, not new trials; exclude their costs from this collection totals.'}
    return parts_by_trial,capsule
