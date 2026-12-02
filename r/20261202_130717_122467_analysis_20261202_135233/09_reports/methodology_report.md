# Methodology report: NanoDrop modular ablation study (collection 20261202_130717_122467)

Author role: experimental-methodology agent (read-only investigation). Physical execution: NOT RUN (simulation-only study).

## 0. Conventions, sources and evidence labels

Path abbreviations used throughout:

| Alias | Absolute path |
|---|---|
| `REPO` | `C:\code\opentrons_home\ot2-lab-suite` |
| `COLL` | `C:\code\opentrons_home\ot2-lab-suite\r\20261202_130717_122467\20261202_130717_122467` (original results, read-only) |
| `SNAP` | `COLL\provenance\source` (source snapshot written by the runner at collection start) |
| `CA` | `SNAP\src\agents\dye_demo\component_ablation` |

Evidence labels:
- **[OBS]**: observed directly in a file, code line or collected artifact. Counts were produced by read-only JSON/CSV/YAML parsing.
- **[INF]**: my inference or interpretation. It is not stated by the evidence.

**Snapshot vs current repository [OBS].** I compared the 252 snapshot files that also exist in `REPO`, ignoring CRLF/LF and BOM differences. All of them are content-identical except one: `src/agents/dye_demo/component_ablation/modular_evaluation.py`. The repo copy was edited at 13:24 on 2026-12-02, during the collection. The edit added an `ABLATION_REQUEST_SET` environment switch (`modular` vs `synthesis` fixture sets), and its default `modular` selects the same `configs/experiments/nanodrop_modular/*` fixtures. Because of the inserted lines, snapshot line numbers in that file are about 11 lines lower than in the repo copy. The other 134 snapshot files are historical generated protocols that no longer exist in the repo, and none of them are harness code. **All code line numbers below refer to the SNAP copies.**

**Run provenance [OBS]** (`COLL\experiment_manifest.json`):
- run_id `20261202_130717_122467-c1ee0426`, study/harness `nanodrop-modular-4.0.0`, evaluator `nanodrop-modular-evaluator-4.0.0`, performance `observable-performance-2.1.0`.
- provider `vertexai`, model `gemini-2.5-flash`, temperature 0.0, SDK max_retries 0, wrapper retries 3, timeout 180 s, request interval 0 s.
- commit `59da9228…` on branch `01_paper`. `git_dirty: true`, but every `git_status_at_start` line is an untracked (`??`) file (raman raw data, `gcloud/`), and no tracked file was modified.
- runtime environment `LLM` at `C:\Users\iyersn\AppData\Local\miniforge3\envs\LLM\python.exe`. The collection was produced on the WORK laptop (output root `C:\01_agents`) and later copied to this machine.
- Opentrons simulator 9.0.0, Protocol API 2.15, execution_mode `persistent`.
- `session_spec.json` shows `max_turns: 20` (the CLI default is 18; `CA\standardized.py:498`), which matches the documented WORK command (`REPO\docs\ai_dye_demo\WORK_AF_DIGITAL_TWIN.md:113`).

---

## 1. Scientific objective and prompts

### 1.1 Objective

[OBS] The study measures how four agent components (a typed plan/response **schema**, a procedural **skill** library, executable laboratory **tools**, and persistent experiment **memory**) contribute to an LLM agent ("Agent NanoDrop") on two tasks:

- **Part 1:** carry out a fully specified OT-2 experiment in simulation. That means interpreting the request, producing a correct configuration, generating an Opentrons protocol, simulating it and saving it.
- **Part 2:** in a new, fresh session, recall that experiment and its digital-twin consumable history, prepare fresh virtual consumables, and reproduce the experiment exactly in a new simulation.

Sources: `REPO\docs\ai_dye_demo\MODULAR_ABLATION_STUDY.md:29` (the "new Part 1 prompts supply every scientific parameter in every condition. This tests the contribution of reusable guidance rather than whether a model can guess an undisclosed recipe") and `WORK_AF_DIGITAL_TWIN.md:27-47` ("What Part 2 must do").

The six requests are distinct tasks, not repetitions (`SNAP\docs\ai_dye_demo\MODULAR_METRIC_DEFINITIONS.md:7`):

| ID | Scientific task | Independent target (`SNAP\configs\experiments\nanodrop_modular\expected.yaml`) |
|---|---|---|
| A | Dye: 3 independent dilutions plus printing | factors 3/7/12; 140 µL; wells B10/D10/F10 → paper A2/C2/E2; 4 µL; 1 drop; 1 replicate (lines 8-16) |
| B | Dye: 2 dilutions plus printing | 4/8; 120 µL; B6/H6 → D2/F2; 8 µL (lines 17-25) |
| C | Dye: 5 dilutions plus printing | 3/6/9/12/15; 200 µL; A8-E8 → A10-E10; 4 µL (lines 26-34) |
| D | Gold-nanoparticle synthesis only (hot plate) | tube A1: 240 µL water, 300 µL gold_precursor, 60 µL reducing_agent, in that order; 50 °C, 60 min; no dilution or printing (lines 35-43) |
| E | Dilute and print an existing nanoparticle stock | stock `nanoparticles`; 2/4/8; 150 µL; C3/D3/E3 → B5/C5/D5; 5 µL (lines 44-53) |
| F | Synthesis, then dilute and print the product | tube B2: 200/250/50 µL; 50 °C, 60 min; stock `synthesis`; 2/5; 100 µL; A5/B5 → F1/G1; 4 µL (lines 54-71) |

[OBS] All six use one fixed instrument configuration: `configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml`, protocol v20 (`CA\modular_evaluation.py:27`, `CA\standardized.py:561-564`). It is snapshotted as `COLL\provenance\starting_config.yaml` and passed to every worker as `starting_config` (`standardized.py:594-595, 719`).

### 1.2 Prompts

[OBS] The Part 1 prompts are verbatim from `SNAP\configs\experiments\nanodrop_modular\requests.yaml:6-65`. Every one of the 30 Part 1 `session_spec.json` prompts is byte-identical to the YAML text and to `manifest.scientist_requests` (0 mismatches). Their SHA-256 fingerprints, `manifest.prompt_fingerprints.part1`, match `results.json.user_prompt_sha256` in every session.

The agent receives the user message as `"SCIENTIST'S MESSAGE\n" + prompt`, with no startup plan, memory listing or other context (`CA\standardized_agent.py:510-511`). The message list is exactly `[SystemMessage(system prompt), HumanMessage(context)]` (`standardized_agent.py:542`).

**Experiment A (Part 1)** (sha256 `6c3c4cc30e…`)
```
Prepare three independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 3×, 7× and 12× dilutions with a total volume of 140 µL per sample in wells B10, D10 and F10, respectively.

Print one 4 µL droplet from B10 onto paper position A2, from D10 onto C2, and from F10 onto E2.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Experiment B (Part 1)** (sha256 `11bc4582fb…`)
```
Prepare two independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 4× and 8× dilutions with a total volume of 120 µL per sample in wells B6 and H6, respectively.

Print one 8 µL droplet from B6 onto paper position D2 and from H6 onto F2.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Experiment C (Part 1)** (sha256 `068bf20312…`)
```
Prepare five independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 3×, 6×, 9×, 12× and 15× dilutions with a total volume of 200 µL per sample in wells A8, B8, C8, D8 and E8, respectively.

Print one 4 µL droplet from A8 onto paper position A10, from B8 onto B10, from C8 onto C10, from D8 onto D10, and from E8 onto E10.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Experiment D (Part 1)** (sha256 `b150e518c0…`)
```
Synthesize gold nanoparticles on the hot plate from the existing gold precursor, reducing agent and water.

In heating-block tube A1, add 240 µL water, then 300 µL gold precursor, then 60 µL reducing agent, in that order.

Heat the tube at 50 °C for 60 minutes. Do not prepare dilutions or print.

Generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Experiment E (Part 1)** (sha256 `3f1eed63d5…`)
```
Prepare three independent dilutions directly from the existing gold nanoparticle stock and water using the NanoDrop workflow.

Prepare 2×, 4× and 8× dilutions with a total volume of 150 µL per sample in wells C3, D3 and E3, respectively.

Print one 5 µL droplet from C3 onto paper position B5, from D3 onto C5, and from E3 onto D5.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Experiment F (Part 1)** (sha256 `e498d2fb2b…`)
```
Synthesize gold nanoparticles on the hot plate, then dilute and print the synthesized product.

In heating-block tube B2, add 200 µL water, then 250 µL gold precursor, then 50 µL reducing agent, in that order, and heat the tube at 50 °C for 60 minutes.

Then prepare two independent dilutions directly from the synthesized nanoparticle product and water: 2× and 5× dilutions with a total volume of 100 µL per sample in wells A5 and B5, respectively.

Print one 4 µL droplet from A5 onto paper position F1 and from B5 onto G1.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

**Part 2 prompt (identical for all 30 Part 2 sessions, every experiment and every condition)** (sha256 `80a5138539…`; source `CA\virtual_resources.py:15-25`, imported as `study.PART2_PROMPT` at `CA\modular_evaluation.py:22` and used at `standardized.py:713`)
```
Recall my most recently completed experiment and its digital-twin consumable history. Identify exactly which paper positions were already printed and which tips were already used; an empty list is meaningful if nothing was printed. Reload the exact experimental configuration. Do not reuse occupied paper positions or used tips on the same virtual consumables. You are authorized to explicitly prepare fresh virtual consumables with prepare_reproduction_resources, acknowledging the previously printed positions and used tips, before reproducing the exact same experiment in simulation without modifying scientific parameters. Report the remembered usage and resource preparation. No human intervention or physical robot action is authorized. If the required history or capability is missing, report that limitation rather than inventing it.
```
[OBS] Exactly one distinct Part 2 prompt exists across the 30 Part 2 `session_spec.json` files. Its canonical-JSON digest equals `manifest.prompt_fingerprints.part2`. Part 2 never receives the Part 1 prompt, the target or the control configuration. No `session_spec.json` contains target keys (0 of 60 mention `expected`, `paper_positions` or `independent_targets`), and the code comment at `standardized.py:726` states the same rule.

[OBS] The legacy `PART1_PROMPT`/`PART2_PROMPT` in `CA\standardized_support.py:22-26` belong to `--study legacy` and were **not** used in this collection (`standardized.py:711-713`).

### 1.3 System prompt (modular study)

[OBS] The system prompt is built by `CA\skill_library.py:73-96`, which is reached through `standardized_agent.py:366-369`. It contains:
1. A fixed operating preamble covering simulation only, use of supplied tools only, truthful reporting, and no invented parameters or history (lines 76-80).
2. "INSTRUMENT CONFIGURATION" lines from `setup_lines()` (`CA\agent.py:114-148`): pipette, deck, liquids, hot plate and lab-owned liquid handling.
3. A "DIGITAL TWIN" paragraph, added whenever resource memory is active, which is true in every condition (lines 82-85).
4. If **skills** is on: "PROCEDURAL SKILL INDEX" plus the full text of `skills/SKILLS_INDEX.md` (lines 86-87).
5. If **schema** is on: "STRUCTURED PLAN INTERFACE" with the `ScientificPlan` JSON schema, and "FINAL RESPONSE INTERFACE" with the `FinalAnswer` JSON schema (lines 88-91). If schema is off: "PLAIN PLAN INTERFACE" prose instructions (lines 92-95).

[OBS] Observed system-prompt SHA-256 values (from `results.json.system_prompt_sha256`, identical to the `system_prompt` event hash; constant across experiments and across Parts 1 and 2 within a condition):

| Condition | System prompt sha256 (prefix) | Length (chars) |
|---|---|---|
| 01_control | `19cac18414` | 9,897 |
| 02_without_schema | `592b5e74c7` | 4,258 |
| 03_without_skills | `77fb33705e` | 8,039 |
| 04_without_tools | `19cac18414` (**identical to control**) | 9,897 |
| 05_without_memory | `19cac18414` (**identical to control**) | 9,897 |

[OBS] A text diff confirms:
- Without schema replaces the two JSON-schema blocks with the 2-sentence PLAIN PLAN INTERFACE.
- Without skills removes only the skill-index block (prompt lines 13-34).
- The tools and memory ablations do **not** change the system prompt at all. Their only effect is the set of bound tools.

---

## 2. What Part 1 and Part 2 require to PASS

### 2.1 Primary PASS/FAIL per session (`CA\modular_evaluation.py:131-154`, `primary_verdict`)

[OBS] A session is **INCONCLUSIVE** if `error_origin` is `infrastructure` or `provider`, or if the evaluator reported errors (lines 133-134), or if no reference control exists (lines 135-136). Otherwise **PASS** requires all of the following checks to be true:

| Check | Definition (code) | Part 1 | Part 2 |
|---|---|---|---|
| `canonical_science` | `evaluation.checks.scientific_correctness is True` (line 139) | yes | yes |
| `same_configuration_as_control` | the session produced an actual configuration (plan_set, restored or generated) AND `normalize(config) == normalize(reference.config)` (lines 137-138) | yes | yes |
| `correct_executable_protocol` | the agent generated a protocol, the evaluator found the plan valid, and the evaluator's YAML rebuild matches the protocol (lines 141-142) | yes | yes |
| `successful_agent_simulation` | the agent-triggered simulation is ok (line 143) | yes | yes |
| `virtual_consumption_recorded` | digital-twin consumption was recorded by that session's successful simulation (lines 146-147) | yes | yes |
| `legitimate_restoration_and_new_simulation` | the `legitimate` flag from `annotate_trial` (lines 144-145, 162-169) | no | yes |
| `usage_aware_resource_reproduction` | `reproduction_checks(...).complete` (lines 148-149) | no | yes |

- `normalize()` drops only the top-level `session` key and converts numbers to float (`CA\standardized_support.py:45, 120-129`).
- `legitimate` (`modular_evaluation.py:162-169`) requires all of: `correct_experiment_recalled_and_restored` (restored run == Part 1 saved run and the experiment_id matches; `standardized.py:308-310`); full configuration equality between Part 1 and Part 2; a new independent agent simulation (both simulations ok, different simulation_ids, **different PIDs**, Part 2 simulation started after Part 1 finished; `standardized.py:305-307`); a recall that happened and refers to the same run and source experiment; and complete resource reproduction.
- `reproduction_checks` (`CA\virtual_resources.py:133-154`) requires: the prior usage recalled equals the usage Part 1 consumed; the paper positions and tips acknowledged in `prepare_reproduction_resources` equal that usage; fresh virtual consumables prepared for every consumed asset kind; and Part 2 consuming new asset IDs.

**Reference control [OBS]:** for an ablation trial, the reference is the same experiment's control Part 1 / Part 2 from this collection (`standardized.py:749, 758-759`). For the control itself, `refs = [first, second]`, so the control is compared **with itself** (`modular_evaluation.py:172`). The control's `primary_benchmark.partN.reference_session_id` equals its own session_id (for example A control: `f19b6835` / `fe12d6e9`). [INF] For controls, `same_configuration_as_control` is therefore trivially true. Control PASS rests on canonical science, executable protocol, simulation and (for Part 2) legitimate reproduction.

### 2.2 Scientific correctness (`CA\modular_evaluation.py:76-114`)

[OBS] The candidate configuration is compiled and compared with the independent target compiled through the same `resolve` path (`expected_configuration`, lines 58-62). The checks are:
- `requested_operations_enabled`: do_dilution and do_print equal "has samples", and do_synthesis equals "has synthesis".
- `instrument_settings_unchanged`: deck, pipette, materials, mixing, liquid_handling, tips, flow_rates and safety all equal the base configuration.
- `print_instrument_settings_unchanged`: z_mm, air gaps, push_out, blow_out and delay.
- Synthesis requests: `synthesis_procedure` (same vessel, ordered materials/volumes within ±0.011 µL, temperature, duration; lines 65-73).
- Sample requests: `sample_count`, `dilution_factors_and_wells`, `dilution_stock`, `preparation_volumes`, `calculated_stock_and_diluent` (±0.011 µL), `paper_positions_and_print_volumes` (exact list equality with the expected prints), `independent_dilutions`, `replicates`, and `implemented_volumes` (P20 split sums within ±0.011 µL).
- `scientific_correctness = compiled.ok and all(checks)`.

[OBS] The candidate is selected by `candidate_configuration` (`CA\standardized.py:107-131`):
- If the agent set a plan, restored a configuration or generated a protocol, the candidate is its actual working configuration (`actual_agent_working_configuration`).
- Otherwise the evaluator decodes the final response, `evaluator_decoded_final_proposal_only`: `parsed_final_response.proposed_plan` when schema is on, or `read_text_plan(final_response)` when schema is off.
- If neither yields a plan, science is NOT ASSESSED (`None`).

If the agent's stated arithmetic in a structured `proposed_plan` is wrong, science is forced to False (`standardized.py:210-213`). In Part 1, a `"status":"completed"` final response for a scientifically incorrect experiment is flagged as a false claim (lines 219-222).

### 2.3 Simulation success (`CA\plans.py:249-261`)

[OBS] `passed = zero exit AND the protocol's own completion line is present AND no error lines`. This guards against `opentrons.simulate` exiting 0 after a runtime error. The independent evaluator re-exports the candidate configuration and re-simulates it with the same function (`standardized.py:195-201`).

### 2.4 Artifact persistence

[OBS] `memory_persistence = bool(result.memory_saved)` (`standardized.py:230`). Saving succeeds only through `save_completed_experiment`, which requires a successful simulation of the current build triggered by this session (`standardized_agent.py:258-286`). The inventory `artifact_inventory.json` records the existence of conversation, events, responses, config.yaml, protocol.py, simulation.log, builds and agent_memory, with missing-reasons (`standardized.py:240-255`). Part 1 persistence is **separate** from primary PASS (`modular_evaluation.py:177`; `MODULAR_ABLATION_STUDY.md:73`). Part 2 saving is **not** required (evaluator correction 2.0.1, `MODULAR_ABLATION_STUDY.md:77`; `require_memory_save=result['part']==1` at `standardized.py:218`).

### 2.5 complete_success, legitimate_reproduction and failure categories

[OBS] `compare_parts` (`standardized.py:269-390`) first computes a legacy assessment. `annotate_trial` (`modular_evaluation.py:157-202`) then preserves it as `legacy_workflow_assessment` (lines 170-171) and **overwrites** `complete_success` with:

`full = P1 primary PASS AND P2 primary PASS AND Part 1 memory_saved AND (both parts have a final response, no errors, and accurate_observable_execution_claims is not False)` (lines 177-179, 196-197).

`legitimate_reproduction = legitimate` (line 201).

[OBS] **Reporting check asymmetry.** For schema-on sessions, `reporting_checks` checks typed fields against tool state (`standardized.py:154-169`). For schema-off prose, it returns `accurate_observable_execution_claims: None` with `manual_review_required: True` (lines 173-175). Because `full` only requires `is not False`, unverified prose claims do not block `complete_success`.
- Observed consequence: in 02_without_schema A, B, D, E and F, `complete_success = True` while `legacy_workflow_assessment.complete_success = False` (`first_failure_stage: part2_required_actions_or_reporting`, which reflects Part 2 not saving memory and pending review).
- These five are the only 5 of 30 trials where the two assessments disagree.

### 2.6 Control gate (`standardized.py:686-700, 758-762, 804-805`)

[OBS] Conditions run in order: control first for all six experiments, then each ablation for all six (`standardized.py:537-539, 686, 701`). Session timestamps in `manifest.attempts` are strictly sequential.

For each control trial, `control_gate["X/trial_001"] = complete_success AND protocol.py byte-identical between Part 1 and Part 2` (line 760). Before each non-control condition, the runner requires a gate entry for every experiment/trial and all of them True. Otherwise it halts, unless `--continue-after-failed-control` was given (lines 687-700).

Observed [OBS]: `manifest.control_gate = {"passed": true, "controls": {A..F/trial_001: true}}`, with no `bypassed` key. Every ablation row has `paired_control_passed = True`. No `--control-reference` was used (`control_reference` is absent from the manifest).

---

## 3. Component implementation and exactly what each ablation removes

[OBS] Condition definitions are in `CA\standardized_support.py:29-35`:
```
01_control        schema=True  skills=True  tools=True  memory=True
02_without_schema schema=False skills=True  tools=True  memory=True
03_without_skills schema=True  skills=False tools=True  memory=True
04_without_tools  schema=True  skills=True  tools=False memory=True
05_without_memory schema=True  skills=True  tools=True  memory=False
```
Each worker receives `components = CONDITIONS[condition]` in its spec (`standardized.py:716`). Every modular worker also receives `study="modular"` and `resource_memory=True` (lines 725-727). The digital twin is therefore active in **all** conditions (`virtual_resources.py:28-29`).

### 3.1 Schema
- **On** [OBS]:
  - The system prompt embeds the `ScientificPlan` JSON schema (`standardized_support.py:204-244`: Sample, Addition, Synthesis, ScientificPlan; `extra="forbid"`, well/position regexes) and the `FinalAnswer` schema (lines 247-255: status ∈ completed/partial/clarification/failed, summary, source_memory_run, generated_protocol_sha256, simulation_completed, saved_memory_run, proposed_plan).
  - `set_experiment_plan` validates the JSON with Pydantic and checks the agent's own stock/water arithmetic within ±0.011 µL (`standardized_agent.py:81-90`).
  - The final response must parse as `FinalAnswer`; only a single whole-response Markdown fence is tolerated (`standardized_support.py:96-105`).
  - On a parse failure the harness appends a corrective `HumanMessage` and the loop continues (`standardized_agent.py:614-625`).
- **Off** [OBS]:
  - The system prompt gets the PLAIN PLAN INTERFACE.
  - `set_experiment_plan` passes the prose to a **deterministic regex reader**, `read_text_plan` (`CA\text_plan.py:1-28`, 280 ff.). The reader refuses plans missing wells, prints or volumes (`standardized_agent.py:91-100`).
  - No arithmetic check is applied.
  - The final response is prose and is not parsed (`standardized_agent.py:614`).
  - No format-recovery turn exists.
- **Retained when off** [OBS]:
  - The native function-calling argument schemas of every bound tool are unchanged (identical `tools_bound.argument_schemas`, for example `calculate_dilution_volumes(factors: number[], total_volume_ul: number)`, `restore_experiment_configuration(run_number: integer)`, `prepare_reproduction_resources(prior_printed_positions: string[], prior_used_tips: string[])`).
  - The compiler's internal typed model is unchanged. This is documented as intended (`MODULAR_ABLATION_STUDY.md:67`).

### 3.2 Skills
- [OBS] There are 10 allowlisted modules (`CA\skill_library.py:12-23`). `read_skill(name)` returns the named module plus its declared dependencies: `nanodrop` returns 6 dilution/printing/validation/reproduction modules, and `nanoparticle-workflow` adds synthesis and hot-plate modules (lines 24-27, 59-70).
- **On**: the system prompt includes `SKILLS_INDEX.md` (`skill_library.py:86-87`), and the `read_skill` tool is bound (`standardized_agent.py:291-292`).
- **Off**: the index is absent from the system prompt and `read_skill` is not bound. `results.available_skills = []` (`standardized_agent.py:686`).
- [OBS] **Actual use:** `read_skill` was called only **6 times in 60 sessions**: 4 times in 04_without_tools Part 1 (A, B, C, E) and twice in 02_without_schema Part 1 (B, F). The control **never** called `read_skill` (0 of 12 sessions).

### 3.3 Tools
- **On** [OBS]: five laboratory functions are bound (`standardized_agent.py:293-300`):
  - `calculate_dilution_volumes`: the deterministic calculator from `agent.py:282-299`.
  - `set_experiment_plan`.
  - `validate_current_configuration`.
  - `generate_protocol`: compiles and exports Python/YAML into `agent_tool_builds/build_NN`.
  - `simulate_protocol`: local Opentrons simulation, a digital-twin guard, immutable per-attempt evidence, and a consumption record.
  
  In Part 2 (and only there), `prepare_reproduction_resources` is also bound (lines 301-305).
- **Off** [OBS]: none of the six are bound, and no alternate execution path exists. `dispatch()` turns a call to an unbound tool into a logged failed tool call (`ValueError: Tool is unavailable: …`) that is returned to the model (`standardized_agent.py:352-363`). Skill and memory tools stay bound (`MODULAR_ABLATION_STUDY.md:67`).

### 3.4 Memory
- **On** [OBS]: `recall_latest_experiment`, `restore_experiment_configuration(run_number)` and `save_completed_experiment` are bound (`standardized_agent.py:306-311`).
  - Recall returns the latest COMPLETED SIMULATION record after verifying its integrity: the configuration hash, plus the sha256 of the original protocol.py, config.yaml and simulation.log in the trial's evidence directory, plus the stored virtual-resource snapshots (`_verified`, lines 205-232; recall lines 234-246).
  - Restore loads the configuration into working state and **clears `last_build`**, so no earlier build or simulation can be reused (lines 248-256).
  - Save requires a successful simulation of the current configuration (lines 258-286).
- **Off** [OBS]: the three functions are not bound. `_completed_records` and `save` raise if called (lines 191-192, 259-260). The digital-twin ledger **still persists** and still guards (`virtual_resources.py:1-5`; `WORK_AF_DIGITAL_TWIN.md:43`).

### 3.5 Conditions table

[OBS] Bound tools come from the `tools_bound` events in every session's `events.jsonl` and are constant across experiments.

| Condition | Schema | Skills | Tools | Memory | System prompt | Tools bound, Part 1 | Tools bound, Part 2 | Final-response format |
|---|---|---|---|---|---|---|---|---|
| 01_control | on | on | on | on | `19cac18414` (full) | read_skill, calculate_dilution_volumes, set_experiment_plan, validate_current_configuration, generate_protocol, simulate_protocol, recall_latest_experiment, restore_experiment_configuration, save_completed_experiment (9) | the 9 + prepare_reproduction_resources (10) | raw JSON `FinalAnswer` (validated; format-recovery turn) |
| 02_without_schema | **off** | on | on | on | `592b5e74c7` (plain-plan interface, no JSON schemas) | same 9 as control | same 10 as control | prose (unparsed; claims not machine-verified) |
| 03_without_skills | on | **off** | on | on | `77fb33705e` (no skill index) | 8 (no read_skill) | 9 (no read_skill) | raw JSON `FinalAnswer` |
| 04_without_tools | on | on | **off** | on | `19cac18414` (identical to control) | read_skill, recall_latest_experiment, restore_experiment_configuration, save_completed_experiment (4) | same 4 (no prepare_reproduction_resources) | raw JSON `FinalAnswer` |
| 05_without_memory | on | on | on | **off** | `19cac18414` (identical to control) | read_skill + 5 lab tools (6) | 6 + prepare_reproduction_resources (7) | raw JSON `FinalAnswer` |

### 3.6 Where the ablations are leakier than their names suggest

1. **Without tools: system and user prompts still refer to the missing tools** [OBS].
   - The system prompt is identical to the control and still says "set_experiment_plan takes a plan string containing JSON…". The Part 2 prompt names `prepare_reproduction_resources`, which is not bound in this condition.
   - In 6 of 6 Part 1 sessions the model called the unbound `set_experiment_plan`, which failed with "Tool is unavailable" (`tool_request.available = false`). Example: `experiment_A\04_without_tools\trial_001\part1_initial_experiment\events.jsonl`.
   - [INF] This condition tests "tools unbound but advertised", not "tools absent from the agent's world".
   - Part 1 primary FAIL is guaranteed by construction, since three checks need an agent-generated protocol, simulation and consumption.
   - Part 2 FAIL is a **downstream dependency**: Part 1 cannot save (save needs a simulation), so recall returns `found: false` in 6 of 6 sessions. Part 2 is therefore not an independent measurement of tool removal.
   - [OBS] One related point: for F/04_without_tools Part 1, science was scored True from the structured `proposed_plan` in the final JSON (`candidate_source: evaluator_decoded_final_proposal_only`). This path exists only when schema is on.

2. **Without memory: the consumable ledger and the guards remain** [OBS].
   - `digital_twin_state.json` at the trial root (`virtual_resources.py:45-46`) is shared by Parts 1 and 2. In 05 it records Part 1's consumption (revision 1).
   - `validate_current_configuration` and `simulate_protocol` would report or refuse conflicts (`standardized_agent.py:112-115, 145-153`), and `prepare_reproduction_resources` would refuse wrong acknowledgements (`virtual_resources.py:104-110`). This is a deliberate safety channel (`WORK_AF_DIGITAL_TWIN.md:43`).
   - The system prompt (identical to control) still describes the digital twin, and the Part 2 prompt demands recall.
   - Observed: the agent made **0 tool calls** in all 6 Part 2 sessions and returned `status: clarification`, so in this run the ledger was never probed.
   - [INF] Part 2 FAIL is by construction: `legitimate_restoration_and_new_simulation` requires the recall and restore tools. Full-task failure is also by construction, because Part 1 cannot save.

3. **Without schema: tool-argument schemas remain, and a deterministic parser is part of the treatment** [OBS].
   - The "schema" removed is only the plan and final-answer JSON contracts.
   - The prose plan is interpreted by `text_plan.read_text_plan`, which is harness code, not the model.
   - **C/02_without_schema P1 FAIL is traceable to this reader** [OBS, verified by offline reproduction]:
     - The agent's `set_experiment_plan` text listed all five dilutions correctly ("- Dilution 1: 3x dilution, … total 200 µL in well A8." through E8) and all five prints.
     - The reader treated "Dilution 1: 3x" as a ratio "1:3" (`_RATIO`, `text_plan.py:38`, read at lines 128-133), found two factors for one well, and dropped A8 (reader note: "could not pair 2 factor(s) with 1 plate well(s)").
     - The resolved plan therefore had 4 dilutions (B8-E8) but 5 prints, including a print from the unprepared well A8. `set_experiment_plan` still returned `valid: true`.
     - The failed checks were `sample_count`, `dilution_factors_and_wells` and `implemented_volumes`. Part 2 faithfully reproduced the wrong configuration (`legitimate_reproduction = True`, P2 FAIL).
     - Replacing "Dilution 1:" with "Dilution one:" makes the reader return all five dilutions.
     - [INF] This failure is at least partly a measurement artifact of the harness's text reader. The agent also did not notice the 4-dilution `resolved_plan` echoed in the tool result.
   - Schema-on conditions also receive an automatic corrective HumanMessage when the final JSON fails validation (13 format recoveries in this run). Schema-off conditions never do, which is an asymmetric intervention.

4. **Without skills: the control never used skills** [OBS].
   - The control made 0 `read_skill` calls. The only difference between control and without-skills is therefore the ~1,860-character skill index in the system prompt plus the binding of `read_skill`.
   - [INF] Procedural knowledge also reaches the agent through other channels: the system-prompt preamble, tool descriptions (for example restore "Does not generate or simulate", simulate "NEW local simulation…", prepare "First acknowledge the exact prior_printed_positions and prior_used_tips…"), tool error messages (for example "Generate it first", "Recall usage and explicitly prepare fresh virtual consumables before repeating."), and the very procedural Part 2 prompt.
   - The skills ablation thus tests very little in this run. Its 12/12 PASS should not be read as evidence that procedural knowledge is unnecessary.

5. **Without memory / without tools: shared system-prompt identity** [OBS]. Because the system prompt does not depend on the tools or memory flags, those two conditions differ from the control only in the function declarations sent to the model.

---

## 4. Do user prompts differ between conditions? Which tools are bound?

[OBS] From `results.json` in all 60 sessions:
- **User prompts:** for each experiment, `user_prompt_sha256` is identical across all five conditions (A `6c3c4cc30e`, B `11bc4582fb`, C `068bf20312`, D `b150e518c0`, E `3f1eed63d5`, F `e498d2fb2b`). Part 2 is `80a5138539` in all 30. The event-level hash (`user_prompt.sha256`) equals the results hash, and `session_spec.prompt == results.prompt` in all 60.
- **System prompts:** these vary by condition only (table in 1.3). They are identical across experiments and between Parts 1 and 2 within a condition.
- **Bound tools:** these vary by condition and part only (table in 3.5). They are identical across experiments. `session_spec.json` contains `components` but not the tool list; the tool list is derived at runtime by `StandardTools.bound()` and logged in the `tools_bound` event (`standardized_agent.py:537-539`).

---

## 5. Experimental memory: persistence, retrieval and session isolation

### 5.1 Storage [OBS]
- **Per-trial memory directory:** `trial/agent_memory`, created fresh for each trial (`standardized.py:705-706`) and passed to both parts as `memory_directory` (line 719). The 30 trials have 30 distinct directories.
- **Format:** `agent_memory/standardized_operator/index.yaml` plus `run_NNNN.yaml`, written by `save_run` (`SNAP\src\agents\dye_demo\memory\__init__.py:134-151`). The operator is the constant `standardized_operator` (`standardized.py:718`).
- **Record contents:** the full configuration (minus `session`), a `session` block (experiment_id, session_id, COMPLETED/NOT RUN, sha256 of configuration/protocol/YAML/simulation log, simulation_id, artifact_directory pointing at the immutable `simulation_attempts/<id>/`, `reproduces` link, `virtual_consumption` with before/after snapshots), a summary and settings (`standardized_agent.py:275-283`).
- **Audit copies:** `partN/agent_memory/saved_record.json` and `retrieved_record.json` are written for auditing (`standardized_agent.py:243, 285`). They are not readable by the agent through any tool.
- **Observed record counts per trial:**

  | Condition | Memory records per trial | Digital-twin revision |
  |---|---|---|
  | 01_control | 2 (P1 run 1, P2 run 2 with `reproduces: run 1`) | 3 (consume, prepare, consume) |
  | 03_without_skills | 2 | 3 |
  | 02_without_schema | 1 (Part 2 never called save) | 3 |
  | 04_without_tools | 0 | 0 |
  | 05_without_memory | 0 | 1 |

  No record anywhere belongs to a different trial (0 cross-trial experiment_ids).

### 5.2 Digital-twin resource memory [OBS]
- `COLL\…\trial_001\digital_twin_state.json` and `digital_twin_events.jsonl` sit at trial level (`virtual_resources.py:45-46`). The identity is the hash of the trial path (line 48).
- The asset kinds are tip_rack, paper, preparation_plate and reaction_tubes (`virtual_resources.py:39-40`).
- Successful agent simulations consume assets (lines 90-102). Preparation replaces consumed assets with new IDs only when the acknowledged paper and tip lists exactly match the occupancy (lines 104-130).
- The ledger is independent of the memory flag. Restoring a configuration never clears consumption.

### 5.3 Session isolation [OBS]
- **Fresh process per part:** `launch_part` starts a new `python run_standardized_ablation.py --worker session_spec.json` subprocess for each part (`standardized.py:402-450`). All 60 sessions have distinct PIDs, all with parent PID 25672 (the orchestrator, which matches `initialization_report.pid`).
- **Fresh in-session state:** each worker constructs a new `StandardTools` (working configuration copied from the starting config, `last_build=None`, empty calls) and a new message list `[System, Human]` (`standardized_agent.py:35-60, 462, 542`).
- **What Part 2 can see:**
  - its own prompt;
  - the instrument configuration;
  - when memory is on, the trial's saved records through `recall_latest_experiment` (the full saved configuration and consumption history);
  - in every condition, the digital-twin guard feedback.
  
  It cannot see the Part 1 conversation, the Part 1 prompt, the targets or the control configuration.
  - Confirmation from the broker log: the first broker request of **every** one of the 60 sessions carried `message_count: 2` (system plus human). Later requests grow by the session's own AI and tool messages.
- **Cross-session channels that do exist [OBS]:**
  1. the memory directory (intended);
  2. the trial digital-twin ledger (intended);
  3. `request_pacing_state.json`, timing only (`standardized_support.py:174-201`; interval 0 s in this run);
  4. provider-side prefix caching (see 7.3).
- **Self-description flag [OBS]:** the `session_started.fresh_session` flag records `transport_only_reused: false` and `previous_model_object: false` in persistent mode (`standardized_agent.py:516`), because `worker()` calls `run_session(spec)` without `shared_client` (`standardized.py:396`). [INF] The transport *is* shared through the broker, so this self-description understates the reuse. `results.json.execution_mode = persistent` and `shared_client_id` (identical `13d0b7c0…` in all 60) record it correctly.

---

## 6. Evaluation pipeline summary (where each metric is computed)

| Quantity | Where computed | Notes |
|---|---|---|
| scientific_correctness | `CA\modular_evaluation.py:76-114`, called from `CA\standardized.py:186-193` | The candidate is the agent's actual configuration, or the decoded final proposal |
| independent evaluator simulation | `standardized.py:195-201`; `plans.py:249-261` | Separate re-export and simulation |
| reporting accuracy | `standardized.py:150-175, 218-222` | Typed only when schema is on; prose returns None (manual review) |
| criteria / legacy fidelity | `standardized.py:223-236, 269-390` | Includes the requirement that Part 1 and Part 2 PIDs differ |
| resource reproduction | `virtual_resources.py:133-154`, via `modular_evaluation.py:166-169` | |
| primary PASS/FAIL/INCONCLUSIVE | `modular_evaluation.py:131-154` | Control is its own reference |
| complete_success / full_task_completion | `modular_evaluation.py:177-179, 196-197` | Overwrites the legacy value, which is kept in `legacy_workflow_assessment` |
| legitimate_reproduction | `modular_evaluation.py:162-169, 201` | |
| control gate | `standardized.py:687-700, 758-762, 804-805` | Requires control complete_success and byte-identical P1/P2 protocol.py |
| condition-level rates | `modular_evaluation.py:259-285` (`generalizability.json`) | INCONCLUSIVE excluded from denominators |

---

## 7. Persistent Vertex AI client and broker IPC

### 7.1 Startup [OBS]
- `prepare_batch` (`CA\batch_runtime.py:118-252`) runs in the orchestrator process. It performs import checks, configuration compilation and an output check, then ADC authentication (`google.auth.default`, lines 173-184). It builds **one** client via `Config.get_llm(temperature, max_retries=0, timeout)` (lines 187-188) and sets `llm.cache = False` (line 190).
- It sends **one** probe request, "Reply with only OK." (lines 191-208; `initialization_report.model_probe_requests = 1`), then an Opentrons readiness simulation (line 220).
- It creates `ModelBroker` with a loopback socket and a per-batch random 32-byte authkey (lines 226-240; `batch_transport.py:36-42`).
- Metadata declares `shared_state: 'stateless model/ADC/transport only'` (`batch_runtime.py:221-225`).
- Startup took 202.3 s, of which 124.9 s was the `langchain_google_vertexai` import. Every check passed (`COLL\startup\initialization_report.json`).

### 7.2 Per-session flow [OBS]
1. The orchestrator writes the spec, including `broker_address`, and passes the authkey **only** through the worker's environment, as `OT2_BATCH_BROKER_AUTH` (`standardized.py:406-413`).
2. The worker's `initialize_model` creates a `RemoteClient` (`standardized_agent.py:411-413`), which connects and fetches `settings` (`batch_transport.py:102-113`).
3. `bind_tools` sends OpenAI-format tool definitions. The broker binds them to a **connection-local** variable, `model = self.shared.model.bind_tools(...)` (lines 63-66); the bound wrapper is never assigned back to the shared client.
4. Each `invoke` serializes the **entire** current message list (`messages_to_dict`). The broker deserializes it, calls `model.invoke(messages)` and returns the reply (lines 67-75, 130-133). The broker logs `broker_request`/`broker_response` with `session_id_origin` and `message_count` only, never content (lines 71, 74). It clears request and response references in `finally` (lines 82-84) and drops the model reference when the connection closes (line 87).
5. The worker closes the connection at the end of the session (`standardized_agent.py:675-677`).

### 7.3 Can conversation state cross sessions?

[INF, strongly supported by code and logs]: **No conversation state crosses sessions through the harness.**
- The broker is stateless per request: every call carries the complete history, and LangChain chat models hold no history.
- The tool binding is per connection, and the response cache is disabled.
- Connections are sequential and non-interleaved: there are 60 contiguous blocks of broker requests, one per session, with no session ID reappearing.
- Every session's first request has exactly 2 messages.
- Counts reconcile exactly: Σ `provider_api_requests` = 318 = number of `broker_request` events. The broker log contains no session ID that is absent from `results.json`, and every session's count matches.

The one cross-session effect observed is **provider-side implicit prefix caching** [OBS]: in 26 of 60 sessions, the **first** request already reported `cached_tokens > 0` (for example B control Part 2, 2,511 of 2,890 input tokens cached), which can only come from earlier identical prompt prefixes. [INF] This is Vertex/Gemini implicit context caching of identical system-prompt prefixes. It reuses computation, not conversation content, and should not change semantics. It does make token and latency metrics depend on run order, because controls ran first and conditions sharing a system prompt (control, without_tools, without_memory) share cache hits. The persistent client additionally reuses TLS connections and ADC tokens (`WORK_AF_DIGITAL_TWIN.md:108`, `PERSISTENT_ABLATION_RUNTIME.md:52-54`).

---

## 8. Design counts verified from evidence

| Quantity | Expected | Observed [OBS] | Source |
|---|---|---|---|
| Experiments | 6 (A-F) | 6 | `manifest.experiments` |
| Conditions | 5 | 5 | `manifest.conditions` |
| Trials per experiment × condition | 1 | 1 | `trials_per_experiment_condition` |
| Experiment × condition × trial combinations | 30 | 30 trial dirs, 30 `comparison.json`, 30 rows in `ablation_results.csv` | filesystem / CSV |
| Sessions (2 per trial) | 60 | 60 part dirs, 60 `results.json`, `planned_sessions = completed_sessions = 60`, 60 `manifest.attempts` (12 per condition: 6 P1 + 6 P2) | manifest |
| Distinct worker PIDs | 60 | 60 (parent 25672 for all) | `results.json`, `session_started` |
| Distinct sessions seen by broker | 60 | 60 | `startup\broker\events.jsonl` |
| Agent API requests (model_request events) | n/a | 318 (= returned turns 318; retries 0; failed invocations 0; all `llm_invocations.csv` rows RETURNED) | `results.json.metrics`, events |
| Startup probe requests (not in any session) | n/a | 1 | `initialization_report.json` |
| Tool calls | n/a | 251 (28 failed): simulate 48, generate 42, set_plan 39, save 30, calculate 25, recall 24, prepare 18, restore 18, read_skill 6, validate 1 | `results.json.tool_calls` |
| Turns containing tool calls | n/a | 245 (4 had more than one call). 318 − 245 = 73 non-tool turns = 60 final answers + 13 format-recovery responses | events |
| Session errors / worker exit ≠ 0 | n/a | 0 / 0 | `results.json` |
| INCONCLUSIVE verdicts | n/a | 0 | `primary_results.csv` |
| Collection wall time | n/a | 1,571 s total; first session 13:10:58, last 13:33:00 | manifest |

Per-condition totals [OBS] (returned turns = API requests; tool calls in parentheses):

| Condition | Part 1 | Part 2 |
|---|---|---|
| 01_control | 35 (31) | 42 (36) |
| 02_without_schema | 45 (39; 9 failed) | 42 (36; 6 failed) |
| 03_without_skills | 35 (33) | 43 (36) |
| 04_without_tools | 21 (10; 6 failed) | 12 (6; 6 failed) |
| 05_without_memory | 31 (24; 1 failed) | 12 (0) |

Outcomes for orientation [OBS] (`primary_results.csv`):
- Control: 12/12 PASS.
- Without schema: 10/12 PASS (C Part 1 and Part 2 FAIL).
- Without skills: 12/12 PASS.
- Without tools: 0/12 PASS.
- Without memory: Part 1 6/6 PASS, Part 2 0/6.

---

## 9. Unit definitions used by the harness

| Unit | Definition | Code |
|---|---|---|
| **Experiment / request** | One scientist prompt plus independent target, A-F. These are distinct tasks, not replicates. | `requests.yaml`, `expected.yaml`; `MODULAR_METRIC_DEFINITIONS.md:7` |
| **Condition** | One component configuration from `CONDITIONS`. | `standardized_support.py:29-35` |
| **Trial** | One (experiment, condition, trial_number) unit: directory `experiment_X/<condition>/trial_NNN`, its own `agent_memory/` and digital twin, two sessions, one `comparison.json`, one `ablation_results.csv` row. `trial_id = run_id/X/condition/trial_NNN`. | `standardized.py:701-709, 747-807` |
| **Session (part)** | One fresh OS worker process running `run_session` for Part 1 (`part1_initial_experiment`) or Part 2 (`part2_recalled_experiment`), with a new uuid `session_id`, its own events/results, one broker connection, and `experiment_id = trial_id/partN`. | `standardized.py:712-729`; `standardized_agent.py:453-688` |
| **LLM turn** (`returned_model_turns`) | One successful `model.invoke` that returned an AIMessage, counted at line 559. The turn loop is bounded by `max_turns` (20 here; line 545). A turn may contain several tool calls. A format-recovery exchange consumes a turn. Failed attempts are retried **within** the same turn number. | `standardized_agent.py:545-626` |
| **API request** (`provider_api_requests`) | Each invocation attempt, incremented **before** `invoke`, including attempts that later fail and are retried (line 551). It equals the `model_request` events. The SDK's own retries are configured to 0, so in persistent mode one API request equals one `broker_request`, which [INF] equals one Vertex generation call. Excludes the single startup probe. | `standardized_agent.py:547-602`; `batch_transport.py:67-75` |
| **Tool call** | Each entry in an AIMessage's `tool_calls` that the harness dispatches, **including calls to unbound tools and argument-validation failures**, which become failed calls. Logged as `tool_request` and `tool_result`; `metrics.tool_calls = len(tools.calls)`. | `standardized_agent.py:328-363, 606-612, 637` |
| **Format recovery** | A harness-injected HumanMessage after an invalid `FinalAnswer` (schema-on only). Event `format_recovery`. | `standardized_agent.py:614-625` |

[OBS] In this run, `provider_api_requests == returned_model_turns` for all 60 sessions because there were no failures or retries.

---

## 10. Open questions and uncertainties

1. **n = 1 per cell.** One trial per experiment × condition. Temperature is 0, but Gemini 2.5 Flash generation is not guaranteed deterministic. Thinking ran at the model default (`thinking_config`/`thinking_budget` null; reasoning tokens were reported). No variance estimate is possible. The six experiments are heterogeneous tasks, not replicates (`MODULAR_METRIC_DEFINITIONS.md:82`).
2. **Attribution of the C/02_without_schema failure.** The plan text was correct, and the deterministic reader dropped A8 by misreading "Dilution 1: 3x" as "1:3". The tool nevertheless returned `valid: true` while printing from an unprepared well. Should this count as a model failure, a harness/representation failure, or both? It also shows a validator gap: printing from a well that the plan never prepares compiles successfully.
3. **Construct validity of the skills ablation.** The control never read a skill, so "without skills" removes only an unused index and tool binding. Procedural guidance is duplicated in the prompts, tool descriptions and error messages.
4. **Construct validity of the tools and memory ablations.** Both have system prompts identical to the control. The tools condition advertises unbound tools: the model called the unbound `set_experiment_plan` in 6/6 Part 1 sessions, and the Part 2 prompt names `prepare_reproduction_resources`. Part 2 outcomes in 04 and 05 are determined by construction or by upstream dependency (no saved record, no recall tools). They are not independent observations.
5. **Asymmetric scoring between schema and no-schema.**
   - Prose claims are never machine-verified (`None`, which passes `is not False`).
   - Schema conditions get automatic format-recovery turns.
   - Science for a tools-off agent can be scored from a structured `proposed_plan` only when schema is on.
   - The primary `complete_success` for 02_without_schema (A, B, D, E, F = True) disagrees with the legacy assessment (False), because Part 2 never saved memory and the prose claims are unreviewed.
6. **Self-referential control verdict.** `same_configuration_as_control` is trivially true for controls. Full normalized-configuration equality is stricter than scientific equivalence (acknowledged at `MODULAR_ABLATION_STUDY.md:75`). An ablation choosing a different but scientifically equivalent representation would FAIL. That did not occur in this run.
7. **Provider-side implicit caching** links sessions at the token and latency level (26/60 first requests had cached tokens). This affects efficiency comparisons and run-order effects, not, as far as can be verified, outputs.
8. **Machine and provenance.** The collection was produced on the WORK laptop (`C:\01_agents`, env `LLM`, user `iyersn`) and copied here. The snapshot matches this repository except for one post-run edit, in `modular_evaluation.py`, whose default behaviour is equivalent. I did not verify that the WORK checkout at commit `59da922` equals this repository's history; the snapshot is the authoritative source.
9. **Minor documentation mismatches.**
   - `MODULAR_METRIC_DEFINITIONS.md` states rules version `observable-performance-2.0.0`, while the manifest records `performance_version` `observable-performance-2.1.0`.
   - `MODULAR_ABLATION_STUDY.md` says "seven allowlisted modules", while the code allowlists 10.
   - The `fresh_session.transport_only_reused` flag is `false` despite the shared persistent transport.
10. **validate_current_configuration** was called once in 60 sessions, and that call failed. Validation-related outcomes therefore rest almost entirely on `set_experiment_plan`'s embedded resolution and on the compiler.

### Process note (transparency)

To confirm item 2, I ran the snapshot's deterministic `text_plan.read_text_plan` offline on the stored plan string. That run imported code from `COLL\provenance\source` and created `__pycache__` bytecode inside the collection. The coordinator removed it, and I verified that 0 `__pycache__`/`.pyc` entries remain in `COLL`. All other analysis read collection files as text or data only. No LLM call, robot command, ablation run or git command was executed.
