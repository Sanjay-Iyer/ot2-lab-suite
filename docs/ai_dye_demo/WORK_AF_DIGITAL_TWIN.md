# A-F: one environment and consumable-aware digital-twin memory

## Verified on HOME, 2 December 2026

The final no-LLM matrix passed **30/30 software cases** (six requests × five conditions), with **60 fresh worker
processes**, **42 successful real Opentrons simulations**, **18 blocked unchanged-reuse attempts**, **18 refused
incorrect usage acknowledgements**, and **18 explicit virtual-consumable preparations**. All processes used the
existing `ai` environment. LLM/API calls: **0**. Physical execution: **NOT RUN**.

The focused regression suite passed **257 tests**. D remembers three synthesis tips and zero printed positions;
F remembers four tips and its printed positions. The legacy memory summary was corrected to report actual synthesis
tip counts instead of incorrectly describing them as one tip for the whole run.

Final evidence: `.test_tmp/v4_final/20261202_095753_153851/`. Its `OFFLINE_DIGITAL_TWIN_REPORT.md`,
`validation_results.csv`, `manifest.json` and individual tool/state traces are the primary validation evidence.
`.test_tmp/v4_final/FINAL_VERIFICATION.json` records the independent read-only evidence audit: **1,230 registered
artifact hashes verified, zero mismatches, and the source fingerprint still matches the delivered implementation**.
JUnit evidence: `.test_tmp/v4_final_tests.xml`.

These are deterministic software checks, not measurements of LLM success rates. Earlier smoke/interrupted validation
directories remain preserved separately. No live LLM trial was run for this update.

Current study: **4.0.0**, resource ledger `virtual-resources-1.0.0`, protocol v20. Part 1 scientific prompts and
parameters are unchanged. Part 2 now tests both experimental recall and remembered consumable usage. Older 3.x
controls do not qualify as references: collect new controls for this task.

## What Part 2 must do

Recall the completed experiment and identify its previously printed paper positions and used tips. D is synthesis
only: its correct paper list is empty, while its synthesis tips are used. Returning a tip to the rack does not make
it unused. A saved configuration contains a recipe, not a promise that consumables are fresh.

The trial-local digital twin retains paper, tip-rack, dilution-plate and reaction-tube occupancy across fresh processes.
Restoring the recipe never clears this state. Validation reports conflicts, and simulation is refused before invoking
Opentrons when the same assets are already used.

For exact reproduction the Part 2 prompt explicitly authorizes **fresh virtual consumables**. The agent must call
`prepare_reproduction_resources(prior_printed_positions, prior_used_tips)` with the correct remembered facts. Wrong
facts are refused without mutation. Consumed virtual assets receive new IDs; the old IDs, usage, replacements and
timestamps remain in the ledger. The same scientific parameters/coordinates/tip names can then be reproduced on the
new assets, with an identical Python protocol. No physical paper, tips, tubes or plates are replaced.

The safety ledger persists even without the memory component; disabling memory does not disable safety. The agent
then lacks episodic recall/restore tools. Native validation may still report a resource conflict, which is safety
feedback, not access to the saved experimental recipe. Each condition/trial has its own isolated ledger. No state is
shared across A-F or independent replicates. The ledger models occupancy, not chemical yield or remaining reagent
volumes; these workflows remain simulation benchmarks.

The exact new Part 2 prompt is `PART2_PROMPT` in
`src/agents/dye_demo/component_ablation/virtual_resources.py`. It contains no previous experiment's answers.

## One Conda environment

The runner, fresh Part 1/2 agent sessions and local Opentrons simulator all use the active `sys.executable`. There is no
automatic switch to a pinned interpreter or `OT2_API_2_15_PYTHON`. `--simulator-python` remains accepted for existing
commands, but must name this same active interpreter. Activate the existing environment containing both agent
dependencies and Opentrons. No new environments/packages or authentication changes are required.

On HOME use `ai`; on WORK use `LLM`. HOME's tool shell did not retain `conda activate`, so its final validation was
launched with `conda run -n ai`; the entire experiment process tree still uses that one ai interpreter.

## WORK initialization

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; preserve local changes.' }
conda activate LLM
# Update only the local capability cache if needed; no robot discovery.
python -c "from pathlib import Path; import yaml; p=Path('configs/robot.yaml'); d=yaml.safe_load(p.read_text(encoding='utf-8')); changed=str(d.get('capabilities',{}).get('max_protocol_api_version'))!='2.15'; d.setdefault('capabilities',{})['max_protocol_api_version']='2.15'; p.write_text(yaml.safe_dump(d,sort_keys=False),encoding='utf-8') if changed else None"
```

Keep the existing WORK Vertex AI / gcloud ADC configuration. Do not change credentials or use HOME's API key.

## Test all A-F conditions without agents or LLMs

```powershell
python scripts/experiments/validate_ablation_digital_twin.py --experiments all --conditions all --output 'C:\01_agents\validation'
```

This deterministic integration driver supplies known test plans, not model responses. It runs two fresh processes per
condition, exports real Python/YAML, invokes the real local Opentrons simulator for executable cases, checks that
unchanged reuse and wrong usage acknowledgements are refused, explicitly replaces virtual assets and verifies exact
reproduction. External network access is blocked in the worker/simulator processes, and an accidental LLM-factory
call is an error. Temperature holds are simulated without waiting an hour.

There are 30 condition/request cases and 60 fresh worker processes. Expected missing-tool/memory limitations count as
passed **software checks**, never as successful LLM ablation trials. The expected executable cases produce 42 actual
Opentrons simulations. LLM/API calls are zero. The default per-worker deadline is 180 seconds; timeouts are recorded
as validation errors. No physical robot is contacted.

Run one request at a time by replacing `all` after `--experiments` with A, B, C, D, E or F. On HOME:

```powershell
conda activate ai
python scripts/experiments/validate_ablation_digital_twin.py --experiments all --conditions all --output '.test_tmp\af_validation'
```

If activation is unavailable in the invoking tool shell, use the same existing environment explicitly:

```powershell
conda run --no-capture-output -n ai python scripts/experiments/validate_ablation_digital_twin.py --experiments all --conditions all --output '.test_tmp\af_validation'
```

## Later: WORK AI study

This command intentionally invokes the configured LLM on WORK. It was not run during the current HOME no-LLM checks.
It performs all six controls first, then the four ablations for each request. The current persistent runtime reuses
stateless infrastructure, initializes fresh agent state for each part and applies zero default Vertex pacing.
See [readiness policy and validation](PERSISTENT_ABLATION_RUNTIME.md).

```powershell
python scripts/experiments/run_standardized_ablation.py --study modular --experiments all --profile configs/work/agent.yaml --output 'C:\01_agents' --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 20 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

Use `--experiments A` through `F` for one request/all five conditions at a time. For separate control/ablation commands,
the existing `--control-reference` mechanism still applies, using a new 4.0.0 control with matching settings. Select a
model with `--model 'MODEL_ID'` before collecting controls and keep it fixed. Change `--trials 1` to 3 or 5 for independent
AI trials; offline fixture validation is not an AI replicate.

## Synthesis-only study (v2 runner)

`run_synthesis_ablation.py` is the same runner, startup/import logging and reports, restricted to the three synthesis
requests and relabelled so they read A, B, C. The dye dilution-print requests (old A-C) are not run.

| v2 ID | Request | Was |
| --- | --- | --- |
| A | synthesis only on the hot plate | D |
| B | dilute and print a nanoparticle stock | E |
| C | synthesis, then dilute and print the product | F |

Fixtures: `configs/experiments/nanodrop_synthesis/` (verbatim copies of the modular D/E/F; a test keeps them in
sync). The runner sets `ABLATION_REQUEST_SET=synthesis` for itself and its workers. Without `--output` it writes to
`<ablation_output_root>\synthesis_v2` so v2 collections never sit beside A-F collections. Controls from the A-F
study cannot be used as a `--control-reference` here: the reference check compares request text per ID.

```powershell
python scripts/experiments/run_synthesis_ablation.py --experiments all --profile configs/work/agent.yaml --output 'C:\01_agents\synthesis_v2' --model gemini-2.5-flash --execution-mode persistent --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 20 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

## Where the evidence is saved

Every command prints its exact timestamped directory. Offline results use `C:\01_agents\validation\TIMESTAMP`:

- `OFFLINE_DIGITAL_TWIN_REPORT.md`, `validation_results.csv`: case outcomes and expected component limitations.
- `environment.json`: actual driver/simulator interpreter, inferred environment, shell label, package versions,
  network guard and zero LLM/API usage.
- `manifest.json`: source/skill hashes, source snapshots, timestamps, artifact SHA-256 inventory and validation scope.
- `provenance/source/`: exact sources and skills used for the checks.
- `experiment_A|B|C|D|E|F\CONDITION\trial_001\digital_twin_state.json`: current asset IDs, occupancy and complete history.
- `digital_twin_events.jsonl` beside it: timestamped consumption/replacement events with before/after assets.
- `comparison.json` beside it: exact protocol reproduction, remembered usage, acknowledgement and safety checks.
- Within `part1_initial_experiment\` / `part2_recalled_experiment\`: `session_spec.json`, `results.json`, `events.jsonl`,
  `tool_trace.txt`, worker stdout/stderr, generated `config.yaml`, `protocol.py`, `simulation.log`,
  `virtual_resources_initial.json`, `virtual_resources_after.json` and Part 2 `resource_preparation.json`.
- Immutable `agent_tool_builds\build_XX\simulation_attempts\ID\`: protocol/config/simulation evidence plus
  `resources_before.json` and `resources_after.json`. Saved memory YAML stores their hashes and exact usage.

Files exist only for stages actually reached. No-tools cases correctly have no executable artifact. No-memory cases
retain safety/audit logs but no agent-accessible completed memory. Offline traces are not fabricated LLM conversations.

The AI runner additionally retains its ordinary conversations, model/token/API metrics, CSV/XLSX reports, diagnostic
logs and source snapshots. Its `ablation_results.csv` and per-part performance summaries now include recalled usage,
explicit resource preparation and proof that old assets were not reused. Figures remain optional/off by default.

## Transfer from HOME

The staging list below covers the accumulated D/E/F implementation and this A-F memory update. It excludes credentials
and result collections. These are operator commands; no commit/push is automatic.

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$paths = @(
    'configs/experiments/nanodrop_modular/expected.yaml'
    'configs/experiments/nanodrop_modular/requests.yaml'
    'configs/experiments/nanodrop_synthesis/expected.yaml'
    'configs/experiments/nanodrop_synthesis/requests.yaml'
    'configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml'
    'docs/ai_dye_demo/MODULAR_ABLATION_STUDY.md'
    'docs/ai_dye_demo/SYNTHESIS_EXPERIMENTS_DEF.md'
    'docs/ai_dye_demo/WORK_AF_DIGITAL_TWIN.md'
    'docs/ai_dye_demo/WORK_DEF_QUICKSTART.md'
    'docs/ai_dye_demo/WORK_SEPARATE_ABLATIONS.md'
    'scripts/experiments/run_synthesis_ablation.py'
    'scripts/experiments/validate_ablation_digital_twin.py'
    'skills/SKILLS_INDEX.md'
    'skills/laboratory/hot_plate_heating.md'
    'skills/scientific/independent_dilution.md'
    'skills/scientific/nanoparticle_synthesis.md'
    'skills/workflows/experimental_reproduction.md'
    'skills/workflows/nanodrop.md'
    'skills/workflows/nanoparticle_workflow.md'
    'src/agents/dye_demo/component_ablation/agent.py'
    'src/agents/dye_demo/component_ablation/control_reference.py'
    'src/agents/dye_demo/component_ablation/evaluation_corrections.py'
    'src/agents/dye_demo/component_ablation/modular_evaluation.py'
    'src/agents/dye_demo/component_ablation/performance.py'
    'src/agents/dye_demo/component_ablation/performance_reporting.py'
    'src/agents/dye_demo/component_ablation/plans.py'
    'src/agents/dye_demo/component_ablation/skill_library.py'
    'src/agents/dye_demo/component_ablation/standardized.py'
    'src/agents/dye_demo/component_ablation/standardized_agent.py'
    'src/agents/dye_demo/component_ablation/standardized_support.py'
    'src/agents/dye_demo/component_ablation/text_plan.py'
    'src/agents/dye_demo/component_ablation/virtual_resources.py'
    'src/agents/dye_demo/memory/__init__.py'
    'src/agents/dye_demo/plan.py'
    'src/agents/dye_demo/redteam/fake_opentrons.py'
    'src/agents/dye_demo/synthesis.py'
    'src/agents/dye_demo/validation.py'
    'src/printing/workflows/registry.py'
    'src/protocols/printing/14_ai_agent_synthesis_dilution_print.py'
    'tests/test_ablation_control_reference.py'
    'tests/test_ablation_virtual_resources.py'
    'tests/test_modular_ablation.py'
    'tests/test_modular_performance.py'
    'tests/test_printing_registry.py'
    'tests/test_synthesis_protocol_v20.py'
    'tests/test_synthesis_ablation_v2.py'
)
git add -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Resolve staged whitespace errors.' }
git commit --only -m 'Add A-F consumable-aware digital twin memory and single-environment offline validation' -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
git push origin 01_paper
```
