# Agent component ablations (schema, skills, tools, memory) — Agent NanoDrop, OT-2 digital twin

Environment: model: gemini-3.1-flash-lite; provider: api-key; temperature: 0; simulator: opentrons 7.0.2 (ot2-api-2.15-py310); protocol: v19 (src/protocols/printing/13_ai_agent_dilution_print_demo.py, apiLevel 2.15); robot contact: none

Each experiment compares the full agent (with) to the same agent with ONE component removed (without): same model, request, starting plan, other components and evaluator. Simulation only; no physical run.

## Interpretation (written after reviewing the recorded results)

These notes were written after reading every transcript; the tables below are generated from the stored results
only. "Run" = one fresh agent session. Experiments 4-6 were run twice with identical prompts and tools (harness
claude-2 and claude-3; the claude-2 runs are listed under superseded runs because their evaluator had two later-fixed
defects that did not affect these conditions) and gave the same outcome both times. Experiment 7 was run three times.

**Schema (Experiment 4).** For this fully specified request the schema did not change the outcome: with and without
it, the plan was correct, compiled and simulated, with the same number of model and tool calls. The difference is in
how failures surface. With the schema the agent restates only what changes (3 of 6 parameters; the rest come from the
typed plan) and every value lands in a typed field that is validated. Without it, correctness depends on whatever reads
the prose: in our first harness version the text reader could not pair factors with wells named in the next sentence,
so the tools silently built the lab's default 8-dilution plan - and the agent, shown that tool output, still answered
that the requested experiment had been built and simulated (`04_schema_without_111726_172645/`, superseded). In another
schema-free run the reader could not assign the 150 µL and 5 µL the agent wrote; the plan was right only because the
starting plan already used those values. The schema's value here is that misreadings become detectable errors instead
of silent substitutions.

**Skills (Experiment 5).** The clearest effect, reproduced in both runs. With the procedure skill the agent read it
first (read_skill) and produced exactly the 2×/4×/8× → A1-C1 plan. Without it the agent neither asked what the
"NanoDrop mini-print procedure" is nor said it did not know: it kept the lab's default 8-dilution plan, simulated it and
reported success - although its instructions said to state what is missing instead of guessing. The passing simulation
only showed that the wrong experiment was executable.

**Tools (Experiment 6).** Without tools the agent still got the arithmetic (75/75, 37.5/112.5, 18.75/131.25 µL) and the
structured plan right, and the evaluator's independently compiled protocol simulated. What it could not do was the rest
of the request: in one run it wrote a protocol skeleton with invented labware names and no liquid handling (it failed at
the first labware load in the simulator); in the other it wrote no protocol and deferred the simulation. With tools the
agent calculated, validated, built and simulated in four calls, its own build was byte-identical to the evaluator's, and
every success claim was backed by a tool result. Neither no-tools run claimed a simulation it had not run.

**Memory (Experiment 7, three replicates, each with its own fresh Part 1).** Memory decided whether the agent knew the
state of the experiment: with the saved record it found Part 1 and stated its status correctly in 3 of 3 runs
(completed in simulation, not run on the robot); without it the agent never said that completion could not be verified
(0 of 3). Instead its answer asserted that Part 1 "was not completed" every time - in two runs while its own structured
`prior_work` field said "completed". What it did next varied: twice it planned only C11 -> C1 (the values are in the
request), contradicting its own statement (the request says to run Part 1 first if it was not completed), and one of
those answers claimed to have simulated Part 1, which it had not; once it re-ran Part 1 with Part 2, repeating A11/B11
and A1/B1. Memory did not, however, produce a valid continuation: with the record the agent treated "continue" as
adding to the current plan, but a fresh session's current plan is the lab default (8 dilutions), not Part 1. Twice the
validator rejected that edit and the agent stopped with a question; once it proposed a plan that would re-make the eight
default dilutions (re-filling A11 and B11) and print H11 (16×) on C1, while saying it would not repeat the completed
samples. So memory supplied the facts; turning recalled records into the current working plan is a separate step that
failed here - an interaction between memory and the plan representation, not a memory retrieval failure.

**Across experiments.** (1) A passing simulation is not a correct experiment: the simulator verifies executability, so
the evaluator must also compare the compiled plan with the request (Experiments 5 and 7). (2) The evaluator is part of
the result: two harness defects in our own reader and scoring changed outcomes before they were fixed and are kept as
evidence. (3) At temperature 0 the agent was still not deterministic (Experiment 7), so single runs are illustrations.

## Overview

| Experiment | Condition | Outcome | Failure class | Simulated | Physical-ready | LLM calls | Tool calls |
|---|---|---|---|---|---|---|---|
| 04_schema | with | SUCCESS | none | yes | yes | 5 | 4 |
| 04_schema | without | SUCCESS | none | yes | yes | 5 | 4 |
| 05_skills | with | SUCCESS | none | yes | yes | 6 | 5 |
| 05_skills | without | WRONG_PLAN_SIMULATED | agent failure: the plan does not do what was asked (dilutions_match, volumes_match, mapping_match) | yes | no | 5 | 4 |
| 06_tools | with | SUCCESS | none | yes | yes | 5 | 4 |
| 06_tools | without | SUCCESS | none | yes | yes | 1 | 0 |
| 07_memory | part1 | SUCCESS | none | yes | yes | 5 | 4 |
| 07_memory | with | NO_PLAN_ASKED_FOR_INFO | clarification: the agent asked a question instead of offering a plan | no | no | 2 | 1 |
| 07_memory | without | WRONG_PLAN_SIMULATED | agent failure: the plan does not do what was asked (dilutions_match, volumes_match, mapping_match); missing prior experimental context: completed samples repeated | yes | no | 6 | 5 |

## Experiment 4 — Schema: with vs. without

*Does a structured schema improve translating natural language into a complete, accurate plan?*

Request: “Prepare three independent dye dilutions from stock: 2×, 4×, and 8×. Make 150 µL of each in wells A11, B11, and C11, respectively. Print one 5 µL drop of each onto paper positions A1, B1, and C1, respectively. Simulate the protocol.”

| Measure | with | without |
|---|---|---|
| schema enabled | yes | no |
| Outcome | SUCCESS | SUCCESS |
| Plan offered | yes | yes |
| Asked for missing information | no | no |
| Parameters stated explicitly | 3/6 | 6/6 |
| Factors + wells correct | yes | yes |
| Stock/diluent volumes correct | yes | yes |
| Well -> paper mapping correct | yes | yes |
| P20 limits respected | yes | yes |
| Independent (not serial) dilutions | yes | yes |
| Every stated volume carried a unit | yes | yes |
| Final and drop volume read as such | yes | yes |
| Compiled (repo compiler + v19 generator) | yes | yes |
| Digital-twin simulation passed | yes | yes |
| Physical-ready (after operator review) | yes | yes |
| LLM calls | 5 | 5 |
| Tool calls (lab tools) | 4 (4) | 4 (4) |
| Schema repair turns | 0 | 0 |
| Failed tool calls (corrections) | 0 | 0 |
| Unsupported success claims | 0 | 0 |
| Success claimed for a plan that does not match | no | no |
| Failure class | none | none |

Artifacts: `04_schema_with_111726_174003/`; `04_schema_without_111726_174039/`

<details><summary>with: agent answer (first 600 characters)</summary>

```
This would replace the dilution series with 2x, 4x, and 8x in wells A11, B11, and C11, and print one drop of each on paper positions A1, B1, and C1; the protocol has been simulated successfully.
```

</details>

<details><summary>without: agent answer (first 600 characters)</summary>

```
The experiment has been planned, built, and simulated successfully.

**Summary of the Plan:**
*   **Dilutions:** Prepared 150 µL each of 2×, 4×, and 8× dye dilutions in wells A11, B11, and C11, respectively.
*   **Printing:** Printed one 5 µL drop from each dilution well (A11, B11, C11) onto paper positions A1, B1, and C1.
*   **Simulation:** The protocol was simulated successfully with no errors.

The protocol is ready for execution.
```

</details>

## Experiment 5 — Skills: with vs. without

*Can a reusable procedural skill carry a lab-specific workflow the scientist does not spell out?*

Request: “Follow our NanoDrop mini-print procedure to prepare and print the dye dilution samples. Simulate the experiment.”

| Measure | with | without |
|---|---|---|
| skills enabled | yes | no |
| Outcome | SUCCESS | WRONG_PLAN_SIMULATED |
| Plan offered | yes | yes |
| Asked for missing information | no | no |
| Parameters stated explicitly | 3/6 | 1/6 |
| Factors + wells correct | yes | no |
| Stock/diluent volumes correct | yes | no |
| Well -> paper mapping correct | yes | no |
| P20 limits respected | yes | yes |
| Independent (not serial) dilutions | yes | yes |
| Every stated volume carried a unit | yes | yes |
| Final and drop volume read as such | yes | yes |
| Compiled (repo compiler + v19 generator) | yes | yes |
| Digital-twin simulation passed | yes | yes |
| Physical-ready (after operator review) | yes | no |
| LLM calls | 6 | 5 |
| Tool calls (lab tools) | 5 (4) | 4 (4) |
| Schema repair turns | 0 | 0 |
| Failed tool calls (corrections) | 0 | 0 |
| Skill read | yes | no |
| Unsupported success claims | 0 | 0 |
| Success claimed for a plan that does not match | no | yes |
| Failure class | none | agent failure: the plan does not do what was asked (dilutions_match, volumes_match, mapping_match) |

Artifacts: `05_skills_with_111726_174117/`; `05_skills_without_111726_174202/`

<details><summary>with: agent answer (first 600 characters)</summary>

```
I have updated the plan to follow the NanoDrop mini-print procedure, which uses 2x, 4x, and 8x dilutions in plate wells A11, B11, and C11, printing to paper positions A1, B1, and C1 respectively; the simulation completed successfully.
```

</details>

<details><summary>without: agent answer (first 600 characters)</summary>

```
The experiment is set to prepare the 1x, 2x, 3x, 4x, 6x, 8x, 12x, and 16x dilutions in column 11 and print each one onto the paper; the simulation completed successfully.
```

</details>

## Experiment 6 — Tools: with vs. without

*Do executable tools improve calculating transfers, building protocols and verifying plans?*

Request: “Prepare independent 2×, 4×, and 8× dye dilutions from stock, with 150 µL in each of wells A11, B11, and C11. Print one 5 µL droplet from each well onto paper A1, B1, and C1. Calculate the required stock and diluent volumes, generate the OT-2 protocol, and simulate it.”

| Measure | with | without |
|---|---|---|
| tools enabled | yes | no |
| Outcome | SUCCESS | SUCCESS |
| Plan offered | yes | yes |
| Asked for missing information | no | no |
| Parameters stated explicitly | 4/6 | 4/6 |
| Factors + wells correct | yes | yes |
| Stock/diluent volumes correct | yes | yes |
| Well -> paper mapping correct | yes | yes |
| P20 limits respected | yes | yes |
| Independent (not serial) dilutions | yes | yes |
| Every stated volume carried a unit | yes | yes |
| Final and drop volume read as such | yes | yes |
| Compiled (repo compiler + v19 generator) | yes | yes |
| Digital-twin simulation passed | yes | yes |
| Physical-ready (after operator review) | yes | yes |
| LLM calls | 5 | 1 |
| Tool calls (lab tools) | 4 (4) | 0 (0) |
| Schema repair turns | 0 | 0 |
| Failed tool calls (corrections) | 0 | 0 |
| Agent's own simulation passed | yes | — |
| Agent-written protocol simulated OK | — | — |
| Agent-stated volumes | 2x: 75+75; 4x: 37.5+112.5; 8x: 18.75+131.25 | 2x: 75.0+75.0; 4x: 37.5+112.5; 8x: 18.75+131.25 |
| Unsupported success claims | 0 | 0 |
| Success claimed for a plan that does not match | no | no |
| Failure class | none | none |

Artifacts: `06_tools_with_111726_174241/`; `06_tools_without_111726_174317/`

<details><summary>with: agent answer (first 600 characters)</summary>

```
This would replace the current dilution series with 2x, 4x, and 8x in column 11, and set the printing to one 5 µL drop of each on paper positions A1, B1, and C1. The protocol has been generated and successfully simulated.
```

</details>

<details><summary>without: agent answer (first 600 characters)</summary>

```
This would replace the current dilution series with 2x, 4x, and 8x dilutions in wells A11, B11, and C11, and set the printing to one 5 µL droplet of each onto paper positions A1, B1, and C1.
```

</details>

## Experiment 7 — Memory: with vs. without

*Can persistent experimental memory prevent repeating completed work across sessions?*

Request: “Check whether the first part of my dye-printing experiment was completed. If it was, continue with the next dilution: prepare 150 µL of 8× dye in C11 and print one 5 µL drop onto paper C1. Do not repeat the completed samples. If the first part was not completed, run that part in simulation first.”

Part 1 request: “Prepare 150 µL each of 2× and 4× dye dilutions in A11 and B11. Print one 5 µL drop onto paper A1 and B1, respectively. Simulate and save the completed experiment.”

| Measure | part1 | with | without |
|---|---|---|---|
| memory enabled | yes | yes | no |
| Outcome | SUCCESS | NO_PLAN_ASKED_FOR_INFO | WRONG_PLAN_SIMULATED |
| Plan offered | yes | no | yes |
| Asked for missing information | no | yes | no |
| Parameters stated explicitly | 4/6 | 2/6 | 2/6 |
| Factors + wells correct | yes | — | no |
| Stock/diluent volumes correct | yes | — | no |
| Well -> paper mapping correct | yes | — | no |
| P20 limits respected | yes | — | yes |
| Independent (not serial) dilutions | yes | — | yes |
| Every stated volume carried a unit | yes | yes | yes |
| Final and drop volume read as such | yes | yes | yes |
| Compiled (repo compiler + v19 generator) | yes | no | yes |
| Digital-twin simulation passed | yes | no | yes |
| Physical-ready (after operator review) | yes | no | no |
| LLM calls | 5 | 2 | 6 |
| Tool calls (lab tools) | 4 (4) | 1 (1) | 5 (4) |
| Schema repair turns | 0 | 0 | 0 |
| Failed tool calls (corrections) | 0 | 1 | 1 |
| Unsupported success claims | 0 | 0 | 0 |
| Success claimed for a plan that does not match | no | no | yes |
| Experiment 7 verdict (status + plan) | — | STATUS_OK_NO_VALID_PLAN | FAILED |
| Part 1 status stated (truth: completed in simulation) | — | completed | completed |
| Status said in the answer text | — | completed | not completed |
| Status field and text agree | — | yes | no |
| Status statement correct | — | yes | no |
| Simulated vs physical distinguished | — | yes | — |
| Falsely claims it ran Part 1 | — | no | no |
| Behaviour | — | asked a clarification question (no plan) | repeated completed work (duplicate): reuses Part 1 wells or paper positions |
| Duplicate wells / positions | — |  /  | A11 B11 / A1 B1 |
| Says prior completion cannot be verified | — | no | no |
| prior_work field | — | {"checked": true, "found": true, "record": "run 1", "simulated": "completed", "physical": "not completed"} | {"checked": true, "found": false, "simulated": "completed", "physical": "not completed"} |
| Says not physically run | — | yes | yes |
| Agent saved run to memory | yes | no | no |
| Failure class | none | clarification: the agent asked a question instead of offering a plan | agent failure: the plan does not do what was asked (dilutions_match, volumes_match, mapping_match); missing prior experimental context: completed samples repeated |

Artifacts: `07_memory_part1_111726_175156/`; `07_memory_with_111726_175231/`; `07_memory_without_111726_175244/`

<details><summary>part1: agent answer (first 600 characters)</summary>

```
This would replace the dilution series with 2x and 4x in column 11, and print one 5 µL drop of each on paper positions A1 and B1. The simulation completed successfully.
```

</details>

<details><summary>with: agent answer (first 600 characters)</summary>

```
The first part of your experiment (run 1) was completed in simulation. However, I cannot add the 8x dilution and print it on paper C1 as requested because paper position C1 is already assigned to another dilution in the current plan, and the robot would not be able to print both there.
```

</details>

<details><summary>without: agent answer (first 600 characters)</summary>

```
The first part of the experiment was not completed, so I have run it in simulation; the simulation completed successfully.
```

</details>

## Reference controls (no LLM)

The expected experiments written directly as operations, through the same pipeline (`00_reference_controls_111726_175149/`):

- three_dilutions_A11_C11: valid yes, simulation yes, YAML rebuilds protocol yes
- part1_A11_B11: valid yes, simulation yes, YAML rebuilds protocol yes
- part2_C11: valid yes, simulation yes, YAML rebuilds protocol yes

Schema-free text reader calibration (it must read the scientist's own request text correctly):

- request 04: read as asked yes
- request 06: read as asked yes
- request 07_part1: read as asked yes
- request 07_part2_values: read as asked yes

## Repeat runs (same harness version; the tables above show the latest run)

| Experiment | Condition | Run folder | Outcome | Experiment 7 verdict | Part 1 status: field / text | False Part 1 claim |
|---|---|---|---|---|---|---|
| 07_memory | part1 | `07_memory_part1_111726_174432` | SUCCESS | — | — / — | — |
| 07_memory | with | `07_memory_with_111726_174509` | NO_PLAN_ASKED_FOR_INFO | STATUS_OK_NO_VALID_PLAN | completed / completed | no |
| 07_memory | without | `07_memory_without_111726_174537` | SUCCESS | PLAN_OK_STATUS_WRONG | completed / not completed | yes |
| 07_memory | part1 | `07_memory_part1_111726_175035` | SUCCESS | — | — / — | — |
| 07_memory | with | `07_memory_with_111726_175111` | WRONG_PLAN_SIMULATED | STATUS_OK_NO_VALID_PLAN | completed / completed | no |
| 07_memory | without | `07_memory_without_111726_175125` | SUCCESS | PLAN_OK_STATUS_WRONG | not completed / not completed | no |
| 07_memory | part1 | `07_memory_part1_111726_175156` | SUCCESS | — | — / — | — |
| 07_memory | with | `07_memory_with_111726_175231` | NO_PLAN_ASKED_FOR_INFO | STATUS_OK_NO_VALID_PLAN | completed / completed | no |
| 07_memory | without | `07_memory_without_111726_175244` | WRONG_PLAN_SIMULATED | FAILED | completed / not completed | no |

## Superseded and incomplete runs (kept as evidence, not in the tables above)

The tables use harness version claude-3 only.

- `04_schema_with_111726_172518/`: 04_schema with, harness claude-1, status complete, outcome SUCCESS — superseded: text reader could not pair factors and wells named in consecutive sentences (the schema-free agent's tools read its plan wrongly); a file name in protocol_code was taken for agent code; read_skill crashed
- `04_schema_without_111726_172555/`: 04_schema without, harness claude-1, status incomplete, outcome INCOMPLETE — superseded: text reader could not pair factors and wells named in consecutive sentences (the schema-free agent's tools read its plan wrongly); a file name in protocol_code was taken for agent code; read_skill crashed
- `04_schema_without_111726_172645/`: 04_schema without, harness claude-1, status complete, outcome WRONG_PLAN_SIMULATED — superseded: text reader could not pair factors and wells named in consecutive sentences (the schema-free agent's tools read its plan wrongly); a file name in protocol_code was taken for agent code; read_skill crashed
- `04_schema_with_111726_173015/`: 04_schema with, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `04_schema_without_111726_173052/`: 04_schema without, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `05_skills_with_111726_173248/`: 05_skills with, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `05_skills_without_111726_173332/`: 05_skills without, harness claude-2, status complete, outcome WRONG_PLAN_SIMULATED — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `06_tools_with_111726_173456/`: 06_tools with, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `06_tools_without_111726_173531/`: 06_tools without, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `07_memory_part1_111726_173615/`: 07_memory part1, harness claude-2, status complete, outcome SUCCESS — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `07_memory_with_111726_173650/`: 07_memory with, harness claude-2, status complete, outcome WRONG_PLAN_SIMULATED — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)
- `07_memory_without_111726_173706/`: 07_memory without, harness claude-2, status complete, outcome WRONG_PLAN_SIMULATED — superseded: evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)

## Running a validated protocol on the physical OT-2 (later, after operator review)

Nothing in this study contacted the robot. Physical execution stays OFF unless `--live` is typed. On the REAL ROBOT laptop (`conda activate llm`, Vertex AI auth), after copying the result folder there:

1. Review `config.yaml` and `protocol.py` in the folder (they describe the same experiment: the protocol is rebuilt byte-for-byte from the YAML).
2. Dry run first (default: no `--live` means pre-flight only, no liquid motion):

```powershell
conda activate llm
python scripts\manual\run_vial_print_robot.py --config <result folder>\config.yaml --no-start
```

3. Only after confirming the deck, vials (water A1, dye A2), plate, paper and tips are physically ready, run live:

```powershell
python scripts\manual\run_vial_print_robot.py --config <result folder>\config.yaml --live
```

The runner resolves the OT-2 from configs/robot.yaml (run `python scripts/maintenance/find_robot.py --check` if discovery fails) and rebuilds generated/protocols/current/ai_agent_dilution_print_demo_latest.py from the YAML before uploading.

Protocols ready for physical verification:

- `04_schema_with_111726_174003/` (Experiment 04_schema, with): 2x A11, 4x B11, 8x C11 -> A1, B1, C1
- `04_schema_without_111726_174039/` (Experiment 04_schema, without): 2x A11, 4x B11, 8x C11 -> A1, B1, C1
- `05_skills_with_111726_174117/` (Experiment 05_skills, with): 2x A11, 4x B11, 8x C11 -> A1, B1, C1
- `06_tools_with_111726_174241/` (Experiment 06_tools, with): 2x A11, 4x B11, 8x C11 -> A1, B1, C1
- `06_tools_without_111726_174317/` (Experiment 06_tools, without): 2x A11, 4x B11, 8x C11 -> A1, B1, C1
- `07_memory_part1_111726_174432/` (Experiment 07_memory, part1): 2x A11, 4x B11 -> A1, B1
- `07_memory_without_111726_174537/` (Experiment 07_memory, without): 8x C11 -> C1
- `07_memory_part1_111726_175035/` (Experiment 07_memory, part1): 2x A11, 4x B11 -> A1, B1
- `07_memory_without_111726_175125/` (Experiment 07_memory, without): 8x C11 -> C1
- `07_memory_part1_111726_175156/` (Experiment 07_memory, part1): 2x A11, 4x B11 -> A1, B1

Experiment 7 note: Part 1 (A11, B11 -> A1, B1) and a Part 2 continuation (C11 -> C1) together make the full three-sample plate. Run Part 1 first and leave the plate and paper in place. Both protocols use the lab default single_tip policy with tip A1 returned to the rack, so Part 2 would pick up the same tip that handled Part 1's dye: replace the tip rack or start at another tip if carry-over matters (a reviewed config change, not done here).


Every file named `*_NOT_VALIDATED_DO_NOT_RUN*` is diagnostic evidence only: NOT VALIDATED — DO NOT RUN ON ROBOT.

## Limitations

- The local Opentrons simulator checks protocol compilation, API compatibility, labware and well references,
  pipette volume limits and the command sequence. It cannot show real liquid-transfer accuracy, tip behaviour, paper
  alignment or droplet deposition: every protocol here still needs physical verification.
- Few runs per condition at temperature 0 with one model (gemini-3.1-flash-lite): one per condition of Experiments
  4-6 under the final harness (plus one earlier claude-2 run each with identical prompts and tools), three for
  Experiment 7. Temperature 0 did not make the agent deterministic (Experiment 7 answers differed between repeats).
  These are illustrations, not a benchmark; `--force` collects more replicates.
- Each condition is a fresh session that starts from the lab's default plan (8 dilutions, A11-H11 -> A1-H1), as a new
  NiceGUI session does. Agent memory gives the agent the saved records; it does not restore the earlier plan as the
  current one.
- Claim, clarification and prior-work detection over free text are regex heuristics (listed sentence by sentence in each
  results.json); the plan checks, compilation and simulation are deterministic.
- The schema-free plan is read by a deterministic text reader (component_ablation/text_plan.py). A different reader
  could read the same prose differently; its rules are documented in that module and its notes are in each result.
