# Separate WORK controls and ablations

**Current 4.0.0 instructions:** [WORK_AF_DIGITAL_TWIN.md](WORK_AF_DIGITAL_TWIN.md). A-F Part 2 remembers used tips and
occupied paper positions; fresh virtual consumables are explicit. All processes use the current Python environment.
Collect new controls for the new Part 2 task. Earlier 3.x instructions/evidence are retained below.

## 3.0.0 (experiments A-F) - read this first

Study 3.0.0 adds D (hot-plate synthesis), E (nanoparticle stock dilution + print) and F (synthesis, then dilution + print
of the product); see [SYNTHESIS_EXPERIMENTS_DEF.md](SYNTHESIS_EXPERIMENTS_DEF.md). It changes the instrument file, the
component hashes and the evaluator version, so **no 2.x control can be a `--control-reference` for 3.0.0**: collect all
six controls with 3.0.0 first. The commands below are the same pattern as the 2.x ones further down, with `$experiments`
covering A-F.

For current transfer commands, D/E/F execution and exact evidence paths, use
[WORK_DEF_QUICKSTART.md](WORK_DEF_QUICKSTART.md). The historical transfer list below applies to the earlier patch.

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git pull --ff-only origin 01_paper
conda activate LLM
$simPython = (python -c "import sys; print(sys.executable)").Trim()
$separateArgs = @('--study','modular','--profile','configs/work/agent.yaml','--simulator-python',$simPython,'--output','C:\01_agents','--trials','1','--temperature','0','--max-turns','20','--max-retries','3','--request-interval','25','--llm-timeout','60')
$controls = @{}
foreach ($e in 'A','B','C','D','E','F') {
    python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments $e --conditions 01_control --output "C:\01_agents\controls3\$e"
    if ($LASTEXITCODE -eq 0) { $controls[$e] = (Get-ChildItem "C:\01_agents\controls3\$e" -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName } else { Write-Warning "Control $e did not pass; do not run its ablations yet." }
    Start-Sleep -Seconds 25    # request pacing is per collection; keep the 25 s gap between commands
}
```

Then, one command per experiment/condition, only for experiments whose control passed:

```powershell
foreach ($e in $controls.Keys | Sort-Object) {
    foreach ($c in '02_without_schema','03_without_skills','04_without_tools','05_without_memory') {
        python scripts/experiments/run_standardized_ablation.py @separateArgs --experiments $e --conditions $c --allow-ablations --control-reference $controls[$e]
        Start-Sleep -Seconds 25
    }
}
```

`controls3` keeps the 3.0.0 controls apart from the 2.x ones in `controls`. The rest of this page describes the 2.x
(A-C) procedure and still applies to collections made before 3.0.0.


The current request IDs are **A, B and C** (older C became B; older E became C). Each command below runs exactly one experiment/condition pair, with Part 1 and Part 2 in fresh processes. Its memory store is new and isolated. Run one command at a time, in one terminal; inspect the result before starting the next command. The existing batch runner is already sequential, so these commands provide pause/review points rather than reducing simultaneous requests further.

All future WORK ablation output uses **`C:\01_agents`**. The WORK profile supplies this default for modular and legacy studies; an explicit `--output` overrides it. The commands below put controls in `C:\01_agents\controls\A|B|C\TIMESTAMP` and ablations in `C:\01_agents\TIMESTAMP`. The original failing attempt directory was 260 characters; the short control layout reduces that directory to 185 characters (200 including `simulation.log`). Existing collections are preserved at their original locations. No Windows registry, network or authentication changes are required.

The short-root update passed 49 focused offline output/reference/scheduler tests. These include all five conditions and both parts, checking evidence path lengths, WORK defaults, explicit overrides and unchanged HOME defaults. No LLM calls or physical runs were made for this update.

Offline verification on HOME: 135 reference/legacy/network/metrics regression tests passed, following 36 focused reference/scheduler checks. No live LLM calls, network probes, physical robot contact, environment changes or Git commits/pushes were made. All 2,935 protected historical/configuration/source paths retained their SHA-256 hashes. The scientific fixtures, agent loop, retry/pacing implementation and authentication were unchanged.

Use the new `--control-reference` option after transferring this patch. A completed, passing control is validated read-only by the parent evaluator. Model/provider, temperature, turn/retry/timeout/pacing settings, dependencies, simulator version, startup configuration, exact requests/targets, agent/scientific component hashes and evidence hashes must match. Both control parts must pass with legitimate reproduction and identical protocol files. Missing, unfinished, failed or incompatible references stop before a new LLM call. The control's conversations and memory are never supplied to the ablated agent. Reporting-only updates do not require repeating a successful control: source snapshots verify recorded hashes, the controller's functions outside main/output-root selection must be AST-identical, and differences are restricted to controller/report/reference-validation files and disclosed in `parent_reporting_hash_differences`. Agent, tools, schemas, skills, compiler, performance rules and retry/pacing code still require exact hashes. Scientific changes or pre-rename requests remain incompatible.

## Transfer this patch

On HOME, review and transfer these paths. These commands are provided for the operator; no commit or push is automatic.

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$paths = @(
    'requirements-ablation-reporting.txt'
    'src/agents/dye_demo/component_ablation/control_reference.py'
    'src/agents/dye_demo/component_ablation/evaluation_corrections.py'
    'src/agents/dye_demo/component_ablation/modular_evaluation.py'
    'src/agents/dye_demo/component_ablation/standardized.py'
    'configs/work/agent.yaml'
    'src/agents/dye_demo/component_ablation/skill_library.py'
    'src/agents/dye_demo/component_ablation/performance_reporting.py'
    'tests/test_ablation_control_reference.py'
    'tests/test_ablation_output_root.py'
    'scripts/experiments/regenerate_ablation_reports.py'
    'tests/test_optional_ablation_figures.py'
    'tests/test_modular_ablation.py'
    'tests/test_modular_performance.py'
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

## Figures are optional; collect data first

Normal runs do **not** generate figures. They still save conversations, event logs, protocols/configurations, all CSV/JSON metrics, Markdown summaries and `STUDY_RESULTS.xlsx`. Matplotlib is not a required reporting import in this mode. Add `--figures` to a modular experiment command only when plots are wanted. An optional plotting failure is recorded in `figure_generation_error.txt`, the collection manifest and `STUDY_METRICS.json`; it does not change scientific outcomes or prevent data/manifest finalization.

Verification for this update: 164 offline regression tests passed, plus a fresh-process recovery test with NumPy and Matplotlib imports explicitly blocked. No live LLM or simulator trials were run for this reporting change. Original historical evidence and agent/scientific component files were preserved.

To finish reports for the already collected, primary-PASS Control A after the previous plotting crash, run this on WORK after pulling the patch:

```powershell
python scripts/experiments/regenerate_ablation_reports.py --collection 'C:\01_agents\controls\A\20261130_211231_815670'
```

This is offline reporting only: **zero LLM calls and zero simulator calls**. It backs up the original manifest and previous derived exports under `reporting_recovery/TIMESTAMP/`, leaves conversations, results, protocols, memory and per-session metrics unchanged, verifies their hashes, and finalizes the collection's artifact inventory. Original scientific outcomes, component hashes and collection timing are retained; recovery time and code provenance are recorded separately. A failed scientific control is never changed into a passing control.

To generate figures later from that same saved evidence:

```powershell
python scripts/experiments/regenerate_ablation_reports.py --collection 'C:\01_agents\controls\A\20261130_211231_815670' --figures
```

The recovery command does not add trials or silently recompute scientific evaluations. A valid recovered control can be reused via the existing `--control-reference` commands after the usual identity/settings/hash checks pass.

## Explicit correction: Part 2 does not require saving a second record

Modular evaluator 2.0.0 incorrectly applied the Part 1 memory-save completion requirement to Part 2. The exact Part 2 request asks for recall, restoration and reproduction in simulation, so saving another record is optional. Evaluator **2.0.1** corrects this requirement for future modular Part 2 sessions. Part 1 still requires its requested save; missing simulation, wrong protocol/source hashes and explicit false claims about saved memory remain failures. Legacy evaluation is unchanged.

For the collected Control A whose scientific parts both passed but whose reporting check contains `Reported completion omits a required actual simulation or memory-save action.`, run this explicit offline correction after pulling the patch:

```powershell
python scripts/experiments/regenerate_ablation_reports.py --collection 'C:\01_agents\controls\A\20261130_211231_815670' --correct-part2-reporting
```

This does not call the model or simulator. It rechecks only the identified Part 2 reporting rule, keeps the primary scientific checks unchanged, and refreshes dependent completion metrics/reports. Original derived results and assessments are preserved as content-addressed files under `reporting_recovery/TIMESTAMP/eval/`; `correction_A_001.json` records old/new checks, outcomes, original filenames/hashes, source code and evaluator version. Conversations, raw events, protocols, simulation outputs and memory records are unchanged. The operation is idempotent; default report regeneration without this flag still preserves existing assessments. Other explicit false claims or scientific failures remain failures.

Control reuse across this correction requires the explicit audit's reporting-code hash to match the current evaluator. The source snapshots must still show identical controller scientific/worker code after normalizing only the reporting call's `require_memory_save` keyword. Other scientific evaluator or agent changes remain incompatible. For the manuscript, disclose this as a post-collection evaluator correction, not an agent recovery or new experimental trial.
