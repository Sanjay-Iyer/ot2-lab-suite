# Initial software performance analysis

Source collection: `C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467`. All analysis is read-only; no new model requests, simulations or robot operations were performed. Derived numeric evidence: `data/performance_audit.json`. Reusable audit: `scripts/analyze_performance.py`.

## Verified execution and usage

There are **60 saved sessions**, 60 distinct session IDs, **60 distinct agent PIDs** and a single shared parent-client ID (`13d0b7c04c7c4e76a225fa900db64349`). All 60 worker exit codes are0. The session logs contain **318 experimental model_request events and318 model_response events**, matching observable invocation counters. The startup probe is a separate successful call; thus319 model invocations are evidenced including readiness. Native HTTP/wire request counts are unavailable, and successful HTTP statuses are stored as null rather than fabricated200s.

Experimental response latency (worker-side SDK/IPC round trip): mean **1.658s**, median **1.367s**, SD **1.029s**, IQR **1.263s**, linear-interpolated p95 **3.692s**, range **0.544-5.973s**. Cumulative time is **527.198s (8.787min)**. Parent broker cumulative model-stage time is524.607s; the worker-minus-parent difference totals2.591s, with median0.0072s per call. Neither measure isolates server-only inference or reasoning time.

| Experimental token category | Count | Interpretation |
|---|---:|---|
| Input | 1,578,569 | Complete submitted context counted on every invocation |
| Candidate output | 30,224 | Excludes separately reported thought tokens |
| Provider thought tokens | 48,602 | Usage count, not private reasoning text |
| Total | 1,657,395 | Input + candidate output + thoughts |
| Cached input | 760,642 | Subset of input; do not add to total |
| Uncached input | 817,927 | Input minus reported cached input |

All 318 experimental response records reconcile total = input + candidate output + thought tokens exactly. Tool-use prompt counts are absent and must remain null, not measured zero. All 60 session aggregates have known counts for the six token categories above. The startup probe records5 input,1 output and24 total tokens; its remaining18 tokens are not explicitly categorized in that simplified startup usage record and must not be labeled measured thoughts. It is excluded from the experimental totals.

There are **zero recorded API retries, initialization retries, rate-limit exceptions, transport exceptions, retry waits, request-pacing waits or network-diagnostic time**. This establishes no observed infrastructure interruptions in this collection, not unlimited capacity or a safe future RPM ceiling.

## Initialization and wall-clock accounting

Manifest interval: **2026-12-02 13:07:17.135 to13:33:28.523 -05:00**. Monotonic recorded duration: **1571.368s = 26.189min**. Timestamp subtraction is1571.388s; the0.020s discrepancy is clock precision/timer-boundary scale.

Readiness takes **202.313s = 3.372min**, including:

| Check | Seconds |
|---|---:|
| langchain_google_vertexai import |124.911|
| ADC authentication |29.917|
| Simulator readiness |31.840|
| All recorded package imports combined |139.065|
| Client construction after import/auth |0.003|
| Minimal generation check |1.294|

These rows overlap: the Vertex import is part of all package imports, and all checks are part of readiness. Do not sum the entire table as independent components. The entry-point orchestration import is another11.450s **outside the manifest timer**. Other pre-manifest preparation is not fully timed, so manifest wall time is not an exact process-launch-to-exit duration. Source: archived `standardized.py` line599 starts the manifest timer after preliminary configuration/version operations; final runtime is written near the end.

Fresh workers still import agent-side packages: median bootstrap0.987s, range0.632-1.647s, cumulative61.157s. Their local transport-proxy initialization has median0.0135s, range0.0101-0.1299s, cumulative1.256s. These are not repeated Vertex client constructions. The60 recorded `model_initialization` events reflect proxy setup.

The following non-overlapping accounting reconciles to the recorded manifest runtime:

| Component | Seconds | Relationship |
|---|---:|---|
| Readiness |202.313| Startup checks |
| Experimental model invocations |527.198| Included in agent loops |
| Tool execution |293.975| Included in agent loops |
| Other agent-loop work |67.542| Agent loop minus model and tools |
| Worker time outside agent loop |142.323| Worker total minus agent-loop total |
| Independent evaluators |271.846| Parent-side evaluation after workers |
| Controller/reporting residual |66.172| Remaining wall time |
| Total |1571.368| Reconciliation error under floating-point precision |

Worker process time totals1031.038s and agent-loop time888.715s. Session setup95.106s partly overlaps the agent loop; bootstrap is inside worker residual; proxy setup overlaps session setup/agent loops; final reporting26.246s and retrospective analysis4.918s are inside controller/reporting residual. These values must not be added again. Tool simulation-call duration totals274.939s across48 calls; only42 sessions record successful agent simulation, and some calls are pre-execution refusals. Independent evaluators record43 successful simulations. All simulations are computational, not physical experiments.

## Descriptive condition comparison

Values below are means over the six heterogeneous tasks for each condition/part; they are not six repeat trials of one experiment.

| Condition | Part | Turns | Tools | Total tokens | Agent-loop seconds |
|---|---:|---:|---:|---:|---:|
| 01_control | 1 | 5.833 | 5.167 | 26,029.5 | 16.927 |
| 01_control | 2 | 7.000 | 6.000 | 47,453.7 | 17.489 |
| 02_without_schema | 1 | 7.500 | 6.500 | 41,574.2 | 21.826 |
| 02_without_schema | 2 | 7.000 | 6.000 | 36,243.2 | 14.595 |
| 03_without_skills | 1 | 5.833 | 5.500 | 24,036.5 | 17.027 |
| 03_without_skills | 2 | 7.167 | 6.000 | 46,232.0 | 19.608 |
| 04_without_tools | 1 | 3.500 | 1.667 | 19,369.0 | 10.360 |
| 04_without_tools | 2 | 2.000 | 1.000 | 5,840.0 | 3.912 |
| 05_without_memory | 1 | 5.167 | 4.000 | 23,019.5 | 20.690 |
| 05_without_memory | 2 | 2.000 | 0.000 | 6,435.0 | 5.684 |

Without-tools and without-memory Part2 sessions terminate earlier or abstain; lower resource use is not superior execution efficiency. Schema-off Part1 means are affected by the difficult C case. Skills-off succeeds but has similar turn counts to control; condition differences cannot establish a universal causal latency benefit because tasks differ, conditions were ordered, caching varies, and each combination has only one trial.

## Counterfactual pacing, not measured historical runtime

Replay the 318 experimental request-start timestamps in their recorded order. Use the saved startup probe epoch as the previous start for the first experimental request. For every gap `d_i`, insert `max(0, interval - d_i)` seconds and shift all later events. The total added delay is the sum of these deficits. This retains all observed model, tool, simulation, evaluation and inter-session gaps; it does not blindly add25s or60s for each call. Timestamps have millisecond resolution.

| Minimum start spacing | Added wait | Estimated manifest runtime |
|---|---:|---:|
| 0s | 0.000s | 26.189min |
| 2s | 104.342s | 27.929min |
| 5s | 679.339s | 37.512min |
| 25s | 6605.055s | 136.274min |
| 60s | 17724.530s | 321.598min |

At25s, **6605.055s** of additional waiting is estimated:5740.493s within sessions and864.562s across session/startup boundaries. Estimated total is **8176.423s (2.271h)** versus the observed26.189min zero-pacing batch. This is a fixed-trace scheduling calculation, not evidence of an experimentally measured speedup. It assumes identical requests, answers, cache behavior, provider durations and ordering; different pacing could change contention and stochastic outcomes.

## State isolation, warnings and logging limits

The archived broker starts each connection from the same stateless base client, creates a local tool-bound wrapper per connection, deletes temporary message/reply references and clears per-request objects. Evidence: `provenance/source/src/agents/dye_demo/component_ablation/batch_transport.py` lines54,65,75,84. All 60 broker sessions begin their first model call with two messages, consistent with fresh system/user context. Workers have distinct PIDs and isolated trial memory paths. These observations and source structure support deliberate transport-only sharing, but do not mathematically prove absence of every latent provider-side state.

Cached input tokens do not contradict disabled response caching. Provider prompt-prefix reuse is distinct from restoring an omitted experimental history; it is not a memory record or a replayed answer. The source sets LangChain `cache=False`. The episodic memory ablation remains a separate tool/file capability.

**Warning availability:** actual ChatVertexAI deprecation and unexpected-request_timeout warning text is absent from every saved runtime .log/.txt/.md in this collection. Treat those warning descriptions as user-reported, not independently recovered evidence. Parent startup stderr was not saved as a dedicated comprehensive transcript, so incremental event logs do not capture every Python warning.

**Timeout concern:** archived `src/core/config.py` line202 passes `request_timeout=180` to the parent constructor. Every saved worker `model_initialized` record reports `timeout=180` and `request_timeout=null`. Archived `standardized_agent.py` lines528-531 set the timeout on the worker RemoteClient object; this does not itself update the parent SDK client. Broker settings are copied at `batch_transport.py` lines60-61. Therefore neither the metadata nor this all-fast successful run proves a180s effective deadline in the parent. This is a future infrastructure-configuration audit item, not a demonstrated cause of the ablation failures. Verify actual supported parent SDK timeout fields and capture parent warnings before a later data-collection version; no harness correction was made here.

`complete_success=False` means at least one required experimental combination did not meet the benchmark, not that the batch crashed. All 60 sessions exited0; expected missing-tool/memory limitations and the schema-C result coexist with successful completion of the collection. Absence of exceptions is not identical to scientific objective completion.

## Evidence anchors and limitations

- `experiment_manifest.json`: recorded timing fields near lines3671,3705-3710; model/provider/settings at beginning.
- `startup/initialization_report.json`: all16 status/duration records and total/import seconds.
- `startup/events.jsonl`: startup request event28 and response event29 (outside experimental budget).
- `startup/broker/events.jsonl`:318 paired broker requests/responses, event IDs1-636.
- Each part's `events.jsonl`: model-request/response pairs and tool events; exact source paths, line numbers and response event IDs are included in `performance_audit.json`.
- Each part's `results.json`: aggregate metrics, worker process duration, simulation/evaluation and shared client/PID fields.

Statistics are descriptive. Individual calls are nested within sessions and tasks and must not be treated as independent experimental replicates for architecture-effect tests. No pre-optimization full collection was measured. Scientific ablation conclusions and software-performance conclusions must remain separate.
