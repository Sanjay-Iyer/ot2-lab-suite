# Initial analysis of modular AI-agent ablations

## Scope and evidence

This is an exploratory analysis of one completed, simulation-only collection, not new experimental data. Original
root: `C:\code\opentrons_home\ot2-lab-suite\r\20261202_130717_122467`. The actual manifest is one directory level below that root. All 2,702 original
files are inventoried with SHA-256, byte size and modification time; the analysis writes only to a separate folder.
The source of truth is the saved result/event/configuration/protocol evidence and archived implementation.

The batch ran from 2026-12-02T13:07:17.135-05:00 to 2026-12-02T13:33:28.523-05:00. Recorded wall time was
**26.189 minutes** (1571.368 s), not nine minutes.
There are **60 separate agent sessions, 30 experiment-condition combinations, six tasks A-F and one trial per combination**.
Each combination has Part 1 and Part 2 in fresh processes, with intentional within-trial memory dependence.
These are not six repeat trials of a single task or 60 independent statistical replicates.

Recorded model: `gemini-2.5-flash`, provider `vertexai`, temperature 0.0, SDK retries
0, wrapper retries 3,
zero intentional pacing. Project/region cannot be independently established from the saved manifest. The existing
control gate passed all six controls; all requested conditions were attempted. See [methodology](METHODOLOGY.md)
and `data/experimental_design.csv` for exact prompts, targets and treatment definitions.

## Verified outcomes

| Condition | Part 1 primary | Part 2 primary | Both parts/full task | Recorded science: correct / incorrect / unassessed |
|---|---:|---:|---:|---:|
| Control | 6/6 | 6/6 | 6/6 | 12 / 0 / 0 |
| Without schema | 5/6 | 5/6 | 5/6 | 10 / 2 / 0 |
| Without skills | 6/6 | 6/6 | 6/6 | 12 / 0 / 0 |
| Without tools | 0/6 | 0/6 | 0/6 | 1 / 0 / 11 |
| Without memory | 6/6 | 0/6 | 0/6 | 6 / 0 / 6 |

Primary PASS means canonical science, configuration equivalence to the matching control, agent-generated executable
protocol and successful agent simulation. Part 2 additionally requires legitimate recall/restoration, a new simulation
in a fresh process and correct usage-aware virtual-resource reproduction. Full trial completion also requires initial
memory persistence and terminal/reporting conditions. Binary primary failures are not automatically software failures.
All 60 session processes completed without recorded session errors; 40/60 parts and 17/30 full combinations met their
respective task endpoints. `complete_success=False` is expected at collection level because not every ablated task completed.

Scientific unassessed is retained as missing, not changed to false or zero. Successful simulation establishes executable
virtual behavior, not correct requested chemistry or physical nanoparticle production. The evaluator does not model
chemical yield, particle properties, adsorption or physically validated deposition.

## Component findings

**Schema.** Five of six tasks passed both parts without the explicit scientific-plan/final-answer schema. C failed both.
The C Part 1 submission contains all five correct dilution rows. The archived text parser treats the label
`Dilution 1: 3x` as both an explicit `3x` factor and a `1:3` ratio, then drops A8 on a factor/well multiplicity mismatch.
The accepted configuration prepares B8-E8 but retains all five printing positions, including a print from unprepared A8.
The agent did not repair that tool-feedback discrepancy and overstated completion in prose. Part 2 faithfully reproduced
the defective recipe. This is a deterministic adapter/parser confound plus inadequate checking of semantic completeness,
not demonstrated faulty initial arithmetic. Simulators accepted it; canonical-science primary checks rejected it.
The reproduction in `scripts/schema_c_parser/` changes only the row label and recovers the missing dilution.
No original artifact or outcome was corrected. Fix and validate the parser before confirmatory schema trials.

**Skills.** All six tasks passed both parts with retrieval disabled. All 12 controls also made zero `read_skill` calls:
the control exposed a skills index/tool, but did not retrieve full procedural bodies. The scientist's explicit parameters,
schemas, tool descriptions and model knowledge provide overlapping information. This is not proof that skills are
universally unnecessary. Control total tokens were 440,899; without-skills 421,611
(-4.37%). Small, mixed token/turn/runtime differences in one ordered trial do not
establish a reliable efficiency benefit. Task complexity and actual control retrieval exposure need stronger manipulation checks.

**Tools.** Removing execution/planning functions prevented protocol generation and agent simulation in every task.
Read-only skill and memory functions remained. All six Part 1 agents attempted scientifically correct structured plans
through the unavailable setter; the audit checks those arguments separately. Only F repeated a sufficiently assessable
plan in the final response, so its saved science check is true while A-E are unassessed. The observed failure is the
capability to execute, not demonstrated inability to reason about all six experiments. Do not overwrite recorded
evaluation with the separate analyst assessment. Tool removal makes the execution endpoint unattainable by design.

**Memory.** All six initial experiments passed primary execution, but none were persisted through the removed episodic
memory component. Fresh Part 2 sessions lacked the prior experimental recipe and usage history, and appropriately
declined to invent them. Their primary failures demonstrate the task's cross-session information requirement, not
reckless scientific behavior. The virtual safety ledger remained active under memory ablation. Successful controls
and other reproductions recalled used tips/printed positions and explicitly prepared fresh virtual consumables.

The shared parent client does not supply prior conversations. All 60 worker PIDs differ, one parent client ID is shared,
and the first broker request of every session has exactly two messages. Cached provider input-prefix tokens are not
equivalent to episodic memory or reuse of an old model response.

## Why primary PASS can have saved=False

There are 5 passing Part 2 sessions without a new memory save. In particular, all six schema-off
Part 2 sessions have `memory_saved=null`; five pass because exact reproduction and new successful simulation are
required, while a second save is optional. The failed C reproduction has a scientifically wrong source. Full-trial
completion requires Part 1 persistence. Free-prose reporting accuracy remains a manual-review flag, so a primary
PASS is not a semantic audit of every sentence in the final answer. C's prose overclaim illustrates this limitation.

## Software performance

| Quantity | Observed value |
|---|---:|
| Experimental invoke requests / returned responses | 318 / 318 |
| Request latency, mean / median / p95 | 1.658 / 1.367 / 3.692 s |
| Cumulative worker-observed model time (includes IPC) | 8.787 min |
| Experimental input / candidate output / provider thought tokens | 1,578,569 / 30,224 / 48,602 |
| Experimental total tokens | 1,657,395 |
| Cached input tokens (already included in input) | 760,642 |
| Tool calls / tool execution time | 251 / 293.975 s |
| Sum of worker process runtime | 1031.038 s |
| Independent evaluator runtime | 271.846 s |
| Recorded startup readiness | 202.313 s |
| Observed API retries / pacing waits | 0 / 0 s |

Recorded startup components include Vertex package import 124.911 s, ADC 29.917 s and simulator readiness 31.840 s.
The entry bootstrap of 11.450 s is recorded separately and lies outside the manifest stopwatch. Startup adds one
separate generation with 24 total tokens; its 18 residual tokens were not explicitly categorized. The headline
experimental totals exclude that probe. Individual successful HTTP response codes are unavailable, not assumed to be 200.
No rate-limit exception, DNS exception, retry or recovery wait was recorded; this does not prove unrestricted capacity.

The fixed-trace 25-second start-to-start pacing replay estimates **136.274 minutes**, adding **110.084 minutes** to the
observed 26.189-minute batch. It preserves measured call durations and intervening work and adds only the shortfall
between consecutive request starts. This is a counterfactual calculation, not a measured historical runtime or proven
causal speedup. Different scheduling could change server latency, caching and model behavior. The persistent architecture
clearly reused one client, but no matched fresh-client live baseline was collected to isolate its speed effect.

The reported ChatVertexAI deprecation and unexpected `request_timeout` warning text is absent from saved runtime
logs and is therefore user-reported, not independently recovered. Archived constructor code passes `request_timeout`,
while worker events show `timeout=180` and `request_timeout=null`. Updating the proxy's timeout field does not prove
the actual parent SDK deadline was enforced. No timeout failure occurred, so this cannot explain the ablation outcomes.
Capture parent stderr and operative SDK fields in the next software revision. See [performance audit](PERFORMANCE_ANALYSIS.md).

## Exploratory figures

The first ten plots cover every requested category; an additional schema-C diagram makes the parser failure visible.
Every PNG/SVG has a matching source CSV. See [captions](../plots/CAPTIONS.md).

1. [All-session primary outcome matrix](../plots/01_primary_outcome_heatmap.png).
2. [Part 1/Part 2 success rates](../plots/02_success_rates.png).
3. [Scientific correctness, execution and persistence](../plots/03_science_execution_persistence.png).
4. [Turns](../plots/04_llm_turns.png), [tokens](../plots/05_token_consumption.png), [tool calls](../plots/06_tool_calls.png).
5. [Runtime partition](../plots/07_runtime_breakdown.png), [request latency](../plots/08_llm_latency.png),
   [startup](../plots/09_startup_timing.png), [failure taxonomy](../plots/10_failure_taxonomy.png).
6. [Submitted-versus-decoded schema-C plan](../plots/11_schema_C_parser_divergence.png).

The most informative initial views are the outcome heatmap, science/execution distinction, runtime partition and C parser
diagram. Statistical summaries are descriptive across heterogeneous fixed tasks, not estimates of repeated-trial reliability.
Means, medians, sample SD, quartiles/IQR and matched task-part differences are in the CSVs; no significance tests or
unsupported confidence intervals are reported. Condition order was fixed, so time/order/cache effects are confounded.

## Next steps and limitations

- Correct the parser ambiguity and validate accepted plans for sample-count/print-source completeness before collecting new schema controls.
- Improve persistent-client startup warning capture and verify the operative parent timeout field; this analysis does not modify the harness.
- Design skill tasks requiring genuinely needed procedural information, verify control exposure/retrieval, and reduce redundant instructions without artificially requiring a tool call as the scientific endpoint.
- Repeat each task-condition independently and counterbalance order. Predefine scientific, execution, restoration and narrative-reporting endpoints separately.
- Keep software failures, appropriate abstention, correct-but-unexecuted plans and wrong-but-simulatable protocols distinct.
- These results involve one model, six workflows, one trial each and a digital twin. Simulated synthesis/heating does not validate reaction chemistry or physical performance.

## Validation and review

Independent primary reconstruction matches 60/60 recorded verdicts.
Manifest/source/artifact hashes match 3088/3088 checks.
Original files unchanged: **True**. See `data/validation.json`,
`data/hash_verification.csv` and [independent review](INDEPENDENT_REVIEW.md). Any remaining missing provenance and
timeout/reporting uncertainties are explicit above. No original evaluation labels were rewritten.
