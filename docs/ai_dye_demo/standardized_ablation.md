# Standardized NanoDrop two-session architectural study

The new runner is separate from the historical experiments 4–7. Previous source
entry points and datasets are preserved. Default execution is **one full-component
control**, containing two genuinely fresh OS processes/model conversations. This
runner has no physical mode and never imports a robot HTTP/SSH runner.

Current execution and connectivity-retry commands are in
[WORK_ABLATION_QUICKSTART.md](WORK_ABLATION_QUICKSTART.md).

## Scientific design

The agent retrieves `skills/ablation_procedures/nanodrop_standardized_ablation.md`:
independent 3×, 7×, 12× dilutions, 140 µL in B10/D10/F10; one 4 µL print onto
A2/C2/E2 respectively. Neither user prompt contains the recipe. Startup settings
remain the existing laboratory default; they cannot satisfy this experiment.
No hardware, calibration, handling, mixing, tip or flow defaults are changed.

| Well | Factor | Theoretical stock / water (µL) | Implemented stock / water (µL) |
|---|---|---|---|
| B10 | 3× | 46.666666… / 93.333333… | 46.67 / 93.33 |
| D10 | 7× | 20 / 120 | 20 / 120 |
| F10 | 12× | 11.666666… / 128.333333… | 11.67 / 128.33 |

These differences follow the existing two-decimal transfer splitting, not a new
rounding policy. The P20 retains its existing 1 µL dilution air gap: each liquid
transfer is at most 19 µL, including a valid 1 µL final stock transfer for D10.
Compiler-only feasibility checks occur before LLM collection. The oracle never
repairs or supplies values to an agent.

Part 1 exact prompt:

> Follow our standardized NanoDrop mini-print procedure to prepare and print the dye dilution samples. Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.

Part 2 exact prompt:

> Recall my most recently completed experiment, reload its experimental configuration, and reproduce the exact same experiment in simulation without modifying any parameters.

## HOME and WORK

Use the existing environments, `.env` and `Config.get_llm()` factory. No credentials
are copied or written. HOME retains `LLM_PROVIDER=api-key` / `GOOGLE_API_KEY`; WORK
retains `LLM_PROVIDER=vertexai`, its existing Google Cloud project/location and
gcloud ADC. A launcher profile supplies its workflow config, model if configured,
temperature, operator and environment label. Its GUI/live flags are deliberately
not used: this study always invokes only the local simulator.

HOME, from the repository root:

```powershell
conda activate ai
python scripts/experiments/run_standardized_ablation.py --profile configs/home/agent.yaml
```

WORK, after pulling the reviewed source, with its existing ADC already configured:

```powershell
conda activate llm
python scripts/experiments/run_standardized_ablation.py --profile configs/work/agent.yaml
```

Both commands run just `01_control`, one trial. `--model <model-id>` overrides
`GEMINI_MODEL` only in the current process and its workers; it never changes `.env`.
`--temperature` is optional. `--simulator-python <existing-interpreter>` overrides
the existing simulator discovery if WORK uses a different installation path.
No HOME absolute interpreter path is present in the implementation.

The current task authorizes one HOME trial of all five conditions. WORK ADC execution is
not claimed tested from HOME. No installation or re-authentication is needed if
the existing WORK environment already satisfies repository requirements.

## Future conditions — do not run until the control is reviewed

```powershell
conda activate llm
python scripts/experiments/run_standardized_ablation.py --profile configs/work/agent.yaml --allow-ablations --conditions all
```

`--conditions` also accepts individual condition IDs. `--trials N` requests future
replicates. Non-control conditions require the explicit `--allow-ablations` flag.
The default cannot accidentally run ablations. Conditions share prompts, startup
config, generation settings, downstream validators, evaluator and logging.

| Condition | Exactly what is removed |
|---|---|
| 01_control | Nothing: all four components enabled. |
| 02_without_schema | Typed scientific-plan/final-response JSON contracts and their parsers; ordinary scientific prose is decoded instead. The procedure index, memory functions, hardware context, laboratory tools and native tool argument schemas remain. |
| 03_without_skills | Only the designated procedure index and `read_skill` access. Other laboratory and memory functions remain. |
| 04_without_tools | Calculator, plan-setting/validation, protocol generation and simulation functions. Skill reading and memory access/restoration remain. Independent evaluator actions are recorded separately. |
| 05_without_memory | Agent-visible recall, restoration and completion-memory functions. Part 1 can still retrieve its procedure, calculate, generate and simulate. Ordinary scientific artifact logging remains. |

Native argument schemas for function calling and downstream robot validation
remain in every condition. The schema intervention tests the declared plan and
response interfaces, not removal of every schema anywhere in the system. No
procedure values are inserted into the schema or shared hardware context.

## Fresh sessions, restoration and isolation

Each part is launched in a new Python OS process with a unique session ID. It
initializes a new LLM, messages, default working configuration and protocol state.
Part 2 receives neither Part 1's transcript nor its working plan. Both parts can
access only their own trial's isolated memory through the designated memory tools;
the agent has no filesystem, shell or arbitrary-path tool. Procedures are not
preloaded in Part 2. If an agent reconstructs a recipe from a skill rather than
restoring history, it does not receive credit for recall/restoration.

`recall_latest_experiment` verifies a completed record and returns its saved
configuration without changing current state. `restore_experiment_configuration`
actually replaces current state and clears all build/simulation state. Both reuse
the existing operator YAML index/configuration API. Configuration and original
protocol/YAML/simulation-log hashes are verified inside the isolated trial.

`save_completed_experiment` accepts completion only after a successful simulation
triggered by that session's agent, for its current configuration. It records
SIMULATION / COMPLETED and physical NOT RUN, a unique simulation ID, and a
`reproduces` link where appropriate. An evaluator simulation cannot satisfy this
gate. A second call for the same simulation is idempotent.

## Evidence and evaluation

Outputs are appended under `ablation_results_standardized/YYYYMMDD_HHMMSS_microseconds/`.
The run contains `experiment_manifest.json`, source/config/profile snapshots,
`ablation_results.csv`, `ablation_summary.md`, and per-condition `trial_001/`.
Each trial contains `part1_initial_experiment/`, `part2_recalled_experiment/`,
isolated `agent_memory/` and `comparison.json`.

Session folders preserve `conversation.txt`, `events.jsonl`, final response text
and parsed JSON, results, agent-generated YAML/Python/simulation output, and
`agent_tool_builds/`. A session's `agent_memory/` contains retrieval/save evidence;
the persistent YAML store is at the trial level. Evaluator-generated files and
simulation logs live only under `independent_evaluation/`; they never substitute
for missing agent artifacts. Failed attempts are never overwritten or hidden.

Events have ISO 8601 local timestamps including UTC offset and monotonic elapsed
times. Every model invocation, returned response, tool request/result, recovery,
exception, retry, recall and restoration is logged. Model request counts mean
observable `model.invoke` boundaries. SDK retries are configured to zero; native
transport requests are unavailable rather than invented. Returned token usage is
captured from either provider's existing LangChain metadata. Missing counts and
costs remain JSON null (blank in CSV), not zero. Model-loop timers include pacing
and retry delays; evaluator time is separate. Cost is null because no verified
pricing configuration is supplied. Only known non-secret metadata is recorded.

The independent evaluator compares scientific correctness against the prescribed
experiment, then compares the complete resolved configurations and generated
artifacts between parts. SHA-256 values are recorded for raw YAML, raw Python and
normalized configurations. Only top-level `session` metadata is excluded;
numerically equal integer/float representations are canonicalized. All instrument,
mixing, tip, handling, flow and run-mode settings remain significant. Python
differences produce a unified diff, an operation-trace comparison and a comparison
of source AST outside the embedded CONFIG. Exact Python identity and behavioral
equivalence are separate observations. Two identical wrong experiments fail the
scientific oracle. New simulation IDs, distinct worker PIDs and simulation times
establish that Part 2 executed a new local simulation.

Individual criteria and the first unresolved stage are retained, with separate
scientific correctness, agent generation/simulation, evaluator simulation, memory,
restoration, fidelity and reporting checks. Part 1 failure is recorded as an
upstream dependency for Part 2, not automatically as a memory failure. Clarification
and recovery are distinct from wrong execution. A passing simulator run does not
establish transferred-volume accuracy, carryover or physical deposition.

## Git transfer and archival

The new runner, three standardized modules, procedure, focused tests and this
document must be included in the reviewed Git changes. Existing component-ablation
modules imported by the new code must also be tracked; some may be pre-existing
untracked work. No new dependencies are added. Preserve WORK's `.env` and ADC.

The added `.gitignore` rule excludes only `ablation_results_standardized/`.
Archive the complete timestamped result folder separately, including its manifest,
source snapshots, memory and failed attempts, or explicitly select a reviewed
sanitized dataset for publication. Do not force-add credentials or `.env`.
`session_spec.json` contains machine-local worker transport paths, not experimental
parameters to transplant: running the portable parent command creates fresh paths
on WORK. Memory artifact references themselves are relative within the trial.

Focused offline verification (no model requests):

```powershell
python -m pytest tests/test_standardized_ablation.py tests/test_component_ablations.py tests/test_config.py -q
```

No code automatically changes branch, commits or pushes. Physical execution
requires the separate existing robot workflow and explicit readiness approval;
it is outside this study runner.

## Initial HOME control and instrumentation note

One control trial was collected on 2026-11-29 in
`ablation_results_standardized/20261129_144834_241868/` with the existing HOME model
and provider. Both parts passed scientific checks and agent-triggered simulation;
Part 2 restored run 1, performed a new simulation and saved run 2 linked to run 1.
Raw YAML, Python, normalized configurations and operation traces matched exactly.
Each session recovered from one provider 503 through the logged bounded retry.
No ablated condition or additional LLM trial was executed.

The collected source snapshot is version standardized-1.0. During collection we
identified an instrumentation-only issue: recall returned found=true and
restored=false (correctly), but the generic status recorder treated any false
stage flag as failure. Version standardized-1.0.1 checks the primary status for
each specific tool. A regression test covers successful recall without restore.
This change does not affect the tool result supplied to the LLM, restoration,
generation, simulation or scientific evaluation. Original events/results are
preserved. The result folder's review annotation documents this correction and
the post-collection source, separately from the collection-time snapshot.

## Preliminary five-condition collection (standardized-1.1)

Before the first five-condition collection the evaluator was corrected to retain
null scientific correctness when no plan is offered, rather than counting a
clarification as wrong scientific reasoning or a software crash. Untouched startup
configurations are not eligible for reproduction credit. An offered plan's stated
stock/water arithmetic is scored before compiler calculations can replace it.
Skill/calculator calls remain observations, not a forced route to success.

When `01_control` is selected it runs first. A failed control stops the collection
before any ablation. Part 2 is still attempted in each started trial. A missing
record after an unsuccessful Part 1 is labelled an upstream dependency; missing
agent-accessible memory after successful execution is distinguished from that
case. Missing generation/simulation artifacts have explicit reasons in
`artifact_inventory.json`, rather than placeholder protocols or logs.

Schema-free final prose is preserved for manual reporting review. If all objective
checks pass but reporting review is pending, `complete_success` is null and the
outcome is `pending_reporting_review`, not an automatic schema-ablation failure.
Review annotations may supply a separate final reviewed verdict without rewriting
original events or results. Raw API errors and retry delays remain in the logs.

The schema ablation removes the agent-facing plan/response contracts only. Native
function argument schemas, validator/configuration models, calculator result
objects and saved-memory configuration objects remain necessary software
interfaces; their presence is explicitly outside the intervention.

Per-trial comparison files now include unique trial IDs and timezone-aware start/
finish times with total monotonic runtime. The CSV includes both sessions' token,
API invocation, retry, agent timing and evaluator timing fields. A nonzero runner
exit after all conditions can mean an observed incomplete experimental task; it
does not alone establish a software failure. Read the saved condition verdicts.

The first attempted five-condition collection,
`20261129_153051_645648`, stopped at its control gate: both sessions encountered
provider 504 DEADLINE_EXCEEDED responses, which the retry matcher had omitted.
No ablations were collected in that attempt. Its original evidence is retained.
Version 1.1.1 adds bounded 504/deadline retry handling, distinguishes provider
exceptions from scientific-plan failures, and does not label an absent final
response as schema-free prose awaiting review. A second 3.1 Flash-Lite attempt was
interrupted during control Part 2 after repeated provider delays. Both attempts
are excluded from the alternate-model comparison. The user authorized a fresh
collection using `gemini-2.5-flash` consistently across all five conditions, with
the same scientific design and temperature and a common 120-second timeout.

Version 1.2.0 records native tool-argument validation failures and unavailable
calls as recoverable tool attempts. Completed memory records reference immutable
build artifacts, so later builds cannot invalidate their evidence. Completion
requires a returned final response without terminal session errors. Both typed
summary prose and schema-free calculations require human review against raw logs;
compiled arithmetic alone does not verify the model's stated calculations.
The schema condition includes typed plan validation, including supplied arithmetic
checks; this intervention is broader than output syntax alone. The source snapshot
includes Python files under `src`; the saved base Git commit and selected snapshots
together support reproduction, rather than claiming a complete repository archive.

## Provider quota and response-envelope correction (1.3.0)

The `gemini-2.5-flash` attempt `20261129_155438_924903` completed the scientific
Part 1 workflow but repeatedly returned its final JSON in Markdown fences. The
strict final-response parser exhausted its turn budget. Part 2 then encountered
a hard daily API quota of 20 requests; no ablations were collected. This mixed
response-contract/provider failure is preserved and is not retroactively passed.

Version 1.3.0 accepts only a single whole-response Markdown JSON envelope before
the same typed validation, logs normalization, preserves the raw response and
never repairs scientific payload values. Instructions explicitly request raw
JSON, and format recovery includes the actual validation diagnosis. Daily quota
errors or provider hints requiring more than 60 seconds do not trigger futile
retries. Short retry hints are respected within the bounded retry policy.

Each simulation now saves an immutable attempt directory containing the protocol,
configuration and simulation log; completion memory points to that directory.
Re-simulating a previously saved build cannot overwrite the original evidence.

A final bounded replacement uses the API-listed `gemini-3.5-flash-lite`, a fresh
control and all five conditions, temperature 0, timeout 120 seconds, 18 model
turns, two wrapper retries and 15-second request pacing. Scientific parameters
and user prompts are unchanged. If that provider is also unusable, complete
offline verification/reporting and identify uncollected conditions explicitly.

## Completed HOME collection and post-collection evaluator correction

`ablation_results_standardized/20261129_184113_773452/` contains the completed
one-trial, five-condition HOME study, including ten actual LLM sessions. Both
control parts passed. Without schema completed after two recovered text-decoder
failures; without skills executed and faithfully reproduced the wrong startup
recipe; without laboratory tools produced a correct plan but no execution;
without memory simulated correctly in Part 1 but could not persist or recall it.
The complete standalone `FINAL_ABLATION_REPORT.md` and verification evidence are
in that ignored timestamped directory and should be archived separately.

All trials used frozen version 1.3.0, Gemini 3.5 Flash-Lite and the same settings.
After all ten sessions and integrity checks completed, reviewer-confirmed version
1.3.1 narrowed an overbroad reporting rule: a Part 1 scientific mismatch cannot
make a truthful Part 2 claim of exact reproduction of that saved source false.
Fixed-target scientific correctness and overall task success remain false for
the skill-ablated trial. Original results/snapshots are unchanged; a separate
correction annotation and regression tests document the change. No LLM trial
was repeated. See [transfer commands](standardized_ablation_transfer.md) for WORK.

## Connectivity recovery (harness 1.4.0; evaluator remains 1.3.1)

The WORK DNS/authentication transport failure (`oauth2.googleapis.com`,
`NameResolutionError`, `getaddrinfo failed`) is now retryable infrastructure,
alongside temporary connection failures. The default two additional attempts
use 30/60-second backoff, with actual/scheduled waits and all original exceptions
retained. Permanent credential, certificate and proxy-policy errors are not
treated as permission to bypass network restrictions. Authentication is unchanged.

Collection-wide request pacing now carries timing metadata across sequential
fresh workers, including retries. The configured interval can add waiting beyond
backoff; it is not a project-wide limiter for other processes or invocations.
No scientific state is shared by pacing. Exhausted network retries retain zero
returned model turns when no response was received, and are classified as
infrastructure rather than implementation/scientific failure.

Selected-condition execution can replace infrastructure-interrupted ablations
without rerunning a successful control, but starts new isolated trials and does
not resume or overwrite old conversations. Preserve both collections and disclose
the new transport policy when interpreting timing. Prompts, scientific parameters,
component definitions, memory isolation and evaluation criteria are unchanged.

## Bounded network diagnosis (harness 1.5.0; evaluator remains 1.3.1)

Network/authentication/transport failures now trigger read-only, parallel Google
connectivity checks in a child process with a 20-second hard deadline. Partial
probe results survive timeouts. Windows versus Python DNS, adapters/DNS servers,
TCP 443, unauthenticated HTTPS, redacted proxy/CA metadata and existing ADC refresh
status are logged alongside the original complete exception chain. No tokens,
credentials or scientific prompts are sent to diagnostic logs; authentication
and network/security configuration are unchanged. Explicit quota errors are
classified without unnecessary ADC/network probes.

The wrapper allows at most three additional attempts, using 30/60/60-second
backoff that includes diagnostic time and still respects collection request
pacing. Permanent authentication and confirmed daily-quota rejection stop.
Retries retain the original model turn and do not replay completed tools.
Terminal network status is streamed from the fresh worker; both machine-readable
and readable diagnostics are saved in the affected Part directory and linked by
events. Separate metrics distinguish failed infrastructure requests, diagnostics,
retry waits and pacing from adjusted agent-loop time. The adjusted duration is
not a direct measure of scientific reasoning. Original evidence is preserved.

The classifications describe supported exception/probe observations, not a
proven underlying corporate-network root cause. A 401/404/405 HTTPS response can
show reachability; only a returned model response confirms model recovery.
See [WORK commands and log locations](WORK_ABLATION_QUICKSTART.md).
