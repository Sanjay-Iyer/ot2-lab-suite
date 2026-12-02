# WORK: synthesis and nanoparticle experiments D, E and F

**Superseded for new collections by study 4.0.0:** use [WORK_AF_DIGITAL_TWIN.md](WORK_AF_DIGITAL_TWIN.md) for A-F
consumable-aware memory, one-environment execution and the complete current transfer list. This page retains the
earlier 3.x task and development evidence; its old controls are incompatible with the new Part 2 task.

Simulation-only agent ablations, study 3.0.0, protocol v20. D combines reagents and heats; E dilutes an existing
nanoparticle stock and prints; F synthesizes, then dilutes the product from the heating tube and prints.
See [definitions and HOME evidence](SYNTHESIS_EXPERIMENTS_DEF.md).

The modeled heater is an Opentrons Temperature Module GEN2 in slot 3 with a 24-tube aluminum block. An arbitrary
external hot plate needs a compatible driver. These are example workflow parameters, not validated synthesis chemistry.
No command below contacts the robot. Heating is simulated without a one-hour wall-clock wait.

## Transfer from HOME

These commands stage only the implementation, tests, skills and documentation for this change. They do not stage
local credentials, result collections or unrelated files. Commit/push are operator actions; they have not been run.

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$paths = @(
    'configs/experiments/nanodrop_modular/expected.yaml'
    'configs/experiments/nanodrop_modular/requests.yaml'
    'configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml'
    'docs/ai_dye_demo/MODULAR_ABLATION_STUDY.md'
    'docs/ai_dye_demo/SYNTHESIS_EXPERIMENTS_DEF.md'
    'docs/ai_dye_demo/WORK_DEF_QUICKSTART.md'
    'docs/ai_dye_demo/WORK_SEPARATE_ABLATIONS.md'
    'skills/SKILLS_INDEX.md'
    'skills/scientific/independent_dilution.md'
    'skills/scientific/nanoparticle_synthesis.md'
    'skills/laboratory/hot_plate_heating.md'
    'skills/workflows/nanodrop.md'
    'skills/workflows/nanoparticle_workflow.md'
    'src/agents/dye_demo/synthesis.py'
    'src/agents/dye_demo/plan.py'
    'src/agents/dye_demo/validation.py'
    'src/agents/dye_demo/redteam/fake_opentrons.py'
    'src/agents/dye_demo/component_ablation/agent.py'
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
    'src/printing/workflows/registry.py'
    'src/protocols/printing/14_ai_agent_synthesis_dilution_print.py'
    'tests/test_ablation_control_reference.py'
    'tests/test_modular_ablation.py'
    'tests/test_modular_performance.py'
    'tests/test_printing_registry.py'
    'tests/test_synthesis_protocol_v20.py'
)
git add -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Resolve staged whitespace errors.' }
git commit --only -m 'Add synthesis and nanoparticle ablations D E F with protocol v20' -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
git push origin 01_paper
```

## WORK initialization

Use the existing LLM environment and existing Vertex/ADC authentication. No environment or authentication changes
are needed. Choose the model in the existing WORK configuration, or append `--model 'MODEL_ID'` to `$runArgs` before
collecting controls and keep it identical for every condition.

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; preserve local changes.' }
conda activate LLM
$simPython = (python -c "import sys; print(sys.executable)").Trim()
# Local capability cache only; no discovery or physical connection.
python -c "from pathlib import Path; import yaml; p=Path('configs/robot.yaml'); d=yaml.safe_load(p.read_text(encoding='utf-8')); d.setdefault('capabilities',{})['max_protocol_api_version']='2.15'; p.write_text(yaml.safe_dump(d,sort_keys=False),encoding='utf-8')"
$runArgs = @(
    '--study','modular','--profile','configs/work/agent.yaml'
    '--simulator-python',$simPython,'--output','C:\01_agents'
    '--trials','1','--temperature','0','--max-turns','20'
    '--max-retries','3','--request-interval','25','--llm-timeout','60'
)
```

## One collection per experiment, all five conditions

Run each line separately. Each collection runs its control first, then the four ablations, with two fresh sessions
per condition. The 25-second interval applies to model-request starts within that collection. Allow 25 seconds
between independent commands. Figures remain off. A scientific FAIL in an ablated condition can be an expected result;
inspect `primary_results.csv` and logs, rather than treating overall `complete_success=False` as a runner crash.

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions all --allow-ablations
```

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments E --conditions all --allow-ablations
```

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments F --conditions all --allow-ablations
```

All three in a sequential collection:

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D E F --conditions all --allow-ablations
```

`--experiments all` runs A-F (six requests), rather than only the three new requests.

For three or five independent trials per condition, append `--trials 3` or `--trials 5`. No minimum wall-clock runtime
guarantees success: retain 20 turns and the provider timeout/retry bounds; actual turns depend on the model.

## Separate control and separate ablations

Run the control command and check it passed before reusing its reference. The following is D; replace D with E or F
consistently in the command, output path and saved control variable to run either other experiment separately.

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions 01_control --output 'C:\01_agents\controls3\D'
if ($LASTEXITCODE -ne 0) { throw 'Control D did not pass.' }
$controlD = (Get-ChildItem 'C:\01_agents\controls3\D' -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
```

Run one line at a time, at least 25 seconds apart:

```powershell
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions 02_without_schema --allow-ablations --control-reference $controlD
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions 03_without_skills --allow-ablations --control-reference $controlD
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions 04_without_tools --allow-ablations --control-reference $controlD
python scripts/experiments/run_standardized_ablation.py @runArgs --experiments D --conditions 05_without_memory --allow-ablations --control-reference $controlD
```

Recollect controls for A-F after this update: old source/instrument fingerprints are incompatible. A control reference
is read only by the evaluator; it does not give the ablated agent access to the control's conversation or memory.

## Saved evidence

The runner prints the exact timestamped collection path under `C:\01_agents\TIMESTAMP`. Separate controls use
`C:\01_agents\controls3\D|E|F\TIMESTAMP`. Each contains:

- `experiment_manifest.json`: settings, timestamps, source/configuration and artifact hashes.
- `provenance/source/`: original implementation/skill snapshots; `provenance/starting_config.yaml`: instrument fixture.
- `primary_results.csv`, `ablation_results.csv`, `ablation_summary.md`, `STUDY_SUMMARY.md`.
- `STUDY_METRICS.json`, `STUDY_METRICS.csv`, `STUDY_RESULTS.xlsx`, `RUNTIME_TOTALS.csv`, `CONTROL_RELATIVE.csv`,
  `DECISION_MILESTONES.csv`, `DESCRIPTIVE_STATISTICS.csv`, `COMPONENT_REUSE.csv`.
- `experiment_D|E|F\CONDITION\trial_001\comparison.json`: paired Part 1/2 outcomes.
- Within that trial, `part1_initial_experiment\` and `part2_recalled_experiment\`: `conversation.txt`,
  `events.jsonl`, `results.json`, `performance_metrics.json`, `performance_summary.md`, generated `protocol.py`,
  generated `config.yaml`, `simulation.log`, and immutable `agent_tool_builds\build_XX\simulation_attempts\...`.
- Per-part `llm_invocations.csv`, `tool_invocations.csv`, `timing_breakdown.json`, `decision_trace.jsonl`,
  `decision_trace.csv`, `decision_milestones.csv`, `error_corrections.csv`, and `skill_usage.json` support detailed analysis.
- `network_diagnostics.jsonl` and `.txt` in an affected part directory when diagnostics were triggered.

Artifacts exist only if the agent reached the relevant stage. No-tools and unsuccessful recall sessions may correctly
have no protocol/configuration/simulation artifact. Original development collections remain preserved on HOME.
