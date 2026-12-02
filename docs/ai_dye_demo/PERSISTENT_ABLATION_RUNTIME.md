# Persistent ablation execution on WORK

The default runner initializes a reusable Vertex client once in the parent, then runs independent agent sessions in fresh worker interpreters through authenticated local JSON IPC. The existing evaluator requires different Part 1/2 process IDs; that criterion is preserved rather than relaxed.
It starts automatically: **no confirmation prompts**. Existing scientific prompts, component switches, targets,
evaluation criteria, memory rules and simulation requirements are unchanged. Runtime version: `persistent-1.0.0`.

## WORK command

After committing/pushing from HOME and pulling on WORK:

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
git pull --ff-only origin 01_paper
conda activate LLM
# Local cached capability only; this makes no robot request.
python -c "from pathlib import Path; import yaml; p=Path('configs/robot.yaml'); d=yaml.safe_load(p.read_text(encoding='utf-8')); changed=str(d.get('capabilities',{}).get('max_protocol_api_version'))!='2.15'; d.setdefault('capabilities',{})['max_protocol_api_version']='2.15'; p.write_text(yaml.safe_dump(d,sort_keys=False),encoding='utf-8') if changed else None"
python scripts/experiments/run_standardized_ablation.py --study modular --experiments all --profile configs/work/agent.yaml --output 'C:\01_agents' --model gemini-2.5-flash --execution-mode persistent --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 20 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

This requests A-F × five conditions × two parts = **60 experimental sessions** for one trial, subject to the existing
control gate. Change `--trials 1` to `3` or `5` for independent replicates. A genuine ablation failure can produce exit
code 1. A critical initialization failure returns 2 before experimental sessions. Do not bypass a failed control
merely to obtain expected results. Figures stay off unless `--figures` is supplied.

Use only the existing LLM Conda environment and WORK Vertex/ADC configuration. The optional `--simulator-python`
argument must name the active `sys.executable`; a second environment is never selected automatically.

## Initialization policy

The runner records package imports, configuration feasibility, output-directory writes, ADC validity, client
construction, a minimal Gemini request and a real minimal simulation through the existing simulator bootstrap.
The successful client receives the same ADC object; automatic token refresh remains available. The startup probe
uses a synthetic prompt and a small output cap, and is ordinary billable traffic. Its attempts/usage are stored in
startup logs, outside experimental turn budgets and per-session token totals.

Only critical failures block execution: unavailable required libraries, an unusable configuration, persistent model
or authentication/transport failure after bounded recovery, inability to simulate, or inability to preserve results.
Transient provider/network failures receive up to three additional attempts, with 30/60/60-second backoff and full
original exception evidence. Permanent authentication rejection, confirmed daily exhaustion and long provider wait
hints stop without futile repeats. Completed laboratory tools are never replayed by an API retry.

Slow imports retain their progress and emit heartbeats. `--initialization-timeout 300` is a **slow-warning threshold**,
not a reason to discard a successful slow initialization. `--llm-timeout 180` separately configures each SDK request.
An uninterruptible third-party import can still remain pending; no experimental session starts with a partially
initialized client. Optional diagnostic/figure-import failures are warnings. A short startup answer that is empty or
truncated is a warning, not a new scientific failure criterion. Quota metadata is not queried as a readiness gate.

If local IPC is unavailable, the runner warns and falls back to the original isolated worker/client path for a new collection. A supplied control reference must still match the effective execution mode.

## Isolation and retained processes

Each fresh worker creates a new `StandardTools` instance, bound tool registry, system/user messages, configuration copy,
response state, calculations, events, session ID and protocol state. A broker connection receives only the current worker's messages and tool schemas. Its bound wrapper is discarded when the connection closes and never assigned back to the reusable base client. LangChain response caching is explicitly disabled. No chat
session or explicit provider context-cache handle is shared.

Only a trial's intended memory directory and virtual-resource ledger span Part 1 and Part 2. Different experiments,
conditions and replicates use different directories. Recall/restore and fresh-resource preparation remain required;
sharing a transport object does not grant recall capability to a memory ablation. Agent tools provide no arbitrary
Python interpreter or parent-oracle file access. Skills and schema text are included only under the existing switches.

Fresh agent, local Opentrons simulator and failure-only network diagnostic subprocesses are retained. Opentrons needs clean
virtual hardware state and the established NumPy compatibility bootstrap; importing it directly into the agent would
incorrectly reject the working HOME setup. These subprocesses use the same Python environment. The expensive
Vertex/LangChain client is not imported or reconstructed in agent workers. Agent-side compiler/validation and LangChain Core imports still occur in fresh workers under the unchanged isolation criterion. IPC uses an authenticated 127.0.0.1 socket on every platform with a per-batch authentication secret passed only through the worker environment; no external route or credential file is changed. Payloads are JSON, not untrusted pickle. `--execution-mode subprocess` retains the
historical fresh-agent-worker path for comparison; it still performs batch readiness first.

## Logs and reproducibility

All evidence remains in `C:\01_agents\TIMESTAMP\`. Existing result formats and names remain available.

| Evidence | Relative location |
|---|---|
| Readiness status, component/import durations and warnings | `startup/initialization_report.json`, `.md` |
| Readiness probe latency, token usage and retry exceptions | `startup/events.jsonl`, `startup/conversation.txt` |
| Parent client latency and original errors | `startup/broker/events.jsonl` |
| Readiness simulation | `startup/readiness_protocol.py`, `startup/simulation.log` |
| Runtime mode, parent import duration, source hashes and startup client ID | `experiment_manifest.json` |
| Session conversations/events | `experiment_A/01_control/trial_001/part1_initial_experiment/conversation.txt`, `events.jsonl` |
| Streamed sanitized console | Same part: `worker_stdout.log`, `worker_stderr.log` |
| Scientific and computational outcomes | Same part: `results.json`, `performance_metrics.json` |
| Generated artifacts | Same part: `protocol.py`, `config.yaml`, `agent_tool_builds/` |
| Agent simulation evidence | Same part: `simulation.log`, immutable `agent_tool_builds/build_XX/simulation_attempts/ID/` |
| Trial evaluation/reproduction | `experiment_A/01_control/trial_001/comparison.json` |
| Consolidated output | `ablation_results.csv`, `ablation_summary.md`, `STUDY_METRICS.json`, performance CSV/JSON/XLSX exports |

Part 2 is `part2_recalled_experiment`; substitute the requested experiment, condition and trial. Worker network diagnostics observe the worker process; the original provider failure can originate in the warm parent. A successful worker-side DNS probe does not prove recovery of the parent client. A returned model response confirms recovery.

Success HTTP statuses
are recorded as unknown when the adapter does not expose them; provider exceptions preserve observed status codes.
Initialization, worker bootstrap, session/proxy setup, parent model latency, actual pacing, retry/backoff, tool and simulation time remain separate. The SDK timeout remains the request timeout; IPC waits display progress without issuing a duplicate request if a third-party call is still pending.
No private reasoning text is requested or logged; provider thought-token counts remain usage metrics.

Collect new matched controls under this runtime. Reference validation checks execution mode, generation/pacing
settings and implementation hashes; it refuses incompatible old controls. Historical collections are not rewritten.
The scientific study/skill version remains unchanged; the separate runtime version identifies this execution policy.

## HOME verification and performance limits

Verification uses the existing `ai` environment, scripted responses and actual local simulation. Across the broad run and affected reruns, 312 unique checks have a latest result of PASS; original failed-run evidence is retained. See `verification/persistent_runtime_verification.json` for test counts, XML paths, outcomes, process IDs and timings. No live model call,
credential refresh, quota probe or physical motion is needed for the offline tests. The two-condition integration
test exercises generation, simulation, persistence, consumable-aware recall/reproduction and a missing-tools case.

The controlled factory microbenchmark compares four constructions with one. It uses a deliberately
specified 20ms fake factory delay, and verifies identical fixture outcomes. Its small wall-time sample is noisy and
does **not** establish a live speedup; a saved sample even has higher total wall time for the persistent path.
The microbenchmark does not measure IPC or fresh-worker import overhead. The parent constructs one live client for all persistent sessions; deliberate Vertex pacing is zero. See
`verification/persistent_runtime_benchmark.json` for the labeled software benchmark.

The supplied WORK observations (137s cold import, 11s warm import, 1.11s median model latency) are user-reported,
not newly measured here. Persistent execution removes repeated client imports/construction but cannot eliminate
the initial import, model latency, compilation, simulations, reporting, or genuine infrastructure recovery. Timing
comparisons across old/new execution policies must disclose the policy change; live scientific outcomes have not
been re-collected for this patch.

## Scoped manual transfer

No commit or push is performed automatically. On HOME:

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
$paths = @(
 'scripts/experiments/run_standardized_ablation.py'
 'scripts/maintenance/check_llm_quotas.py'
 'scripts/maintenance/probe_vertex_calls.py'
 'scripts/maintenance/test_vertex_rate_limits.py'
 'scripts/maintenance/vertex_capacity_info.py'
 'src/core/config.py'
 'src/core/rate_limiter.py'
 'src/utils/limits_per_minute.py'
 'src/agents/dye_demo/component_ablation/batch_runtime.py'
 'src/agents/dye_demo/component_ablation/batch_transport.py'
 'src/agents/dye_demo/component_ablation/network_diagnostics.py'
 'src/agents/dye_demo/component_ablation/standardized.py'
 'src/agents/dye_demo/component_ablation/standardized_agent.py'
 'src/agents/dye_demo/component_ablation/standardized_support.py'
 'src/agents/dye_demo/component_ablation/control_reference.py'
 'src/agents/dye_demo/component_ablation/skill_library.py'
 'tests/test_ablation_control_reference.py'
 'tests/test_modular_ablation.py'
 'tests/test_standardized_ablation.py'
 'tests/test_optional_ablation_figures.py'
 'tests/test_persistent_ablation.py'
 'tests/test_batch_transport.py'
 'tests/test_probe_vertex_calls.py'
 'tests/test_vertex_capacity.py'
 'docs/ai_dye_demo/PERSISTENT_ABLATION_RUNTIME.md'
 'docs/ai_dye_demo/VERTEX_RATE_LIMIT_FINDINGS.md'
 'docs/ai_dye_demo/VERTEX_CALL_DIAGNOSTICS.md'
 'docs/ai_dye_demo/WORK_ABLATION_QUICKSTART.md'
 'docs/ai_dye_demo/WORK_AF_DIGITAL_TWIN.md'
 'docs/ai_dye_demo/verification/persistent_runtime_benchmark.json'
 'docs/ai_dye_demo/verification/persistent_runtime_verification.json'
 'docs/COMMANDS.md'
 'docs/WORK_ABLATION_QUICKSTART.md'
)
git add -- $paths
git diff --cached --check -- $paths
git commit --only -m 'Add persistent ablation readiness and bounded Vertex capacity diagnostics' -- $paths
git push origin 01_paper
```
