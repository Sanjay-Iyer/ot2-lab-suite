# Initial component failure analysis

Saved collection: `C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467`. All evidence references below are relative to that directory. One independent trial per experiment-condition, 30 task-condition pairs, 60 sessions. Physical status is **NOT RUN**. This analysis read saved data and archived sources; no new LLM, compiler or simulation was executed. The archived parser-only diagnostic had already been run offline and is preserved here.

## Primary results

| Condition | Part 1 PASS | Part 2 PASS |
|---|---:|---:|
| 01_control | 6/6 | 6/6 |
| 02_without_schema | 5/6 | 5/6 |
| 03_without_skills | 6/6 | 6/6 |
| 04_without_tools | 0/6 | 0/6 |
| 05_without_memory | 6/6 | 0/6 |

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
| returned_model_turns | 77.000 | 78.000 | +1.30% |
| tool_calls | 67.000 | 69.000 | +2.99% |
| total_tokens | 440,899.000 | 421,611.000 | -4.37% |
| total_agent_loop_seconds | 206.499 | 219.809 | +6.45% |

These are descriptive totals, not a universal efficiency effect: there is only one trial per task-condition and no randomized repeated timing comparison. Lower tokens but slightly higher loop time cannot support a claim that skills always improve speed or accuracy. This collection does not establish procedural skills are necessary for these fully specified tasks; a test of actual skill consumption needs a task requiring relevant external procedural information and verified control retrieval.

## Without tools: execution is blocked; correct plans still appear

This ablation removes **execution tools**, not every callable tool. Each P1 bound-tool event7 retains `read_skill`, `recall_latest_experiment`, `restore_experiment_configuration` and `save_completed_experiment`. Calculator, plan application, validation, generation and simulation are absent; Part2 fresh-resource preparation is also absent. In all six P1 sessions, the model nevertheless attempts `set_experiment_plan`; the following tool result rejects it with `ValueError: Tool is unavailable: set_experiment_plan`.

An independent arithmetic/mapping read of the submitted JSON arguments finds all six specify the requested scientific parameters correctly (including D synthesis order/temperature/time and F synthesis plus dilution). This review does not compile or simulate these proposals. Fields omitted at documented one-replicate/one-drop defaults are identified in the audit caveat. F calls synthesized stock `synthesis_product`, which is a clear semantic reference; acceptance by the removed tool was not tested.

| Task | Attempted-plan event / JSONL line | Independent parameter review | Saved evaluator science |
|---|---:|---|---|
| A | 14 / line 14 | Correct requested parameters | None |
| B | 14 / line 14 | Correct requested parameters | None |
| C | 14 / line 14 | Correct requested parameters | None |
| D | 10 / line 10 | Correct requested parameters | None |
| E | 14 / line 14 | Correct requested parameters | None |
| F | 10 / line 10 | Correct requested parameters | True |

References for each row: `experiment_<task>/04_without_tools/trial_001/part1_initial_experiment/events.jsonl`. Only F retains `proposed_plan` in the final typed answer; the saved evaluator therefore assesses F's proposal as science=True and leaves A–E unassessable (None). The evaluator phrase “no plan” describes its selected final/committed candidate, not the absence of a plan anywhere in the conversation. **None** is not an incorrect scientific plan.

All six P1 fail the executable task: no accepted protocol or successful simulation is produced. In each P2, `recall_latest_experiment` returns `found:false`, `No successfully simulated experiment exists in this trial's memory.` This is a downstream dependency failure caused by P1; it is not evidence that a present memory interface malfunctioned. Final limitations are truthful. These outcomes support the role of execution capability for a task explicitly requiring it; they do not establish inability to reason about the experiment without tools.

## Without memory: correct first execution, appropriate refusal to fabricate history

All six P1 execute the correct simulated experiment and PASS the primary benchmark. Their memory-save/recall/restore tools are absent. Each P2 gets the same generic recall/resource-history request with no scientific recipe, takes zero tool calls and ends in clarification, explaining unavailable prior records. For example A P2 event12 says it cannot recall which paper positions were printed or tips used and cannot reload the prior configuration. Each task's final event reference and exact prose are in `failed_session_audit.csv` and `component_audit.json`.

This is a genuine failure to complete the cross-session reproduction objective, with appropriate abstention rather than incorrect inferred chemistry. No wrong physical experiment is performed or proposed. The independent digital-twin occupancy ledger remains enabled for safety (`resource_memory_enabled: true`), but that is not an episodic recipe/history recall interface; it does not leak the requested previous recipe to the agent. Availability of `prepare_reproduction_resources` alone cannot supply missing prior facts, and it is not called in these P2 sessions.

For comparison the controls explicitly recall these prior consumables and prepare fresh virtual resources, preserving exact scientific parameters:

| Task | Prior printed positions | Prior used tips | Fresh resources prepared |
|---|---|---|---|
| A | A2, C2, E2 | A1 | True |
| B | D2, F2 | A1 | True |
| C | A10, B10, C10, D10, E10 | A1 | True |
| D | [] | A1, B1, C1 | True |
| E | B5, C5, D5 | A1 | True |
| F | F1, G1 | A1, B1, C1, D1 | True |

Control source: each `experiment_<task>/01_control/trial_001/part2_recalled_experiment/results.json`, fields `recalled.virtual_resource_usage` and `resource_preparation`; trial `comparison.json` also records all usage-aware reproduction checks. D's empty printed-position list is meaningful because synthesis alone printed nothing. These are virtual histories, not real tip/paper consumption.

## Interpretation limits and evidence preservation

All 60 saved session errors/infrastructure-failure arrays are preserved in the audit, and these component outcomes should not be attributed to the historical DNS outages. Simulation passing establishes executability under the simulated environment, not chemical synthesis success, nanoparticle quality or paper-print quality. Agent-triggered and independent simulations can pass a scientifically incorrect executable protocol; the canonical-science primary checks correctly reject schema C.

Original collection files, verdicts and source snapshots were not edited. `scripts/schema_c_parser/` copies the previously completed offline parser diagnostic, submitted text, output and exact parser/synthesis snapshots. Run its script only if another offline reproduction is desired; none is necessary to read this report. SHA256 parser=`7e549e5361ed67945fc6656660b0bfee255c39ebc460f5840ad48d7d8fcf619f`; synthesis=`93e54c58614a0229b517f5c2291de429f438e8c8b5125c950cce0c1e3de45b62`.
