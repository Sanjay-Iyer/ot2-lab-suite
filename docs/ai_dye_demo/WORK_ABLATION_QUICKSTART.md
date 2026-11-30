# WORK ablation execution

Use the existing WORK **LLM** environment for both the agent and Opentrons 9.0.0 simulation, with existing Vertex AI/ADC authentication. All commands run local simulations. The cached Protocol API 2.15 value is separate from the installed Opentrons package version.

## Transfer the retry/pacing patch first

On HOME, review and commit only these files, then push manually:

```powershell
Set-Location -LiteralPath 'C:\code\opentrons_home\ot2-lab-suite' -ErrorAction Stop
$retryPaths = @(
    'src/agents/dye_demo/component_ablation/standardized.py'
    'src/agents/dye_demo/component_ablation/standardized_agent.py'
    'src/agents/dye_demo/component_ablation/standardized_support.py'
    'tests/test_standardized_ablation.py'
    'docs/ai_dye_demo/standardized_ablation.md'
    'docs/ai_dye_demo/WORK_ABLATION_QUICKSTART.md'
)
git add -- $retryPaths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $retryPaths
if ($LASTEXITCODE -ne 0) { throw 'Review staged whitespace errors.' }
git diff --cached -- $retryPaths
# After reviewing the staged changes:
git commit --only -m "Retry transient infrastructure failures and pace ablation sessions" -- $retryPaths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed; do not push.' }
git push origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Push failed.' }
```

On WORK, inspect local changes and pull without discarding them:

```powershell
Set-Location -LiteralPath 'C:\Code\opentrons_home\versions\git\ot2-lab-suite' -ErrorAction Stop
git status --short
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; preserve local changes and resolve before running.' }
```

The source patch is local until you execute those Git commands. Original experiment folders are not part of the commit.

## Initialize once

```powershell
Set-Location -LiteralPath 'C:\Code\opentrons_home\versions\git\ot2-lab-suite' -ErrorAction Stop
conda activate LLM
$simPython = (python -c "import sys; print(sys.executable)").Trim()

# Ensure the local API capability cache; never discover/contact the robot.
python -c "from pathlib import Path; import yaml; p=Path('configs/robot.yaml'); d=yaml.safe_load(p.read_text(encoding='utf-8')); c=d.setdefault('capabilities', {}); changed=str(c.get('max_protocol_api_version', '')) != '2.15'; c['max_protocol_api_version']='2.15'; p.write_text(yaml.safe_dump(d, sort_keys=False), encoding='utf-8') if changed else None"
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the local API cache; stop here.' }

# Use the existing configured model.
$workModel = (python -c "from src.core.config import Config; print(Config.get_gemini_model())").Trim()
# Or select a specific model available to your existing Vertex project:
# $workModel = 'gemini-3.5-flash-lite'

$ablationArgs = @(
    '--profile', 'configs/work/agent.yaml', '--model', $workModel
    '--simulator-python', $simPython
    '--temperature', '0', '--max-turns', '18', '--max-retries', '2'
    '--request-interval', '25', '--llm-timeout', '120'
)
```

The cache command changes `configs/robot.yaml` only if the cached API is not already `2.15`; it makes no robot request. `$ablationArgs` explicitly selects the active Python interpreter, so automatic simulator discovery and a second environment are unnecessary. Set the model before constructing the array and keep model/settings fixed across comparable conditions. Use a request interval suitable for your quota; `60` provides a more conservative collection-wide interval.

## Run each experiment individually

Each command automatically runs Part 1 and a fresh Part 2, with a new timestamped output directory. Run and review the control before individual ablations; individual ablation commands do not add a control automatically.

```powershell
# Experiment 1: control — all four components enabled
python scripts/experiments/run_standardized_ablation.py @ablationArgs --conditions 01_control --trials 1

# Experiment 2: without schema
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 02_without_schema --trials 1

# Experiment 3: without skills
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 03_without_skills --trials 1

# Experiment 4: without laboratory tools
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 04_without_tools --trials 1

# Experiment 5: without persistent memory
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 05_without_memory --trials 1
```

## Run all five together

```powershell
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions all --trials 1
```

Control runs first; a failed control stops the remaining collection. Expected ablation failures or pending reporting review can produce exit code 1 without indicating broken software.

## Three or five independent replicates per condition

Choose one alternative:

```powershell
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions all --trials 3
```

```powershell
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions all --trials 5
```

Trials run sequentially in condition order, each with isolated memory and two fresh sessions. Three/five trials per condition mean 30/50 sessions if the collection completes. Previous collections are not overwritten.

## Locate results

```powershell
$latestStudy = Get-ChildItem -LiteralPath ablation_results_standardized -Directory |
    Where-Object Name -Match '^\d{8}_\d{6}_\d{6}$' |
    Sort-Object Name -Descending | Select-Object -First 1
$studyPath = $latestStudy.FullName
$studyPath
Get-Content -LiteralPath (Join-Path $studyPath 'ablation_summary.md') -Encoding UTF8
Import-Csv -LiteralPath (Join-Path $studyPath 'ablation_results.csv') | Format-Table -AutoSize
```

Individual commands create separate collection directories; retain the path printed by each run. An all-five command puts all five conditions under one collection.

## Temporary connectivity failures: harness 1.4.0

Temporary DNS, connection and Google authentication transport failures receive at most `--max-retries` additional attempts (default two). Backoff is 30 seconds, then 60 seconds, capped at 60 for later retries. Daily quota exhaustion, long provider wait hints, certificate verification, proxy-authentication and invalid-credential rejection are not blindly retried. No authentication, DNS, proxy or corporate-network settings are changed.

The configured request interval also applies to retrying LLM requests and may require additional waiting beyond backoff. A shared `C/request_pacing_state.json` carries the last request time across Part 1/Part 2 and conditions within one sequential collection. It contains timing/session metadata only, not experiment memory. This does not coordinate separate invocations, concurrent collections or other applications using the same project.

Every exception, retry and scheduled/actual wait is recorded in `events.jsonl` and `conversation.txt`. New wait-completion events include `api_retry_completed` and `request_pacing_completed`; initialization transport retries have their own events/counter. `results.json` adds `initialization_retries`, `retry_wait_seconds` and `request_pacing_seconds` inside metrics. API invocations and returned model turns remain separate. Failed requests do not advance the scientific turn budget; exhausting retries ends the session as an infrastructure failure, with no invented protocol or success.

Persistent DNS failure cannot be repaired by pacing. Preserve failed evidence and resolve connectivity through the existing permitted network configuration.

## Continue failed ablations without repeating a successful control

There is no in-place conversation/Part 2 resume. Rerun only conditions that were interrupted by confirmed infrastructure failures; each gets a fresh Part 1/Part 2 and isolated memory in a new timestamped directory:

```powershell
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 02_without_schema 03_without_skills 04_without_tools 05_without_memory --trials 1 --max-retries 2 --request-interval 25
```

This command does **not** rerun a control or copy its memory into an ablation. Retain the successful control and failed attempts in `20261130_113239_512895`, and link the replacement folder in the report. No automatic merge or control gate is applied to this selected-only command.

The prior control used harness 1.3.1; the retry/pacing patch uses harness 1.4.0 with unchanged evaluator 1.3.1, scientific prompts/parameters/component definitions and memory isolation. Disclose the transport-policy/source change when combining the reference control and replacement observations. Raw timing is not a strictly matched comparison across those policies. For a future strictly matched performance collection, the all-five command runs a new control and all ablations under one policy. Do not rerun a genuine scientific/agent failure merely to obtain an expected outcome.

## Exact file locations

All paths below are relative to the WORK repository. Let:

- `C = ablation_results_standardized/YYYYMMDD_HHMMSS_microseconds/`
- `T = C/<condition>/trial_001/` (or `trial_002`, etc.)
- `P = T/part1_initial_experiment/` or `T/part2_recalled_experiment/`

| Item | Location |
|---|---|
| Experiment runner | `scripts/experiments/run_standardized_ablation.py` |
| Agent, schemas, tools and evaluator | `src/agents/dye_demo/component_ablation/` |
| Experimental skill | `skills/ablation_procedures/nanodrop_standardized_ablation.md` |
| WORK profile | `configs/work/agent.yaml` |
| Starting workflow configuration | `configs/workflows/defaults/ai_agent_dilution_print_demo.yaml` |
| Cached API capability | `configs/robot.yaml` → `capabilities.max_protocol_api_version: '2.15'` |
| Complete observable LLM conversation | `P/conversation.txt` |
| Timestamped events | `P/events.jsonl` |
| Final LLM response | `P/agent_response.txt`; typed response also `P/agent_response.json` |
| Generated Python protocol | `P/protocol.py` |
| Generated YAML configuration | `P/config.yaml` |
| Simulation output | `P/simulation.log` |
| Build and immutable simulation copies | `P/agent_tool_builds/build_01/` |
| Token consumption, turns, retries and execution metrics | `P/results.json` → `metrics` |
| Persistent experimental records | `T/agent_memory/<operator>/index.yaml` and `run_0001.yaml`, etc. |
| Independent evaluator evidence | `P/independent_evaluation/` |
| Part 1 versus Part 2 comparison | `T/comparison.json` |
| Consolidated CSV | `C/ablation_results.csv` |
| Automated summary | `C/ablation_summary.md` |
| Settings, versions, source/artifact hashes and session inventory | `C/experiment_manifest.json` |
| Collection-wide request timing metadata | `C/request_pacing_state.json` |

Condition directories are `01_control`, `02_without_schema`, `03_without_skills`, `04_without_tools`, `05_without_memory`. Protocol/configuration/simulation files exist only for actions actually performed. Schema-free final answers have no `agent_response.json`. Evaluator files do not count as agent execution. Experimental output is Git-ignored.
