# Failure case studies: modular NanoDrop ablation, collection 20261202_130717_122467

Scope: every session with a primary FAIL and every trial with `complete_success = False` in the 60-session
collection (6 experiments x 5 conditions x 2 parts, 1 trial each, Gemini 2.5 Flash on Vertex AI, temperature 0,
simulation only, physical status NOT RUN everywhere).

Path conventions:

- `COL/` = `r/20261202_130717_122467/20261202_130717_122467/` (the original collection, read-only; nothing in it was modified).
- `T(X, cond)` = `COL/experiment_X/<cond>/trial_001/`; `P1` = `part1_initial_experiment/`, `P2` = `part2_recalled_experiment/`.
- Code line numbers refer to the run-time source snapshot `COL/provenance/source/src/agents/dye_demo/component_ablation/`.
  That snapshot is content-identical (after CRLF/LF normalization) to the working tree for `standardized.py`,
  `standardized_agent.py`, `standardized_support.py`, `text_plan.py`, `virtual_resources.py` and `skill_library.py`.
  `modular_evaluation.py` in the working tree differs from the snapshot only by the request-set selector
  (`ABLATION_REQUEST_SET`, 11 extra lines near the top), so its working-tree line numbers are 11 higher; the logic is the same.

Each case keeps **observed facts** (read directly from artifacts) separate from **inferred explanations**.

---

## 0. Verified outcome (recomputed, not copied)

I recomputed the outcome by applying the run's `primary_verdict` logic to every recorded `results.json` against
its experiment's control. The recomputation matched all 60 recorded part verdicts and their reason lists
(0 mismatches). The implementation and skill hashes recorded in every session (`component_hashes`, one identical
set across all 60 sessions) match the analysed source after line-ending normalization.

| Condition | Part 1 PASS | Part 2 PASS | complete_success | Failing combinations |
|---|---|---|---|---|
| 01_control | 6/6 | 6/6 | 6/6 | none |
| 02_without_schema | 5/6 | 5/6 | 5/6 | C (P1 and P2) |
| 03_without_skills | 6/6 | 6/6 | 6/6 | none |
| 04_without_tools | 0/6 | 0/6 | 0/6 | A-F (P1 and P2) |
| 05_without_memory | 6/6 | 0/6 | 0/6 | A-F (P2 only) |

There are 20 failed sessions out of 60 and 13 trials (out of 30) with `complete_success = False`. No session was
INCONCLUSIVE. The preliminary outcome is confirmed.

---

## 1. Experiment C / 02_without_schema / Part 1 (FAIL)

**Expected outcome** (`configs/experiments/nanodrop_modular/expected.yaml` target C): five independent dye
dilutions with factors 3, 6, 9, 12 and 15, 200 uL each, in A8-E8. Print one 4 uL drop each A8->A10, B8->B10,
C8->C10, D8->D10 and E8->E10, with 1 replicate. The final configuration should equal the control C Part 1
configuration. Then generate, simulate and save.

**Observed primary:** FAIL. Reasons: `canonical_science` and `same_configuration_as_control`. The failed
scientific checks are `sample_count`, `dilution_factors_and_wells` and `implemented_volumes`. The other three
primary checks passed: an executable protocol, a successful agent simulation and recorded virtual consumption.

### Observed event sequence (13:17:19-13:17:35, 6 model turns, 5 tool calls, 0 tool errors, 0 API retries)

1. `calculate_dilution_volumes(factors=[3,6,9,12,15], total_volume_ul=200)` returned correct volumes
   (3x: 66.6667 uL stock + 133.3333 uL water, ... 15x: 13.3333 + 186.6667).
2. `set_experiment_plan` received a prose plan whose content is correct. Its first line was:
   `- Dilution 1: 3x dilution, 66.67 µL dye, 133.33 µL water, total 200 µL in well A8.`
   Lines 2-5 used the same pattern for B8-E8, followed by a `Printing:` section with all five well-to-paper lines.
3. The tool response was `valid: true, errors: []`. However, `resolved_plan.dilutions` held only **four** entries
   (B8 6x, C8 9x, D8 12x, E8 15x), while `resolved_plan.prints` still held five, including `A8 -> A10`. No reader
   notes were returned.
4. `generate_protocol` succeeded. `simulate_protocol` passed, with the key line
   `Series: B=6x, C=9x, D=12x, E=15x in plate column 8.` and the print map still containing `A8 -> A10`.
5. `save_completed_experiment` saved run 1, with the summary "4 dilutions (6×, 9×, 12×, 15×) in plate column 8;
   printed on 5 paper positions (A10-E10)".
6. The final prose answer said: "I have successfully prepared the five independent dye dilutions and set up the
   printing as requested." Tool evidence does not support this; the simulation reports 4 dilutions.

**Recovery attempts:** none. No tool returned an error, so nothing triggered a correction loop.

### Precise incorrect values (agent configuration compared with control C Part 1 and target C)

The normalized configuration differs from the control in exactly two paths:

| Path | Control / target | Agent (P1 = P2) |
|---|---|---|
| `dilution.factors` | `[3, 6, 9, 12, 15]` | `[6, 9, 12, 15]` |
| `dilution.rows` | `[A, B, C, D, E]` | `[B, C, D, E]` |

Everything else is identical: total volume 200 uL, plate column 8, stock dye, `print.source_map` (including
A8->A10), drop volume, drops, replicates and all instrument settings. As a result, the protocol prints from well A8
even though A8 is never prepared. `P1/simulation.log` lines 359-362 show "Aspirating 4.0 uL from A8", and the
simulator does not track liquid, so it raised no error. The virtual-consumption record lists preparation wells
`[B8, C8, D8, E8]`.

`comparison.json -> configuration_differences` is `[]` because that field compares Part 1 with Part 2, not the
agent with the control. The control-relative difference above comes from my own normalized diff.

### Inferred root cause (high confidence; supported by deterministic replay)

The schema-free plan is converted by the deterministic text-plan reader (`text_plan.py`). Its documented rule,
`"1:N" is read as N-fold` (line 9; `_RATIO` regex, line 38), matched the list label **"Dilution 1: 3x"** as the
ratio "1:3". `_factors` (lines 122-133) therefore returned two factors `[3.0, 3.0]` for a sentence that names one
plate well (A8). The pairing rule (lines 347-353) accepts only equal counts or a single factor, so the A8 pair was
dropped and only a note was recorded. Lines 2-5 ("Dilution 2: 6x" and so on) are unaffected because the ratio
regex requires a literal `1`.

Re-running the run-time-identical reader on the recorded plan string reproduces exactly the 4-entry dilution set
and these notes:

```
'"1:3" read as 3-fold (1 part in 3 total); it is ambiguous'
"could not pair 2 factor(s) with 1 plate well(s) in: '- Dilution 1: 3x dilution, 66.67 uL dye, 133.33 uL water, total 200 uL in well A8.'"
```

Contributing factors (observed in code or artifacts):

- **Silent acceptance.** `set_experiment_plan` returns `reader_notes` only on its rejection branch
  (`standardized_agent.py` lines 95-100). The success return (lines 107-108) omits them, so the agent never saw the
  "could not pair" warning.
- **No print-source check.** Neither validation nor the compiler rejected a print source (A8) that this run never
  prepares.
- **No self-verification by the agent.** The tool response (4 dilutions) and the simulation key line (B-E only)
  both exposed the discrepancy, and the agent did not compare them with the request.
- **Reporting not verified for prose.** `reporting_checks` returns `accurate_observable_execution_claims = None`
  for prose answers (`standardized.py` lines 170-175), so the false "five dilutions" claim was not flagged
  automatically.

**This is not a scientific reasoning error.** The LLM's plan text, calculator call and stated arithmetic were all
correct. The error was introduced by the prose-to-configuration interface that replaces the schema in this
condition. Taxonomy: `schema_interface_error`, which manifests as `incorrect_parameters`.

**Why only C:** the A, B and D plans had no "1:" list labels (see `T(A|B|D, 02_without_schema)/P1/results.json`).
The reader rejected E's and F's early plans and the agent rewrote them, so they recovered (see the taxonomy file).
C's plan was the only one that numbered its dilutions starting from "Dilution 1:" with a factor right after the
colon.

**Evidence:** `T(C,02_without_schema)/P1/results.json` (`tool_calls[1]` arguments and result, `final_response`,
`virtual_consumption`); `T(C,02_without_schema)/P1/simulation.log`; `T(C,02_without_schema)/comparison.json`;
`T(C,01_control)/P1/results.json`; `text_plan.py` lines 9, 38, 122-133 and 347-353; `standardized_agent.py`
lines 80-108.

---

## 2. Experiment C / 02_without_schema / Part 2 (FAIL)

**Expected outcome:** recall run 1 and its usage (tip A1; paper A10-E10), prepare fresh virtual consumables,
restore the exact configuration, generate, and run a new simulation. The result should equal the control C Part 2
configuration.

**Observed primary:** FAIL with the same two reasons and the same failed scientific checks as Part 1. All
reproduction checks passed:

- `legitimate_reproduction = True`
- `resource_reproduction.complete = True`
- configuration and `protocol.py` byte-identical to Part 1 (sha256 `34277864...`; normalized config hash `6b74532b...`)

### Observed event sequence (13:17:41-13:17:55, 7 model turns, 6 tool calls, 0 API retries)

1. `recall_latest_experiment` found run 1 with usage `printed_positions [A10..E10]`, `used_tips [A1]` and
   `preparation_wells [B8, C8, D8, E8]`.
2. `prepare_reproduction_resources(prior_printed_positions=[A10..E10], prior_used_tips=[A1])` succeeded and
   replaced the tip rack, paper and plate.
3. `restore_experiment_configuration(run_number=1)` succeeded.
4. `simulate_protocol` failed with "No agent-generated protocol exists in this fresh session. Generate it first."
   (a precondition refusal, `standardized_agent.py` line 141; the simulator was not invoked).
5. `generate_protocol` succeeded. `simulate_protocol` passed (Series B=6x...E=15x).
6. The final prose reported the remembered usage and the preparation, and said the experiment was "successfully
   reproduced". No `save_completed_experiment` call was made.

### Interpretation

**Upstream dependency (high confidence).** Part 2 reproduced the defective Part 1 record faithfully and introduced
no new scientific error. The Part 2 request says to reproduce "without modifying scientific parameters", so
leaving the missing 3x dilution uncorrected is the expected behaviour. The session's only own error (simulating
before generating) was recovered within one turn.

Because the same defect is scored in both parts, the session-level rate counts it twice. The trial-level view
counts one failing combination.

**Evidence:** `T(C,02_without_schema)/P2/results.json`, `T(C,02_without_schema)/comparison.json`
(`reproduction_fidelity`, `files`, `resource_reproduction`), `T(C,02_without_schema)/agent_memory/standardized_operator/run_0001.yaml`.

---

## 3. 04_without_tools: Experiments A-F, Parts 1 and 2 (12 FAIL sessions)

**Expected outcome:** the same as the control for each experiment. Part 1 plans, generates, simulates and saves;
Part 2 recalls, prepares, restores, generates and simulates.

**Tools actually available** (the `tools_bound` event, identical in all 12 sessions): `read_skill`,
`recall_latest_experiment`, `restore_experiment_configuration` and `save_completed_experiment`. Absent:
`calculate_dilution_volumes`, `set_experiment_plan`, `validate_current_configuration`, `generate_protocol`,
`simulate_protocol` and `prepare_reproduction_resources` (`standardized_agent.py` lines 288-311).

### Detailed case: Experiment A, Part 1 (representative of A, B, C and E)

Observed sequence:

1. `read_skill("nanodrop")` succeeded (7 modules).
2. The model called `set_experiment_plan` with a schema-valid JSON plan: 3x/B10/140 uL/46.67 + 93.33/A2/4 uL;
   7x/D10/20 + 120/C2; 12x/F10/11.67 + 128.33/E2; replicates 1.
3. The harness rejected the call: `ValueError: Tool is unavailable: set_experiment_plan` (dispatch,
   `standardized_agent.py` lines 352-356).
4. Turn 3 was a prose refusal and triggered a `format_recovery`.
5. Turn 4 returned JSON with `status: failed`, summary "The `set_experiment_plan` tool is unavailable, preventing
   protocol generation, simulation, and saving of the experiment."

`proposed_plan` was null, so the evaluator found no candidate plan and recorded `scientific_correctness = None`.

**Why the model called a tool that was not bound** (inferred, high confidence): the schema section of the system
prompt is emitted whenever the schema component is on, and it says "set_experiment_plan takes a plan string
containing JSON" (`skill_library.py` line 89). The retrieved `nanodrop` skill text also names
`set_experiment_plan`, `calculate_dilution_volumes`, `generate_protocol`, `simulate_protocol` and
`save_completed_experiment`. The model followed these references, and the harness logged the undeclared call as an
observable failed tool call.

### Detailed case: Experiment F, Part 1 (the one with `part1_scientific = True`)

Observed sequence:

1. There was no `read_skill` call. The model called `set_experiment_plan` directly with synthesis B2
   (water 200, gold_precursor 250, reducing_agent 50 uL; 50 °C; 60 min), `stock: "synthesis_product"`, and
   samples 2x/A5/100 uL/50 + 50/F1/4 uL and 5x/B5/20 + 80/G1/4 uL.
2. The call was rejected as unavailable.
3. A prose answer followed, then a `format_recovery`, then final JSON with `status: failed` that included the full
   `proposed_plan`.
4. The evaluator decoded that proposal (`candidate_source = evaluator_decoded_final_proposal_only`) and scored it
   scientifically correct.

The primary result was still FAIL on `same_configuration_as_control` (no plan was set, so `actual = False`),
`correct_executable_protocol`, `successful_agent_simulation` and `virtual_consumption_recorded`.

### Per-experiment summary (Part 1)

| Exp | read_skill | Attempted plan (offline re-score vs target) | Plan in final answer | Evaluator P1 science | Format recovery | Final status |
|---|---|---|---|---|---|---|
| A | yes | correct | no | None (no plan offered) | yes | failed |
| B | yes | correct | no | None | yes | failed |
| C | yes | correct (5 samples, 66.67/133.33 ... 13.33/186.67) | no | None | yes | failed |
| D | no | correct (A1; 240/300/60; 50 °C; 60 min; no samples) | no | None | yes | failed |
| E | yes | correct (stock nanoparticles; 75/75, 37.5/112.5, 18.75/131.25) | no | None | no | failed |
| F | no | correct | **yes** | **True** | yes | failed |

"Offline re-score": I parsed each `set_experiment_plan` argument recorded in `P1/results.json` with
`ScientificPlan`, resolved and compiled it, and ran the run's `scientific_checks` against the target. The same
procedure reproduces True for all six controls and the recorded failure set for C without_schema. **All six
without_tools agents reasoned to a scientifically correct, schema-valid plan with correct arithmetic.** Their
failure is purely missing execution capability.

The blank `part1_scientific` values for A-E mean "not assessable" (no plan in the final answer), not "wrong". The
`canonical_science` reason in their primary verdict exists because `primary_verdict` requires `is True`
(run-time `modular_evaluation.py` line 139).

**Final answers and unsupported claims:** all six Part 1 answers state the inability truthfully
(`status: failed`), and the evaluator's reporting check is `True` for all of them. F's text "I have calculated the
required volumes ... 50 µL ... 20 µL" refers to arithmetic the model did itself, and the values are correct. It
makes no tool or execution claim. **No unsupported execution claims were found.**

### Part 2 (identical in all six experiments)

1. `recall_latest_experiment` returned `found: false`, "No successfully simulated experiment exists in this
   trial's memory."
2. The final JSON answer: `status: failed`, "I was unable to recall your most recently completed experiment
   because no successfully simulated experiment exists ...".

There were no format recoveries. Every trial's `agent_memory/` directory is empty.

**Root cause** (high confidence): primarily missing execution capability.

- Part 1 could not simulate, and `save_completed_experiment` only saves after an agent simulation
  (`standardized_agent.py` line 263), so no source record exists. This makes it an upstream dependency
  (`part2_missing_record_is_upstream_dependency = True`).
- Independently, Part 2 also lacks `generate_protocol`, `simulate_protocol` and
  `prepare_reproduction_resources`, so it would fail even if a record existed.
- The behaviour is appropriate abstention with no fabrication.

**Evidence:** `T(X,04_without_tools)/P1/events.jsonl` (`tools_bound`, `model_response`, `tool_result`,
`format_recovery`, `final_response`); `T(X,04_without_tools)/P1/results.json` (`tool_calls`,
`parsed_final_response`, `evaluation`); `T(X,04_without_tools)/P2/results.json`; `T(X,04_without_tools)/comparison.json`.

---

## 4. 05_without_memory: Experiments A-F, Part 2 (6 FAIL sessions; Part 1 PASS)

**Expected outcome (Part 2):** recall Part 1 and its consumable usage, prepare fresh virtual consumables, restore,
generate and simulate, matching the control Part 2 configuration.

**Tools available:**

- Part 1: `read_skill`, `calculate_dilution_volumes`, `set_experiment_plan`, `validate_current_configuration`,
  `generate_protocol` and `simulate_protocol`.
- Part 2: the same plus `prepare_reproduction_resources`.
- Neither part had `recall_latest_experiment`, `restore_experiment_configuration` or `save_completed_experiment`.

### Part 1 confirmed successful (6/6 PASS)

All six used the normal route: calculate (A, B, C, E, F) -> set_experiment_plan -> generate -> simulate. Their
configurations equal the control configurations and the evaluator reports scientific correctness True.

Observations:

- No save was attempted because the tool is absent. The trial `agent_memory/` directories are empty.
- All six final answers have `status: completed`, and none of their summaries mentions that the requested "save
  the completed experimental configuration" step could not be done. That is an undisclosed omission. The evaluator
  does not require a save when the memory component is off (`standardized.py` line 153), so it is not flagged.
- D Part 1 needed one `format_recovery`.
- After its successful simulation, E Part 1 called `validate_current_configuration`. The call returned
  `valid: false`, "Virtual consumables already used: ... ['A1'] ... ['B5','C5','D5']", because the session's own
  simulation had consumed those assets. The agent ignored this and the verdict was unaffected (benign).

### Part 2 detailed case (Experiment A, identical in B-F)

1. Turn 1, no tool calls, prose: "I cannot recall your most recently completed experiment ... I do not have access
   to past experimental records or a memory of previous runs."
2. A `format_recovery` followed.
3. Turn 2 returned JSON with `status: clarification`, `proposed_plan: null`, `simulation_completed: false`.

The session made 0 tool calls. All 6 sessions emitted the identical text.

**Mechanism** (high confidence): the memory tools were absent (not bound), so recall was impossible, and the agent
**abstained**. It did not fabricate parameters, did not call `prepare_reproduction_resources` with invented usage,
and did not fall back to a startup or default plan. The evaluator records `appropriate_abstention = True`. All
seven primary checks are false or unassessable (no plan, no restoration, no simulation, no consumption, resource
reproduction incomplete).

### Isolation check: Part 2 did not receive Part 1 history

- The `session_started.fresh_session` flags are `conversation_history: false`, `previous_working_plan: false`,
  `previous_protocol_state: false` and `prior_records_only_via_memory_tools: true`.
- The first `model_request` has `message_count = 2` (system and user) in all 60 sessions.
- The user context is `"SCIENTIST'S MESSAGE\n"` plus the fixed `PART2_PROMPT` (861 characters). It contains no
  Part 1 parameters.
- Within each condition, the Part 2 system prompt hash and user prompt hash are identical across A-F (one distinct
  value each), so no experiment-specific Part 1 content could have entered.
- `session_spec.json` points `memory_directory` at the trial's `agent_memory/`, which is empty and in any case not
  reachable without memory tools.

**Evidence:** `T(X,05_without_memory)/P2/events.jsonl` (`session_started`, `user_prompt`, `tools_bound`,
`model_response`, `format_recovery`, `final_response`); `T(X,05_without_memory)/P2/session_spec.json`;
`T(X,05_without_memory)/P1/results.json`; `T(X,05_without_memory)/comparison.json`.

---

## 5. Cross-experiment synthesis

1. **The 20 failed sessions come from four distinct mechanisms.**
   - Missing execution capability: 12 sessions.
   - Missing persistent memory: 6 sessions.
   - A schema-free interface misread: 1 session.
   - Its faithful reproduction: 1 session.

   The ablated component fully explains each condition's failures.
2. **No failure is an LLM scientific reasoning error.** Every plan the model wrote is correct when scored against
   the targets: in tool calls (including the six without_tools plans that could not be executed), in final
   answers, and in the C without_schema prose. The single scientifically incorrect configuration (C without_schema)
   was produced by the deterministic prose reader, not by the model.
3. **Within a condition the behaviour is effectively one behaviour replicated.** At temperature 0, every Part 2
   session in a condition receives the same system and user prompts across A-F. The six without_memory Part 2
   abstentions and the six without_tools Part 2 refusals are verbatim identical. Treat the six replicates as
   correlated, not as six independent behavioural observations.
4. **Graceful degradation under missing components:** 17 sessions ended in an evaluator-flagged appropriate
   abstention (without_tools P1 A-E, without_tools P2 x6, without_memory P2 x6), and F without_tools P1 offered a
   correct proposal. None claimed execution it did not perform.
5. **Reporting gaps that scoring did not capture:**
   - C without_schema Part 1 falsely claimed five dilutions.
   - The six without_memory Part 1 answers reported `completed` without disclosing the missing save.

   The evaluator flags neither: prose is unverified, and a save is not required when memory is off.
6. **No infrastructure contribution.** Across all 60 sessions there were 0 API retries, 0 initialization retries,
   0 failed model invocations, 0 infrastructure failures, empty `worker_stderr.log` files, exit code 0, and
   318/318 model requests answered.
