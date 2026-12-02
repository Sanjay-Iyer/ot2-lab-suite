"""Regenerate this collection's methodology JSON and curated source-based report.

Read-only inputs. This is intentionally guarded to the original collection: the
authored interpretations are not silently applied to another experimental run.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re


OBJECTIVES={
    'A':'Three independent dye dilutions and sparse paper printing',
    'B':'Two independent dye dilutions with larger print droplets',
    'C':'Five independent dye dilutions and one-to-one paper mapping',
    'D':'Reagent addition and simulated nanoparticle synthesis/heating only',
    'E':'Independent dilution of existing nanoparticle stock and paper printing',
    'F':'Sequential synthesis, dilution of the synthesis product and printing',
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def reconstruct(input_root,output_root):
    raw=Path(input_root).resolve();out=Path(output_root).resolve()
    if out==raw or out.is_relative_to(raw):
        raise ValueError('Analysis output must be outside the read-only input directory.')
    candidates=[raw/'experiment_manifest.json'] if (raw/'experiment_manifest.json').is_file() else list(raw.rglob('experiment_manifest.json'))
    if len(candidates)!=1:raise ValueError('Expected exactly one experimental manifest.')
    manifest_path=candidates[0];c=manifest_path.parent;m=load(manifest_path)
    own=Path(__file__).resolve().parent;proof=load(own/'methodology_provenance.json')
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest()!=proof['manifest_sha256'] or m['run_id']!=proof['run_id']:
        raise ValueError('Curated methodology reference does not match the original manifest.')
    def verified(path):
        relative=path.relative_to(c).as_posix()
        expected=m['artifact_hashes'].get(relative)
        if expected is not None and hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('Original methodology evidence hash changed: '+relative)
        return path
    results=[];specs=[];events={}
    for path in sorted(c.glob('experiment_*/*/trial_001/*/results.json')):
        r=load(verified(path));s=load(verified(path.parent/'session_spec.json'))
        results.append(r);specs.append(s)
        events[r['session_id']]=[json.loads(line) for line in verified(path.parent/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    expected=m['independent_targets'];definitions=[]
    prefix='' if c==raw else c.relative_to(raw).as_posix()+'/'
    for experiment,target in expected.items():
        facts=m['expected_scientific_experiment'][experiment];samples=[]
        for index,factor in enumerate(target.get('factors',[])):
            volume=target['preparation_volume_ul']
            samples.append(dict(factor=factor,well=target['wells'][index],paper_position=target['paper_positions'][index],
                preparation_volume_ul=volume,theoretical_stock_ul=volume/factor,theoretical_diluent_ul=volume-volume/factor,
                droplet_volume_ul=target['droplet_volume_ul'],implemented=facts.get('volumes',[])[index]))
        control=next(r for r in results if r['condition']=='01_control' and r['part']==1 and '/'+experiment+'/' in r['experiment_id'])
        definitions.append(dict(experiment=experiment,objective=OBJECTIVES[experiment],part1_prompt=m['scientist_requests'][experiment],
            target=target,samples=samples,expected_resolved_plan=facts['resolved_plan'],
            observed_control_consumable_usage=control['virtual_consumption']['usage'],
            sources=dict(manifest=prefix+'experiment_manifest.json',target_json_pointer='/independent_targets/'+experiment,
                prompt_json_pointer='/scientist_requests/'+experiment,
                session_prompt=prefix+f'experiment_{experiment}/01_control/trial_001/part1_initial_experiment/session_spec.json#/prompt')))
    tools={}
    for condition in m['conditions']:
        tools[condition]={}
        for part in (1,2):
            result=next(r for r in results if r['condition']==condition and r['part']==part and '/A/' in r['experiment_id'])
            event=next(e for e in events[result['session_id']] if e['type']=='tools_bound')
            tools[condition][str(part)]=dict(names=event['names'],event_id=event['event_id'],
                source=prefix+f"experiment_A/{condition}/trial_001/part{part}_{'initial' if part==1 else 'recalled'}_experiment/events.jsonl")
    p2=next(s['prompt'] for s in specs if s['part']==2)
    checks=dict(result_files=len(results),unique_session_ids=len({r['session_id'] for r in results}),
        unique_agent_pids=len({r['pid'] for r in results}),unique_memory_directories=len({s['memory_directory'] for s in specs}),
        unique_shared_client_ids=len({r.get('shared_client_id') for r in results}),
        all_first_requests_have_two_messages=all(next(e for e in events[r['session_id']] if e['type']=='model_request')['message_count']==2 for r in results),
        part1_user_prompts_match_experiment_manifest_across_conditions=all(s['prompt']==m['scientist_requests'][next(e for e in expected if '/'+e+'/' in s['experiment_id'])] for s in specs if s['part']==1),
        unique_part2_prompts=len({s['prompt'] for s in specs if s['part']==2}),
        returned_model_turns=sum(r['metrics']['returned_model_turns'] for r in results),
        tool_calls=sum(r['metrics']['tool_calls'] for r in results),
        returned_turns_per_session_range=[min(r['metrics']['returned_model_turns'] for r in results),max(r['metrics']['returned_model_turns'] for r in results)])
    payload=dict(collection_root=c.as_posix(),original_root=raw.as_posix(),run_id=m['run_id'],experiments=definitions,
        part2_prompt=p2,conditions=m['conditions'],bound_tools_observed=tools,design_checks=checks,
        run_settings={k:m.get(k) for k in ('provider','model','temperature','generation_settings','dependencies','python','platform','simulator_version','protocol_api_version','started_at','finished_at','repository_commit','branch','git_dirty','runtime','initialization','control_gate')},
        generation_settings_observed=results[0]['generation_settings'],interpretation_notes=[
            'Different A-F tasks are not six replicate trials of the same task.',
            'Part2 saving a new memory record is not required by the recorded modular primary endpoint.',
            'Without schema retains native function argument schemas; it removes the explicit ScientificPlan and FinalAnswer interfaces.',
            'Project ID/region are not explicitly recorded in the manifest.',
            'Simulation assesses command-level feasibility, not nanoparticle yield, size, composition or physical deposition.'])
    template=(own/'methodology_template.md').read_text(encoding='utf-8')
    if hashlib.sha256(template.encode('utf-8')).hexdigest()!=proof['template_sha256']:
        raise ValueError('Curated methodology template changed without its provenance record.')
    report=template.replace('{{COLLECTION_ROOT}}',c.as_posix())
    prompts=re.findall(r'```text\n(.*?)\n```',report,re.S)
    if prompts!=[d['part1_prompt'] for d in definitions]+[p2]:
        raise ValueError('Curated prompt text differs from actual saved experimental prompts.')
    (out/'data').mkdir(parents=True,exist_ok=True);(out/'reports').mkdir(parents=True,exist_ok=True)
    (out/'data/experiment_definitions.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    (out/'reports/METHODOLOGY.md').write_text(report,encoding='utf-8')
    return checks


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    print(json.dumps(reconstruct(args.input,args.output),indent=2))


if __name__=='__main__':main()
