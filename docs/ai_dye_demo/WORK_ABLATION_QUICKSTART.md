# WORK ablation execution

**Current optimized runtime:** see [PERSISTENT_ABLATION_RUNTIME.md](PERSISTENT_ABLATION_RUNTIME.md). The runner
pre-initializes once, starts automatically, and creates fresh agent state for every part while reusing the stateless
client. WORK defaults to zero request pacing; slow initialization and optional diagnostics are warnings. Quota
metadata is not a readiness requirement. Required model access, simulation and result preservation remain essential.

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
conda activate LLM
python scripts/experiments/run_standardized_ablation.py --study modular --experiments all --profile configs/work/agent.yaml --output 'C:\01_agents' --model gemini-2.5-flash --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 20 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

Use the linked guide for the local API 2.15 cache command and scoped Git transfer. The remaining named-recipe
examples describe the historical study; use `--study modular --experiments all` for the current A-F benchmark.

Use the existing WORK **LLM** environment for both the agent and Opentrons 9.0.0 simulation, with existing Vertex AI/ADC authentication. All commands run local simulations. The cached Protocol API 2.15 value is separate from the installed Opentrons package version.

Future WORK collections default to **`C:\01_agents\TIMESTAMP\`** to keep Windows evidence paths short. Existing collections retain their original locations. For the redesigned A/B/C modular study and separate controls/ablations, use [WORK_SEPARATE_ABLATIONS.md](WORK_SEPARATE_ABLATIONS.md); the commands below describe the historical named-recipe study.

## Transfer the diagnostics/recovery patch first

On HOME, review and commit only these files, then push manually:

```powershell
Set-Location -LiteralPath 'C:\code\opentrons_home\ot2-lab-suite' -ErrorAction Stop
$retryPaths = @(
    'src/agents/dye_demo/component_ablation/standardized.py'
    'src/agents/dye_demo/component_ablation/standardized_agent.py'
    'src/agents/dye_demo/component_ablation/standardized_support.py'
    'src/agents/dye_demo/component_ablation/network_diagnostics.py'
    'tests/test_standardized_ablation.py'
    'tests/test_standardized_network_diagnostics.py'
    'docs/ai_dye_demo/standardized_ablation.md'
    'docs/ai_dye_demo/WORK_ABLATION_QUICKSTART.md'
)
git add -- $retryPaths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
git diff --cached --check -- $retryPaths
if ($LASTEXITCODE -ne 0) { throw 'Review staged whitespace errors.' }
git diff --cached -- $retryPaths
# After reviewing the staged changes:
git commit --only -m "Diagnose and recover ablation network failures" -- $retryPaths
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
# $workModel = 'gemini-2.5-flash'

$ablationArgs = @(
    '--profile', 'configs/work/agent.yaml', '--model', $workModel
    '--simulator-python', $simPython
    '--output', 'C:\01_agents'
    '--temperature', '0', '--max-turns', '18', '--max-retries', '3'
    '--request-interval', '0', '--llm-timeout', '180'
)
```

The cache command changes `configs/robot.yaml` only if the cached API is not already `2.15`; it makes no robot request. `$ablationArgs` explicitly selects the active Python interpreter, so automatic simulator discovery and a second environment are unnecessary. Set the model before constructing the array and keep model/settings fixed across comparable conditions. WORK's Vertex default is zero pacing; optional `--request-interval 2` provides light spacing. API-key defaults remain conservative.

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
$latestStudy = Get-ChildItem -LiteralPath 'C:\01_agents' -Directory |
    Where-Object Name -Match '^\d{8}_\d{6}_\d{6}$' |
    Sort-Object Name -Descending | Select-Object -First 1
$studyPath = $latestStudy.FullName
$studyPath
Get-Content -LiteralPath (Join-Path $studyPath 'ablation_summary.md') -Encoding UTF8
Import-Csv -LiteralPath (Join-Path $studyPath 'ablation_results.csv') | Format-Table -AutoSize
```

Individual commands create separate collection directories; retain the path printed by each run. An all-five command puts all five conditions under one collection.

## Network diagnostics and recovery: harness 1.5.0

Temporary DNS, connection and Google authentication transport failures receive up to three additional attempts (`--max-retries 3`, also the default): four total attempts per initialization or model invocation. Backoff is 30/60/60 seconds measured after failure, including diagnostic time; the configured request interval may add further waiting. Permanent authentication rejection, confirmed daily quota exhaustion, long provider wait hints, certificate verification and proxy-authentication errors stop automatically. No authentication, DNS, proxy, CA, VPN or corporate-network settings are changed.

Relevant failures launch a separate diagnostic child with a 20-second deadline. Checks run in parallel: Windows `Resolve-DnsName`, Python `socket.getaddrinfo`, active adapters/configured DNS servers, TCP 443, unauthenticated HTTPS HEAD requests and existing Google ADC refresh status. OAuth and the configured/derived Vertex endpoint are tested; only Google hosts are allowed. Individual transport probes use three-second timeouts and PowerShell probes four seconds; the parent terminates a blocked diagnostic child and retains partial results. Explicit quota responses do not trigger unnecessary ADC/network probes.

Proxy host/port and whether custom CA settings exist are recorded with credential values omitted. HTTPS keeps existing environment proxies and CA verification; any HTTP response demonstrates transport reachability, including expected 401/404/405, and does not establish authenticated model access. A direct TCP failure alongside successful proxied HTTPS can reflect the corporate route; this is evidence, not permission to change the route. ADC refresh uses existing credentials, never a new login or changed credential file, and never logs tokens.

Classifications retain the original complete exception chain and separate DNS, Python-specific DNS, TCP, TLS/HTTPS, authentication, rate limit, daily quota, provider unavailable/timeout, unknown infrastructure and local implementation errors. Python-specific DNS requires Windows success and Python failure for the same host. Healthy point-in-time probes cannot prove the original error's permanent root cause. An actual returned model response confirms model connectivity recovery.

Illustrative terminal output (not a newly collected experiment):

```text
[network] model_invocation attempt 1: dns_resolution_failure; collecting bounded diagnostics.
[network] windows_dns@oauth2.googleapis.com=PASS, python_dns@oauth2.googleapis.com=FAIL, ...
[network] classification=python_dns_resolution_failure; connectivity=still_failing; diagnostics=completed.
[network] Retry 1/3 in 24.0s; backoff 30s includes diagnostic time; original turn 1 retained.
[network] Model response received; connectivity recovered; continuing original turn.
```

The configured request interval also applies to retrying LLM requests and may require additional waiting beyond backoff. A shared `C/request_pacing_state.json` carries the last request time across Part 1/Part 2 and conditions within one sequential collection. It contains timing/session metadata only, not experiment memory. This does not coordinate separate invocations, concurrent collections or other applications using the same project.

Every exception, retry and scheduled/actual wait is recorded in `events.jsonl` and `conversation.txt`. Diagnostic and recovery records also go to `network_diagnostics.jsonl` and `network_diagnostics.txt` in the affected Part directory; these files are created only when diagnostics are triggered. Redacted worker output is retained in `worker_stdout.log` and `worker_stderr.log`, while `[network]` status lines stream to the terminal immediately.

`results.json` → `metrics` separates `network_diagnostics_seconds`, `infrastructure_failed_invocation_seconds`, `infrastructure_failed_initialization_seconds`, `retry_wait_seconds`, `request_pacing_seconds`, `infrastructure_retry_pacing_seconds` and `initialization_retries`. `infrastructure_recovery_seconds` includes failed initialization/invocations, diagnostics, retry sleep and retry-only pacing; it is an infrastructure-handling duration even when recovery ultimately fails. `agent_loop_excluding_infrastructure_and_pacing_seconds` subtracts failed infrastructure time, diagnostics, retry sleep and all request pacing. Neither adjusted value is pure model reasoning time. API invocations and returned model turns remain separate; diagnostic HTTP/ADC probes are not LLM invocations and server-side usage of failed requests is unknown. A retry preserves the same message history/turn and does not replay completed tools. Exhaustion is an infrastructure failure, not a scientific ablation result.

Persistent DNS failure cannot be repaired by pacing. Preserve failed evidence and resolve connectivity through the existing permitted network configuration.

## Continue failed ablations without repeating a successful control

There is no in-place conversation/Part 2 resume. Rerun only conditions that were interrupted by confirmed infrastructure failures; each gets a fresh Part 1/Part 2 and isolated memory in a new timestamped directory:

```powershell
python scripts/experiments/run_standardized_ablation.py @ablationArgs --allow-ablations --conditions 02_without_schema 03_without_skills 04_without_tools 05_without_memory --trials 1
```

This command does **not** rerun a control or copy its memory into an ablation. Retain the successful control and failed attempts in `20261130_113239_512895`, and link the replacement folder in the report. No automatic merge or control gate is applied to this selected-only command.

The older reference control and the new harness have different transport policies; harness 1.5.0 retains evaluator 1.3.1, scientific prompts/parameters/component definitions and memory isolation. Disclose the source/policy change when combining collections; raw timing is not a strictly matched comparison. The all-five command runs a new control and all ablations under one policy. Do not rerun a genuine scientific/agent failure merely to obtain an expected outcome.

## Exact file locations

Source paths below are relative to the WORK repository; the collection root is absolute. Let:

- `C = C:\01_agents\YYYYMMDD_HHMMSS_microseconds\`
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
| Network diagnostics and recovery (when triggered) | `P/network_diagnostics.jsonl`; `P/network_diagnostics.txt` |
| Redacted process output | `P/worker_stdout.log`; `P/worker_stderr.log` |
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

Condition directories are `01_control`, `02_without_schema`, `03_without_skills`, `04_without_tools`, `05_without_memory`. Protocol/configuration/simulation files exist only for actions actually performed. Schema-free final answers have no `agent_response.json`. Evaluator files do not count as agent execution. Experimental output is Git-ignored. Original collections, logs and source snapshots remain unchanged; new runs snapshot/hash the diagnostics module too.
