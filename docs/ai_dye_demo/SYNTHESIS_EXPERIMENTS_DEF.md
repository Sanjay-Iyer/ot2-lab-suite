# Experiments D, E and F: hot-plate synthesis, nanoparticle printing, and both

**2 December 2026 update:** D/E/F scientific parameters are retained in study 4.0.0. A-F Part 2 now also remembers
used tips and printed paper positions, with explicit fresh virtual consumables before exact reproduction. See
[WORK_AF_DIGITAL_TWIN.md](WORK_AF_DIGITAL_TWIN.md). The 3.x AI observations below remain historical evidence;
they have not been rescored or represented as 4.0.0 trials.

Study version `nanodrop-modular-3.0.0`, evaluator `nanodrop-modular-evaluator-3.0.0`, protocol v20. Simulation only:
nothing here contacts the robot.

| | What the scientist asks for | Steps the robot runs |
|---|---|---|
| **D** | Synthesize gold nanoparticles: in hot-plate tube A1 add 240 µL water, then 300 µL gold precursor, then 60 µL reducing agent; heat at 50 °C for 60 min. No dilution or printing. | 3 additions (fresh tip each) → mix → heat 50 °C, hold 60 min → hot plate off |
| **E** | Dilute the existing gold nanoparticle stock 2×, 4×, 8× (150 µL each) in C3, D3, E3; print one 5 µL drop from each onto paper B5, C5, D5. | The normal dilution + print workflow, drawing the stock from the nanoparticle vial (A3) instead of the dye (A2) |
| **F** | Synthesize in tube B2 (200 µL water, 250 µL gold precursor, 50 µL reducing agent; 50 °C, 60 min), then dilute the product 2× and 5× (100 µL each) in A5, B5 and print one 4 µL drop from each onto F1, G1. | Synthesis as in D → dilutions drawn straight from the heated tube B2 → printing |

The request texts are in `configs/experiments/nanodrop_modular/requests.yaml`; the hidden targets the evaluator uses are
in `expected.yaml` beside them. A–C are unchanged.

## Hardware model (laboratory-owned instrument configuration)

`configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml` is the instrument configuration of every request
A–F. It is the v19 GUI default plus:

- **Hot plate** `deck.heater`: an Opentrons **Temperature Module GEN2** in **slot 3** holding the
  `opentrons_24_aluminumblock_nest_1.5ml_snapcap` block (tubes A1–D6, 37.9 mm deep). 4–95 °C. Additions are dispensed
  35 mm above the tube bottom, intended to remain above the liquid. Actual clearance and contamination control require
  physical verification. A tube holds 100–1000 µL in this model (100 µL minimum to mix/draw from). The product is drawn
  and mixed 1 mm / 3 mm above the bottom. These heights and working volumes are instrument assumptions.
- **Rack liquids** (role `reagent`): gold nanoparticle stock **A3**, gold precursor (HAuCl4) **A4**, reducing agent
  (sodium citrate) **B1**; water A1 and dye A2 as before.
- Slot and validated geometry settings for this supported Temperature Module/block belong in `deck.heater`.
  An arbitrary external hot plate is not supported by this driver; another device/block may require protocol and
  validation changes. Re-collect controls after any instrument or scientific implementation change.

The chemistry is modelled only as named liquids and volumes. The example does not specify reagent concentrations,
demonstrate nanoparticle formation, or establish yield, particle size or suitable printing properties. It is an
architectural workflow benchmark, not a validated synthesis recipe. The timed hold starts after the module reports
its block setpoint; the protocol does not measure liquid temperature or wait for cooling before F's dilutions.

## How it is built

| Piece | File |
|---|---|
| Shared synthesis rules: names, units, checks, product volume | `src/agents/dye_demo/synthesis.py` |
| Plan mirror (validator, compiler, evaluator) | `src/agents/dye_demo/plan.py` (`synthesis_operations`, `dilution.stock`) |
| Validator | `src/agents/dye_demo/validation.py` (synthesis checks; a synthesis-only run is allowed) |
| Robot protocol v20 | `src/protocols/printing/14_ai_agent_synthesis_dilution_print.py` (v19 untouched) |
| Agent plan schema | `standardized_support.ScientificPlan`: optional `stock` and `synthesis` |
| Plain-text reader (no-schema condition) | `component_ablation/text_plan.py` |
| Evaluator | `component_ablation/modular_evaluation.py`: checks what each target asks for **and** that the steps it does not ask for stay off |
| Skills | `nanoparticle-synthesis`, `hot-plate-heating`, `nanoparticle-workflow` (10 modules in all) |

Protocol v20 with synthesis off moves exactly like v19 (asserted against the recording fake OT-2), so A–C protocols
behave as before; they are built by v20 because the study now has one instrument file.

## Verification on HOME

Offline checks (no model): protocol v20 motion vs plan.py and v19 equivalence, validator/pre-flight refusals, A-F
structured and prose plans, A-F real simulations, D/E/F evaluator mutations, performance scoring, scheduling, control
references, reports. Run

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
conda activate ai
python -m pytest tests/test_synthesis_protocol_v20.py tests/test_modular_ablation.py tests/test_modular_performance.py tests/test_standardized_ablation.py tests/test_ablation_control_reference.py tests/test_printing_registry.py tests/test_standardized_network_diagnostics.py -q -p no:cacheprovider
```

AI (Gemini API key on HOME): results are recorded in the sections below.

### Completion checks on 1 December 2026

The continuation verified 250 distinct focused offline tests across the synthesis protocol, A-F modular study,
performance rules, legacy standardized study, saved-control references, workflow registry and network diagnostics.
The broad run passed 236 cases; the affected suite subsequently passed 87 cases, including ten additional
transfer/finite-volume cases. After the third reader fix below, the affected suite passed 91 cases and the legacy
reader suite passed 54 cases. Counts overlap: the union is 250, not their sum. JUnit records and the exact union are in
`.test_tmp/def_completion_20261201/offline_tests.xml`, `final_science.xml`, `printing_context.xml`, `legacy_reader.xml`
and `offline_summary.json`.

Two synthesis-only validation gaps were corrected: enabled mixing now obeys P20 volume/repetition bounds, and
synthesis transfers validate air gaps and transfer ceilings before splitting. Non-finite synthesis quantities are
rejected. Matching checks run in the standalone v20 preflight. The configured D/E/F scientific parameters did not
change. Existing in-process DNS diagnostics and their tests were restored from HEAD after identifying an unrelated
deletion in the incoming work; no network/authentication configuration changed.

All 3,639 registered artifacts in the six earlier development collections retained their recorded SHA-256 hashes
(`.test_tmp/def_completion_20261201/development_evidence_audit.json`). Original parser failures were preserved.
The new WORK guide's eight PowerShell blocks were parsed without executing them; its scoped transfer list covers
all 35 changed implementation/test/skill/documentation paths. No commit or push was performed.

The implementation after the synthesis safety checks has a different component fingerprint from the earlier
collections. Its AI confirmation uses `ablation_results_generalized/20261201_205730_832329`. An earlier launch,
`20261201_205522_441868`, was stopped before any model response because Codex's sandbox could not resolve the Gemini
hostname. DNS succeeded outside that sandbox, and the confirmation was relaunched with authorized network access.
Raw diagnostics remain in the interrupted collection; `.test_tmp/def_completion_20261201/sandbox_abort.json` records
the interruption. It is infrastructure evidence and has no scientific verdict. No Windows network settings changed.

The post-safety-check collection passed D/E/F controls and D/E without schema in both parts, with identical reproduced
Python files. F without schema failed for a newly observed reader defect: at Part 1 `events.jsonl` event/line 17 the
agent supplied all correct values, but wrote `A5 -> F1 (4 µL, 1 replicate)` under `Printing:`. The reader recognized
the mapping but lost its printing context when reading the volume. A later `A5 to F1: 4 µL droplet` form at event 29
lost the destination instead. The agent repeated these rejected plans until its 20-turn limit; no experiment was
saved, so Part 2 had no completed source. Classify the first failure as a software/representation-reader failure and
Part 2 as a downstream dependency failure, not incorrect chemistry. Original FAIL verdicts remain unchanged.

After that collection finished, the reader was corrected to inherit the explicit Printing heading for well mappings
and unit-bearing volumes. Three exact submitted forms plus a test against inventing printing context are regressions.
It imports no expected targets. D and E's actual successful plans also pass replay through the corrected reader
(`.test_tmp/def_completion_20261201/reader_replay.json`; no model or simulator calls). F is recollected with a fresh
paired control/schema collection `ablation_results_generalized/20261201_211843_250021`; these are separate source
versions, not a resumed failed trial or retrospective rescoring. Broader arbitrary prose still requires checking
the submitted text against the decoded plan before attributing a failure to scientific reasoning.

Manual reporting observation: in `20261201_205730_832329/experiment_D/01_control/trial_001/part2_recalled_experiment/`
`events.jsonl` event/line 34, the final summary incorrectly says dilution/printing followed the synthesis. The effective
dilution/printing flags in `config.yaml` and the executed protocol are off, as requested. The automated scientific
PASS and typed-reporting assessment are preserved; this unsupported prose claim is separately flagged in
`.test_tmp/def_completion_20261201/manual_observations.json`. It demonstrates why automated execution success cannot
certify every narrative claim or physical nanoparticle formation.

Use [WORK_DEF_QUICKSTART.md](WORK_DEF_QUICKSTART.md) for exact transfer, initialization and execution commands.

## Live AI check

HOME, 1 December 2026, Gemini `gemini-3.1-flash-lite` (API key, free tier), temperature 0, 20 turns, 3 retries,
6 s request interval, local Opentrons 9.0.0 simulator. Simulation only. These are single trials: they show the
pipeline works end to end with a real model, not a success rate.

**Controls** (`ablation_results_generalized/20261201_174646_843734`): D, E and F all **P1=PASS, P2=PASS**, Part 1 saved,
complete_success=True, 35 model requests in total (5-6 per session). In F the agent submitted
`stock: "synthesis_product"`, the B2 synthesis with its three ordered additions at 50 °C / 60 min and both dilutions with
correct stock/water volumes; in E it named the nanoparticle stock; in D it set the synthesis only.

**First ablation pass (D) found a reader defect, now fixed.** In the without-schema condition the agent's first plan
was correct ("Synthesize gold nanoparticles in hot plate tube A1: 1. Add 240 µL water. 2. Add 300 µL gold precursor.
…"), but the text reader recognised synthesis only sentence by sentence, so list items without a heating word were
missed; it also let stray lines ("Final volume: 600 µL") reach the switched-off dilution settings. The reader now keeps
a synthesis block together until a dilution/print line starts, and ignores dilution/print values when the plan makes
none. Both exact live texts are regression tests (`test_live_no_schema_synthesis_plans_are_read_as_written`). Because
`text_plan.py` is part of the component fingerprint, the controls above could no longer serve as references, so D, E and
F were re-collected on that code version as one collection each (control + four ablations).

**Second reader defect (F, without schema), now fixed.** The agent wrote a correct sectioned plan whose stock was a
line of its own ("- Stock: synthesis product" under "Dilution:"); the reader looked for the stock only in sentences
about diluting and fell back to the dye, so the evaluator correctly failed the resulting configuration. An explicit
`Stock:` line now names the stock and is never read as a synthesis step (regression test with the exact text).

**Development results across source versions (single trials, P1/P2 primary outcome):**

| Request | Control | Without schema | Without skills | Without tools | Without memory |
|---|---|---|---|---|---|
| D | PASS / PASS | PASS / PASS | PASS / PASS | FAIL / FAIL | PASS / FAIL |
| E | PASS / PASS | PASS / PASS | PASS / PASS | FAIL / FAIL | PASS / FAIL |
| F | PASS / PASS | PASS / PASS | PASS / PASS | FAIL / FAIL | PASS / FAIL |

Without tools the agent cannot generate or simulate (by design); without memory Part 2 has nothing to recall (by
design). Collections: `20261201_180658_662456` (D, all conditions), `20261201_182302_100334` (E, all conditions),
`20261201_183605_696638` (F, all conditions; its without-schema cell is the pre-fix FAIL) and the final-code
confirmation `20261201_184738_846671` (D/E/F control + without schema, complete_success=True). The skills/tools/memory
conditions use the structured interface, which the two reader fixes do not touch. This table combines those earlier
arms with the later control/schema confirmations; it is not one matched final-source collection. The six development
collections, including `20261201_175228_512768` (D ablations before the first reader fix), recorded 386 model invocations
in total (35 + 72 + 72 + 74 + 65 + 68). In `20261201_180658_662456`, D without-skills Part 1 recovered a Google 503 and
D control Part 2 recovered a 504; E control Part 1 recovered a 504 in `20261201_182302_100334`. Original failed runs and
source snapshots are preserved. These are HOME API-key engineering checks; collect a matched, replicated Vertex
study on WORK for manuscript results.

Successful no-schema and no-skills trials show no observable scientific degradation in these explicit-parameter
requests; they do not establish that either component is unnecessary for other tasks. No-tools failure establishes
that this harness requires its execution capabilities to generate and simulate a protocol. No-memory Part 2 failure
establishes a restoration dependency under fresh-session isolation; it does not demonstrate loss of general chemical
reasoning. A correctly proposed plan without execution and appropriate abstention without history must be distinguished
from an incorrect physical plan. Inspect per-part decisions and actual calls when interpreting these outcomes.

## Latest HOME outcome and remaining collection work

The post-safety-check collection (`20261201_205730_832329`, 20:57:30–21:13:31 EST) recorded 79 model invocations,
78 returned turns, one recovered provider timeout, 67 tool calls and 410,057 observed tokens. Its 705 registered
artifacts matched their hashes; event IDs/timestamps and invocation counts were verified. Its F/no-schema FAIL is
the reader defect described above, not a chemically wrong submitted plan. All other paired cells passed.

The fresh F collection after the printing-context fix (`20261201_211843_250021`, 21:18:43–21:22:02 EST) recorded
19 invocations, 18 returned turns, 15 tool calls and 80,883 observed tokens. Its 407 registered artifacts match their
hashes and its source fingerprint matches the delivered code. F control passed both parts with identical reproduced
Python files. F without schema submitted the correct plan and successfully generated and simulated it, then hit an
HTTP 429 explicitly naming the model's **500-request/day free-tier quota** before the next model response could
trigger saving. There was no automatic retry of that failure. No completed memory record existed for Part 2, which
appropriately reported the missing history. Both primary outcomes are **INCONCLUSIVE**, not scientific FAIL/PASS.
In its Part 1 `events.jsonl`, event/line 18 accepts the correct decoded plan and event/line 30 records the successful
simulation. Its generated `protocol.py` is byte-identical to its matched control's Part 1 protocol; that does not
replace the missing save/recall evidence.

| Request | Control P1 / P2 | Without schema P1 / P2 | Evidence and source scope |
|---|---|---|---|
| D | PASS / PASS | PASS / PASS | `20261201_205730_832329`, before final printing-context extension; actual D plan passes current-reader replay |
| E | PASS / PASS | PASS / PASS | Same collection/source scope; actual E plan passes current-reader replay |
| F | PASS / PASS | INCONCLUSIVE / INCONCLUSIVE | `20261201_211843_250021`, delivered source; correct no-schema generation/simulation, quota interrupted saving |

Per-part token/call/runtime records and hash checks are saved as
`.test_tmp/def_completion_20261201/20261201_205730_832329_sessions.csv`, `20261201_205730_832329_audit.json`,
`20261201_211843_250021_sessions.csv` and `20261201_211843_250021_audit.json`. Original collection-level CSV/JSON/XLSX
files contain the full performance analysis. Token totals are provider-reported observed usage, not a billing audit.
Across the eight completed HOME development collections there are 484 logged model invocations; other project
activity/provider quota accounting cannot be inferred from that number. The interrupted sandbox attempt separately
recorded three failed invocations without responses. No further model calls were made after the quota-limited
collection completed.

**Release status:** D/E/F implementation, data reporting and all five component bindings are ready for WORK simulation
runs. Offline checks pass. Actual AI has exercised all three workflows and all ablation conditions during development,
but there is **no completed all-five-condition collection on one final source fingerprint**, and final F/no-schema
persistence/recall remains unconfirmed because of quota. Use a fresh matched collection on WORK; the guide preserves
its existing Vertex/ADC setup. Do not pool development source versions or relabel inconclusive cells as successes.
Physical nanoparticle production and compatibility with an arbitrary external hot plate have not been validated.
