# Exploratory figure captions

## 01_primary_outcome_heatmap

Primary PASS/FAIL, six fixed tasks × five conditions × two parts (n=60 sessions). FAIL is task noncompletion, not necessarily scientific reasoning error or software failure.

## 02_success_rates

Six heterogeneous tasks per condition/part, one trial each. Fractions summarize this task set, not repeated estimates of a stochastic success probability.

## 03_science_execution_persistence

Saved evaluator science is true/false/unassessed; unassessed is not treated as wrong. Only F without-tools P1 has a final assessable plan, although all six P1 attempted plans can be independently checked. P2 re-saving is optional, so memory-save frequency is not primary success.

## 04_llm_turns

Each dot is one task/part; horizontal ticks are medians within part. No inferential error bars. Turns and tool calls are not independent experimental replicates.

## 05_token_consumption

Cached tokens are a subset of input and are shown as a partition, not added twice. Candidate output excludes separately reported thoughts. These are experimental-session tokens; the startup probe is separate. Lower usage in incomplete sessions is not superior task efficiency.

## 06_tool_calls

Tools condition removes execution/planning functions, not every read/memory function. Counts include attempted unavailable functions; inspect tool_calls.csv for dispatcher and domain outcomes.

## 07_runtime_breakdown

Additive partition of worker plus independent evaluator time. Agent simulation is a subset of tool time. Shared startup and controller/reporting residual are excluded rather than arbitrarily assigned to a condition. Failed/abstaining tasks often finish earlier.

## 08_llm_latency

318 worker-observed invoke/response intervals include local IPC. Requests are nested in 60 sessions and are not independent task replicates. Successful SDK responses do not expose raw HTTP status; no request exception or retry was recorded.

## 09_startup_timing

One readiness run, not repeated startup measurements. Per-check durations plus bookkeeping reconcile to 202.313 s. The separately recorded entry-point bootstrap of 11.450 s is outside this readiness total and the manifest stopwatch.

## 10_failure_taxonomy

Twenty primary-failing parts in 13 experiment-condition combinations. Categories summarize observed task failure, not counts of network exceptions. Schema C is confounded by deterministic text parsing; tools/memory limitations can coexist with correct reasoning or appropriate abstention.

## 11_schema_C_parser_divergence

Experiment C without schema, Part 1: the first label "Dilution 1: 3x" is also read as ratio1:3 by the archived parser, leading to a factor/well multiplicity mismatch and omission of A8. The model submitted correct arithmetic; the accepted executable plan was wrong. No original evidence was repaired.
