"""Concise, evidence-qualified initial analysis report and reproduction notes."""
from pathlib import Path
import json

from run_analysis import CONDITIONS,LABELS


def write_report(data,conditions,totals,validation,out,raw):
    m=data['manifest'];audit_path=out/'data/performance_audit.json';audit=json.loads(audit_path.read_text(encoding='utf-8')) if audit_path.exists() else {}
    table=['| Condition | Part 1 primary | Part 2 primary | Both parts/full task | Recorded science: correct / incorrect / unassessed |',
           '|---|---:|---:|---:|---:|']
    for label,row in zip(LABELS,conditions):
        table.append(f"| {label} | {row['part1_pass']}/6 | {row['part2_pass']}/6 | {row['complete_trials']}/6 | {row['scientific_correct']} / {row['scientific_incorrect']} / {row['scientific_unassessed']} |")
    req=data['requests'];import numpy as np
    latency=[r['latency_seconds'] for r in req if r.get('returned_response')]
    saved_false_pass=[r for r in data['sessions'] if r['part']==2 and r['primary_status']=='PASS' and not r['memory_saved']]
    skills_control=[r for r in data['sessions'] if r['condition']=='01_control'];skills_removed=[r for r in data['sessions'] if r['condition']=='03_without_skills']
    control_tokens=sum(r['total_tokens'] for r in skills_control);removed_tokens=sum(r['total_tokens'] for r in skills_removed)
    report=f'''# Initial analysis of modular AI-agent ablations

## Scope and evidence

This is an exploratory analysis of one completed, simulation-only collection, not new experimental data. Original
root: `{raw}`. The actual manifest is one directory level below that root. All {validation['original_files']:,} original
files are inventoried with SHA-256, byte size and modification time; the analysis writes only to a separate folder.
The source of truth is the saved result/event/configuration/protocol evidence and archived implementation.

The batch ran from {m['started_at']} to {m['finished_at']}. Recorded wall time was
**{totals['batch_runtime_seconds']/60:.3f} minutes** ({totals['batch_runtime_seconds']:.3f} s), not nine minutes.
There are **60 separate agent sessions, 30 experiment-condition combinations, six tasks A-F and one trial per combination**.
Each combination has Part 1 and Part 2 in fresh processes, with intentional within-trial memory dependence.
These are not six repeat trials of a single task or 60 independent statistical replicates.

Recorded model: `{m['model']}`, provider `{m['provider']}`, temperature {m['temperature']}, SDK retries
{m['generation_settings']['sdk_max_retries']}, wrapper retries {m['generation_settings']['wrapper_max_retries']},
zero intentional pacing. Project/region cannot be independently established from the saved manifest. The existing
control gate passed all six controls; all requested conditions were attempted. See [methodology](METHODOLOGY.md)
and `data/experimental_design.csv` for exact prompts, targets and treatment definitions.

## Verified outcomes

{chr(10).join(table)}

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
universally unnecessary. Control total tokens were {control_tokens:,}; without-skills {removed_tokens:,}
({(removed_tokens/control_tokens-1)*100:+.2f}%). Small, mixed token/turn/runtime differences in one ordered trial do not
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

There are {len(saved_false_pass)} passing Part 2 sessions without a new memory save. In particular, all six schema-off
Part 2 sessions have `memory_saved=null`; five pass because exact reproduction and new successful simulation are
required, while a second save is optional. The failed C reproduction has a scientifically wrong source. Full-trial
completion requires Part 1 persistence. Free-prose reporting accuracy remains a manual-review flag, so a primary
PASS is not a semantic audit of every sentence in the final answer. C's prose overclaim illustrates this limitation.

## Software performance

| Quantity | Observed value |
|---|---:|
| Experimental invoke requests / returned responses | 318 / 318 |
| Request latency, mean / median / p95 | {np.mean(latency):.3f} / {np.median(latency):.3f} / {np.quantile(latency,.95):.3f} s |
| Cumulative worker-observed model time (includes IPC) | {totals['model_seconds']/60:.3f} min |
| Experimental input / candidate output / provider thought tokens | {totals['input_tokens']:,} / {totals['output_tokens']:,} / {totals['reasoning_tokens']:,} |
| Experimental total tokens | {totals['total_tokens']:,} |
| Cached input tokens (already included in input) | {totals['cached_tokens']:,} |
| Tool calls / tool execution time | {totals['tool_calls']} / {totals['tool_seconds']:.3f} s |
| Sum of worker process runtime | {totals['worker_seconds']:.3f} s |
| Independent evaluator runtime | {totals['evaluator_seconds']:.3f} s |
| Recorded startup readiness | {totals['startup_seconds']:.3f} s |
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

Independent primary reconstruction matches {validation['primary_reconstruction_matches']}/60 recorded verdicts.
Manifest/source/artifact hashes match {validation['manifest_hashes_match']}/{validation['manifest_hashes_checked']} checks.
Original files unchanged: **{validation['original_files_unchanged']}**. See `data/validation.json`,
`data/hash_verification.csv` and [independent review](INDEPENDENT_REVIEW.md). Any remaining missing provenance and
timeout/reporting uncertainties are explicit above. No original evaluation labels were rewritten.
'''
    (out/'reports/INITIAL_ANALYSIS.md').write_text(report,encoding='utf-8')
    dictionary='''# Data dictionary and statistical definitions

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
'''
    (out/'reports/DATA_DICTIONARY.md').write_text(dictionary,encoding='utf-8')
    readme=f'''# Initial ablation analysis

Start with [the summary report](reports/INITIAL_ANALYSIS.md), [independent review](reports/INDEPENDENT_REVIEW.md),
[methodology](reports/METHODOLOGY.md), [component failures](reports/COMPONENT_FAILURE_ANALYSIS.md) and
[performance](reports/PERFORMANCE_ANALYSIS.md). Raw evidence is read-only; output is this separate analysis directory.

## Reproduce the core datasets, eleven plots and summary

```powershell
Set-Location 'C:\\code\\opentrons_home\\ot2-lab-suite'
conda activate ai
python 'r/20261202_130717_122467_analysis/scripts/run_analysis.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
```

Dependencies: Python3.10+, numpy, matplotlib, PyYAML. No model credentials, robot, simulation execution or network
is needed. Existing output files are deterministically regenerated; original source files are never modified.
The baseline hash inventory is checked before processing and again at completion. Choose a different output directory
to make a fresh copy, outside the original source directory. `--no-plots` regenerates data/report without rendering.

To also rebuild the methodology and detailed numeric/component audits, run these before the core command above:

```powershell
python 'r/20261202_130717_122467_analysis/scripts/reconstruct_methodology.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
python 'r/20261202_130717_122467_analysis/scripts/analyze_performance.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis/data'
python 'r/20261202_130717_122467_analysis/scripts/component_failure_audit.py' --collection 'r/20261202_130717_122467/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
```

For a new output directory, change every `--output` consistently (the performance command targets its `data` subfolder).
Keep these scripts and `schema_c_parser/` together. The contributor scripts read existing parser evidence, never rerun an
experiment. The performance and independent-review prose documents are curated records of this original analysis;
their numerical evidence is reproducible, but visual review is a separately documented human/model inspection.
The root summary and plots use only source records and static, reviewed interpretations. See [dictionary](reports/DATA_DICTIONARY.md).

## Contents

- `data/`: outcomes, design, raw request/tool/memory/event extracts, usage, timing, descriptive/paired comparisons,
  inventory/hash checks, contributor audits and verification JSON.
- `plots/`: eleven PNGs and SVGs, eleven source CSVs and captions.
- `scripts/`: reproducible Python extraction/plotting/reporting plus the frozen schema-C parser reproduction.
- `reports/`: concise interpretation and specialist/independent audits.

Principal limitations: one trial per task-condition, different tasks, fixed run order, simulation-only results,
schema/parser confound, no control skill retrieval, unrecorded SDK warning text/effective parent timeout.
No new LLM trials or physical operations were conducted for this analysis.
'''
    (out/'README.md').write_text(readme,encoding='utf-8')
    (out/'scripts/requirements_analysis.txt').write_text('numpy>=1.24\nmatplotlib>=3.7\nPyYAML>=6\n',encoding='utf-8')
