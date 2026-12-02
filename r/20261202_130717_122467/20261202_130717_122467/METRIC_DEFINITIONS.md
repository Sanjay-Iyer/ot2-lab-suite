# Predefined modular-study metrics

Rules version: observable-performance-2.0.0. Defined before new autonomous collection. This document is copied into each new collection as METRIC_DEFINITIONS.md and included in provenance hashes. Scientific fixtures and retrospective assessments are never supplied to the model. Outputs are static exports of saved evidence, not editable Excel calculation models. The workbook uses fitted rows and references the corresponding machine-readable file for nested values longer than 600 characters; no raw evidence is truncated or replaced.

## Populations and outcomes

The scientific requests are distinct tasks, not identical independent repetitions. Each request/condition/replicate has two fresh OS sessions and isolated memory. Report individual sessions and paired comparisons with the same request's successful control and replicate. PASS means canonical science, a control-identical complete normalized configuration, correct executable generation and successful agent simulation. Part 2 also requires source-linked recall/restoration, source equality and a fresh simulation. Part 1 persistence is separate. Full task completion additionally requires Part 1 persistence and supported terminal responses. Scientific accuracy is PASS/FAIL/NOT ASSESSED. Missing required execution can cause primary FAIL while science is NOT ASSESSED.

INCONCLUSIVE includes infrastructure/provider/evaluator interruptions or unavailable validated control. Exclude these from architectural success-rate denominators and report attempted, assessed, inconclusive and completed counts. NOT RUN is not a failed trial. Source reproduction fidelity and fixed canonical accuracy are distinct; faithfully reproducing an incorrect source does not pass the primary benchmark.

## Token accounting

Prefer raw Gemini prompt/candidate/thought/total/cache/tool-use fields, accepting snake_case or camelCase. Preserve raw provider and SDK usage dictionaries in model_response events alongside normalized counts. Provider prompt counts include cached input. Total usage includes prompt, candidates, thoughts and tool-use prompt categories when reported; cache is not added again. Candidate output excludes separately reported thoughts. If only SDK output is available, mark overlap semantics unverified and never reconstruct total by adding potentially overlapping categories. Unreported reasoning counts remain null, never inferred from a total-token residual.

Official definition: [Google Cloud UsageMetadata](https://docs.cloud.google.com/dotnet/docs/reference/Google.Cloud.AIPlatform.V1/latest/Google.Cloud.AIPlatform.V1.UsageMetadata), consulted 30 November 2026. Differences across provider/SDK versions remain inspectable through raw fields and reconciliation. A missing tool-use count is not asserted to be measured zero. Thought tokens are provider-reported consumption, not access to private chain-of-thought text. API cost remains unavailable without verified pricing/currency; no current pricing lookup is substituted for billing evidence.

| Metric | Source and calculation | Unit and missing-value treatment |
|---|---|---|
| input_tokens | Raw prompt count, otherwise SDK input; includes cached input | tokens; null if absent |
| output_tokens | Raw candidate count, otherwise SDK output with overlap warning | tokens; null if absent |
| reasoning_tokens | Explicit thoughts count or SDK reasoning detail only | tokens; null if not reported |
| total_tokens | Provider/SDK reported total; never recomputed from overlapping fields | tokens; null if absent |
| cached_tokens | Explicit cached content/cache-read count; subset of input | tokens; null if absent |
| uncached_tokens | Input minus cached when both reported and cache <= input | tokens; otherwise null |
| tool_use_prompt_tokens | Explicit provider tool-use count; retained separately | tokens; null if absent |
| LLM invocations | Number of model_request events, including failed/retry attempts | calls; unavailable if no event log |
| Returned/successful invocations | Number of returned model_response events, regardless of task correctness | responses; distinct from valid final answers |
| Failed invocations | Number of model_exception events; failed-request server usage unavailable | calls; tokens on failed rows null |
| API/init retries | Existing wrapper counters; initialization is separate from generation | attempts; no unreturned scientific turn consumed |
| Invocation duration | Existing elapsed seconds around synchronous model.invoke | seconds; includes provider/network/generation latency |
| Model initialization | Measured factory-call intervals in modular sessions; retries included | seconds; unavailable for historical traces without instrumentation |
| Tool calls | Logged attempted dispatches, including unbound/invalid calls | calls; successful and failed separate |
| Tool time | Sum of tool_result.seconds; generation/simulation/retrieval are subsets | seconds; never add subsets twice |
| Repeated operations | Repeated identical name/arguments within a session | count; review candidate, not proof of waste |
| Skill modules retrieved | Distinct names in successful read_skill.modules, including composed dependencies | module count; retrieval not proof of internal use |
| Skill content sizes | Retrieved module characters/UTF-8 bytes and content hashes | characters/bytes; token size unavailable without verified tokenizer |
| Plan submissions/revisions | Observable set_experiment_plan requests; revisions=max(submissions-1,0) | attempts; no forced route or new model call |
| First plan outcome | First represented plan correct, later corrected, never correct, or no assessable plan; explicit final-response proposals are included | categorical; malformed/partial representation documented; proposals are not tool submissions or committed execution |
| First-attempt complete plan accuracy | First plan's required recipe fields complete and correct under the active interface | bool/null; not final task success |
| Unique incorrect decisions | Distinct applicable categories ever observed INCORRECT | categories; repeated attempts not independent errors |
| Corrected categories | Previously incorrect category whose latest observation is CORRECT | categories; later regression remains visible |
| Error episodes | First incorrect observation until a correct observation; later regression starts another episode | episodes, separate from unique category count |
| Correction effort | Differences in cumulative invocation/token/time measures between first wrong and correcting event | observed window; not causally isolated cost; missing/unresolved stays null |
| Decision accuracy | CORRECT / (CORRECT + INCORRECT), using one first or latest observation per applicable category | ratio; numerator/denominator explicit; null with zero denominator |
| Decision coverage | Observed applicable categories / all applicable categories | ratio; INCOMPLETE and AMBIGUOUS are observed, not accuracy successes |
| First/final statuses | Counts of CORRECT, INCORRECT, INCOMPLETE, AMBIGUOUS, NOT OBSERVED, NOT APPLICABLE | categorical counts; never equate abstention to wrong chemistry |
| Milestone time | elapsed_seconds of the actual first qualifying evidence event | seconds; NOT REACHED if absent; UNAVAILABLE when artifacts prove completion but timing cannot be established, or logs are absent |
| Workflow stages/prerequisites | Logged tool outcomes and decision checkpoints; identify completed, attempted, unobserved and repeated stages, plus generation-before-simulation and simulation-before-save violations | operational evidence; optional unobserved stages are not automatically omissions; advanced_workflow means operational stage progress, not proof of scientific correctness |
| Milestone effort | Cumulative returned turns, requests, completed tools, reported tokens, model/pacing/infra durations at that event | counts/tokens/seconds; no internal-decision backdating |
| Worker wall time | Parent interval around worker execution and result retrieval | seconds; includes process/import/relay overhead |
| Agent-loop time | Existing worker monotonic interval, excluding pre-loop imports | seconds; distinct timer boundary |
| Pacing delay | Actual completed request-pacing waits, including retry pacing | seconds; deliberate delay, not network error |
| Pacing-adjusted wall time | Worker wall interval minus actual request pacing | seconds; not pure computation or reasoning |
| Infrastructure recovery | Existing failed calls/init + diagnostics + retry sleep + retry-only pacing | seconds; includes unsuccessful exhausted handling |
| Infrastructure/pacing adjusted time | Wall minus infrastructure handling minus non-retry pacing | seconds; avoid subtracting retry pacing twice |
| Other loop overhead | Loop minus model, init, tool, pacing, diagnostics and retry-wait intervals | seconds; non-overlapping residual, with recording jitter |
| Process overhead | Worker wall minus loop; includes imports, startup/teardown and parent relay | seconds; startup versus teardown individually unavailable |
| Independent evaluation | Existing parent evaluator execution_seconds | seconds; never agent execution credit |
| Retrospective analysis | Parent analysis intervals after both sessions complete | seconds; not model reasoning time and no agent feedback |
| Collection/reporting time | Collection monotonic total, with final reporting and retrospective durations separately recorded | seconds; not sum of overlapping session timers |
| Active experiment/condition runtime | Sum of recorded disjoint two-part trial runtime windows for a request or condition; includes evaluation/analysis within those windows | seconds; excludes inter-trial gaps and final collection reporting; null when any trial timing is missing; measured/attempted counts in RUNTIME_TOTALS.csv |
| Reuse/modifications | Compare recorded skill/schema/selected implementation hashes with collection baseline | zero only when verified; unknown if metadata absent or changed |
| Descriptive statistics | n, mean, median, min, max and sample SD over available observations | n always reported; SD null for n<2; no significance claims |
| Control-relative difference | Observed minus matching successful control; percent=100*delta/control | percent null for zero control/missing data; incomplete workload labelled |

## Predefined decision checkpoints and evidence rules

The fixed categories are sample count, dilution method, factors, preparation volume, stock/diluent calculations, source materials, dilution wells, paper positions, source/destination mapping, droplet volume, drops per position, replicates, instrument configuration, transfer feasibility, protocol generation, simulation, persistence, recall, restoration and exact reproduction.

Part 1 recall/restoration/exact reproduction are NOT APPLICABLE. Part 1 persistence remains applicable when memory is removed because the scientist requested saving. Part 2 persistence is optional: assess it if attempted; otherwise NOT APPLICABLE. Other Part 2 scientific attributes can be observed in legitimately recalled/restored configuration without repeating calculations. Correctly declining unavailable history is appropriate abstention, not a fabricated recall success.

Parameter selection first becomes observable in returned model tool arguments, before dispatch. Calculator arguments expose factors/count/volume; calculator results expose numeric calculations. Typed plan arguments expose supplied recipe fields. Successful configuration checkpoints expose committed state. Tool results expose actual action outcomes; an unavailable or failed action is INCOMPLETE, not a fabricated scientific value. Directly comparable values are scored CORRECT/INCORRECT with the existing volume tolerance. Missing expressed fields are INCOMPLETE; no evidence is NOT OBSERVED.

Unstructured submissions are evaluated under the existing deterministic text interface and labelled as decoded representations, not independently established natural-language intentions. Unsupported/ambiguous prose or parser failure is not automatically proof of wrong LLM reasoning or parser corruption. Raw text and accepted values remain linked for manual review; no second LLM judges intentions and no explanations are mandated. Generic schema/type, numeric and duplicate-assignment errors remain in actual tool/validator feedback. Required workflow dependencies (generation before simulation, simulation before save, legitimate restoration before reproduction) are distinguished from optional or interchangeable planning order. A separate explicit validation call is observed, never imposed solely to force failures.

Each decision row records request/condition/trial/session/part, category, model turn/invocation, event/time, expected and observed values, source stage and evidence. Errors are grouped into category episodes; repeated observations and wrong attempts remain visible without inflating unique error count. Within-invocation tool/representation changes are distinguished from corrections in later model attempts. Agent self-detection remains UNAVAILABLE unless directly supported; retrospective detection must not be relabelled as agent insight. A successful compile does not prove that the model explicitly verified scientific agreement before generation.

Milestones include first correct factors, calculator request, mapping, complete represented plan, committed configuration, valid representation, successful validation, protocol, simulation, persistence, recall, restoration, exact source reproduction, scientific execution and full task completion. Scientific execution records the first canonically correct committed configuration with current generated protocol and successful simulation; Part 2 also requires source restoration and source equality. A later infrastructure interruption or unavailable control can still make the final primary assessment inconclusive. Optional stages may be NOT REACHED without causing primary failure. Event elapsed timing begins at Events construction; it is not interchangeable with process/loop timing. Cumulative tokens cover returned responses only; failed-request billing is unknown. No hidden thinking text is logged or inferred.

## Aggregation, inference and limitations

Session rows are separate for both parts. Condition totals sum only additive measurements; one unavailable member makes that total unavailable. Decision rates are not summed. Means exclude unavailable values with n reported. Infrastructure-inconclusive trials are excluded from architectural completion rates, with separate attempted/inconclusive/assessed counts. Both successful and incomplete control-relative comparisons are retained, but workload reductions in incomplete tasks are not efficiency gains. Different requests are heterogeneous tasks, and one trial each cannot establish statistical significance, universal component necessity or a cognitive causal mechanism.

The same normalized full configuration is required by the primary control comparison; scientifically equivalent alternate execution orders/configuration encodings may therefore fail this deliberately strict reproducibility benchmark. Selected-file hash equality is not complete environment attestation. Retrieval may increase tokens while improving reliability; fewer tokens is not automatically better. No absent metric or unreached milestone is plotted or exported as measured zero. Raw provider usage, actual arguments/results, configurations and event timestamps remain authoritative.
