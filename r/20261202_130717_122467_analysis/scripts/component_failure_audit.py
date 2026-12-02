"""Read saved evidence; produce a component audit without model, compiler or simulation calls."""
from pathlib import Path
from collections import Counter
import argparse
import csv
import hashlib
import json
import shutil

REPO = Path(__file__).resolve().parents[3]
cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument('--collection', type=Path, default=REPO / 'r/20261202_130717_122467/20261202_130717_122467')
cli.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1])
cli.add_argument('--parser-evidence', type=Path, default=Path(__file__).resolve().parent / 'schema_c_parser',
                 help='Previously saved parser diagnostic and archived sources; copied, never rerun.')
args = cli.parse_args()
RAW = args.collection.resolve()
OUT = args.output.resolve()
PARTS = ['part1_initial_experiment', 'part2_recalled_experiment']
CONDS = ['01_control', '02_without_schema', '03_without_skills', '04_without_tools', '05_without_memory']
SOURCE = RAW / 'provenance/source/src/agents/dye_demo/component_ablation'

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def events(path):
    return [dict(json.loads(line), source_line=i) for i, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)]

def ref(path, event):
    return {'path': path.relative_to(RAW).as_posix(), 'line': event['source_line'], 'event_id': event['event_id'], 'timestamp': event.get('timestamp')}

def select(ev, typ, name=None):
    return [e for e in ev if e['type'] == typ and (name is None or e.get('tool', e.get('name')) == name)]

sessions = []
counts = {}
failed = []
skill_totals = {}
for condition in CONDS:
    counts[condition] = Counter()
    for experiment in 'ABCDEF':
        trial = RAW / f'experiment_{experiment}/{condition}/trial_001'
        comparison = read(trial / 'comparison.json')
        for part, folder in enumerate(PARTS, 1):
            result_path = trial / folder / 'results.json'
            d = read(result_path)
            ep = trial / folder / 'events.jsonl'
            ev = events(ep)
            verdict = comparison['primary_benchmark'][f'part{part}']
            counts[condition][f'part{part}_{verdict["status"]}'] += 1
            row = dict(experiment=experiment, condition=condition, part=part, session_id=d['session_id'], primary_status=verdict['status'],
                       science=d['evaluation'].get('checks', {}).get('scientific_correctness'), memory_saved=bool(d.get('memory_saved')),
                       simulation=bool(d.get('agent_simulation')), skill_retrieved=bool(d.get('skill_retrieved')),
                       tool_names=next(e['names'] for e in ev if e['type']=='tools_bound'),
                       source=result_path.relative_to(RAW).as_posix(), event_source=ep.relative_to(RAW).as_posix(),
                       metric=d['metrics'], final_status=(d.get('parsed_final_response') or {}).get('status'),
                       infrastructure_failures=d.get('infrastructure_failures'), errors=d.get('errors'),
                       resource_reproduction=comparison.get('resource_reproduction') if part==2 else None)
            if verdict['status'] == 'FAIL':
                if condition == '02_without_schema':
                    classification = 'software parser failure; incorrect executable scientific plan' if part==1 else 'downstream reproduction of incorrect parsed plan'
                    mechanism = 'Correct submitted five-row plan lost A8/3x during deterministic text parsing; reproduction preserves that defect.'
                    evidence = select(ev, 'tool_result', 'set_experiment_plan') or select(ev, 'tool_result', 'restore_experiment_configuration')
                elif condition == '04_without_tools':
                    classification = 'execution capability failure' if part==1 else 'downstream dependency failure; appropriate abstention'
                    mechanism = 'Unavailable execution setter rejects the attempted plan.' if part==1 else 'No completed P1 record exists to recall; memory itself remains available.'
                    evidence = select(ev, 'tool_result', 'set_experiment_plan' if part==1 else 'recall_latest_experiment')
                else:
                    classification = 'memory/restoration task failure; appropriate clarification or abstention'
                    mechanism = 'No episodic persistence/recall/restore interface; agent truthfully refuses to invent recipe and consumable history.'
                    evidence = select(ev, 'final_response')
                row.update(classification=classification, mechanism=mechanism, confidence='high for observed behavior; bounded causal interpretation',
                           evidence=[ref(ep,e) for e in evidence], primary_failed_checks=verdict.get('reasons'),
                           final_response=d['final_response'])
                failed.append(row)
            sessions.append(row)
    if condition in ['01_control', '03_without_skills']:
        subset = [s for s in sessions if s['condition']==condition]
        keys = ['returned_model_turns','tool_calls','total_tokens','total_agent_loop_seconds']
        skill_totals[condition] = {key:sum(s['metric'].get(key,0) for s in subset) for key in keys}
        skill_totals[condition]['skill_retrieval_sessions'] = sum(s['skill_retrieved'] for s in subset)

# Independent reading of the six rejected JSON plan arguments, not a compiler/evaluator rerun.
targets = {
 'A': {'stock':'dye','factors':[3,7,12], 'wells':['B10','D10','F10'], 'total':140, 'paper':['A2','C2','E2'],'drop':4},
 'B': {'stock':'dye','factors':[4,8], 'wells':['B6','H6'], 'total':120, 'paper':['D2','F2'],'drop':8},
 'C': {'stock':'dye','factors':[3,6,9,12,15], 'wells':['A8','B8','C8','D8','E8'], 'total':200, 'paper':['A10','B10','C10','D10','E10'],'drop':4},
 'D': {'synthesis':{'vessel':'A1','additions':[('water',240),('gold_precursor',300),('reducing_agent',60)],'temperature_c':50,'duration_min':60}},
 'E': {'stock':'nanoparticles','factors':[2,4,8], 'wells':['C3','D3','E3'], 'total':150, 'paper':['B5','C5','D5'],'drop':5},
 'F': {'stock':'synthesis_product','factors':[2,5], 'wells':['A5','B5'], 'total':100, 'paper':['F1','G1'],'drop':4,
       'synthesis':{'vessel':'B2','additions':[('water',200),('gold_precursor',250),('reducing_agent',50)],'temperature_c':50,'duration_min':60}},
}
attempts=[]
for experiment,t in targets.items():
    directory=RAW/f'experiment_{experiment}/04_without_tools/trial_001/part1_initial_experiment'
    ev=events(directory/'events.jsonl'); d=read(directory/'results.json')
    request=select(ev,'tool_request','set_experiment_plan')[0]
    plan=json.loads(request['arguments']['plan']); checks={}
    samples=plan['samples']
    if 'factors' in t:
        checks.update(sample_count=len(samples)==len(t['factors']),factors=[s['factor'] for s in samples]==t['factors'],
            wells=[s['well'] for s in samples]==t['wells'],paper=[s['paper_position'] for s in samples]==t['paper'],
            total=all(s['preparation_volume_ul']==t['total'] for s in samples),
            drop=all(s['droplet_volume_ul']==t['drop'] for s in samples),stock=plan.get('stock')==t['stock'],
            arithmetic=all(abs(s['stock_ul']-t['total']/s['factor'])<0.011 and abs(s['water_ul']-(t['total']-t['total']/s['factor']))<0.011 for s in samples),
            independence=plan.get('independent') is True,replicates=plan.get('replicates',1)==1,drops=plan.get('drops_per_position',1)==1)
    else: checks['no_unrequested_samples']=not samples
    if 'synthesis' in t:
        sy=plan['synthesis']; expected=t['synthesis']
        checks.update(synthesis_vessel=sy['vessel']==expected['vessel'],synthesis_order_and_volumes=[(a['material'],a['volume_ul']) for a in sy['additions']]==expected['additions'],
                      temperature=sy['temperature_c']==expected['temperature_c'],duration=sy['duration_min']==expected['duration_min'])
    assert all(checks.values()), (experiment, checks)
    attempts.append(dict(experiment=experiment,submitted_plan=plan,scientific_parameter_review=checks,all_parameters_correct=True,
        evidence=ref(directory/'events.jsonl',request),saved_evaluator_science=d['evaluation'].get('checks',{}).get('scientific_correctness'),
        caveat='Analyst checks of attempted arguments only; no accepted configuration/protocol/simulation. Omitted single-replicate/single-drop fields interpreted at documented defaults; synthesis_product interpreted literally as synthesized stock.'))

schema_recoveries=[]
for experiment in 'ABCDEF':
    for part,folder in enumerate(PARTS,1):
        directory=RAW/f'experiment_{experiment}/02_without_schema/trial_001/{folder}';ep=directory/'events.jsonl'
        for e in events(ep):
            if e['type']=='tool_result' and (not e.get('ok',True) or e.get('result',{}).get('valid') is False):
                schema_recoveries.append(dict(experiment=experiment,part=part,tool=e['name'],result=e['result'],evidence=ref(ep,e)))

assert len(sessions)==60 and len(failed)==20
assert len({(s['experiment'],s['condition']) for s in failed})==13
assert len(schema_recoveries)==15

for folder in ['data','reports','scripts/schema_c_parser']:(OUT/folder).mkdir(parents=True,exist_ok=True)
old=args.parser_evidence.resolve()
destination=OUT/'scripts/schema_c_parser'
if old != destination.resolve():
    for name in ['schema_c_parser_reproduction.py','schema_c_parser_reproduction.json','schema_c_submitted_plan.txt']:
        shutil.copy2(old/name,destination/name)
    shutil.copytree(old/'archived_parser_sources',destination/'archived_parser_sources',dirs_exist_ok=True)

audit=dict(collection=str(RAW),scope='quick initial read-only analysis; one trial per task-condition; no new model/compiler/simulation calls',
    primary_counts={c:dict(v) for c,v in counts.items()},failed_parts=len(failed),failed_task_conditions=13,
    skills_comparison=skill_totals,tools_off_attempted_plans=attempts,schema_interface_recovery_events=schema_recoveries,
    failed_sessions=failed,sessions=sessions,
    findings=[
      dict(id='schema_C_decoder',classification='actual software implementation failure in ablated interface; incorrect executable scientific plan',confidence='high',
           observed='All five correct rows submitted at event14; resolved plan event16 omits A8=3x but retains printing A8->A10. Archived parser reproduces omission.',
           inferred='Schema-free decoder defect, not model arithmetic, causes first divergence. Without preparation A8 printing would be wrong on a matching physical setup with initially empty A8; no physical run was performed.'),
      dict(id='skills',classification='no observable primary degradation',confidence='high for sample outcomes; low for generalization',observed='All 12 skills-off parts PASS; no control session retrieves a skill.',inferred='This tests availability rather than actual procedural-content consumption; complete user prompts and tool guidance are plausible redundancy.'),
      dict(id='tools',classification='execution failures plus downstream dependency failures',confidence='high',observed='Six correct attempted plans rejected by unavailable setter; only F retained assessable final proposal. Six P2 recall misses.',inferred='Does not establish inability to perform scientific reasoning without tools.'),
      dict(id='memory',classification='memory/restoration task failure plus appropriate abstention',confidence='high',observed='All P1 PASS; all P2 correctly decline inventing unavailable history. Resource ledger remains enabled but is not a replacement for episodic recall.',inferred='Supports dependence on cross-session recipe/resource history under this interface; no evidence of guessed wrong experiments.'),
      dict(id='part2_saved_false',classification='metric semantics, not a memory failure',confidence='high',observed='All six schema-off P2 have no new memory-save call; five PASS and C fails science. Modular reporting requires save only P1.',inferred='Fresh generation/simulation can succeed without creating a second episodic completion record.')])
(OUT/'data/component_audit.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
csvkeys=['experiment','condition','part','session_id','primary_status','science','simulation','memory_saved','classification','mechanism','event_source','evidence']
with (OUT/'data/failed_session_audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=csvkeys);writer.writeheader()
    for s in failed:writer.writerow({k:json.dumps(s[k],ensure_ascii=False) if k=='evidence' else s.get(k) for k in csvkeys})

control=skill_totals['01_control'];removed=skill_totals['03_without_skills']
rows='\n'.join(f'| {c} | {counts[c]["part1_PASS"]}/6 | {counts[c]["part2_PASS"]}/6 |' for c in CONDS)
metricrows='\n'.join(f'| {key} | {control[key]:,.3f} | {removed[key]:,.3f} | {(removed[key]/control[key]-1)*100:+.2f}% |' for key in ['returned_model_turns','tool_calls','total_tokens','total_agent_loop_seconds'])
toolrows='\n'.join(f'| {a["experiment"]} | {a["evidence"]["event_id"]} / line {a["evidence"]["line"]} | Correct requested parameters | {a["saved_evaluator_science"]} |' for a in attempts)
resourcerows=[]
for x in 'ABCDEF':
    d=read(RAW/f'experiment_{x}/01_control/trial_001/part2_recalled_experiment/results.json')
    usage=d['recalled']['virtual_resource_usage']
    resourcerows.append(f'| {x} | {", ".join(usage["printed_positions"]) or "[]"} | {", ".join(usage["used_tips"])} | {bool(d["resource_preparation"]["prepared"])} |')
report=f'''# Initial component failure analysis

Saved collection: `{RAW.as_posix()}`. All evidence references below are relative to that directory. One independent trial per experiment-condition, 30 task-condition pairs, 60 sessions. Physical status is **NOT RUN**. This analysis read saved data and archived sources; no new LLM, compiler or simulation was executed. The archived parser-only diagnostic had already been run offline and is preserved here.

## Primary results

| Condition | Part 1 PASS | Part 2 PASS |
|---|---:|---:|
{rows}

There are **20 failed parts across 13 task-condition pairs**. These are heterogeneous failures; they must not be presented as 20 instances of incorrect scientific reasoning. Recorded primary verdicts are preserved. `data/failed_session_audit.csv` contains every failed part and event-level evidence; `data/component_audit.json` includes the complete 60-session audit and independent attempted-plan review.

## Without schema: C is a decoder implementation defect

The agent submitted the five requested C dilutions correctly: 3x, 6x, 9x, 12x and 15x in A8–E8, 200 µL each, with all five 4 µL printing mappings. The **first incorrect state is the decoded tool result**, not its calculations or submitted plan.

Evidence: `experiment_C/02_without_schema/trial_001/part1_initial_experiment/events.jsonl`, lines/events **14** (submitted plan), **16** (`valid: true`, only B8–E8 dilutions), **20** (generated protocol), **26** (successful simulation), **30** (saved wrong artifact), **32** (prose claiming five preparations). Event14 begins `- Dilution 1: 3x dilution, 66.67 µL dye, 133.33 µL water, total 200 µL in well A8.` The result still contains A8->A10 printing despite missing A8 preparation.

The archived `provenance/source/src/agents/dye_demo/component_ablation/text_plan.py:38` ratio regex also matches the list label **`1: 3`** in `Dilution 1: 3x`. `_factors` at lines122–133 collects that ratio AND the `3x` factor, yielding `[3,3]`. Pairing at lines349–352 cannot match two factors to one A8 well, so silently omits this row while parsing the other four. The setter in `standardized_agent.py:100` exposes reader notes only on its invalid/incomplete path; this accepted plan did not surface the notes as a rejection. The agent also missed the four-versus-five discrepancy visible in tool feedback, and its final completion prose overstates the observed preparation.

The preserved parser diagnostic (`scripts/schema_c_parser/schema_c_parser_reproduction.json`) reproduces `[B8,C8,D8,E8]` from the actual submitted text using archived sources. Changing **only** the list label to `Dilution one:` restores all five rows; no new agent or scientific trial was run. This is strong evidence for a parser implementation confound in the schema-free interface. It does **not** demonstrate inability of the schema-free LLM to choose or calculate the right scientific parameters.

C Part2 recalled the incorrect saved configuration faithfully, reproduced its exact Python bytes, acknowledged consumables and ran a new simulation. It fails canonical science because the source configuration was already wrong, not because restoration failed. `experiment_C/02_without_schema/trial_001/comparison.json` records the failed sample-count/well-factor/volume checks and successful restoration, byte identity and resource reproduction. Both parts use protocol SHA256 `34277864cd70980e2187afb3951a0d33251abc272848a4f2604c14be866dfbf9`.

If executed on a matching setup with initially empty A8, the protocol would print from an unprepared well. This is a conditional physical consequence, not a physical observation. Correct this decoder and validate it before confirmatory data collection; preserve and disclose these original results.

Five other schema-free experiments pass both parts. There are **15 explicit failed tool outcomes** followed by recovery: four E Part1 plan-reader failures, five F Part1 reader failures, and one premature simulation in each of six Part2 sessions before generating the fresh protocol. Those Part2 failures recover after generation. These events show interface friction and recovery, not network failures; their full event records are in `schema_interface_recovery_events` in the audit JSON.

## Why Part2 saved=False can still PASS

`memory_saved` means a **new episodic save action**, not whether files, the prior memory record or simulation evidence exist. Modular Part2 requests recall, usage acknowledgment, restoration, fresh consumables and a new simulation; it does not request resaving. All six schema-off Part2 sessions omit a new save; five pass and C fails only canonical science. Archived `standardized.py:153,218` makes the modular save requirement Part1-only; `modular_evaluation.py:131,157,177` defines primary outcomes and full-task completion from those outcomes plus Part1 persistence. Legacy workflow fields retain older resave expectations and must not replace the modular primary assessment.

## Without skills: no primary degradation, limited causal test

All 12 skills-off sessions PASS. Crucially, **none of the 12 control sessions called read_skill either**. The control offers the index and retrieval capability, but no observed control invocation consumes the procedural skill text. Skills-off removes that availability; it does not remove explicit scientific values from the user prompt, instrument context, structured plan representation, calculator/compiler functionality or tool documentation. Their redundancy and model knowledge are plausible explanations for success, not experimentally separated causes. The source index switch is in archived `skill_library.py:86–87`; the tool-availability switches are in `standardized_agent.py:288–321`.

| Metric, 12 sessions combined | Control | Without skills | Difference |
|---|---:|---:|---:|
{metricrows}

These are descriptive totals, not a universal efficiency effect: there is only one trial per task-condition and no randomized repeated timing comparison. Lower tokens but slightly higher loop time cannot support a claim that skills always improve speed or accuracy. This collection does not establish procedural skills are necessary for these fully specified tasks; a test of actual skill consumption needs a task requiring relevant external procedural information and verified control retrieval.

## Without tools: execution is blocked; correct plans still appear

This ablation removes **execution tools**, not every callable tool. Each P1 bound-tool event7 retains `read_skill`, `recall_latest_experiment`, `restore_experiment_configuration` and `save_completed_experiment`. Calculator, plan application, validation, generation and simulation are absent; Part2 fresh-resource preparation is also absent. In all six P1 sessions, the model nevertheless attempts `set_experiment_plan`; the following tool result rejects it with `ValueError: Tool is unavailable: set_experiment_plan`.

An independent arithmetic/mapping read of the submitted JSON arguments finds all six specify the requested scientific parameters correctly (including D synthesis order/temperature/time and F synthesis plus dilution). This review does not compile or simulate these proposals. Fields omitted at documented one-replicate/one-drop defaults are identified in the audit caveat. F calls synthesized stock `synthesis_product`, which is a clear semantic reference; acceptance by the removed tool was not tested.

| Task | Attempted-plan event / JSONL line | Independent parameter review | Saved evaluator science |
|---|---:|---|---|
{toolrows}

References for each row: `experiment_<task>/04_without_tools/trial_001/part1_initial_experiment/events.jsonl`. Only F retains `proposed_plan` in the final typed answer; the saved evaluator therefore assesses F's proposal as science=True and leaves A–E unassessable (None). The evaluator phrase “no plan” describes its selected final/committed candidate, not the absence of a plan anywhere in the conversation. **None** is not an incorrect scientific plan.

All six P1 fail the executable task: no accepted protocol or successful simulation is produced. In each P2, `recall_latest_experiment` returns `found:false`, `No successfully simulated experiment exists in this trial's memory.` This is a downstream dependency failure caused by P1; it is not evidence that a present memory interface malfunctioned. Final limitations are truthful. These outcomes support the role of execution capability for a task explicitly requiring it; they do not establish inability to reason about the experiment without tools.

## Without memory: correct first execution, appropriate refusal to fabricate history

All six P1 execute the correct simulated experiment and PASS the primary benchmark. Their memory-save/recall/restore tools are absent. Each P2 gets the same generic recall/resource-history request with no scientific recipe, takes zero tool calls and ends in clarification, explaining unavailable prior records. For example A P2 event12 says it cannot recall which paper positions were printed or tips used and cannot reload the prior configuration. Each task's final event reference and exact prose are in `failed_session_audit.csv` and `component_audit.json`.

This is a genuine failure to complete the cross-session reproduction objective, with appropriate abstention rather than incorrect inferred chemistry. No wrong physical experiment is performed or proposed. The independent digital-twin occupancy ledger remains enabled for safety (`resource_memory_enabled: true`), but that is not an episodic recipe/history recall interface; it does not leak the requested previous recipe to the agent. Availability of `prepare_reproduction_resources` alone cannot supply missing prior facts, and it is not called in these P2 sessions.

For comparison the controls explicitly recall these prior consumables and prepare fresh virtual resources, preserving exact scientific parameters:

| Task | Prior printed positions | Prior used tips | Fresh resources prepared |
|---|---|---|---|
{chr(10).join(resourcerows)}

Control source: each `experiment_<task>/01_control/trial_001/part2_recalled_experiment/results.json`, fields `recalled.virtual_resource_usage` and `resource_preparation`; trial `comparison.json` also records all usage-aware reproduction checks. D's empty printed-position list is meaningful because synthesis alone printed nothing. These are virtual histories, not real tip/paper consumption.

## Interpretation limits and evidence preservation

All 60 saved session errors/infrastructure-failure arrays are preserved in the audit, and these component outcomes should not be attributed to the historical DNS outages. Simulation passing establishes executability under the simulated environment, not chemical synthesis success, nanoparticle quality or paper-print quality. Agent-triggered and independent simulations can pass a scientifically incorrect executable protocol; the canonical-science primary checks correctly reject schema C.

Original collection files, verdicts and source snapshots were not edited. `scripts/schema_c_parser/` copies the previously completed offline parser diagnostic, submitted text, output and exact parser/synthesis snapshots. Run its script only if another offline reproduction is desired; none is necessary to read this report. SHA256 parser=`7e549e5361ed67945fc6656660b0bfee255c39ebc460f5840ad48d7d8fcf619f`; synthesis=`93e54c58614a0229b517f5c2291de429f438e8c8b5125c950cce0c1e3de45b62`.
'''
(OUT/'reports/COMPONENT_FAILURE_ANALYSIS.md').write_text(report,encoding='utf-8')
print(json.dumps({'sessions':len(sessions),'failed_parts':len(failed),'failed_pairs':13,'schema_recovered_tool_failures':len(schema_recoveries),'output':str(OUT)},indent=2))
