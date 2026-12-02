# Data dictionary and statistical definitions

`data/data_dictionary.csv` documents every exported column, inferred type, units and missing-value treatment.
All tables are UTF-8 CSV, with nested arrays/maps encoded as JSON text. `NA` means unrecorded/unavailable/not applicable;
zero is reserved for measured absence/count zero. Scientific unknown is not incorrect. Empty error tables retain headers.

`session_results.csv` is the canonical 60-row analytical table; `trial_results.csv` has 30 pairs. `condition_summary.csv`
uses six task observations per part and twelve sessions per condition. Combined full-task success uses six pairs.
`scientific_correct_rate_assessed` excludes unknown science; `scientific_correct_fraction_all_sessions` instead reports
true checks among all twelve and is labeled accordingly. The saved primary and its independent reconstruction coexist.

`llm_requests.csv` joins model_request and model_response by session/turn/attempt, preserves event IDs/line numbers,
and separates worker latency from parent-broker latency. Output tokens are candidate output; reasoning is separate;
total=input+candidate+reasoning in every experimental response. Cached input is not another additive category.
Native HTTP request counts/status and monetary costs cannot be invented from SDK invoke counts.

`descriptive_statistics.csv`: arithmetic mean, median, sample SD (ddof=1), linear-interpolation q1/q3/IQR, minimum,
maximum. Groups combine distinct task instances; part-specific and combined summaries are provided. SD is task
heterogeneity, not a confidence interval on model reliability. `paired_descriptive_comparisons.csv` matches condition
to its control by experiment and part; delta=ablation-control, ratio=ablation/control where the denominator is nonzero.
Tasks and parts are dependent design blocks; requests/tool calls are nested, not independent experimental replicates.

Runtime partitions: agent_loop = model + tools + pacing/retries/diagnostics + residual other-agent time;
worker_other=worker-agent_loop. Independent evaluator time is additional. Simulation tool time is a subset of tools.
Startup and shared controller/reporting time belong to the collection, not each session. Session setup and bootstrap
are diagnostic intervals and can overlap these accounting categories; do not add them again.

`simulation_results.csv` separates `row_kind=tool_attempt` from `row_kind=session_final_state`. Count the former for
agent invocation attempts and filter the latter for one final agent/evaluator state per session; adding both duplicates evidence.
`01_file_inventory.csv` is the retained initial inventory alias; `file_inventory.csv` is the current identical inventory.
Contributor `failed_session_audit.csv` adds narrative evidence to the canonical disjoint `failed_sessions.csv` taxonomy.

`semantic_success` describes domain tool outcome, not canonical scientific correctness. A missing lookup is a valid
observation of no stored record. A `valid=True` parser result can still encode incorrect requested science (C).
`schema_validation_events.csv` includes actual recovery and separately identified harmless envelope normalization.
`failed_sessions.csv` is a disjoint primary-failure taxonomy; `errors_and_recovery.csv` is an event-level table and is
not another set of experimental replicates. Analyst-only assessment of unavailable tool-plan arguments is retained
in the component audit and does not overwrite the saved evaluator's unassessed science.
