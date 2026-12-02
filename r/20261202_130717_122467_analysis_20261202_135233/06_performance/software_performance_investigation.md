# Software performance investigation: collection 20261202_130717_122467

Role: software performance agent. Scope: runtime, initialization, transport, logging and provider behaviour of the
persistent-mode collection. **These are software findings only.** Ablation-effect conclusions (scientific success,
failure mechanisms) belong to the scientific analysis; where trial outcomes are mentioned below it is only to explain
runtime or status flags.

- Collection (read-only): `r/20261202_130717_122467/20261202_130717_122467`
- Run: `20261202_130717_122467-c1ee0426`, study `nanodrop-modular-4.0.0`, runtime `persistent-1.0.0`,
  `gemini-2.5-flash` on Vertex AI (ADC), temperature 0, `--request-interval 0`, `--llm-timeout 180`,
  `--max-retries 3`, Python 3.12.13, langchain-core 1.3.3, langchain-google-vertexai 3.2.4,
  google-cloud-aiplatform 1.157.0, opentrons 9.0.0 (all from `experiment_manifest.json`).
- Repository source cited below matches the run's `provenance/source` snapshot (identical content; only line endings
  differ), so the line numbers apply to the code that ran.

## 1. Summary

- **All nine preliminary claims hold** within rounding. Two need a qualifier: the "~3.37 min" initialization figure
  is the readiness phase only (the collection start to the first session took 220.98 s = 3.68 min), and the
  "~8.79 min" of LLM time is measured from the worker, so it includes about 2.6 s of local IPC.
- **Software health: no failures.** 60/60 workers exited 0. Every `results.json` has `errors: []`,
  `infrastructure_failures: []` and `error_origin: null`. All 318 requests returned `finish_reason=STOP`. There were
  0 retries, 0 HTTP 429 / RESOURCE_EXHAUSTED responses, 0 timeouts, 0 broker exceptions, 0 network diagnostics and
  0 seconds of pacing.
- **Wall-clock time: 1,571.37 s (26.19 min).** The time splits into:
  - 202.31 s cold start, of which the import of `langchain_google_vertexai` alone was 124.91 s;
  - 1,322.58 s from the first session start to the last session end;
  - 26.25 s of final reporting.
- **Local simulation took longer than the LLM.** Agent simulation plus independent-evaluator simulation took
  546.8 s, against 527.2 s of LLM time.
- **The 180 s per-request timeout was most likely NOT applied (main software issue).**
  - `src/core/config.py:202` passes `request_timeout=`. In langchain-google-vertexai 3.2.4 this is not a field of
    `ChatVertexAI`, so it goes into `model_kwargs` and is ignored. This is the origin of the "unexpected
    'request_timeout'" warning.
  - The recorded `actual_generation_settings.timeout = 180.0` is a worker-side proxy attribute, not the value on the
    parent client.
  - This had no impact in this run, because the slowest request took 5.97 s. It does leave requests without a
    deadline set by the harness.
- **The `ChatVertexAI` deprecation warning** comes from the class decorator
  (`since="3.2.0", removal="4.0.0"`, alternative `ChatGoogleGenerativeAI`). It had no runtime impact. It is a risk
  when the package is upgraded.
- **Neither warning is saved in the collection.** The console output of the parent process is not saved. The
  warnings are emitted only by the parent, and all 60 `worker_stderr.log` files are empty.
- **`complete_success=False` at collection level is the expected ablation outcome.** It is the AND over all 30
  trials. 13 ablation trials did not complete, all controls passed, and there were no infrastructure failures.
- **No session state crossed sessions through the persistent client.** Every session's first request carried
  exactly 2 messages (60/60), and the message count rose strictly within each session (60/60). Vertex implicit
  caching reported cached tokens on 185/318 requests. These hits come from byte-identical static prompt prefixes
  (system prompt, tool declarations, the identical Part 2 prompt). They do not carry over conversation content.
- **Counterfactual pacing (ESTIMATE, not measured):** the same 318 requests would have needed about 8,176 s
  (2 h 16 min) with a 25 s minimum interval, and about 19,296 s (5 h 22 min) with 60 s. That is 5.2× and 12.3× the
  measured 1,571 s.

## 2. Verification of preliminary claims

| Preliminary claim | Verified value | Source / method | Status |
|---|---|---|---|
| 60 completed sessions | 60 (planned 60). 60 `attempts`, 60 distinct worker PIDs, `worker_exit_code=0` ×60, 60 `session_completed` events | `experiment_manifest.json` (`completed_sessions`, `planned_sessions`, `attempts`); every `results.json`; every `events.jsonl` | Confirmed. "Completed" means the process completed. It does not mean scientific success; see §10 |
| ~318 successful experimental LLM requests | 318 returned, 0 failed. Excludes 1 non-experimental startup probe (319 Vertex calls in total) | 318 rows in the 60 `llm_invocations.csv` files, all `status=RETURNED`. Σ`metrics.provider_api_requests` = 318. Σ`failed_model_invocations` = 0. Session `events.jsonl` has 318 `model_request` and 318 `model_response`. `startup/broker/events.jsonl` has 318 `broker_request` and 318 `broker_response` | Confirmed |
| Median response latency ~1.37 s | 1.3666 s, worker-measured (n=318). The broker-side median is 1.3603 s (parent `model.invoke` only) | Median of `duration_seconds` in `llm_invocations.csv`, and median of `seconds` in `broker_response` | Confirmed |
| Zero rate-limit failures | 0. No 429, RESOURCE_EXHAUSTED or DEADLINE_EXCEEDED; `api_retries` = 0; `retry_wait_seconds` = 0; no `model_exception`, `broker_exception` or `api_retry*` events | All `llm_invocations.csv` `error` columns are empty. Grep of all `events.jsonl`, worker logs and broker events for these signatures: the only matches were false positives (timestamps containing "429") | Confirmed |
| Vertex AI package import ~124.91 s | 124.911 s (`import:langchain_google_vertexai`, cold, `previously_loaded=false`) | `startup/initialization_report.json` check 8 | Confirmed (this is the LangChain Vertex integration, which pulls in google-cloud-aiplatform) |
| ADC authentication ~29.92 s | 29.917 s | `initialization_report.json` `adc_authentication` | Confirmed; see §3 for the timeout caveat |
| Simulator readiness check ~31.84 s | 31.840 s | `initialization_report.json` `opentrons_simulation` | Confirmed |
| Total recorded initialization ~3.37 min | 202.313 s = 3.372 min | `initialization_report.json.total_seconds` = `manifest.initialization.startup_seconds` | Confirmed, with a qualifier. It excludes 17.10 s of manifest/provenance setup before readiness, and the parent's ≥11.45 s bootstrap import, which precedes the manifest timer. Collection start to first session = 220.98 s (3.68 min) |
| Cumulative LLM processing ~8.79 min | 527.198 s = 8.787 min | Σ`metrics.model_invocation_seconds` = Σ`llm_invocations.duration_seconds`. Broker-side Σ = 524.607 s = 8.743 min. The ≈2.59 s difference is IPC overhead | Confirmed. Startup probe (1.29 s) excluded |

Percentiles in this report use linear interpolation between closest ranks (the NumPy default). Medians are exact.

## 3. Cold-start initialization (parent process, PID 25672)

`prepare_batch` (`batch_runtime.py:118-246`) runs each check once, in this order. Times come from
`startup/initialization_report.json`. Every check has `status=PASS` and `slow_initialization_warning=false`; the
warning threshold is 300 s.

| # | Check | Seconds | % of 202.31 s | Notes |
|---|---|---|---|---|
| 1 | import:langchain_core.messages | 6.669 | 3.3% | First LangChain import (cold) |
| 2 | import:langchain_core.tools | 0.040 | | |
| 3 | import:yaml | 0.0006 | | already loaded |
| 4 | import:pydantic | 0.0018 | | already loaded |
| 5 | import:…standardized_agent | 0.137 | | |
| 6 | import:src.agents.dye_demo.llm | 0.0007 | | already loaded |
| 7 | import:…batch_transport | 0.304 | | |
| 8 | **import:langchain_google_vertexai** | **124.911** | **61.7%** | Imported at `batch_runtime.py:149`. Same order as the 137 s cold import reported earlier (user-reported, `PERSISTENT_ABLATION_RUNTIME.md:109`) |
| 9 | import:openpyxl | 7.000 | 3.5% | Modular reporting only (`:150`) |
| 10 | configuration_validation | 0.010 | | |
| 11 | output_directory | 0.004 | | |
| 12 | **adc_authentication** | **29.917** | 14.8% | `google.auth.default()` plus `creds.refresh()`, with the refresh HTTP timeout bounded to `min(llm_timeout,30)` = 30 s (`:174-184`) |
| 13 | client_initialization | 0.003 | | `Config.get_llm` → `ChatVertexAI(...)` (`:187-188`); both warnings in §8 come from here |
| 14 | gemini_test_request | 1.294 | 0.6% | One probe, "Reply with only OK.": 1.290 s, 5 input / 1 output / 24 total tokens, STOP (`startup/events.jsonl` events 28-29) |
| 15 | **opentrons_simulation** | **31.840** | 15.7% | Cold Opentrons subprocess bootstrap for a 1-command protocol. Later in-session simulations of full protocols took 4.4-10.6 s |
| 16 | persistent_transport | 0.004 | | Loopback broker and handshake |
| | Sum of checks | 202.137 | | Imports alone: 139.065 s (68.7%) |
| | `total_seconds` | 202.313 | | 0.176 s of event/report writes between checks |

The ADC time of 29.917 s is only 0.08 s under the 30 s bound on the token-refresh request. This may be coincidence. It
may also mean one network attempt ran until its timeout before a later attempt succeeded. The evidence does not show
which sub-step used the time: ADC discovery (the gcloud CLI project lookup is a known slow path,
`docs/ai_dye_demo/VERTEX_CALL_DIAGNOSTICS.md:85`), the token refresh, or a timed-out attempt. Instrumenting these
sub-steps is recommended.

Before readiness, and not inside `initialization_report.total_seconds`:

- **Parent bootstrap import: 11.45 s** (`manifest.runtime.bootstrap_import_seconds`). This is the import of the
  orchestration module (`scripts/experiments/run_standardized_ablation.py:11-14`). It happens before the manifest
  timer starts (`standardized.py:599`), so it is not part of `total_runtime_seconds`.
- **Manifest/provenance setup: 17.10 s.** This runs from `started_at` 13:07:17.135 to readiness start at
  13:07:34.238 (`standardized.py:600-646`). It covers the 387-file source snapshot and hashing, the expected-plan
  checks and the manifest write. The manifest does not label this interval; it is derived from the two timestamps.

## 4. Persistent client vs per-worker initialization, and worker overhead

These are measured in this collection:

| Quantity (per worker, n=60) | Median | Min-max | Sum | Definition / source |
|---|---|---|---|---|
| Model initialization (`model_initialization_seconds`) | 0.014 s | 0.010-0.130 | 1.256 s | `RemoteClient(spec)` connects over loopback IPC and runs the `settings` handshake (`standardized_agent.py:411-419`; `batch_transport.py:104-113`). The worker never imports or builds the Vertex client |
| Worker bootstrap import (`bootstrap_import_seconds`) | 0.987 s | 0.632-1.647 | 61.16 s | Worker import of `standardized` (`run_standardized_ablation.py:11-13`, saved at `standardized.py:397`). Compare the parent's cold 11.45 s |
| Session setup (`session_setup_seconds`) | 1.663 s | 0.917-2.574 | 95.11 s | From `run_session` entry to tools bound (`standardized_agent.py:455-544`). This overlaps the start of the loop, so do not add it to the loop time |
| Worker wall (`worker_process_seconds`) | 16.83 s | 6.50-46.64 | 1,031.04 s | Parent `Popen` to exit (`standardized.py:416-449`) |
| Agent loop (`total_agent_loop_seconds`) | 15.19 s | 3.63-45.07 | 888.71 s | `standardized_agent.py:464-638` |
| Process start/import/teardown residual (wall − loop) | 2.65 s | 1.51-3.34 | 142.32 s | `performance.py:430`. Start and teardown cannot be separated ("UNAVAILABLE; combined residual only") |
| Other loop overhead (loop − LLM − tools − init − pacing − retry − diagnostics) | 1.08 s | 0.68-1.98 | 66.29 s | `performance.py:438-439`. Covers tool binding, message (de)serialization and event writes |

**Parent versus worker cost.** The parent paid the Vertex import (124.9 s), ADC (29.9 s) and client construction
(0.003 s) once. Each worker paid about 0.01 s to connect over IPC, plus about 2.6 s of general Python process
turnover.

**IPC overhead per request** (worker-measured latency minus broker-measured latency for the same request, all 318
matched by session and order): median 7.2 ms, maximum 48.8 ms, total 2.59 s. This is negligible.

**Subprocess-mode comparison (NOT measured here).** This collection does not measure what subprocess mode would have
cost. The docs record a user-reported warm import of about 11 s (`PERSISTENT_ABLATION_RUNTIME.md:109`). If every
worker paid that import, it would add about 60 × 11 s ≈ 11 min. This is an unmeasured illustration only.

The process residual (and session setup) roughly doubles in the late part of the run. Control Part 1 has a median
residual of 1.73 s; no-skills Part 1 has 2.78 s and no-memory Part 1 has 2.97 s. This matches the host-level slowdown
in §6.3.

## 5. LLM requests: latency, tokens, failures

### 5.1 Latency distribution (seconds; worker-measured `duration_seconds` unless stated)

| Condition | n requests | min s | median s | p90 s | max s | mean s | sum s |
|---|---|---|---|---|---|---|---|
| All | 318 | 0.544 | 1.367 | 3.025 | 5.973 | 1.658 | 527.20 |
| 01_control | 77 | 0.549 | 1.345 | 2.682 | 4.771 | 1.562 | 120.31 |
| 02_without_schema | 87 | 0.544 | 1.309 | 3.123 | 5.973 | 1.700 | 147.93 |
| 03_without_skills | 78 | 0.554 | 1.014 | 2.485 | 3.534 | 1.337 | 104.31 |
| 04_without_tools | 33 | 0.908 | 1.701 | 3.771 | 5.240 | 2.154 | 71.09 |
| 05_without_memory | 43 | 0.586 | 1.893 | 3.182 | 4.385 | 1.943 | 83.56 |
| Part 1 (all conditions) | 167 | 0.544 | 1.677 | 3.648 | 5.973 | 1.887 | 315.20 |
| Part 2 (all conditions) | 151 | 0.570 | 1.277 | 2.291 | 4.259 | 1.404 | 211.99 |
| Broker-side (parent `model.invoke` only) | 318 | 0.518 | 1.360 | 3.020 | 5.967 | 1.650 | 524.61 |

**Generated length explains the latency, not the condition.**

- Spearman ρ between latency and generated tokens (output + thinking) is 0.914, across 318 requests.
- The correlation with input tokens is −0.27, and with cached share −0.08.
- A linear fit gives latency ≈ 0.774 s + 3.57 ms × generated tokens.
- Median generated tokens per request by condition: control 105, no-schema 177, no-skills 88, no-tools 185,
  no-memory 311. This ranks the conditions in the same order as their median latency.

Requests per session: median 6, range 2-11, sum 318.

**Throughput.** The request span from 13:10:58.914 to 13:32:58.859 is 1,319.9 s.

- Mean rate: 14.4 requests/min and about 75,300 total tokens/min.
- Peak: 22 requests in one 60 s window (starting 13:18:21.3), and 150,705 total tokens in one 60 s window.
- This was sustained with no 429 responses. It is one collection's evidence only, not a quota guarantee
  (`docs/ai_dye_demo/VERTEX_RATE_LIMIT_FINDINGS.md` describes this caveat).

### 5.2 Tokens per request (n=318; from `llm_invocations.csv`)

| Token field | min | median | p90 | max | sum |
|---|---|---|---|---|---|
| input | 1,313 | 4,768.5 | 7,790.7 | 14,033 | 1,578,569 |
| output | 10 | 36 | 312.2 | 745 | 30,224 |
| reasoning (provider "thoughts" count) | 12 | 77.5 | 346.9 | 1,075 | 48,602 |
| total (= input + output + reasoning, exact) | 1,616 | 4,900.5 | 7,933.7 | 14,651 | 1,657,395 |
| cached (implicit cache, see §11) | 0 | 2,216.5 | 6,966.8 | 10,706 | 760,642 (48.2% of input) |

Per session total tokens: median 25,624 (range 5,840-115,975). The largest session was F / 02_without_schema / Part 1:
11 requests, 115,975 tokens, 38.98 s of LLM time, including 5 rejected `set_experiment_plan` submissions. The largest
single request was 14,651 tokens (3.11 s).

### 5.3 Failures, retries, 429s, timeouts

- `status` is RETURNED for 318/318 requests and `finish_reason` is STOP for 318/318. The `error` column is empty for
  all 318.
- `api_retries`, `initialization_retries`, `retry_wait_seconds`, `request_pacing_seconds`,
  `network_diagnostics_seconds`, `infrastructure_failed_*` and `infrastructure_recovery_seconds` are 0 in all 60
  sessions.
- No events of type `model_exception`, `api_retry`, `api_retry_stopped`, `request_pacing`,
  `model_initialization_exception`, `network_diagnostics_failed`, `session_exception` or `broker_exception`.
- Timeouts: none. The slowest request was 5.97 s, against a nominal 180 s timeout that most likely did not apply
  (§8).
- Five worker heartbeats "`[llm] Waiting for warm client: invoke, 5.0s; SDK request timeout remains active.`" appear
  in three `worker_stdout.log` files: E/04 Part 1, F/02 Part 1 (×3) and F/04 Part 1. They are progress messages from
  `batch_transport.py:121-122` for requests that took longer than 5 s, and each request then returned. The "SDK
  request timeout remains active" wording is inaccurate in this configuration (§8).
- Success HTTP status is `null` by design; the adapter does not expose it (`batch_transport.py:74`).

## 6. Tools, simulation, evaluation and the complete timeline

### 6.1 Component times (sums over 60 sessions)

| Component | Sum s | Per-session median | Notes |
|---|---|---|---|
| LLM invocation (worker-measured) | 527.20 | 8.56 | Broker-side 524.61 |
| Tool execution (all agent tools) | 293.98 | 5.10 | 251 calls: 223 succeeded, 28 failed (agent/scientific outcomes, below) |
| Agent `simulate_protocol` | 274.94 | 4.76 | 48 calls; 42 succeeded, taking 4.42-10.61 s (median 5.01) |
| Protocol generation (`generate_protocol`) | 11.89 | 0.18 | 42 calls, all succeeded, 0.17-0.52 s |
| Skill retrieval (`read_skill`) | 0.15 | 0 | 6 calls |
| Other tools | 7.14 | | recall 3.52, restore 1.33, save 1.01, set_plan 0.51, prepare_resources 0.47, calculator 0.14, validate 0.01 |
| Independent evaluation (parent, after each worker) | 271.85 | 4.41 | 43 sessions with an evaluator simulation (4.22-10.91 s); 17 sessions had no candidate protocol (0-0.001 s) |
| Retrospective per-trial analysis (`performance.analyze_session`) | 4.92 | | `manifest.retrospective_analysis_seconds` (`standardized.py:750-757`) |
| Retry/backoff waits | 0 | | Policy is 30/60/60 s backoff (`standardized_support.py:85-93`); never triggered |
| Request pacing | 0 | | Interval 0 |
| Final reporting (`export_study`) | 26.25 | | `manifest.final_reporting_seconds` (`standardized.py:834-837`) |

**The 28 tool failures are agent or scientific outcomes, not software faults.** They are recorded identically in
`events.jsonl` (`tool_result ok=false`) and in `tool_invocations.csv`:

- 6 × `set_experiment_plan` "Tool is unavailable" (no-tools Part 1);
- 9 × `set_experiment_plan` validation rejections (no-schema E and F, Part 1);
- 6 × `simulate_protocol` "No agent-generated protocol exists…" (no-schema Part 2);
- 6 × `recall_latest_experiment` failures (no-tools Part 2);
- 1 × `validate_current_configuration` reporting already-used virtual consumables (no-memory E, Part 1).

### 6.2 Wall-clock accounting (manifest `total_runtime_seconds` = 1,571.368 s)

| Interval | Seconds | % | Evidence |
|---|---|---|---|
| Manifest/provenance setup before readiness | 17.103 | 1.1 | `started_at` → readiness `started_at` |
| Readiness / cold start | 202.313 | 12.9 | §3 |
| Readiness end → first trial | 0.044 | | 13:10:56.548 → 13:10:56.592 |
| 30 trial windows | 1,317.855 | 83.9 | Σ `comparison.trial_timing.total_runtime_seconds` = Σ `RUNTIME_TOTALS.csv` conditions |
|  ↳ 60 worker processes | 1,031.038 | 65.6 | LLM 527.20 + tools 293.98 + loop overhead 66.29 + IPC init 1.26 + process residual 142.32 |
|  ↳ independent evaluation | 271.846 | 17.3 | |
|  ↳ retrospective analysis | 4.918 | 0.3 | |
|  ↳ other parent work in trial windows (session metadata, comparison, JSON writes) | 10.05 | 0.6 | residual |
| 29 inter-trial gaps (per-trial `write_reports` + manifest rewrite) | 7.156 | 0.5 | `finished_at(i)` → `started_at(i+1)`; 0.05-0.53 s each |
| End of last trial → `collection_before_final_reporting` | 0.586 | | broker close and manifest write |
| Final reporting | 26.246 | 1.7 | |
| Unattributed residual | 0.065 | | timestamp rounding |

The parent's 11.45 s bootstrap import (§3) comes before this timer. The full wall-clock from process launch was
therefore at least 1,582.8 s.

Agent simulation plus evaluator simulation (546.8 s, 34.8%) is larger than LLM time (527.2 s, 33.6%). Every session
that produces a protocol is simulated twice, once by the agent and once by the independent evaluator.

### 6.3 Host-level simulation slowdown (software-environment confound)

Simulation times fall into two groups:

| | Fast group | Slow group |
|---|---|---|
| Agent simulations | 4.42-5.16 s (n=24) | 7.67-10.61 s (n=18) |
| Evaluator simulations | 4.22-5.06 s (n=24) | 7.85-10.91 s (n=19) |

**The slow group follows the clock, not the condition.** Slow simulations occur only:

- in the first trial (A/control, 13:10:58-13:12:04, cold caches), and
- from 13:21:40 onward: no-skills B-F, no-tools F Part 1 evaluator, and no-memory Part 1 A-F.

**The work itself was the same.** The protocols were byte-identical to the control's in every experiment
(`protocol_sha256`, Part 1: control = no-skills = no-memory for A-F). The B control and B no-skills `simulation.log`
files are identical apart from 32-hex IDs.

**CPU-bound work slowed while network-bound work did not.** Over the same period, worker import and turnover times
rose. LLM latency did not rise: no-skills has the lowest median latency.

**Interpretation:** host-level slowdown, for example CPU frequency, thermal limits or background load. The cause is
not recorded. ESTIMATE: if all slow simulations had run at the fast-group median, the total would have been about
157 s lower (agent: 160.35 − 18 × 4.75; evaluator: 165.63 − 19 × 4.39).

### 6.4 Complete execution timeline

Key timestamps (EST, 2026-12-02):

- **13:07:17.135** — collection start (`manifest.started_at`).
- **13:07:34.238** — readiness start.
- **13:09:46.379** — Vertex import done.
- **13:10:23.364** — ADC done.
- **13:10:23.389 → 13:10:24.681** — startup probe request and response.
- **13:10:56.548** — readiness passed.
- **13:10:58.114** — first session start. The first LLM request was at 13:10:58.914.
- **13:32:58.859** — last LLM request.
- **13:33:00.698** — last session end.
- **≈13:33:02.21** — reporting start (`collection_before_final_reporting` at t = 1,545.07 s).
- **13:33:28.523** — collection finished.

| Span | Seconds |
|---|---|
| Collection start → first session | 220.98 |
| First session start → last session end | 1,322.58 |
| Last session end → collection end | 27.83 (last evaluation + per-trial reports + 26.25 s final reporting) |

**Idle gaps.** The gaps between one session's end and the next session's start (n=59) have a median of 6.32 s
(range 2.95-13.68) and total 433.7 s. They are not idle. Each contains the previous session's independent evaluation
(271.8 s in total), worker teardown, and the spawn and bootstrap of the next worker. Gaps after sessions with no
evaluator simulation are 2.95-3.75 s, which is the pure process turnaround. No unexplained stalls were found.

Sessions, in execution order. Times are HH:MM:SS.mmm. "Loop" is `total_agent_loop_seconds`, "Worker" is
`worker_process_seconds`, and "Gap" runs from this session's end to the next session's start.

| # | Exp | Condition | Part | Session start | Session end | Agent loop s | Worker wall s | Evaluator window | Eval s | Gap to next session start s |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | A | 01_control | 1 | 13:10:58.114 | 13:11:16.864 | 18.75 | 20.96 | 13:11:17.580-13:11:26.600 | 9.04 | 12.32 |
| 2 | A | 01_control | 2 | 13:11:29.187 | 13:11:54.693 | 25.50 | 28.56 | 13:11:55.304-13:12:03.878 | 8.59 | 12.37 |
| 3 | B | 01_control | 1 | 13:12:07.061 | 13:12:29.012 | 21.94 | 25.03 | 13:12:29.493-13:12:34.027 | 4.53 | 6.45 |
| 4 | B | 01_control | 2 | 13:12:35.464 | 13:12:55.975 | 20.51 | 22.31 | 13:12:56.392-13:13:00.691 | 4.31 | 6.43 |
| 5 | C | 01_control | 1 | 13:13:02.400 | 13:13:20.261 | 17.86 | 19.60 | 13:13:20.620-13:13:24.978 | 4.37 | 5.97 |
| 6 | C | 01_control | 2 | 13:13:26.232 | 13:13:42.109 | 15.88 | 17.43 | 13:13:42.510-13:13:47.174 | 4.67 | 6.80 |
| 7 | D | 01_control | 1 | 13:13:48.912 | 13:14:00.325 | 11.42 | 13.13 | 13:14:00.732-13:14:05.153 | 4.42 | 6.19 |
| 8 | D | 01_control | 2 | 13:14:06.517 | 13:14:21.820 | 15.30 | 17.00 | 13:14:22.204-13:14:27.249 | 5.06 | 7.12 |
| 9 | E | 01_control | 1 | 13:14:28.935 | 13:14:44.141 | 15.21 | 16.91 | 13:14:44.516-13:14:48.754 | 4.25 | 5.89 |
| 10 | E | 01_control | 2 | 13:14:50.027 | 13:15:03.503 | 13.48 | 15.01 | 13:15:03.863-13:15:08.333 | 4.48 | 6.41 |
| 11 | F | 01_control | 1 | 13:15:09.915 | 13:15:26.313 | 16.39 | 18.02 | 13:15:26.723-13:15:31.144 | 4.45 | 6.10 |
| 12 | F | 01_control | 2 | 13:15:32.411 | 13:15:46.677 | 14.27 | 15.95 | 13:15:47.210-13:15:51.836 | 4.64 | 6.74 |
| 13 | A | 02_without_schema | 1 | 13:15:53.420 | 13:16:08.208 | 14.79 | 16.39 | 13:16:08.594-13:16:13.001 | 4.42 | 6.09 |
| 14 | A | 02_without_schema | 2 | 13:16:14.300 | 13:16:31.375 | 17.07 | 18.65 | 13:16:31.748-13:16:36.186 | 4.45 | 6.57 |
| 15 | B | 02_without_schema | 1 | 13:16:37.942 | 13:16:53.361 | 15.41 | 17.12 | 13:16:53.719-13:16:57.931 | 4.24 | 5.83 |
| 16 | B | 02_without_schema | 2 | 13:16:59.188 | 13:17:13.090 | 13.91 | 15.42 | 13:17:13.464-13:17:17.670 | 4.22 | 6.23 |
| 17 | C | 02_without_schema | 1 | 13:17:19.317 | 13:17:35.119 | 15.80 | 17.47 | 13:17:35.525-13:17:39.838 | 4.34 | 6.00 |
| 18 | C | 02_without_schema | 2 | 13:17:41.121 | 13:17:55.361 | 14.23 | 15.87 | 13:17:55.814-13:18:00.358 | 4.56 | 6.75 |
| 19 | D | 02_without_schema | 1 | 13:18:02.113 | 13:18:14.687 | 12.57 | 14.28 | 13:18:15.062-13:18:19.403 | 4.35 | 6.00 |
| 20 | D | 02_without_schema | 2 | 13:18:20.690 | 13:18:35.866 | 15.17 | 16.74 | 13:18:36.225-13:18:40.474 | 4.26 | 6.32 |
| 21 | E | 02_without_schema | 1 | 13:18:42.184 | 13:19:09.510 | 27.32 | 29.03 | 13:19:09.885-13:19:14.245 | 4.38 | 5.99 |
| 22 | E | 02_without_schema | 2 | 13:19:15.497 | 13:19:29.513 | 14.01 | 15.55 | 13:19:29.888-13:19:34.152 | 4.27 | 6.24 |
| 23 | F | 02_without_schema | 1 | 13:19:35.752 | 13:20:20.838 | 45.07 | 46.64 | 13:20:21.246-13:20:25.620 | 4.39 | 6.27 |
| 24 | F | 02_without_schema | 2 | 13:20:27.109 | 13:20:40.293 | 13.18 | 14.94 | 13:20:40.680-13:20:45.139 | 4.48 | 6.54 |
| 25 | A | 03_without_skills | 1 | 13:20:46.831 | 13:21:02.321 | 15.48 | 17.08 | 13:21:02.695-13:21:06.992 | 4.32 | 5.86 |
| 26 | A | 03_without_skills | 2 | 13:21:08.184 | 13:21:22.135 | 13.94 | 15.48 | 13:21:22.542-13:21:26.867 | 4.33 | 6.35 |
| 27 | B | 03_without_skills | 1 | 13:21:28.484 | 13:21:39.930 | 11.44 | 12.97 | 13:21:40.279-13:21:48.426 | 8.15 | 10.85 |
| 28 | B | 03_without_skills | 2 | 13:21:50.777 | 13:22:09.808 | 19.02 | 21.81 | 13:22:10.453-13:22:18.975 | 8.54 | 12.07 |
| 29 | C | 03_without_skills | 1 | 13:22:21.880 | 13:22:41.523 | 19.64 | 22.37 | 13:22:42.181-13:22:50.427 | 8.28 | 10.85 |
| 30 | C | 03_without_skills | 2 | 13:22:52.370 | 13:23:15.682 | 23.30 | 25.78 | 13:23:16.326-13:23:25.842 | 9.54 | 13.44 |
| 31 | D | 03_without_skills | 1 | 13:23:29.118 | 13:23:45.155 | 16.03 | 18.93 | 13:23:45.797-13:23:53.871 | 8.09 | 10.93 |
| 32 | D | 03_without_skills | 2 | 13:23:56.082 | 13:24:14.799 | 18.70 | 21.37 | 13:24:15.474-13:24:23.977 | 8.51 | 12.68 |
| 33 | E | 03_without_skills | 1 | 13:24:27.484 | 13:24:47.392 | 19.92 | 23.14 | 13:24:48.083-13:24:56.248 | 8.17 | 11.65 |
| 34 | E | 03_without_skills | 2 | 13:24:59.039 | 13:25:21.881 | 22.84 | 26.11 | 13:25:22.540-13:25:31.005 | 8.48 | 12.36 |
| 35 | F | 03_without_skills | 1 | 13:25:34.241 | 13:25:53.876 | 19.64 | 22.48 | 13:25:54.440-13:26:03.392 | 8.96 | 12.17 |
| 36 | F | 03_without_skills | 2 | 13:26:06.043 | 13:26:25.889 | 19.85 | 22.94 | 13:26:26.515-13:26:35.123 | 8.60 | 12.16 |
| 37 | A | 04_without_tools | 1 | 13:26:38.054 | 13:26:48.025 | 9.97 | 12.51 | 13:26:48.572-13:26:48.572 | 0.00 | 3.04 |
| 38 | A | 04_without_tools | 2 | 13:26:51.066 | 13:26:54.703 | 3.63 | 6.50 | 13:26:55.235-13:26:55.235 | 0.00 | 3.65 |
| 39 | B | 04_without_tools | 1 | 13:26:58.357 | 13:27:07.965 | 9.60 | 12.48 | 13:27:08.468-13:27:08.468 | 0.00 | 2.95 |
| 40 | B | 04_without_tools | 2 | 13:27:10.912 | 13:27:14.879 | 3.98 | 6.72 | 13:27:15.364-13:27:15.364 | 0.00 | 3.64 |
| 41 | C | 04_without_tools | 1 | 13:27:18.518 | 13:27:30.492 | 11.97 | 14.80 | 13:27:31.009-13:27:31.009 | 0.00 | 3.14 |
| 42 | C | 04_without_tools | 2 | 13:27:33.628 | 13:27:37.595 | 3.97 | 6.89 | 13:27:38.079-13:27:38.079 | 0.00 | 3.62 |
| 43 | D | 04_without_tools | 1 | 13:27:41.215 | 13:27:48.756 | 7.54 | 10.43 | 13:27:49.243-13:27:49.243 | 0.00 | 3.23 |
| 44 | D | 04_without_tools | 2 | 13:27:51.989 | 13:27:55.904 | 3.92 | 6.96 | 13:27:56.350-13:27:56.350 | 0.00 | 3.56 |
| 45 | E | 04_without_tools | 1 | 13:27:59.463 | 13:28:09.810 | 10.35 | 13.24 | 13:28:10.360-13:28:10.360 | 0.00 | 3.59 |
| 46 | E | 04_without_tools | 2 | 13:28:13.400 | 13:28:17.381 | 3.99 | 7.33 | 13:28:17.837-13:28:17.837 | 0.00 | 3.51 |
| 47 | F | 04_without_tools | 1 | 13:28:20.894 | 13:28:33.625 | 12.74 | 15.57 | 13:28:34.125-13:28:44.973 | 10.91 | 13.68 |
| 48 | F | 04_without_tools | 2 | 13:28:47.308 | 13:28:51.306 | 3.99 | 6.61 | 13:28:51.776-13:28:51.776 | 0.00 | 3.60 |
| 49 | A | 05_without_memory | 1 | 13:28:54.904 | 13:29:14.493 | 19.59 | 22.57 | 13:29:14.995-13:29:22.831 | 7.85 | 10.86 |
| 50 | A | 05_without_memory | 2 | 13:29:25.357 | 13:29:31.189 | 5.83 | 8.61 | 13:29:31.627-13:29:31.627 | 0.00 | 3.29 |
| 51 | B | 05_without_memory | 1 | 13:29:34.479 | 13:29:51.880 | 17.40 | 20.04 | 13:29:52.416-13:30:00.550 | 8.14 | 11.01 |
| 52 | B | 05_without_memory | 2 | 13:30:02.887 | 13:30:08.279 | 5.39 | 8.09 | 13:30:08.811-13:30:08.811 | 0.00 | 3.67 |
| 53 | C | 05_without_memory | 1 | 13:30:11.947 | 13:30:35.712 | 23.77 | 26.89 | 13:30:36.292-13:30:45.417 | 9.15 | 11.93 |
| 54 | C | 05_without_memory | 2 | 13:30:47.643 | 13:30:52.705 | 5.06 | 7.63 | 13:30:53.207-13:30:53.207 | 0.00 | 3.75 |
| 55 | D | 05_without_memory | 1 | 13:30:56.453 | 13:31:16.146 | 19.69 | 22.72 | 13:31:16.707-13:31:25.344 | 8.64 | 11.76 |
| 56 | D | 05_without_memory | 2 | 13:31:27.901 | 13:31:33.923 | 6.02 | 8.80 | 13:31:34.328-13:31:34.328 | 0.00 | 3.63 |
| 57 | E | 05_without_memory | 1 | 13:31:37.557 | 13:31:58.674 | 21.11 | 24.09 | 13:31:59.307-13:32:07.846 | 8.57 | 11.78 |
| 58 | E | 05_without_memory | 2 | 13:32:10.450 | 13:32:16.478 | 6.03 | 8.83 | 13:32:16.858-13:32:16.858 | 0.00 | 3.04 |
| 59 | F | 05_without_memory | 1 | 13:32:19.519 | 13:32:42.087 | 22.57 | 25.42 | 13:32:42.754-13:32:52.171 | 9.44 | 12.83 |
| 60 | F | 05_without_memory | 2 | 13:32:54.919 | 13:33:00.698 | 5.78 | 8.84 | 13:33:01.263-13:33:01.263 | 0.00 | - |

## 7. Runtime differences between conditions (descriptive; n = 6 tasks per condition-part)

**Caveats.** Each cell has one trial per experiment, so n=6. The conditions ran in contiguous blocks (all controls,
then no-schema, and so on), which fully confounds condition with time of run (§6.3). Medians are shown with the
min-max range. These are software-runtime descriptions, not effect estimates.

Trial-level time (both parts + evaluations + analysis; `comparison.trial_timing`):

| Condition | Trial median s | Trial values s (A-F) | Σ s (`RUNTIME_TOTALS.csv`) |
|---|---|---|---|
| 01_control | 44.96 | 67.76, 56.51, 46.47, 39.98, 41.02, 43.45 | 295.20 |
| 02_without_schema | 43.46 | 44.28, 41.36, 42.65, 39.97, 53.62, 70.85 | 292.73 |
| 03_without_skills | 60.77 | 41.54, 52.18, 66.72, 57.72, 66.68, 63.82 | 348.66 |
| 04_without_tools | 20.39 | 19.47, 19.76, 22.23, 17.83, 21.02, 33.58 | 133.88 |
| 05_without_memory | 41.26 | 39.63, 36.72, 44.19, 40.64, 41.89, 44.32 | 247.38 |

Per condition and part. Values are median (min-max) in seconds, except requests, tool calls and tokens:

| Condition | Part | Worker wall | Agent loop | LLM time | Requests | Tool calls | Agent sim | Evaluator | Proc. overhead | Tokens |
|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 1 | 18.81 (13.13-25.03) | 17.12 (11.42-21.94) | 9.91 (5.69-11.95) | 6 (5-6) | 5 (4-7) | 4.96 (4.72-8.90) | 4.43 (4.25-9.04) | 1.73 (1.63-3.08) | 27106 (18617-31107) |
| 01_control | 2 | 17.21 (15.01-28.56) | 15.59 (13.48-25.50) | 9.48 (7.46-14.69) | 7 (7-7) | 6 (6-6) | 4.93 (4.57-9.05) | 4.66 (4.31-8.59) | 1.69 (1.53-3.06) | 47068 (46219-50200) |
| 02_without_schema | 1 | 17.29 (14.28-46.64) | 15.60 (12.57-45.07) | 10.01 (6.65-38.98) | 6.5 (5-11) | 5.5 (4-10) | 4.78 (4.59-5.05) | 4.37 (4.24-4.42) | 1.69 (1.56-1.71) | 28851 (11903-115975) |
| 02_without_schema | 2 | 15.71 (14.94-18.65) | 14.12 (13.18-17.07) | 8.14 (7.14-11.05) | 7 (7-7) | 6 (6-6) | 4.72 (4.62-5.16) | 4.36 (4.22-4.56) | 1.57 (1.51-1.76) | 36350 (34781-37741) |
| 03_without_skills | 1 | 20.65 (12.97-23.14) | 17.84 (11.44-19.92) | 8.59 (5.68-9.94) | 6 (5-6) | 5.5 (4-7) | 8.26 (4.42-9.07) | 8.16 (4.32-8.96) | 2.78 (1.53-3.22) | 25624 (16340-28756) |
| 03_without_skills | 2 | 22.37 (15.48-26.11) | 19.43 (13.94-23.30) | 8.53 (7.98-11.53) | 7 (7-8) | 6 (6-6) | 8.94 (4.64-9.48) | 8.52 (4.33-9.54) | 2.72 (1.54-3.28) | 44987 (43976-52550) |
| 04_without_tools | 1 | 12.87 (10.43-15.57) | 10.16 (7.54-12.74) | 9.00 (6.63-11.33) | 3.5 (3-4) | 2 (1-2) | 0.00 (0.00-0.00) | 0.00 (0.00-10.91) | 2.86 (2.55-2.89) | 21374 (9975-26340) |
| 04_without_tools | 2 | 6.81 (6.50-7.33) | 3.97 (3.63-3.99) | 2.69 (2.52-2.89) | 2 (2-2) | 1 (1-1) | 0.00 (0.00-0.00) | 0.00 (0.00-0.00) | 2.90 (2.62-3.34) | 5840 (5840-5840) |
| 05_without_memory | 1 | 23.40 (20.04-26.89) | 20.40 (17.40-23.77) | 9.65 (7.22-12.13) | 5 (5-6) | 4 (3-5) | 8.97 (8.45-10.61) | 8.60 (7.85-9.44) | 2.97 (2.64-3.12) | 22933 (19598-27712) |
| 05_without_memory | 2 | 8.71 (7.63-8.84) | 5.80 (5.06-6.03) | 4.40 (3.89-4.53) | 2 (2-2) | 0 (0-0) | 0.00 (0.00-0.00) | 0.00 (0.00-0.00) | 2.78 (2.56-3.06) | 6435 (6435-6435) |

What drives each difference:

- **No tools: fastest (trial median 20.4 s).** There was less work, because no protocol could be generated or
  simulated. Part 1 had a median of 3.5 requests and Part 2 had 2. The evaluator ran a simulation only once (F
  Part 1, 10.91 s). The speed reflects early termination, not efficiency.
- **No memory: 41.3 s.** Part 1 did control-like work, but its simulations fell in the slow host period (agent
  8.97 s, evaluator 8.60 s; control 4.96 s and 4.43 s). Part 2 was 2 requests with no tools (8.71 s).
- **No skills: slowest (60.8 s).** Its LLM time is *lower* than control (Part 1 8.59 vs 9.91 s; Part 2 8.53 vs
  9.48 s), and its protocols are byte-identical to the control's. The roughly +16 s per trial comes from agent and
  evaluator simulations running at about 2× duration in the slow host period (§6.3). It is not attributable to
  removing skills.
- **No schema: control-like medians (43.5 s) with a heavy tail.** Two Part 1 sessions stand out: F (46.6 s; 11
  requests; 5 plan rejections; 115,975 tokens) and E (29.0 s; 4 rejections).

## 8. ChatVertexAI deprecation warning and the unexpected `request_timeout` warning

### 8.1 Where the warnings are (and are not) recorded

- None of the warning text is preserved anywhere in the collection.
  - All 60 `worker_stderr.log` files are 0 bytes.
  - `worker_stdout.log`, `startup/events.jsonl`, `startup/conversation.txt`, `startup/initialization_report.*`,
    `startup/simulation.log` and `startup/broker/*` were grepped for `deprecat`, `Unexpected argument`, `model_kwargs`
    and `request_timeout`. The only hits are the recorded settings key `"request_timeout": null` in
    `results.json`/`conversation.txt`/`events.jsonl` (`model_initialized`) and in `manifest.attempts[*]`.
- Why the warnings are absent:
  - `ChatVertexAI` is imported and constructed **only in the parent orchestrator**: the import check is at
    `batch_runtime.py:146-154`, and `client_initialization` at `batch_runtime.py:187-188` calls `Config.get_llm`,
    then `src/core/config.py:179-217`.
  - Persistent workers build `RemoteClient` instead (`standardized_agent.py:411-413`) and never import
    `langchain_google_vertexai`.
  - Only the workers' stdout/stderr are written to files (`standardized.py:417-435`). The parent console is not
    saved. The warnings therefore exist only on the operator's console, as the user observed them.

### 8.2 Origin, from the exact package versions in the manifest

I read the upstream source of langchain-google-vertexai v3.2.4 (tag `libs/vertexai/v3.2.4`, files `chat_models.py`
and `_base.py`) and the locally installed langchain-core 1.3.3 (`langchain_core/utils/utils.py:216-245`).

- **Deprecation.**
  - `ChatVertexAI` is decorated `@deprecated(since="3.2.0", removal="4.0.0",
    alternative_import="langchain_google_genai.ChatGoogleGenerativeAI")`, plus a PEP-702 `typing_deprecated`.
  - The `LangChainDeprecationWarning` is raised when the class is instantiated, in `client_initialization`
    (13:10:23.364-13:10:23.377).
  - It is advisory. The class works in 3.x and is scheduled for removal in 4.0.0. The suggested replacement,
    langchain-google-genai 4.2.2, is already installed (`manifest.dependencies`).
  - **Impact on this run: none.**
  - **Risk:** an unpinned upgrade to langchain-google-vertexai 4.x would break `Config._get_vertex_llm`. Migrating to
    `ChatGoogleGenerativeAI` changes the SDK path, so it should be a versioned runtime change with new matched
    controls.
- **`request_timeout`.**
  - `config.py:202` passes `"request_timeout": 180`.
  - In 3.2.4 the timeout field is `timeout: float | httpx.Timeout | None = Field(default=None, …)` in
    `_VertexAICommon`, with **no alias**. There is no `request_timeout` field.
  - `ChatVertexAI.__init__` warns `Unexpected argument '<arg>' provided to ChatVertexAI.<suggestion>` for
    unrecognized arguments.
  - The `build_extra` validator then calls langchain-core `_build_model_kwargs`, which moves the value into
    `model_kwargs`. That function itself warns "WARNING! request_timeout is not default parameter … transferred to
    model_kwargs".
  - `model_kwargs` is documented as "Holds any unexpected initialization parameters". It is not read on the request
    path.
  - The generate path passes `timeout=self.timeout`, which here is still `None`. Call-time parameters are filtered to
    an allowed list that contains `timeout`, not `request_timeout`.

### 8.3 Does the 180 s timeout actually apply? Most likely not, in persistent mode

1. **Package behaviour.** Per §8.2, the parent's `ChatVertexAI.timeout` stays at its default of `None`.
2. **Recorded settings are misleading.**
   - `RemoteClient.__init__` copies the parent's `getattr(model, field)` values (`batch_transport.py:59-62`,
     `110-113`).
   - `run_session` then picks `timeout`, because it is a declared model field, and runs
     `setattr(llm, "timeout", 180)` on the **worker-side proxy** (`standardized_agent.py:528-531`). That assignment
     never reaches the parent model.
   - The recorded `generation_settings` (`:532-536`) and `manifest.attempts[*].actual_generation_settings`
     (`standardized.py:741`) therefore show `timeout: 180.0` for all 60 sessions. This is the proxy value, not
     evidence about the parent.
   - `request_timeout: null` is consistent with the parent having no such attribute.
   - The broker's `settings` reply, which holds the parent's real values, is not logged.
3. **Asymmetry with subprocess mode.**
   - In `--execution-mode subprocess`, the same `setattr` (`standardized_agent.py:529-531`) acts on the real
     `ChatVertexAI` and does set the timeout.
   - Historical subprocess collections (for example with `--llm-timeout 60`) were therefore bounded. This persistent
     collection most likely was not.
   - Neither `prepare_batch` (unlike its `cache=False` fix at `batch_runtime.py:190`) nor the broker applies the
     timeout to the parent.
4. **Effective deadline.** With `timeout=None` the deadline is whatever the Vertex SDK and REST transport apply by
   default. That is not determinable from the collection and may be unbounded.
   - The IPC layer adds no deadline: `RemoteClient._exchange` polls every 5 s indefinitely
     (`batch_transport.py:121-122`).
   - Its message "SDK request timeout remains active" is inaccurate here, and so is the documentation claim that
     `--llm-timeout 180` configures each SDK request (`docs/ai_dye_demo/PERSISTENT_ABLATION_RUNTIME.md:43, 90`).
5. **Impact on this collection: none observed.** The maximum latency was 5.97 s, with 0 timeouts and 0 exceptions.
   **Latent risk:** a stalled provider call would have stalled the whole sequential collection with no harness-level
   bound.

**Recommended fixes (not applied; repository edits were out of scope):**

- Pass `timeout=` instead of `request_timeout=` in `config.py:202`, or set `llm.timeout` after construction in
  `prepare_batch` next to the `cache` fix.
- Record the broker's `settings` reply (the parent's real values) in `initialization_report.json`.
- Add a test that inspects the real parent model's `timeout`.
- Capture parent `warnings` and logging output to a file under `startup/`.

**Verification for the work laptop, offline and with no LLM call:** `python -B -c "from langchain_google_vertexai
import ChatVertexAI; f=ChatVertexAI.model_fields; print('timeout' in f, f['timeout'].alias, 'request_timeout' in f)"`
should print `True None False`. Note that this still includes the slow (about 2 min) cold import.

## 9. Counterfactual pacing (ESTIMATE, not measured)

**Definition.** `RequestPacer` enforces a minimum interval between request *starts* across the sequential collection,
using a shared state file. Retries are included (`standardized_support.py:174-201`;
`manifest.request_pacing.scope=collection_sequential_sessions`, `applies_to_retries=true`). The state is seeded with
the startup probe's request time (`standardized.py:670-671`).

This run used interval 0, so every observed gap between consecutive request starts is the natural, unpaced work time
(model latency, tools, evaluation, worker turnover). With an interval *I*, the pacer only sleeps before a request, so
gap *i* becomes `max(I, g_i)`.

```
g_1 = t(first experimental request) - t(startup probe request)      = 35.52 s
g_i = t(request i) - t(request i-1),  i = 2..318   (request_timestamp in llm_invocations.csv, all sessions merged)
added_wait(I)       = sum_i max(0, I - g_i)
estimated_total(I)  = 1,571.37 s (measured total_runtime_seconds) + added_wait(I)
```

Observed gaps (n=317): median 2.34 s, p90 9.90 s, maximum 20.28 s. Gaps within a session have a median of 1.80 s;
gaps between sessions have a median of 9.05 s (range 5.37-20.28).

| Interval | Gaps shorter than I | Added wait (ESTIMATE) | Estimated total (ESTIMATE) | × measured | Request span (first → last) |
|---|---|---|---|---|---|
| 0 s (measured) | — | 0 | 1,571.4 s (26.2 min) | 1.0 | 1,319.9 s |
| 25 s | 317 of 318 (probe gap 35.5 s ≥ 25) | 6,605.1 s (110.1 min) | 8,176.4 s (136.3 min ≈ 2 h 16 min) | 5.20 | ≥ 317 × 25 = 7,925 s |
| 60 s | 318 of 318 | 17,724.5 s (295.4 min) | 19,295.9 s (321.6 min ≈ 5 h 22 min) | 12.28 | ≥ 317 × 60 = 19,020 s |

**Assumptions.**

- The same 318 requests, with identical non-pacing durations.
- No additional retries.
- Evaluation and reporting are unchanged.
- At temperature 0 the agent still need not repeat the same trajectory.

The 25 s and 60 s settings were historically paired with `--llm-timeout 60`. That pairing does not change the
estimate, since no request exceeded 6 s. Under pacing, the waits would appear as `request_pacing_seconds` and would be
removed by the pacing-adjusted metrics (`performance.py:421, 435`).

## 10. Meaning of `complete_success=False`

- **Collection level (`experiment_manifest.json`).**
  - `standardized.py:767` computes `success &= comparison["complete_success"] is True` over **every trial of every
    condition**. Line 828 writes it, and line 847 returns exit code 1 when it is false.
  - The docs state that "A genuine ablation failure can produce exit code 1" (`PERSISTENT_ABLATION_RUNTIME.md:21-22`).
  - The flag is therefore false whenever any ablated trial is incomplete. **That is the expected outcome of an
    ablation study, not a software failure.**
  - The separate software and run-integrity indicators are all healthy: `initialization_passed=true`;
    `control_gate.passed=true` (6/6 controls); 60/60 sessions completed with exit code 0; 0 session errors; 0
    infrastructure failures.
- **Trial level (`comparison.json`).**
  - `complete_success=true` in 17/30 trials: control 6/6, no-schema 5/6, no-skills 6/6.
  - It is false in 13/30: no-schema C (Part 1, `incorrect_experimental_plan`); no-tools 6/6 (Part 1,
    `downstream_dependency_failure` + `appropriate_clarification_or_abstention`); no-memory 6/6 (Part 2, failure to
    recall or abstention).
  - None of the 13 is categorized `infrastructure_or_evaluator_failure`.
  - Five no-schema trials have `complete_success=true` but `automated_objective_success=false`
    (`partial_task_completion`). These are different flags with different meanings; their interpretation belongs to
    the scientific analysis.
- **Software note.** Naming the collection-level AND `complete_success` mixes run health with ablation outcome. A
  separate `run_health` / `software_complete` flag would avoid misreading a successful ablation collection as failed.

## 11. Did the persistent client keep session state across sessions?

**Design (`batch_transport.py`, `batch_runtime.py`, `standardized_agent.py`).**

- The parent holds one `ChatVertexAI` with `cache=False` (`config.py:203`; `batch_runtime.py:190`; `cache: false`
  recorded in all 60 sessions). `manifest.initialization.response_cache_enabled=false`.
- **Per worker connection.**
  - The broker starts with the shared base model (`_session`, `:53-54`).
  - `bind_tools` creates a per-connection `RunnableBinding` assigned to a local variable, never back to the shared
    client (`:63-66`).
  - Each `invoke` deserializes exactly the messages the worker sent and calls `model.invoke(messages)` (`:67-75`).
  - References are dropped after each request (`:75`, `:82-84`), and the bound model is dropped when the connection
    closes (`:86-87`).
- The broker keeps no message list, history, response cache, chat session or provider cached-content handle. It logs
  only `message_count` and timing, never content (`:71`, `:74`).
- Conversation state lives only in the fresh worker's `messages` list (`standardized_agent.py:542, 605, 611`).
- What *is* shared: the client object, its HTTP transport/connection pool, and the ADC credentials and token. These
  hold transport state, not conversational state.
- Workers ran sequentially, so no two sessions used the broker at the same time.

**Empirical checks.**

- The first request of every session had `message_count=2` (system + scientist message) in 60/60 sessions.
- `message_count` rose strictly from request to request within all 60 sessions.
- 60 distinct `session_id_origin` values appear in the broker log, with 318 requests and 318 responses matching the
  workers' counts.
- All 60 workers had distinct PIDs.

**Implicit provider caching (`cached_tokens`).**

- What the field is. It reports Vertex AI's `cachedContentTokenCount`: how many of *this request's* input tokens were
  served from Vertex implicit caching. According to Google's context-cache overview
  (docs.cloud.google.com/vertex-ai/generative-ai/docs/context-cache/context-cache-overview):
  - implicit caching is on by default for all projects;
  - it applies to Gemini 2.5 Flash;
  - it stores prompt **prefixes**;
  - cached content "is never shared across projects";
  - entries expire within 24 h;
  - cached tokens are discounted (90% for 2.5 models).
- Observed values in this collection.
  - 185/318 requests had `cached_tokens > 0`, totalling 760,642 of 1,578,569 input tokens (48.2%).
  - Cached share by condition: control 54.3%, no-schema 43.0%, no-skills 58.3%, no-tools 30.8%, no-memory 35.9%.
  - `cached ≤ input` held for 318/318 requests.
- Cache hits on the first request of fresh sessions: 26/60.
  - They take a small set of repeating values: 703, 708, 1,411 (×4), 1,642, 2,459 (×5), 2,511 (×5), 2,541 (×4),
    2,588 (×5).
  - For example, all control Part 2 sessions B-F show exactly 2,511.
  - This is what prefix caching of **byte-identical static content** produces. Within a condition, the system prompt
    and tool declarations are identical, and the Part 2 user prompt is identical across experiments (one
    `prompt_fingerprints.part2` digest). Part 1 prompts differ per experiment, and their first requests show far fewer
    hits.
- **Why this does not leak conversation content.**
  - A hit requires the cached prefix to be token-identical to the beginning of the *current* request. The model
    therefore conditions on exactly the tokens the worker sent.
  - The cache holds the provider's processing of those same tokens, not earlier answers, tool results or later turns
    of another session.
  - Nothing that was absent from a request can enter it through implicit caching.
- **The legitimate concern is measurement, not leakage.**
  - Cache-hit status is not controlled by the experiment. It depends on recent traffic in the same project, possibly
    including other collections within 24 h.
  - It is a latency and cost covariate. Median latency was 1.27 s on hits and 1.60 s on misses, but generated length
    dominates (ρ = 0.91, against −0.08 for cached share).
  - No cost metric was computed (`estimated_api_cost: null`), so the discount does not bias any reported number.
  - Google's advice to scope cached data per user session addresses cross-*user* leakage in multi-tenant apps. This
    collection is single-project and single-operator.
- **Minor provenance inconsistency.** In persistent mode the worker calls `run_session(spec)` without
  `shared_client` (`standardized.py:396`). As a result, `session_started.fresh_session` records
  `previous_model_object: false, transport_only_reused: false` (`standardized_agent.py:516`), although the warm
  transport *was* reused. `results.json` correctly records `execution_mode: persistent` and `shared_client_id`. This
  is a labelling issue only.

## 12. Did incremental logging capture all important failures?

| Evidence class | events.jsonl (append-per-event, `standardized_support.py:149-156`) | CSV traces | results.json | Broker / startup | Consistent? |
|---|---|---|---|---|---|
| Model requests | 318 `model_request` / 318 `model_response` | 318 rows in `llm_invocations.csv`, all RETURNED | Σ`provider_api_requests` 318, Σ`failed_model_invocations` 0 | 318 / 318, 0 `broker_exception` | Yes |
| Tool failures | 28 `tool_result ok=false` | 28 rows with `success≠True` in `tool_invocations.csv` | per-session performance counts | — | Yes |
| Output-contract recoveries | 13 `format_recovery`, 32 `response_envelope_normalized` | — | `format_corrections` | — | Yes |
| Session-terminating errors | 0 `session_exception` | — | `errors: []`, `infrastructure_failures: []`, `error_origin: null` ×60 | — | Yes |
| Worker crashes | — | — | `worker_exit_code 0` ×60; no fallback "exited without results" records (`standardized.py:439-445`) | — | Yes |
| Startup | 34 readiness events + probe request/response | — | — | `initialization_report.json/.md` | Yes |

**Conclusion.** Every failure that occurred was an agent, scientific or contract outcome, and each was captured
incrementally and consistently across sources. `results.json.errors` is reserved for session-terminating exceptions,
so `errors: []` does **not** mean "nothing failed". The failures appear in `events.jsonl`, the CSV traces and
`comparison.json`.

**Logging gaps (software).**

1. The parent console (stdout/stderr) is not saved. This lost both §8 warnings and the parent-side progress lines
   (`[startup] …`, `PRIMARY …`). It would also lose any parent traceback raised after the last manifest write.
2. The broker `settings` reply (the parent's real generation settings) is not logged. Combined with the proxy
   `setattr`, this makes `actual_generation_settings.timeout` misleading (§8.3).
3. ADC sub-step timings are not recorded (§3).
4. Successful HTTP status is unavailable (adapter limitation, documented), and no provider request IDs are recorded.
5. The 5-second IPC heartbeats appear only in `worker_stdout.log`. They are informational, but their wording is
   inaccurate (§8.3).

## 13. Software issues, ranked

1. **Medium — per-request timeout not applied in persistent mode.** `config.py:202` uses `request_timeout`, which
   langchain-google-vertexai 3.2.4 ignores. The proxy `setattr` hides this, and there is no IPC-level deadline. No
   impact in this run; it is a hang risk for future runs.
2. **Low-medium — parent console and warnings not persisted.** The warnings in §8 cannot be audited from the
   collection.
3. **Low — `ChatVertexAI` deprecated, with removal planned in 4.0.0.** Pin the version, or migrate as a versioned
   runtime change with new controls.
4. **Low — collection-level `complete_success` mixes run health with ablation outcome,** and the exit code is 1 for
   a healthy ablation run.
5. **Low — provenance labels.** `fresh_session.transport_only_reused=false` in persistent mode; the recorded
   `actual_generation_settings` are worker-proxy values.
6. **Observation — host-level slowdown.** About 2× simulation and process time from 13:21:40 onward. Because
   conditions ran in blocks, run order is confounded with condition for runtime. Interleaving or randomizing the
   condition order would remove this.
7. **Observation — cold start dominated by the `langchain_google_vertexai` import** (124.9 s, 61.7%), with ADC
   (29.9 s) and the first simulator bootstrap (31.8 s) next. Per-worker cost after warm-up is about 2.6 s, and IPC is
   negligible (7 ms per request).

## 14. Method and reproducibility

- **Read-only handling.** Original files were read only. No LLM, robot or runner was executed, and the repository was
  not edited or committed.
- **Interpreter.** Analysis used `C:\Users\iyer95\miniconda3\envs\ai\python.exe` with `-I` and, after the
  coordinator's reminder, `-B`. Scripts were run from outside the collection.
- **Early commands.** A few early inline `python -I -c` commands ran with the shell's working directory inside the
  collection. They were stdlib-only (json, collections, statistics) and imported no collection code. A later check
  found no `__pycache__` or `.pyc` files in the collection.
- **Scripts** (session scratchpad, not in the analysis directory, per the single-file assignment):
  `…\scratchpad\perf_extract.py` (per-session/per-request extraction, timeline, counterfactual),
  `perf_extra.py` (history-isolation, cache and throughput checks) and `perf_lat.py` (latency vs tokens). Full
  scratchpad path:
  `C:\Users\iyer95\AppData\Local\Temp\claude\f7a65f3e7fec7f7d\87cd90e5-6c8c-489c-a148-f680205b11ee\scratchpad\`.
  The scratchpad may be cleared; the formulas used are stated inline above.
- **External sources (read-only web).**
  - langchain-google-vertexai v3.2.4 source: `raw.githubusercontent.com/langchain-ai/langchain-google/libs/vertexai/v3.2.4/libs/vertexai/langchain_google_vertexai/{chat_models.py,_base.py}`.
  - Google Vertex AI context-cache overview (docs.cloud.google.com).
  - langchain-core 1.3.3 `_build_model_kwargs` was read from the local `ai` environment, which matches the WORK
    version.
