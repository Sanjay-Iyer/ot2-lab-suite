# Reusable NanoDrop architecture and execution

**Current: study 4.0.0 (2 December 2026).** A-F Part 2 now includes persistent virtual tip/paper usage and explicit
fresh-consumable preparation. The standardized runner uses one active Python environment for workers and simulation.
See [WORK_AF_DIGITAL_TWIN.md](WORK_AF_DIGITAL_TWIN.md) for current methods and commands. The 3.x results/methods below
describe the earlier recipe-only recall task and must not be pooled with 4.0.0.

Implementation: `nanodrop-modular-3.0.0`; scientific evaluator: `nanodrop-modular-evaluator-3.0.0`; observational performance rules: `observable-performance-2.0.0` (two categories added for D-F: `dilution_stock`, `synthesis_procedure`).

**3.0.0 (1 December 2026): experiments D, E and F.** D synthesizes gold nanoparticles on the hot plate; E dilutes and prints an existing gold nanoparticle stock; F synthesizes, then dilutes and prints the product. Every request A-F now uses one study instrument configuration, `configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml` (protocol v20: the v19 deck plus a Temperature Module GEN2 hot plate with a 24-tube aluminum block in slot 3 and three further rack liquids), instead of the GUI default. With synthesis off, protocol v20 moves exactly like v19 (tested). See [SYNTHESIS_EXPERIMENTS_DEF.md](SYNTHESIS_EXPERIMENTS_DEF.md). **Controls collected with 2.x cannot be reused as `--control-reference` for 3.0.0** (component hashes, starting configuration and evaluator version all differ): collect A-F controls with 3.0.0.

The redesign reuses `scripts/experiments/run_standardized_ablation.py`, the existing fresh-process model loop, deterministic calculator/compiler/exporter, local Opentrons simulator, verified YAML memory, event logger, network diagnostics, bounded retries and collection request pacing. Authentication, Conda environments, robot/network configuration and historical collections are unchanged. No autonomous LLM trials are run as part of implementation verification.

## Responsibilities and differences from the historical study

| Layer | New responsibility |
|---|---|
| Scientist Part 1 message | Complete experiment-specific factors, volumes, wells, print mapping, drops and replicates |
| Skills | Recipe-free, reusable scientific/procedural guidance; seven allowlisted modules |
| Schemas | Existing variable-length ScientificPlan/Sample/FinalAnswer models; representation/arithmetic constraints, no expected recipe |
| Tools | The same parameterized calculation, complete-plan setting, validation, generation and simulation functions |
| Memory | Same verified completed records, recall, explicit restoration and source-linked reproduction |
| Instrument config | Existing deck, pipette, sources, limits and release parameters |
| Harness | Existing orchestration, with a new versioned study mode and parent-side analysis |
| Independent evaluator | A common implementation with inaccessible canonical fixtures; corresponding successful controls |

The historical `skills/ablation_procedures/nanodrop_standardized_ablation.md` and all old collections/reports/snapshots remain intact. `--study legacy` (also the compatibility default) retains that previous route. Use **`--study modular`** for the redesigned study. HOME results default to **`ablation_results_generalized/`**; the WORK profile defaults both studies to the short **`C:\01_agents`** root. An explicit `--output` wins. Every collection creates a new timestamped subdirectory; existing collections are preserved.

The previous named-procedure task withheld recipe values when skills were removed. The new Part 1 prompts supply every scientific parameter in every condition. This tests the contribution of reusable guidance rather than whether a model can guess an undisclosed recipe. The new base system prompt retains hardware, truthful reporting and basic tool operation but moves substantial procedural sequencing into skills. It no longer supplies the startup scientific recipe in the HumanMessage. Generic native tool descriptions and hardware topology remain in every condition.

## Skill library and reuse

`skills/SKILLS_INDEX.md` discovers independent-dilution, liquid-transfer, sample-mapping, paper-printing, experimental-validation, experimental-reproduction and nanodrop. Their files are organized under `skills/scientific/`, `skills/laboratory/` and `skills/workflows/`.

`read_skill("nanodrop")` returns the high-level workflow and its six dependencies in one call, with individual versions, hashes, character/byte sizes and a composed-content fingerprint. Individual modules remain independently retrievable. This adapts existing dilution/printing/compiler semantics without copying the older interactive-edit examples or hardcoded study recipe. The skill library is not modified between requests. A calibration workflow can retrieve dilution/mapping/transfer modules without paper-printing.

The current backend supports variable sample counts within its configured plate, arbitrary supported factors, one preparation/drop volume per run, a single dilution-plate column with selectable rows, and explicit paper mapping. Unsupported mixed per-sample volumes, unsupported mappings or missing concentration units require clarification; neither skills nor tools silently change the scientific request. Existing deterministic rounding/splitting remains authoritative.

## Requests, hidden targets and ablations

Exact supplied Part 1 prompts are in `configs/experiments/nanodrop_modular/requests.yaml`. Independently specified canonical targets are in `expected.yaml` beside it. Only the parent evaluator reads targets. Worker specs carry the current scientist prompt, generic mode and ordinary run identifiers, never a target fixture, control configuration or original Part 1 prompt in Part 2. The allowlisted skill reader cannot retrieve fixture files, historical recipes or arbitrary paths.

| Request | Factors | Preparation | Dilution wells | Paper positions | Drop |
|---|---|---|---|---|---|
| A | 3, 7, 12 | 140 µL | B10, D10, F10 | A2, C2, E2 | 4 µL |
| C | 4, 8 | 120 µL | B6, H6 | D2, F2 | 8 µL |
| E | 3, 6, 9, 12, 15 | 200 µL | A8–E8 | A10–E10 | 4 µL |

(The table above uses the original A/C/E names; they are A/B/C now.) Added in 3.0.0:

| Request | Synthesis (hot-plate tube: additions in order; heating) | Stock | Factors | Preparation | Dilution wells | Paper positions | Drop |
|---|---|---|---|---|---|---|---|
| D | A1: 240 µL water, 300 µL gold precursor, 60 µL reducing agent; 50 °C, 60 min | — (no dilution, no printing) | — | — | — | — | — |
| E | — | gold nanoparticle stock (rack) | 2, 4, 8 | 150 µL | C3, D3, E3 | B5, C5, D5 | 5 µL |
| F | B2: 200 µL water, 250 µL gold precursor, 50 µL reducing agent; 50 °C, 60 min | the synthesis product | 2, 5 | 100 µL | A5, B5 | F1, G1 | 4 µL |

All use independent preparation, one drop per position and one replicate. The same generic schemas/tools/compiler/skills/harness handle all requests; only the scientist prompt and independent target change. Essential hardware and within-session tool feedback remain available even without skills.

| Condition | Agent-facing plan/final contracts | Skill index/retrieval | Five laboratory functions | Three memory functions |
|---|---|---|---|---|
| Control | On | On | On | On |
| Without schema | Prose interface | On | On | On |
| Without skills | On | Off | On | On |
| Without tools | On | On | Off | On |
| Without memory | On | On | On | Off |

Schema removal retains native function argument schemas and the compiler's internal typed data. Tool removal retains skill and memory functions, without an alternate execution path. Memory removal retains audit artifacts but gives the fresh Part 2 process no way to read them as history. No skill/calculator route is artificially required for passing if another valid observable workflow succeeds.

## Matrix, benchmark and controls

The full matrix is six requests (A-F) × five conditions × two parts = **30 two-part trials / 60 fresh sessions**, per replicate (three requests / 30 sessions before 3.0.0). The experiment IDs were renamed from A/C/E to A/B/C on 30 November 2026 (C became B, E became C; request and target content unchanged; fixtures version 2.1.0); collections made before that use the old IDs. All selected controls (A-F) for the selected replicates run before any ablation. If any control fails, all requested controls are still attempted and ablations are NOT RUN, unless `--continue-after-failed-control` is given: then every ablation still runs, the manifest records `control_gate.bypassed: true`, and each trial records `paired_control_passed` (false for every condition of an experiment/trial whose control failed). Such trials are exploratory, not control-validated, and the summary says so. A canonical control is mandatory for the modular benchmark. Ablation-only commands require a completed passing `--control-reference` collection with identical agent/scientific components, scientific requests/targets, model/provider, dependencies and generation/pacing limits. Validation happens before workers start and supplies no source history or memory to agents. Reference controls are labelled as previously collected, with their costs excluded from new-session totals. See [WORK_SEPARATE_ABLATIONS.md](WORK_SEPARATE_ABLATIONS.md) for exact separate-run commands, validation rules and timing guidance. There is no in-place conversation resume.

Primary P1 PASS requires canonical scientific correctness, the same complete normalized configuration as the corresponding successful control, valid generated protocol and successful agent-triggered simulation. P1 persistence is reported separately: a memory-ablated P1 may PASS scientific execution while failing the save step. P2 additionally requires legitimate source-linked recall/restoration, unchanged source configuration and a new simulation. Guessing an identical recipe without memory cannot pass recall. Exact source YAML/Python fidelity remains a separate endpoint, including faithful reproduction of an incorrect source.

No candidate -> scientific NOT ASSESSED, although missing execution/history may make the primary task FAIL. Network/provider/evaluator interruptions are INCONCLUSIVE and excluded from architectural success-rate denominators. If interrupted P1 leaves no verified source, source-dependent P2 is also INCONCLUSIVE rather than an architectural failure. No-schema/no-skills success, lower costs and valid alternative action ordering are preserved. Full normalized configuration equality is deliberately stricter than all possible meanings of scientific equivalence; this limitation is explicit.

Evaluator correction 2.0.1: Part 2 reporting no longer requires saving another memory record, because the supplied prompt asks only for recall/restoration/reproduction. Part 1 saving and explicit false-claim checks are retained. Previously collected modular assessments are corrected only with the explicit offline `--correct-part2-reporting` option, with original assessments, before/after hashes and evaluator-source audit records preserved. Primary science is not rescored, and no new model/simulation trial is performed. See WORK_SEPARATE_ABLATIONS.md for the exact correction command and publication disclosure.

## Performance and evidence

Rules and field definitions are in [MODULAR_METRIC_DEFINITIONS.md](MODULAR_METRIC_DEFINITIONS.md), copied into every collection. No explanation prompts, hidden reasoning extraction, extra model requests or evaluator feedback are introduced. Raw provider usage remains in events, with separate prompt/candidate/thought/cache/total counts and missing values preserved. Analyses occur after both sessions finish and remain outside the agent context.

Each session saves existing conversation/events/results/protocol/YAML/simulation evidence plus performance_metrics.json, performance_summary.md, llm_invocations.csv, tool_invocations.csv, decision_trace.csv/.jsonl, decision_milestones.csv, error_corrections.csv, workflow_trace.md, skill_usage.json and timing_breakdown.json. Decisions are event-linked, category-based observations rather than private reasoning. Accuracy includes its numerator/denominator and is accompanied by coverage. Raw prose intent and unverified semantic fidelity remain labelled, not fabricated.

Collection layout:

```text
<COLLECTION_ROOT>/TIMESTAMP/  (HOME: ablation_results_generalized; WORK: C:\01_agents)
  experiment_A/01_control/trial_001/part1_initial_experiment/
  experiment_A/01_control/trial_001/part2_recalled_experiment/
  experiment_A/02_without_schema/...
  experiment_B/...
  experiment_C/...
  STUDY_SUMMARY.md
  STUDY_METRICS.csv / STUDY_METRICS.json
  STUDY_RESULTS.xlsx
  primary_results.csv / ablation_results.csv / ablation_summary.md
  DECISION_MILESTONES.csv / COMPONENT_REUSE.csv
  CONTROL_RELATIVE.csv / DESCRIPTIVE_STATISTICS.csv
  RUNTIME_TOTALS.csv
  METRIC_DEFINITIONS.md / generalizability.json
  experiment_manifest.json / provenance/ / request_pacing_state.json
  figures/  (optional: 16 PNG/SVG figures when --figures is requested)
```

Each experiment directory also has experiment_summary.md, experiment_metrics.csv/.json and ablation_comparison.md/.csv. The 20-sheet workbook (17 before 3.0.0) covers overview, primary matrix, one sheet per request A-F (unselected requests labelled NOT RUN), sessions and condition totals, LLM/tool usage, decisions/milestones/errors, skills/schema, timing, reuse, infrastructure and definitions. Headers freeze/filter, unavailable data remain explicit, numeric units are defined, and PASS/FAIL/INCONCLUSIVE formatting is consistent. It is a static export generated from the saved machine-readable evidence. Data/workbook export runs once after collection, outside agent timing; reporting and retrospective analysis time are separately recorded. Figures are **off by default**. Opt in with `--figures`, or use `scripts/experiments/regenerate_ablation_reports.py --collection PATH --figures` later without model/simulator calls. Optional plotting errors are logged separately and cannot prevent scientific data and manifest finalization. Data-only regeneration backs up the original reporting files and preserves per-session evidence, scientific outcomes, component hashes and original timing.

Component fingerprints record skill files, schema JSON and selected agent/harness/compiler/exporter/performance implementations. Observed modification counts are zero only if every recorded fingerprint matches the baseline; otherwise unknown, never presumed zero. Input/target fixture changes are distinguished from implementation changes. Hash equality is not a complete environment attestation.

## Offline verification and limitations

Use the existing HOME `ai` environment. The focused tests cover A-F JSON and prose representations (D/E/F synthesis and stock mutations included), scientific mutations, actual deterministic compilation/export/simulation, interface boundaries, all-controls-first scheduling, 30-session isolation, missing-token/retry handling, first-attempt/correction traces, factor-to-well associations, milestones, paired controls, Excel and figure export. Synthetic example outputs are explicitly labelled OFFLINE SYNTHETIC TRACE — NOT LLM RESULTS. Deterministic simulator checks establish compatibility, not successful autonomous agent behavior.

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
conda activate ai
python -m pytest tests/test_modular_ablation.py tests/test_modular_performance.py tests/test_standardized_ablation.py tests/test_standardized_network_diagnostics.py -q -p no:cacheprovider
```

One trial across three different requests gives descriptive generalizability observations, not statistical significance or universal component necessity. Repetitions are supported with --trials. Ambiguous prose, absent metrics, unknown internal skill use, unavailable billing and provider latency decomposition stay explicit. Timing adjustments do not measure pure reasoning. No physical accuracy, precision or paper deposition quality is established.

Verification completed on HOME on 30 November 2026 using the existing `ai` environment and Opentrons 9.0.0: the integrated suite passed **141 tests**, including actual deterministic A/C/E simulations and the existing network/retry regressions. After workbook layout improvements, **31 performance/reporting tests** passed; two final focused checks verified authoritative evidence references and inconclusive denominators. Independent architecture and observable-metrics reviewers found no remaining blocking issue in their focused final passes. All **2,274 historical evidence files plus five protected source/configuration files** retained their original SHA-256 hashes. The 17-sheet synthetic workbook was imported/rendered with the bundled spreadsheet runtime, and all 16 PNG/SVG figure pairs were inspected. No live LLM, Google endpoint or robot call was made, and no packages, credentials, network settings or environments were changed.

Local offline evidence is under `.test_tmp/modular_20261130/`: `final_checks.xml`, `reporting_checks.xml`, `workbook_path_checks.xml`, `preservation_after.json`, reviewer notes, A/C/E simulation logs under `pytest_final/`, and a clearly labelled `offline_example/` containing session/experiment summaries, workbook and figures. These derived test artifacts are ignored by Git and are not autonomous study results.

The final active-runtime aggregation and complete export checks also passed (2 tests; `export_checks.xml`). Experiment/condition runtimes sum recorded, non-overlapping active trial windows with measured/attempted counts; collection setup, gaps and final reporting are kept distinct.

## HOME future execution

These commands will invoke the configured model; they were **not** executed during implementation. Existing HOME API-key configuration is retained. The simulator uses the current existing `ai` interpreter (Opentrons is already installed here).

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
conda activate ai
$simPython = (python -c "import sys; print(sys.executable)").Trim()
$model = (python -c "from src.core.config import Config; print(Config.get_gemini_model())").Trim()
$modularArgs = @(
    '--study', 'modular', '--experiments', 'all'
    '--profile', 'configs/home/agent.yaml', '--model', $model
    '--simulator-python', $simPython
    '--temperature', '0', '--max-turns', '18', '--max-retries', '3'
    '--request-interval', '25', '--llm-timeout', '60'
)
python scripts/experiments/run_standardized_ablation.py @modularArgs --allow-ablations --conditions all --trials 1
```

That single command includes all six control sessions before the 24 ablation sessions. Do not run a separate control collection first unless intentionally spending calls on that separate check. For controls only, replace the last line with --conditions 01_control --trials 1. For repeated full matrices, change --trials to3 or5 (90 or150 sessions if every control gate passes). No complete result is guaranteed or filled in before actual collection.

## Git transfer: manual HOME commit and push

No commit or push is performed automatically. Review only the implementation paths:

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$modularPaths = @(
    '.gitignore'
    'requirements-ablation-reporting.txt'
    'skills/SKILLS_INDEX.md'
    'skills/scientific/independent_dilution.md'
    'skills/laboratory/liquid_transfer.md'
    'skills/laboratory/sample_mapping.md'
    'skills/laboratory/paper_printing.md'
    'skills/laboratory/experimental_validation.md'
    'skills/workflows/experimental_reproduction.md'
    'skills/workflows/nanodrop.md'
    'configs/experiments/nanodrop_modular/requests.yaml'
    'configs/experiments/nanodrop_modular/expected.yaml'
    'src/agents/dye_demo/component_ablation/skill_library.py'
    'src/agents/dye_demo/component_ablation/modular_evaluation.py'
    'src/agents/dye_demo/component_ablation/performance_usage.py'
    'src/agents/dye_demo/component_ablation/performance.py'
    'src/agents/dye_demo/component_ablation/performance_reporting.py'
    'src/agents/dye_demo/component_ablation/standardized.py'
    'src/agents/dye_demo/component_ablation/standardized_agent.py'
    'tests/test_modular_ablation.py'
    'tests/test_modular_performance.py'
    'docs/ai_dye_demo/MODULAR_ABLATION_STUDY.md'
    'docs/ai_dye_demo/MODULAR_METRIC_DEFINITIONS.md'
)
git status --short
git add -- $modularPaths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $modularPaths
if ($LASTEXITCODE -ne 0) { throw 'Resolve staged whitespace errors.' }
git diff --cached -- $modularPaths
git commit --only -m "Generalize NanoDrop ablations and add observable performance reporting" -- $modularPaths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed; stop here.' }
git push origin 01_paper
```

Historical evidence, reports, .env, robot configuration and generated study outputs are not staged by these commands.

## WORK pull and future execution

Use the existing single `LLM` environment and preserve Vertex/ADC authentication. Do not create another environment or reauthenticate for this change.

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git status --short
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; preserve local changes and stop here.' }

conda activate LLM
$simPython = (python -c "import sys; print(sys.executable)").Trim()
$model = (python -c "from src.core.config import Config; print(Config.get_gemini_model())").Trim()
# Select a different available model here if desired, before building the arguments.
# $model = 'gemini-2.5-flash'

$modularArgs = @(
    '--study', 'modular', '--experiments', 'all'
    '--profile', 'configs/work/agent.yaml', '--model', $model
    '--simulator-python', $simPython
    '--temperature', '0', '--max-turns', '18', '--max-retries', '3'
    '--request-interval', '25', '--llm-timeout', '60'
)
python scripts/experiments/run_standardized_ablation.py @modularArgs --allow-ablations --conditions all --trials 1
```

The existing cached `configs/robot.yaml` -> `capabilities.max_protocol_api_version: '2.15'` is required to keep protocol generation from trying physical capability discovery. The modular preflight checks the cache without contacting the robot. Do not use discovery, --live or robot HTTP commands for this study.

Data/workbook export requires openpyxl; Matplotlib is used only for optional figures. If openpyxl is missing on WORK, the runner stops **before any LLM call**. Reporting dependencies can be installed into the same existing environment if needed:

```powershell
python -m pip install -r requirements-ablation-reporting.txt
```

No packages are installed by the runner. The fixed request interval is a minimum between request starts across one collection, including fresh sessions/retries; it does not coordinate other applications or separate collections. Retry policy and diagnostics are unchanged. A nonzero final exit can reflect observed incomplete ablation tasks, not an implementation crash. Open STUDY_SUMMARY.md or STUDY_RESULTS.xlsx and inspect per-session performance_summary.md for exact failure evidence.
