# Independent review of the initial analysis

The reviewer first read the original saved evidence and archived evaluator rules, without using the contributor reports to set expected counts. The original collection was read only. No model/API calls, simulations, compiler runs, robot commands, or harness edits were performed. The reproducible review is `scripts/independent_review.py`; detailed observations are in `data/independent_review.json`.

## Original evidence preservation

All 2,702 original files were independently rehashed against `data/original_hashes.json` and checked against `data/01_file_inventory.csv`. No files were added, removed, or changed; hashes and sizes agree. Every saved manifest artifact hash also agrees with the original file. This is a check against the preserved analysis baseline, not a claim of independent chain of custody before that baseline was created.

## Counts and primary outcomes

The original tree contains 60 session result files, 60 distinct session IDs, 30 distinct trial IDs and 30 trial comparisons. All 60 sessions record physical status **NOT RUN**. The primary outcomes were independently reconstructed from saved state using the archived `modular_evaluation.py` definition, including normalization excluding only top-level `session`, matching control configurations, executable protocol and simulation flags, correct source restoration, new simulation IDs/PIDs/timestamps, and virtual-resource replacement checks. All 60 reconstructed primary outcomes and all 30 reconstructed full-task outcomes match the saved verdicts. Embedded evaluation objects agree with the separate saved independent-evaluation JSON in all 60 sessions.

| Condition | Part 1 PASS | Part 2 PASS | Full-task pairs |
|---|---:|---:|---:|
| Control | 6/6 | 6/6 | 6/6 |
| Without schema | 5/6 | 5/6 | 5/6 |
| Without skills | 6/6 | 6/6 | 6/6 |
| Without tools | 0/6 | 0/6 | 0/6 |
| Without memory | 6/6 | 0/6 | 0/6 |

There are 40 PASS and 20 FAIL sessions, with zero INCONCLUSIVE sessions. There are 17 complete and 13 incomplete task-condition pairs. Session process completion, primary execution success, scientific correctness, and full-task completion are distinct endpoints.

## Scientific interpretation checks

**Without-schema C:** The reviewer inspected the actual submitted plan, calculator volumes, accepted decoded tool result, final prose, and both saved resolved plans. The submitted Part 1 text contains all five requested dilutions with correct arithmetic and mappings. The accepted resolved configuration omits A8 preparation but retains its A8-to-A10 print. Archived parser source recognizes both `3x` and the list label `1: 3` as factors, creating two factors for one well. This supports the reported parser/validation explanation. It does not establish an LLM arithmetic failure. The reviewer did not execute the preserved parser diagnostic; its stored output and source logic were inspected. Part 2 faithfully restores the same scientifically defective configuration, with identical protocol bytes, a new simulation, and complete virtual-resource checks. Its failure is inherited canonical science, not failed recall.

The C Part 1 final prose claims five preparations despite the decoded omission. All 12 schema-free reporting objects have `accurate_observable_execution_claims=null` and `manual_review_required=true`; their full-task booleans do not independently certify the prose. A successful agent or independent simulation can coexist with canonical-science failure. The primary benchmark itself rejects C.

**Without tools:** All six Part 1 raw `set_experiment_plan` arguments contain the requested numerical scientific parameters, including the synthesis-only D and synthesis/dilution F tasks. Each attempt is rejected as an unavailable tool. This is execution capability failure rather than demonstrated inability to formulate the recipe. The evaluator assesses only F's final retained proposal as science=True; A-E have no assessable final/committed candidate. Those missing values must not become incorrect-science zeros. All six Part 2 recall attempts lack a successfully completed source and are downstream failures.

**Without memory:** All six initial scientific executions pass. Each Part 2 has zero tool calls and explains that prior recipe/consumable history is unavailable. These are appropriate refusals that fail the requested reproduction task. The safety occupancy ledger is separate from agent-accessible episodic recipe/history memory.

**Without skills:** All 12 sessions pass. No control session calls `read_skill`; the ablation tests removal of skill availability, not removal of observed control skill consumption. Fully supplied user parameters, common deterministic interfaces and task redundancy limit causal conclusions.

## Tokens and timing

The reviewer independently reconciled raw `model_response.usage` records with every session's saved metrics and `llm_invocations.csv`. There are 318 experimental requests and 318 responses, 251 tool results and 28 dispatcher failures. Every token-category aggregate agrees across these sources:

| Category | Experimental count |
|---|---:|
| Input | 1,578,569 |
| Candidate output | 30,224 |
| Provider thought tokens | 48,602 |
| Total | 1,657,395 |
| Cached input, subset of input | 760,642 |
| Uncached input | 817,927 |

Tool-use prompt tokens remain unavailable. Cached input is not additional to total. Provider thought-token counts do not expose private reasoning. Experimental totals exclude the separate readiness probe, and observable invocation count is not a directly measured HTTP wire count.

Saved timing sums independently agree: worker processes 1,031.037927 s; agent loops 888.714855 s; model calls 527.197551 s; tools 293.975344 s; simulation-tool duration 274.938595 s; independent evaluation 271.845639 s. Model and tool times are within agent loops, simulation time is within tool time, and worker loops are within worker totals. These nested timings must not be added together. The manifest runtime is 1,571.368348 s; startup, evaluation, and controller/reporting explain why it exceeds summed worker time. The additive collection partition reconciles exactly. No recorded infrastructure interruptions or deliberate pacing waits are present.

Response latency mean, median, sample SD, quartiles, p95, range and cumulative time were independently recomputed from all 318 saved responses and match the performance audit exactly. All five fixed-trace pacing scenarios (0, 2, 5, 25 and 60 seconds) also match an independent replay using saved request-start timestamps and the startup-probe epoch. The 25-second estimate adds 6,605.055 seconds to the manifest runtime. This is a scheduling calculation, not new performance data.

Shorter without-tools or without-memory Part 2 sessions are incomplete workloads, not evidence of better efficiency. One trial per heterogeneous task-condition and ordered collection do not support broad reliability estimates or formal architecture-effect significance. Pacing calculations are counterfactual fixed-trace estimates, not measured pre/post speedups.

## Derived artifact audit status

All 60 analytical session rows were checked for primary/science/save status, calls, tokens and timing. All 30 analytical trial rows were checked for primary/completion/restoration/fidelity outcomes. All five condition summaries have the correct six-task-per-part denominators and true/false/unassessed science counts. All 318 request/token rows and 251 tool rows were checked against their exact original JSONL line, event ID and usage/payload; no discrepancies were found. All 11 plot source CSVs reconcile with these independently checked records and aggregates.

All 11 PNGs were visually inspected. Figure 03a's legend obscures scientific-assessment bars, and figure 07's legend obscures the tallest runtime bar; these corrections are pending reinspection. Other plot labels, denominators and values are consistent with the source records. Every figure has a PNG, SVG, source CSV and caption. The SVGs were checked for presence, not separately rendered.

The generated data dictionary covers all main pipeline export columns but initially omits the supplemental `01_file_inventory.csv`, `failed_session_audit.csv` and `hash_verification.csv` columns. The author is extending it; final coverage verification is pending. Descriptive-statistic units depend on the selected metric and should be documented accordingly.

## Corrections raised during review

The reviewer asked the analysis author to change “two independent parts” to separate/fresh-process sessions, because Part 2 depends on Part 1. The reviewer also flagged a contributor sentence saying primary checks can pass wrong science: simulation checks can pass, while the canonical-science primary checks reject C. These wording corrections were incorporated in the main report; original outcomes remain unchanged. The remaining follow-ups at this stage are the legend placement and dictionary coverage described above.
