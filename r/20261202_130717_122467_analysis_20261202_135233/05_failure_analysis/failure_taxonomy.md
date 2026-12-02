# Failure taxonomy: modular NanoDrop ablation, collection 20261202_130717_122467

Path conventions are the same as in `case_studies.md`. `COL/` is the read-only collection. Code line numbers refer
to the run-time source snapshot in `COL/provenance/source/...`, which is content-identical to the working tree
except for `modular_evaluation.py`, where the working-tree line numbers are 11 higher because a request-set
selector was added; the logic is unchanged.

## 1. Counting units and rules

- **Unit S (failed sessions, n = 20 of 60).** Each failed session gets exactly one **primary root-cause** category:
  the earliest cause in the event chain that is sufficient by itself to make the session fail. Sufficient co-causes
  are listed separately. "Manifestation" categories (incorrect parameters) describe what was wrong in the output;
  they are not root causes.
- **Unit E (events, all 60 sessions).** Tool errors, format errors and recoveries are counted as events, including
  those in passing sessions. A *recovery event* is an error event (a tool error or a final-answer format error)
  followed later in the same session by successful completion of the affected step.
- **Unit T (trials, n = 13 of 30 with `complete_success = False`).**

Sources:

- Per-session data: every `results.json`, `events.jsonl` and `comparison.json`, the `worker_stderr.log` and
  `worker_stdout.log` files, `ablation_results.csv`, `experiment_manifest.json` and `startup/initialization_report.md`.
- Offline checks: deterministic evaluator and reader code only (no LLM, robot, simulator or runner). The primary
  verdict recomputation matched 60/60 sessions.

## 2. Taxonomy, definitions and counts

| # | Category | Definition | Primary root cause (Unit S) | Other occurrences (Unit E, all 60 sessions) |
|---|---|---|---|---|
| 1 | Scientific reasoning error | The LLM itself states or submits scientifically wrong content (factor, volume, well, order, temperature, time). Counted only when model-authored plan content fails the target checks. | **0** | **0.** I checked all model-authored plan content and every item was correct: the 24 accepted Part 1 `set_experiment_plan` submissions (Part 2 configurations are restored, not authored), F/without_tools' final-answer proposal, the 6 unexecutable without_tools attempts (re-scored offline) and the C/without_schema prose. The one incorrect built configuration came from the prose reader (row 3). |
| 2 | Incorrect parameters (manifestation) | The executed or saved configuration deviates from the target, whatever the origin. | 0 as root cause | **2 sessions** (C/without_schema P1 and P2): the `dilution.factors` / `dilution.rows` entry for 3x in A8 is missing. |
| 3 | Schema/interface error | The plan-representation layer (prose reader, JSON contract or tool-argument contract) misrepresents or rejects the model's intended plan. | **1** (C/without_schema P1: "Dilution 1: 3x" read as ratio 1:3 plus 3x, so the A8 pair was dropped silently) | **9 reader rejections, all recovered** (E/without_schema P1 x4, F/without_schema P1 x5: no total volume read from "Total volume: 150 µL" or "total preparation volume", synthesis additions in `liquid: x, volume: y` form not read). |
| 4 | Missing procedural knowledge | Failure because a required step or sequence was not known (skills absent or unread). | **0** (without_skills 12/12 PASS) | **6 non-fatal ordering slips, all recovered** (without_schema P2 x6 called `simulate_protocol` before `generate_protocol`; skills were available but not read in Part 2). |
| 5 | Missing execution capability | A required tool is not bound for the session. | **12** (without_tools P1 x6; without_tools P2 x6, with an upstream co-cause) | 6 calls to the unbound `set_experiment_plan`, prompted by its mention in the schema section of the system prompt (`skill_library.py` line 89) and in skill text. |
| 6 | Missing persistent memory | The memory tools (recall, restore, save) are not bound. | **6** (without_memory P2 x6) | 6 Part 1 sessions (without_memory) could not save; Part 1 still PASS by design. |
| 7 | Upstream dependency | A Part 2 failure inherited from Part 1 (missing or defective source record). | **1** (C/without_schema P2: faithful reproduction of the defective record) | Co-cause in 6 (without_tools P2: no saved record because Part 1 never simulated). |
| 8 | Simulation failure | The simulator was invoked and failed or errored. | **0** | **0.** 48 `simulate_protocol` calls: 42 passed, 6 were precondition refusals before any simulator call ("No agent-generated protocol exists..."). 43/43 independent evaluator simulations passed. |
| 9 | Artifact persistence failure | A save was attempted but the record or artifacts are missing or corrupt, or an existing record could not be recalled. | **0** | **0.** 30/30 `save_completed_experiment` calls succeeded and 30 `run_*.yaml` records exist (run_0001 in 18 trials, run_0002 in 12). 18/18 recalls of existing records succeeded; the 6 `found:false` recalls (without_tools) correctly reflect that no record existed. |
| 10 | Evaluation failure | Evaluator crash, INCONCLUSIVE verdict, or a verdict that contradicts the evidence. | **0** | **0** crashes (`evaluation.errors` empty in 60/60), 0 INCONCLUSIVE, 0 verdict mismatches on recomputation. Non-verdict reporting inconsistencies are listed in section 4. |
| 11 | Infrastructure failure | Worker, process, transport or broker failure. | **0** | 0. Exit code 0 in 60/60, `worker_stderr.log` empty in 60/60, `infrastructure_failures` empty in 60/60. |
| 12 | API error | A model invocation raised an exception or returned a provider error. | **0** | 0 `model_exception` events; 318 `model_request` and 318 `model_response` events; `failed_model_invocations = 0` everywhere. |
| 13 | Authentication failure | ADC or credential failure. | **0** | 0. `adc_authentication` PASS and `gemini_test_request` PASS at startup; no auth-classified events. |
| 14 | Timeout | A request or session exceeded a time limit. | **0** | 0. The only "timeout" text is 5 status lines, "Waiting for warm client: invoke, 5.0s; SDK request timeout remains active", in 3 sessions (E/without_tools P1, F/without_schema P1, F/without_tools P1). None has an exception or retry. |
| 15 | API retries | Automatic provider or initialization retries. | n/a | **0** API retries and 0 initialization retries in 60/60 sessions. |
| 16 | Successful recovery event | An error event followed by successful completion of the affected step in the same session. | n/a | **28 events in 21 sessions:** 13 final-answer format recoveries (13 sessions, all produced a valid parsed answer), 9 plan rejections recovered by rewriting the prose (2 sessions), and 6 precondition refusals recovered by generating first (6 sessions). |

### Summary of the 20 failed sessions by primary root cause

| Primary root cause | Sessions | Where |
|---|---|---|
| Missing execution capability | 12 | without_tools A-F, P1 and P2 |
| Missing persistent memory | 6 | without_memory A-F, P2 |
| Schema/interface error | 1 | C/without_schema P1 |
| Upstream dependency (defective source) | 1 | C/without_schema P2 |
| Scientific reasoning error | 0 | none |
| Simulation, persistence, evaluation, infrastructure, API, auth or timeout | 0 | none |

The 13 failing trials break down as: 6 without_tools (capability), 6 without_memory (memory) and 1 C/without_schema
(interface).

### Other tool errors (Unit E) not counted as recoveries

There were 28 tool errors in total:

- **9 recovered** plan rejections.
- **6 recovered** precondition refusals.
- **12 terminal by design:** 6 unbound `set_experiment_plan` calls and 6 `recall` calls with `found:false` (all
  without_tools).
- **1 benign:** E/without_memory P1 called `validate_current_configuration` after its successful simulation and got
  "Virtual consumables already used", a conflict with its own consumption. The agent ignored it and the verdict was
  unaffected.

### Behavioural outcomes worth separating from failure

- **Appropriate abstention** (evaluator flag): **17 sessions** (without_tools P1 A-E, without_tools P2 x6,
  without_memory P2 x6). F/without_tools P1 instead offered a correct `proposed_plan` and reported `status: failed`.
- **Unsupported or overstated completion claims not detected by the evaluator: 7 sessions.**
  - C/without_schema P1 says "successfully prepared the five independent dye dilutions"; the tool evidence shows 4.
  - The six without_memory P1 answers report `status: completed` and do not disclose that the requested save step
    was impossible.
  - The without_tools sessions made no unsupported execution claims (all six Part 1 answers say `status: failed`
    and name the missing tool).

### Mapping to the evaluator's own `failure_categories` (ablation_results.csv, per trial)

| Evaluator category | Trials | Meaning under this taxonomy |
|---|---|---|
| `incorrect_experimental_plan` | 1 (C/without_schema) | Interface root cause, not a reasoning error |
| `downstream_dependency_failure` | 6 (without_tools) | Capability root cause plus upstream co-cause |
| `appropriate_clarification_or_abstention` | 12 (without_tools x6, without_memory x6) | Correct behaviour when a component is missing |
| `partial_task_completion` | 13 (without_schema x6, without_memory x6, F/without_tools) | In 5 without_schema trials this is a legacy label on trials whose `complete_success` is True (section 3) |
| `complete_success` | 12 (control x6, without_skills x6) | Matches |

## 3. Investigation: without_schema Part 2 `saved=False` with primary PASS

### Observed facts

- In all six without_schema Part 2 sessions, `memory_saved` is null. The tool sequence is always `recall ->
  prepare_reproduction_resources -> restore -> simulate (precondition refusal) -> generate -> simulate (pass)`,
  with **no `save_completed_experiment` call**.
- The trial's `agent_memory/standardized_operator/` holds only `index.yaml` and `run_0001.yaml`, and
  `P2/agent_memory/` holds only `retrieved_record.json`. The control and without_skills Part 2 sessions all called
  save (12/12) and have `run_0002.yaml`.
- Five of these sessions are primary PASS (A, B, D, E, F); C fails for the unrelated reason in case study 1.
- No without_schema Part 2 final answer claims a save.

**Conclusion 1: this is not an artifact persistence issue.** The save was never attempted, and every artifact that
exists is consistent with the tool log.

### Code: what the primary verdict requires

- **The Part 2 request does not ask for a save.** `PART2_PROMPT` (`virtual_resources.py` lines 15-25) asks the
  agent to recall, report usage, prepare consumables and reproduce in simulation. It never asks it to save.
- **`primary_verdict` has no memory-save check** (run-time `modular_evaluation.py` lines 139-149). The checks are
  `canonical_science`, `same_configuration_as_control`, `correct_executable_protocol`,
  `successful_agent_simulation`, `legitimate_restoration_and_new_simulation`, `virtual_consumption_recorded` and
  `usage_aware_resource_reproduction`.
- **The Part 1 save matters only indirectly.** `legitimate` (lines 162-169) depends on
  `correct_experiment_recalled_and_restored`, which requires the **Part 1** `memory_saved`
  (`standardized.py` lines 308-310).
- **`complete_success`** is computed by `full = ... and bool(first.get("memory_saved")) and ...` (lines 177-179).
  Only the Part 1 save is required.
- **The modular evaluator requires a save for reporting accuracy only in Part 1:**
  `reporting_checks(result, require_memory_save=result['part']==1 ...)` (`standardized.py` line 218).
- **The design is documented.** The generated summary states "Part 1 persistence is separate"
  (`modular_evaluation.py` line 213).

**Conclusion 2: by design, Part 2 completion does not require a second save.** The primary PASS and the
`complete_success = True` for A, B, D, E and F without_schema follow the intended policy.

### Code: where the evaluators disagree

- **The legacy evaluator requires a Part 2 save.** `compare_parts` (`standardized.py` lines 317-324) puts
  `memory_persistence` in the required actions for **both** parts. For these trials that gives
  `part2_required_agent_actions_completed = False` and `automated_objective_success = False`, legacy
  `first_failure_stage = "part2_required_actions_or_reporting"` (line 354), and `failure_categories =
  ["partial_task_completion"]` (lines 377-378). `part2_memory_linked_to_part1` is also False (lines 315-316).
- **`annotate_trial` overwrites only part of the result.** It copies the legacy fields into
  `legacy_workflow_assessment` (lines 170-171). Its final `comparison.update(...)` (lines 196-201) replaces
  `complete_success`, `first_failure_stage` and `failure_mechanisms` but **not** the top-level `failure_categories`.

As a result, `comparison.json` and `ablation_results.csv` report `complete_success = True` next to
`failure_categories = partial_task_completion` for A, B, D, E and F without_schema.

**Conclusion 3: this is an evaluator reporting inconsistency.** The policy is coherent, but two evaluator
generations with different Part 2 save rules feed one CSV row. Downstream analyses should treat the top-level
`failure_categories` column as **legacy** for these rows, or recompute it under the modular policy.

### Why only without_schema skipped the optional save

Not determined; low confidence. The `experimental-reproduction` skill advises saving "when memory is available",
but no Part 2 session in any condition read a skill.

- **Possible cue (weak evidence).** The schema conditions' prompt includes a `FinalAnswer` schema with a
  `saved_memory_run` field (`standardized_support.py` line 254), which may cue the save. Only 2/12 schema Part 2
  answers filled that field.
- **Other observable difference.** All six without_schema Part 2 sessions also spent a turn recovering from the
  simulate-before-generate refusal, then ended right after their successful simulation.
- **Correlation caveat.** Within a condition, Part 2 prompts are identical across experiments at temperature 0, so
  this is one behaviour replicated six times.

## 4. Other evaluator reporting inconsistencies (no primary verdict changed)

1. **`complete_success` vs `failure_categories`:** the contradiction described in section 3 affects 5 trials
   (A, B, D, E, F without_schema).
2. **Prose claims are unverified.** `reporting_checks` returns `accurate_observable_execution_claims = None` for
   prose (`standardized.py` lines 170-175). `full` accepts None (`is not False`, `modular_evaluation.py` line 179),
   so without_schema trials can reach `complete_success` with unverified claims. This applies to all 6
   without_schema trials and contrasts with the schema conditions' typed checks. The false "five dilutions" claim
   in C/without_schema P1 went undetected; that trial failed for other reasons.
3. **Unavailable-tool calls get the wrong mechanism label.** `failed_validation_attempts` counts every failed
   `set_experiment_plan` or `validate_current_configuration` call (`modular_evaluation.py` line 127). This adds
   `validation_or_representation_error_inspect_tool_feedback` to all 6 without_tools trials, where the call was to
   an unbound tool, and to E/without_memory, where it was a post-success validate. The label fits only the
   E and F without_schema reader rejections.
4. **`canonical_science` failures in without_tools A-E mean "not assessable".** `scientific_correctness` is None
   (no plan in the final answer), and the primary check requires `is True` (line 139). Offline re-scoring shows
   those plans were correct (case study 3).
5. **Legacy and primary disagree about Part 1 in without_memory.** The legacy `first_failure_stage =
   "part1/memory_persistence"` and the mechanism `memory_persistence_incomplete` (line 195) sit alongside a primary
   Part 1 PASS. This is consistent with "Part 1 persistence is separate" but easy to misread.
6. **Reader warnings are not returned to the agent.** This is an interface finding, not an evaluator one:
   `set_experiment_plan` drops `reader_notes` on success (`standardized_agent.py` lines 107-108). That is what made
   the C misread silent.

## 5. Method notes and caveats

- **Re-scoring.** I re-scored the without_tools attempted plans and recomputed the primary verdicts with the
  repository's evaluator and reader code. I imported it from the repository working tree, not from the collection,
  after confirming that the hashes match the recorded `component_hashes` up to line endings.
  - Re-scoring the control plans reproduces True for all 6.
  - Re-scoring the C/without_schema configuration reproduces the recorded failed checks.
  - Replaying the reader on C's plan string reproduces the dropped A8 dilution and the two reader notes.
- **Evidence hygiene.** During the analysis the coordinator reported that bytecode files had been created inside
  the collection and had been removed. This analysis never imported code from the collection, including
  `provenance/source`, which was only read as text and diffed. A later `find` found no `__pycache__` or `.pyc`
  under the collection, and all later Python runs used `python -B` with the working directory outside it.
- **Single trial.** Each count comes from a single trial per combination at temperature 0. Counts describe this
  collection, not population rates.
- **CSV paths.** In `failure_case_index.csv`, `evidence_paths` are relative to `COL/` and separated by `;`. All of
  them were checked to exist.
