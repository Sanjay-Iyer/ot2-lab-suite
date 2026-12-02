"""Reproduce archived schema-C parser omission; no model, compiler, simulator or raw writes."""
import argparse,hashlib,json,re,sys,types
from pathlib import Path
import yaml

def load_source(path,name):
    module=types.ModuleType(name);module.__file__=str(path);sys.modules[name]=module
    exec(compile(path.read_text(encoding='utf-8'),str(path),'exec'),module.__dict__)
    return module

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--collection',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    saved=a.collection/'provenance/source'
    paths={'synthesis':saved/'src/agents/dye_demo/synthesis.py','parser':saved/'src/agents/dye_demo/component_ablation/text_plan.py'}
    snapshots=a.output/'archived_parser_sources';snapshots.mkdir(exist_ok=True)
    for name,path in paths.items():(snapshots/(name+'.py')).write_bytes(path.read_bytes())
    previous=sys.modules.get('src.agents.dye_demo.synthesis')
    try:
        load_source(snapshots/'synthesis.py','src.agents.dye_demo.synthesis')
        parser=load_source(snapshots/'parser.py','analysis_archived_text_plan')
        event_path=a.collection/'experiment_C/02_without_schema/trial_001/part1_initial_experiment/events.jsonl'
        events=[json.loads(x) for x in event_path.read_text(encoding='utf-8').splitlines()]
        event=next(e for e in events if e['type']=='tool_request' and e.get('arguments',{}).get('plan'))
        text=event['arguments']['plan'];config=yaml.safe_load((a.collection/'provenance/starting_config.yaml').read_text(encoding='utf-8'))
        plan=parser.read_text_plan(text,config)
        first=parser._segments(parser.normalize(text))[0]
        factors=parser._factors(first,parser.TextPlan());wells=parser._wells(first)
        alternative=text.replace('Dilution 1:','Dilution one:',1)
        counter=parser.read_text_plan(alternative,config)
        assert list(sorted(plan.dilutions))==['B8','C8','D8','E8']
        assert list(sorted(counter.dilutions))==['A8','B8','C8','D8','E8']
        assert factors==[3.0,3.0]
        (a.output/'schema_c_submitted_plan.txt').write_text(text,encoding='utf-8')
        result=dict(original_input_event=event['event_id'],original_event_file=str(event_path),original_first_segment=first,
          factor_matches=[m.group(0) for m in parser._FACTOR.finditer(first)],ratio_matches=[m.group(0) for m in parser._RATIO.finditer(first)],
          first_segment_factors=factors,first_segment_plate_wells=wells[0],first_segment_paper_wells=wells[1],
          actual_parsed_plan=plan.found(),actual_notes=plan.notes,
          diagnostic_counterfactual={'change':'Replace only the list label Dilution 1: with Dilution one:','parsed':counter.found(),'notes':counter.notes},
          conclusion='The label 1: 3 is also read as 1:N ratio; duplicate factor3 creates two factors for one well, dropping A8. No LLM scientific arithmetic error is needed.',
          archived_source_sha256={name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in paths.items()},
          live_llm_calls=0,simulation_calls=0,original_files_modified=False)
        (a.output/'schema_c_parser_reproduction.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(result,indent=2))
    finally:
        if previous is None:sys.modules.pop('src.agents.dye_demo.synthesis',None)
        else:sys.modules['src.agents.dye_demo.synthesis']=previous
if __name__=='__main__':main()
