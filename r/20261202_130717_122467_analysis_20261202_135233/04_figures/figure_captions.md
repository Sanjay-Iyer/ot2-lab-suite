# Figure captions

Main-text figures: fig01_workflow_architecture, fig02_outcome_heatmap, fig05_reasoning_vs_execution, fig09_memory_chain, fig18_component_summary. All others are supplementary.

## fig01_workflow_architecture (main)

**Figure 1. Experimental workflow and ablation architecture.** Each of six standardized tasks (A–F) was run in two independent agent sessions. Part 1: the agent receives the scientist's request, plans, generates an OT-2 protocol, simulates it on the digital twin and saves a run record. Part 2: a new worker process with no conversation history receives a generic request to reproduce the previous experiment and must recall and restore the saved record, prepare fresh virtual consumables and re-simulate. An independent evaluator in the parent process assigns PASS/FAIL. Five conditions: control (all components) and four single-component ablations (Sc schema, Sk skills, T experiment tools, M memory; ✓ present, ✗ removed). Under the no-tools ablation the agent keeps read_skill and the memory tools; under the no-skills ablation read_skill is not bound.

## fig02_outcome_heatmap (main)

**Figure 2. Primary outcome of all 60 agent sessions.** Rows are the six tasks (A–C dye dilution and printing; D nanoparticle (NP) synthesis; E dilution and printing of an NP stock; F synthesis followed by dilution and printing of the product); columns are condition × part (P1 run and save; P2 recall and reproduce in a new session). Cell colour is the evaluator's primary verdict; the second line marks whether the session's experimental plan matched the canonical target (✓/✗) or no assessable plan existed (–). Part 1 / Part 2 PASS counts: Control 6/6 / 6/6; No schema 5/6 / 5/6; No skills 6/6 / 6/6; No tools 0/6 / 0/6; No memory 6/6 / 0/6. One trial per cell; temperature 0.

## fig03_part_success_rates (supplementary)

**Figure 3. Part 1 and Part 2 primary success by condition.** Bars show the percentage of the six tasks with an evaluator PASS; labels give k/n (n = 6 tasks, one trial each). Solid: Part 1 (run and save); hatched: Part 2 (recall and reproduce in a new session). The six tasks differ in content, so rates are descriptive.

## fig04_delta_vs_control (supplementary)

**Figure 4. Contribution of each component relative to the control.** Difference in the share of tasks passing (ablation minus control, percentage points; n = 6 tasks per condition, control 6/6 in both parts). Removing experiment tools abolished success in both parts (−100 pp); removing memory left Part 1 intact but abolished Part 2 (−100 pp); removing the schema cost one task (C) in both parts (−17 pp); removing skills produced no change in binary success.

## fig05_reasoning_vs_execution (main)

**Figure 5. Scientific reasoning versus executable completion in Part 1.** Each cell gives the number of tasks (of six) meeting the criterion; shading is proportional to the fraction. A plan counts as scientifically correct only when the evaluator could assess a submitted plan and it matched the canonical target. Without experiment tools the agent produced no protocol, simulation or saved record in any task, although 1 of 6 final answers contained an assessable, correct plan (the remaining answers abstained or gave no assessable plan). Without the schema, task C produced an executable, simulated protocol that was scientifically wrong. Removing memory or skills did not change any Part 1 criterion.

## fig06_llm_turns (supplementary)

**Figure 6. LLM turns per session.** Each point is one agent session (n = 6 per condition and part); circles Part 1, squares Part 2; open symbols are primary FAILs; bars are medians. A turn is one returned model response; in every session the number of turns equalled the number of provider API requests because no request was retried. Fewer turns in the no-tools and no-memory conditions reflect fewer available actions, not greater efficiency.

## fig07_token_consumption (supplementary)

**Figure 7. Token consumption by condition.** (a) Input (prompt) tokens and (b) output tokens per session, as reported by the provider for each request and summed per session (n = 6 sessions per condition and part; symbols as in Fig. 6). Across all 60 sessions: 1,578,569 input and 30,224 output tokens. Input tokens grow with the number of turns because the full conversation is resent each turn; part of the input was served from the provider's implicit cache (cached_tokens, see 08_token_usage.csv).

## fig08_tool_calls (supplementary)

**Figure 8. Tool calls and failures by condition.** Number of calls per tool summed over the 12 sessions of each condition (both parts); (n✗) = calls that returned an error. Tool names are coloured by class: experiment tools (green; removed in the no-tools ablation), memory tools (purple) and skill retrieval (blue). In total 251 tool calls were logged, 28 of which returned an error. Failed set_experiment_plan calls under the no-schema condition are free-text plans rejected by validation; failed recall calls in the no-tools condition find no saved record. read_skill was called only in the conditions where it was bound.

## fig09_memory_chain (main)

**Figure 9. Memory persistence and cross-session reproduction.** The chain from saving a run record in Part 1 to a legitimate reproduction in the new Part 2 session (n = 6 tasks per condition). Without memory, Part 1 still completed but nothing was saved or recalled, so no Part 2 session reproduced the experiment. Without experiment tools, no Part 1 record existed to recall. In the control, no-schema and no-skills conditions every saved record was recalled and restored and every Part 2 protocol was byte-identical to Part 1; the no-schema task C reproduced its own, scientifically incorrect Part 1 configuration and therefore still failed.

## fig10_errors_recovery (supplementary)

**Figure 10. Error episodes and recovery by condition.** Error episodes detected by the harness's error-correction trace (error_corrections.csv), summed over the 12 sessions of each condition and grouped by type; solid = corrected later in the same session, hatched = unresolved. Without the schema, free-text plan submissions were rejected by interface validation and resubmitted; in task C the agent's scientific parameters stayed incorrect (unresolved). Scientific-parameter episodes in the control and no-skills conditions were corrected within the session. Unavailable-tool episodes occur only when experiment tools were removed. Episode definitions follow the harness and are not independent events.

## fig11_failure_taxonomy (supplementary)

**Figure 11. Evaluator failure taxonomy.** Failure mechanisms assigned by the independent evaluator (comparison.json, failure_mechanisms) to the 30 experiment-condition combinations, coloured by condition. A combination can carry several mechanisms, so bars do not sum to the number of failed combinations. Mechanisms are evaluator labels, not independently verified root causes; see the case studies in 05_failure_analysis for the evidence behind each.

## fig12_llm_latency (supplementary)

**Figure 12. LLM request latency.** (a) Distribution of the 318 returned Gemini 2.5 Flash requests (median 1.37 s, p90 3.02 s, max 5.97 s); (b) empirical cumulative distribution by condition. Latency is the wall time from request to response recorded by the harness; requests are nested within 60 sessions and are not independent samples. All requests returned on the first attempt (no retries, no rate-limit errors).

## fig13_startup_timing (supplementary)

**Figure 13. One-time startup initialization.** Duration of the readiness checks run once before any scientific session (total 202.3 s = 3.37 min). Importing langchain_google_vertexai dominated, followed by the OT-2 simulator readiness protocol and Application Default Credentials authentication; one Gemini test request confirmed connectivity. 'Unattributed' is the difference between the recorded total and the sum of the individual checks. These costs are paid once per collection in persistent mode.

## fig14_runtime_breakdown (supplementary)

**Figure 14. Runtime composition by condition.** Session time summed over the 12 sessions of each condition, from timing_breakdown.json. Agent-loop components (client setup, LLM requests, simulation, other tools, loop overhead) plus worker process start/teardown and the parent-side independent evaluation; request pacing was 0 s in all sessions. Conditions with fewer available actions (no tools, no memory) used less time because they performed less work, not because they were faster. One-time startup (Fig. 13) and final reporting are excluded.

## fig15_pacing_counterfactual (supplementary)

**Figure 15. Measured runtime with zero request pacing versus estimated runtime under earlier pacing settings.** The solid bar is the measured collection runtime (start to finish, including startup and reporting) with no minimum interval. Hatched bars are counterfactual estimates for the same 318 requests if each request start had to wait 25 s or 60 s after the previous one: estimated added wait = Σ max(0, interval − measured gap between consecutive request starts). They are not measurements, and they assume all other work durations unchanged.

## fig16_batch_timeline (supplementary)

**Figure 16. Execution timeline of the complete batch.** Each bar is one agent session in execution order (controls for A–F first, then each ablation for A–F), from worker start to finish; Part 2 sessions are lighter; × marks a primary FAIL. The collection ran 26.2 min in total: 3.7 min of one-time startup before the first session, 22.0 min of sessions and evaluation, and the remainder for final reporting. Gaps between bars are parent-side evaluation and bookkeeping.

## fig17_tokens_latency_outcome (supplementary)

**Figure 17. Token consumption, LLM time and outcome per session.** Each point is one session (colour = condition, circle/square = Part 1/2, open = primary FAIL). LLM time rises with tokens because both scale with the number of turns (Spearman ρ = 0.65, n = 60 sessions; descriptive). Failures cluster at low token use (no-tools, no-memory Part 2 sessions that stop early) except the no-schema task C sessions, which used tokens comparable to successful sessions.

## fig18_component_summary (main)

**Figure 18. Summary of component contributions.** Rows: single-component ablations; columns: change in primary success relative to the control (percentage points, n = 6 tasks) and median task-matched ratios (ablation/control) of Part 1 LLM turns, input tokens and agent-loop time (n = 6 pairs). Blue = lower than control, red = higher. Tools and memory are necessary for the task as defined (execution and cross-session reproduction respectively); schema removal cost one task and increased interaction overhead; skill removal changed neither success nor efficiency appreciably for these fully specified requests. One trial per cell; descriptive only.

