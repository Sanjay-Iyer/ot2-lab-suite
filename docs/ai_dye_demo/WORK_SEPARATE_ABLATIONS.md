# Separate WORK controls and ablations

The current request IDs are **A, B and C** (older C became B; older E became C). Each command below runs exactly one experiment/condition pair, with Part 1 and Part 2 in fresh processes. Its memory store is new and isolated. Run one command at a time, in one terminal; inspect the result before starting the next command. The existing batch runner is already sequential, so these commands provide pause/review points rather than reducing simultaneous requests further.

All future WORK ablation output uses **`C:\01_agents`**. The WORK profile supplies this default for modular and legacy studies; an explicit `--output` overrides it. The commands below put controls in `C:\01_agents\controls\A|B|C\TIMESTAMP` and ablations in `C:\01_agents\TIMESTAMP`. The original failing attempt directory was 260 characters; the short control layout reduces that directory to 185 characters (200 including `simulation.log`). Existing collections are preserved at their original locations. No Windows registry, network or authentication changes are required.

The short-root update passed 49 focused offline output/reference/scheduler tests. These include all five conditions and both parts, checking evidence path lengths, WORK defaults, explicit overrides and unchanged HOME defaults. No LLM calls or physical runs were made for this update.

Offline verification on HOME: 135 reference/legacy/network/metrics regression tests passed, following 36 focused reference/scheduler checks. No live LLM calls, network probes, physical robot contact, environment changes or Git commits/pushes were made. All 2,935 protected historical/configuration/source paths retained their SHA-256 hashes. The scientific fixtures, agent loop, retry/pacing implementation and authentication were unchanged.

Use the new `--control-reference` option after transferring this patch. A completed, passing control is validated read-only by the parent evaluator. Model/provider, temperature, turn/retry/timeout/pacing settings, dependencies, simulator version, startup configuration, exact requests/targets, component hashes and evidence hashes must match. Both control parts must pass with legitimate reproduction and identical protocol files. Missing, unfinished, failed or incompatible references stop before a new LLM call. The control's conversations and memory are never supplied to the ablated agent. A control from an older code patch or before the request-ID rename is incompatible; run fresh controls with this same patch, then reuse those controls for all four ablations.

## Transfer this patch

On HOME, review and transfer these paths. These commands are provided for the operator; no commit or push is automatic.

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$paths = @(
    'src/agents/dye_demo/component_ablation/control_reference.py'
    'src/agents/dye_demo/component_ablation/standardized.py'
    'configs/work/agent.yaml'
    'src/agents/dye_demo/component_ablation/skill_library.py'
    'src/agents/dye_demo/component_ablation/performance_reporting.py'
    'tests/test_ablation_control_reference.py'
    'tests/test_ablation_output_root.py'
    'docs/ai_dye_demo/WORK_SEPARATE_ABLATIONS.md'
    'docs/ai_dye_demo/MODULAR_ABLATION_STUDY.md'
    'docs/ai_dye_demo/WORK_ABLATION_QUICKSTART.md'
)
git add -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Resolve staged whitespace errors.' }
git commit --only -m "Use short WORK output paths and validated saved controls" -- $paths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
git push origin 01_paper
```

On WORK:

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; preserve local changes.' }
conda activate LLM
$simPython = (python -c "import sys; print(sys.executable)").Trim()
$separateArgs = @(
    '--study', 'modular', '--profile', 'configs/work/agent.yaml'
    '--simulator-python', $simPython
    '--output', 'C:\01_agents'
    '--trials', '1', '--temperature', '0', '--max-turns', '20'
    '--max-retries', '3', '--request-interval', '25', '--llm-timeout', '60'
)
```

The model comes from the existing WORK configuration. No `$model` variable is needed. To select a model explicitly, add `--model 'MODEL_ID'` to `$separateArgs` **before the first control**, then keep it fixed. Preserve existing Vertex/ADC authentication, the LLM Conda environment and cached `configs/robot.yaml` API 2.15. Do not use robot discovery or `--live`.

## Run the three controls separately, before any ablations

Run each command individually. If it fails, inspect that result and retry that control later; do not advance to its ablations. A successful control-only command returns exit code 0. The variables below remember its exact timestamped collection for this terminal session.

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments A --conditions 01_control --output 'C:\01_agents\controls\A'
if ($LASTEXITCODE -ne 0) { throw 'Control A did not pass.' }
$controlA = (Get-ChildItem 'C:\01_agents\controls\A' -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
```

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments B --conditions 01_control --output 'C:\01_agents\controls\B'
if ($LASTEXITCODE -ne 0) { throw 'Control B did not pass.' }
$controlB = (Get-ChildItem 'C:\01_agents\controls\B' -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
```

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments C --conditions 01_control --output 'C:\01_agents\controls\C'
if ($LASTEXITCODE -ne 0) { throw 'Control C did not pass.' }
$controlC = (Get-ChildItem 'C:\01_agents\controls\C' -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
```

## Run each ablation separately

After all three controls pass, execute **one line at a time**. Do not use `--continue-after-failed-control`. Keep at least 25 seconds between the end of one command and starting the next, because request pacing is shared within each collection, not across independent commands.

Without schema:

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments A --conditions 02_without_schema --allow-ablations --control-reference $controlA
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments B --conditions 02_without_schema --allow-ablations --control-reference $controlB
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments C --conditions 02_without_schema --allow-ablations --control-reference $controlC
```

Without skills:

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments A --conditions 03_without_skills --allow-ablations --control-reference $controlA
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments B --conditions 03_without_skills --allow-ablations --control-reference $controlB
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments C --conditions 03_without_skills --allow-ablations --control-reference $controlC
```

Without tools:

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments A --conditions 04_without_tools --allow-ablations --control-reference $controlA
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments B --conditions 04_without_tools --allow-ablations --control-reference $controlB
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments C --conditions 04_without_tools --allow-ablations --control-reference $controlC
```

Without memory:

```powershell
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments A --conditions 05_without_memory --allow-ablations --control-reference $controlA
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments B --conditions 05_without_memory --allow-ablations --control-reference $controlB
python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments C --conditions 05_without_memory --allow-ablations --control-reference $controlC
```

If a new terminal loses the variables, set `$controlA`, `$controlB` and `$controlC` to the full timestamped paths printed by those successful control commands. The loader checks the paths and rejects failed or incompatible runs; the variables must point to collection roots, not individual part directories.

For three or five independent replicates, change `--trials` in the common arguments **before collecting the controls**, then retain the same value for ablations. Each ablation replicate must have its own corresponding control replicate; a single control replicate cannot validate five independent replicates.

## Timing and results

- **60 seconds** is the recommended per-request timeout based on the earlier successful run. It is a maximum wait setting, not a mandatory 60-second delay. A two-second timeout can create repeated 30/60-second retry waits and make a run slower. A specific timeout is not a guaranteed hard deadline for every initialization, diagnostic, tool or entire session.
- **25 seconds** is the previously successful minimum interval between model-request starts. The smallest quota-safe interval cannot be inferred without the actual request/token quotas and other clients' usage. Do not reduce this value merely because requests are timing out.
- **20 returned turns per part** retains the latest requested scientific budget. Reducing the turn budget changes the experimental conditions. Keep it identical for controls and ablations.
- **Three additional retries** retains the bounded recovery policy. With a 60-second invocation timeout and 30/60/60-second backoffs, repeated infrastructure failures can take several minutes for one scientific turn. They do not consume returned scientific turns.
- The earlier successful control Part 1 took about **150 seconds**. Allow several minutes for both parts, with roughly 5–10 minutes per experiment/condition as a planning estimate when there are no infrastructure interruptions. This is not a runtime guarantee or a minimum that must elapse. Separating commands does not make each underlying model invocation faster.

Each command creates its own timestamped directory and its own `STUDY_SUMMARY.md`, `STUDY_RESULTS.xlsx`, conversations, metrics and artifacts. Control-only collections are under `C:\01_agents\controls\A|B|C\TIMESTAMP\`; ablations use `C:\01_agents\TIMESTAMP\`. Open the individual `experiment_X/CONDITION/trial_001/part1_initial_experiment/performance_summary.md` and `part2_recalled_experiment/performance_summary.md` as before.

An ablation collection additionally saves `control_reference.json` with source collection identity, verified hashes and saved reference metrics. Control-relative comparisons still work. Referenced controls appear as previously collected reference rows in the workbook and JSON; their model calls/tokens/time are **excluded** from new-session counts, condition totals, descriptive statistics and figures. Each command reports only its own newly collected trials; no automatic cross-collection pooled study is created. Preserve the original control directories alongside the ablation results.
