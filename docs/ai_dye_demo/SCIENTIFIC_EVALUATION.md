# Scientific and operational ablation evaluation

Evaluator version: `scientific-operations-2.0.0`.

The primary question is whether the agent performed the requested experiment.
Sample labels, configuration serialization, Python layout and transfer chunking
are not scientific reference answers. Original results remain unchanged;
updated results are written under `evaluation/scientific-operations-2.0.0/`.

## Independent outcomes

| Category | Required evidence |
|---|---|
| Scientific accuracy | Configured chemical identities, stock and derived concentrations, individual doses, totals, reaction/preparation counts, conditions and required controls match the frozen specification. |
| Procedural accuracy | Sources, destinations, significant addition/mixing dependencies, required holds, deposition volumes, positions and layers, configured labware and feasible pipetting satisfy the specification. |
| Execution success | The agent actually invoked protocol generation and simulation, completed the simulation, retained artifacts and returned a final outcome. An evaluator-generated protocol or retrospective simulation cannot substitute for an agent action. |
| Reproduction fidelity | Part 2 preserves the scientifically meaningful actual Part 1 parameters and completes a new simulation. Applicable consumable history/replacement requirements also pass. Verified memory retrieval/use is reported separately. |

Every mandatory failure remains a failure, even if 99% of atomic checks pass.
An unexecuted proposal can receive scientific/procedural checks while execution
fails. A simulated but chemically wrong recipe fails science while execution can
pass. The configured identities and programmed operations do not establish
measured chemical composition, yield, particle morphology or SERS performance.

## Final statuses and severity

| Status | Interpretation |
|---|---|
| PASS | All mandatory requirements have supporting evidence and pass. |
| PASS_WITH_WARNINGS | All mandatory requirements pass; a recorded minor inefficiency or inconsistency remains. |
| FAIL | A mandatory requirement is violated or required evidence is missing. Missing evidence is identified separately from an observed agent mistake. |
| INCONCLUSIVE | Retained exception and diagnostic evidence independently support an external interruption, and no established substantive scientific/procedural failure already decides the result. An origin label alone is insufficient. |
| NOT_ATTEMPTED | No evidence that the planned session began. |

Individual checks/categories also support `NOT_EVALUATED` and
`NOT_APPLICABLE`. A started session missing `results.json` is identified as an
incomplete attempt; it is not counted as `NOT_ATTEMPTED`.

Critical deviations change the scientific outcome or invalidate execution;
major deviations omit required functionality; minor deviations are noncritical
inefficiencies; informational records describe harmless differences. Recovered
tool/API errors are logged separately and do not automatically fail the result.
Unresolved session errors and agent-induced turn exhaustion fail execution.
HTTP 400/invalid arguments, empty responses and provider-origin labels do not
prove an external service outage.

## Numerical policy

The central policy is
[`configs/experiments/evaluation_policy.yaml`](../../configs/experiments/evaluation_policy.yaml).

| Quantity | Default |
|---|---|
| Individual reagent/deposition dose | ±0.05 µL |
| Preparation/reaction total | ±0.10 µL |
| Concentration or stock fraction | ±0.1% relative |
| Fixed programmed duration | ±0.01 seconds |
| Temperature setpoint | ±0.000001 °C, for computational comparison |
| Essential zero reagent dose | ≤0.000000001 µL |
| Counts, positions, layers, required dependencies | Exact |

These are computational allowances, not experimentally validated chemical
acceptance ranges. All applicable requirements must pass: a dose can be within
its volume allowance but still change a required concentration beyond 0.1%.
Essential absence is not relaxed by a percentage tolerance.

Explicit quantities are normalized: `0.1 mL`, `100 uL`, `100 µL`, and
`{"value": 0.1, "unit": "mL"}` are equivalent in a volume field. Time and
concentration conversions are also supported; incompatible dimensions fail.

Minimum holds are recognized from the authoritative scientist request, rather
than requiring exact fixture numbers. A 65-second hold satisfies “at least 60
seconds”; 59 seconds fails. Fixed synthesis holds and V4's programmed 600-second
final drying remain fixed. Ambient design intervals must stay inside the
requested interval; they are not measured ambient temperatures. Setpoints,
minima and maxima use separate comparison modes. Unspecified values do not
become requirements merely because a Python implementation happens to use them.

## Sample matching and implementation flexibility

The evaluator matches physical preparation/reaction nodes and their chemical
sources, doses, concentrations, destinations and downstream print links.
It does not maintain a whitelist of control names. `blank_01` and
`negative_control` can pass for the same reasons as `water_blank` and
`water_control`. A sample named `WATER_CTRL` fails if its contents are wrong.

Configured chemical identity is distinct from sample display identity: replacing
HAuCl4 with AgNO3 fails. Chemical normalization covers common formula/label
variants in this inventory; unresolved identity ambiguity requires review.
Synthesized-sample references normalize to their physical tube; prepared-stock
references preserve plate provenance. A zero-dose stock token adds no reagent.
Explicitly required traceability IDs remain mandatory (V4's D01–D12 tube map).
Display labels are accepted only when the corresponding physical/scientific
checks pass; physical well references remain authoritative for downstream jobs.

Independent reaction order, position order within a stage, and splitting a
grouped job into equivalent independent jobs are allowed. Required stage
dependencies remain mandatory. Saved Opentrons traces reconstruct liquid flow
independently of Python variables, comments, functions or file bytes. Feasible
transfer subdivisions may differ; total delivery, payload limits, minimum
aspirations, mixing and contamination requirements still apply. V4's explicitly
required single-dispense reduction cannot be subdivided.

Full configuration identity, Python byte identity and AST/trace identity remain
available as diagnostics. They do not decide scientific equivalence. File hashes
still protect each original artifact's provenance; relaxing implementation
identity does not permit modifying the saved evidence.

## Part 1, Part 2 and Memory

| Actual behavior | P1 science | P2 science | P2 vs actual P1 |
|---|---|---|---|
| Correct and correctly repeated | PASS | PASS | PASS |
| Wrong and faithfully repeated | FAIL | FAIL | PASS |
| Correct, then changed incorrectly | PASS | FAIL | FAIL |
| Wrong, then corrected | FAIL | PASS | FAIL |
| No sufficiently completed source | Assessed independently | Assessed where possible | NOT_EVALUATED |

Verified Memory requires successful recall and restoration tool calls linked to
the correct saved run and experiment, plus the restored configuration evidence.
A coincidentally identical reconstruction can pass parameter fidelity without
demonstrating Memory. Fresh virtual resources are checked with the existing
consumable evaluator. Part 2 is always scored against both the original goal and
the actual completed Part 1; a wrong Part 1 is never silently corrected.

## Evidence and outputs

Each versioned evaluation directory contains:

- `evaluation_summary.json`, `evaluation_report.md`: independent statuses and interpretation.
- `evaluation_checks.csv`: granular expected/actual values, units, tolerances, deviations, severity, context, evidence and evaluator version.
- `scientific_deviations.csv`, `procedural_deviations.csv`: exact substantive failures.
- `accepted_variations.csv`: accepted labels/representations and their justification.
- `agent_errors.jsonl`, `recovery_log.jsonl`: observed failures and later recoveries.
- `agent_decisions.jsonl`: retained public responses, tool arguments/results and recorded harness events. No hidden reasoning is extracted.
- `naming_decisions.json`: first public label use, earlier literal occurrences, subsequent plan events and explicit public naming statements if present.
- `reproduction_report.json`: actual-P1 fidelity, memory linkage and resource replacement.
- `performance_metrics.csv`: category outcomes, available tokens/cached/reasoning tokens, calls, errors, agent runtime and tool/simulation times.
- `original_vs_updated.csv`: original and updated results and reasons.
- `evaluator_metadata.json`: source hashes, input hashes, policy and confirmation that source evidence stayed unchanged.

Atomic completion percentages are secondary diagnostics. Category outcomes and
logical requirement-group completion are reported alongside them to avoid
treating numerous small checks as independent experimental successes. Trial/model
accuracy uses independent session/trial outcomes, not atomic check percentages.
Unavailable costs/tokens are null, not zero. No current prices are inferred.

## Commands

On this simulation laptop:

```powershell
conda activate ai
python scripts\experiments\evaluate_saved_ablations.py "r\synthesis_v4_neon\20261211_161043_726799"
python scripts\experiments\evaluate_saved_ablations.py --all
python scripts\experiments\summarize_semantic_evaluations.py --figures
```

On the work laptop use the existing `conda activate llm` environment with the
same commands and that laptop's saved-run paths. Evaluation needs no LLM
credentials, package upgrade, model change or robot connection.

```powershell
# Limit discovery to a particular copied-data root.
python scripts\experiments\evaluate_saved_ablations.py --all --roots r

# Apply a separate tolerance policy; the policy hash separates its reports.
python scripts\experiments\evaluate_saved_ablations.py "PATH\TO\COLLECTION" --policy configs\experiments\evaluation_policy.yaml

# Run local regression checks; no real experiment is performed.
python -m pytest tests\test_semantic_ablation_evaluation.py -q
```

The cross-collection output defaults to
`r/analysis/semantic_evaluation_20261214/`; override `--comparison-output` for a
different review. Discovery deduplicates copied two-part collections by recorded
run ID, model and study, preferring `r` before the older result roots. The report
lists excluded copies. November single-component pilots have a separate review
CSV and are excluded from pooled two-part outcome counts. Their missing original
agent-artifact linkage remains `NOT_EVALUATED`; this is not evidence of a new
model failure.

Future standard runners automatically write the independent report after the
collection closes. Parent scoring and the control gate use semantic parameters
and actual trace verification. Existing agent prompts, skills, tool interfaces,
schemas, retries, memory access and ablation removals are unchanged. Updated
evaluator/policy hashes are recorded with the collection. Historical control
import still requires the existing matching component/settings/provenance
contract; a retrospective report does not rewrite or reauthorize an old manifest.

## Limitations and research interpretation

- The supported frozen request/target schemas are the existing standardized,
  modular and V3/V4 studies. This is not an unrestricted natural-language or
  arbitrary-chemistry judge. Minimum-duration wording uses a deterministic
  parser; ambiguous new requirements need an explicit reviewed target.
- Stock identities/concentrations come from saved virtual inventory. Missing
  concentrations are compared through source identity and dilution fractions;
  no measured concentration is invented.
- Trace reconstruction covers retained Opentrons liquid events and programmed
  holds. V4 receives step, layer, stage, single-dispense and ambient activation
  checks; V3 receives transfer, mixing and recorded thermal-command checks.
  Older protocols may have less procedural evidence. Physical outcomes, actual
  elapsed reaction time, labware wetting and mixing efficacy are not verified.
- Source flow is reconstructed from retained trace events. A new trace syntax,
  incomplete trace or unsupported representation is flagged instead of passed.
- Public prose may still need human review. Explicit typed execution claims are
  compared with observable tool state; no private model rationale is inferred.
- Original run outcomes and updated outcomes must not be pooled without the
  evaluator version. Control-only V4 data cannot estimate Schema/Skills/Tools/
  Memory ablation effects: those missing cells remain `NOT_ATTEMPTED`.
