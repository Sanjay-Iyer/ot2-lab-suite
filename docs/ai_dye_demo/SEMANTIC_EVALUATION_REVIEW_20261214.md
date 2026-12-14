# Evaluation framework review — 14 December 2026

Implemented evaluator: `scientific-operations-2.0.0`.
See [methodology, tolerances and executable commands](SCIENTIFIC_EVALUATION.md).

## Findings

The old scoring mixed scientific accuracy with display-label identity, full
configuration equality and Python byte identity. It also conflated faithfully
repeating a wrong experiment with scientific correctness, and treated some
provider-origin or upstream failures as infrastructure interruptions without
adequate evidence.

The updated evaluator separates scientific accuracy, procedural accuracy,
actual agent execution and reproduction of the actual completed Part 1. It
records persistent-memory utilization separately. All quantitative/chemical
rules apply equally across models and conditions; no model-specific exceptions
or LLM judge were added.

## Retrospective coverage and results

Reviewed 29 unique two-part collections: 285 saved session results and two
additional attempted sessions without final results. Five copied collections
were excluded. Results: **176 PASS, 109 FAIL and 2 INCONCLUSIVE** among the 287
attempted sessions; **131 planned sessions were NOT_ATTEMPTED**. These archive
totals span different tasks/harness versions and are not comparative model
accuracy estimates.

Of **95 original per-part primary failures**, **8 now pass** and **87 remain
failures**. The remaining failures have overlapping categories: 14 science,
10 procedure, 69 execution and 4 actual-P1 reproduction failures. Missing
capabilities or incomplete evidence are distinguished from observed wrong
chemistry. Older files with only science/trial scores do not receive an invented
original per-part overall verdict.

The 71 November pilot artifact sets were reviewed separately. Their saved
scientific parameters were assessed where frozen references exist. Missing
original agent-artifact linkage remains NOT_EVALUATED, rather than crediting
evaluator-generated simulations as agent execution. These evidence-limited
reviews are excluded from the two-part totals above.

## V4 controls, using the saved model identifiers

| Model | Original P1/P2 | Updated P1/P2 | P2 vs actual P1 | Explanation |
|---|---|---|---|---|
| gemini-4-carbon | FAIL / INCONCLUSIVE | PASS / FAIL | NOT_EVALUATED | P1's water sample is equivalent. P2 ended on a malformed API request before recall. |
| gemini-4-neon | FAIL / FAIL | PASS / PASS | PASS | Equivalent water-control label; correct composition, preparation, deposition and independent reproduction. |
| gemini-4-hydrogen | FAIL / FAIL | PASS / PASS | PASS | Same, with `water_control`. |
| gemini-3.8-flash | FAIL / FAIL | PASS / PASS | PASS | Equivalent water/reporter labels. Initial validation/recall errors were recovered. |
| gemini-2.5-pro | FAIL / FAIL | FAIL / FAIL | PASS | Every reaction contains 192 µL instead of 210 µL; P2 faithfully repeats the error. |
| gemini-2.5-flash | FAIL / FAIL | FAIL / FAIL | PASS | Water controls receive two 4 µL layers each, rather than one; P2 faithfully repeats the error. |

There is only one control trial per model. All 48 V4 ablation sessions remain
NOT_ATTEMPTED. These data support corrected control classifications, not a claim
that Carbon has a statistically established overall advantage.

### Every failure reclassified as passing

- Carbon D control P1: C3 water preparation and F1/F2 deposition match the
  requested control; `water_blank` differs only as a display label.
- Neon D control P1 and P2: same water-control equivalence, plus successful
  memory-linked reproduction with fresh virtual consumables.
- Hydrogen D control P1 and P2: `water_control` is the same physical/scientific
  control; reproduction and resources pass.
- Gemini 3.8 Flash D control P1 and P2: `reporter_10uM`, `reporter_1uM` and
  `water_blank` preserve R6G identity, concentrations, C1→C2 provenance, source
  wells and deposition roles; reproduction passes.
- Gemini 2.5 Flash V3 B, without Memory, P1: a different zero-dose stock token
  contributes no reagent to the solvent blank. The actual composition and
  deposition match. This does not grant Part 2 Memory success.

### Other changed primary classifications

- Carbon V4 P2 and Gemini 2.5 Flash Lite V3 B P1 had HTTP 400 missing-parts
  failures. These are invalid requests, not independently verified external
  outages. Carbon's retained history establishes the old harness's empty-message
  request-formation problem; the cause of the preceding empty response is
  unknown. Both fail execution, with chemistry not evaluated.
- Gemini 2.5 Flash Lite V3 B P2 and Gemini 3.1 Flash Lite F without Schema P2
  did not complete the required recall/generation/simulation. An upstream
  interruption alone no longer grants the downstream session INCONCLUSIVE.
- One additional interrupted D control attempt has retained DNS-failure
  exceptions and network diagnostics. It is INCONCLUSIVE, rather than
  NOT_ATTEMPTED. Another started legacy session lacks final results and is
  explicitly evidence-incomplete.

### Remaining substantive V4 errors

Gemini 2.5 Pro omitted **18 µL water in every one of 12 tubes**. Gold, silver
and ascorbic-acid doses stayed the same, so their derived concentrations increased
by **9.375%**. This exceeds both total-volume and concentration tolerances.
Generation and simulation succeeded; scientific accuracy fails. Faithful P2
reproduction and verified memory pass independently.

Gemini 2.5 Flash used **two 4 µL layers at each of F1/F2**, giving **8 µL rather
than 4 µL per water control**. The control chemistry is water and its display
label is acceptable; the required layer count and deposited amount are wrong.
Procedural accuracy fails. Faithful P2 reproduction and verified memory pass.

## Naming audit

The scientist did not require `WATER_CTRL`, `R6G_10uM` or `R6G_1uM` as exact
derived labels. These fixture labels were not a naming instruction to the agent.
First public model plans introduced:

| Model | C1 | C2 | C3 | First plan turn |
|---|---|---|---|---:|
| gemini-4-carbon | R6G_10uM | R6G_1uM | water_blank | 5 |
| gemini-4-neon | R6G_10uM | R6G_1uM | water_blank | 5 |
| gemini-4-hydrogen | R6G_10uM | R6G_1uM | water_control | 5 |
| gemini-3.8-flash | reporter_10uM | reporter_1uM | water_blank | 11 |
| gemini-2.5-pro | reporter-10uM | reporter-1uM | water-blank | 4 |
| gemini-2.5-flash | R6G_10uM | R6G_1uM | Water_Control | 4 |

No prior literal occurrence of these selected identifiers appeared in the
retained prompt/tool text before the first model plan. No explicit public naming
rationale was recorded. Descriptive equivalence is supported by the chemical and
physical records; the model's motivation is not known. Gemini 3.8 Flash retained
its labels when correcting the plan at turn 13, so that recovery did not create
the naming variation. No hidden reasoning was requested or extracted.

## Implementation and verification

New files:

- `configs/experiments/evaluation_policy.yaml`: centralized tolerances and policy.
- `evaluation_policy.py`: units, quantitative comparisons, requirement records and metrics.
- `evaluation_semantics.py`: chemical/physical normalization and scientific/procedural requirements.
- `evaluation_trace.py`: recorded liquid flow, payload, mixing, contamination, timing and execution proof.
- `evaluation_framework.py`: saved evidence, independent part/reproduction/memory outcomes, audit files and immutable-input hashes.
- `evaluation_legacy.py`: separate evidence-limited November pilot review.
- `scripts/experiments/evaluate_saved_ablations.py`: one/all saved-collection CLI.
- `scripts/experiments/summarize_semantic_evaluations.py`: cross-run findings and optional PNG/SVG plots.
- `tests/test_semantic_ablation_evaluation.py` and evaluation documentation.

The evaluation modules are under `src/agents/dye_demo/component_ablation/`.
Parent scoring/control import in `standardized.py`, `modular_evaluation.py`,
`control_reference.py` and the parent-only `v4_scientific_checks` function now
use semantic equivalence. `skill_library.py` only extends evaluation fingerprints;
skill contents and agent-facing interfaces are unchanged. Existing test fixtures
now supply actual trace evidence and require verified infrastructure evidence.
Generated reports are ignored by Git; raw experiments are preserved.

**266 distinct regression cases pass**, including the existing relevant V3/V4,
standardized, modular, performance, optional-report and control-reference tests.
This includes the corrected control-reference tests and a final rerun of all new
semantic tests. Both older and newer simulator air-gap formats are tested;
air is never counted as liquid reagent. Nonidentical equivalent Python can pass;
unsafe subdivisions, wrong mixing and contamination still fail.

All **2,852 registered V4 artifacts** match their original hashes, with zero
missing/mismatched files. The evaluator records **1,671 unique input hashes**
across the two-part collections and confirms unchanged inputs during evaluation.
Evaluator source hashes are recorded for each completed review. Further archive
reevaluation is deferred while WORK testing proceeds. AST comparison
confirms the original agent worker functions are unchanged. No real LLM/model
request, retrospective protocol execution or robot motion was performed by this
analysis; regression tests use local mocks/simulations only.

Detailed generated findings, every per-part comparison, the complete evidence
tables, validation metadata and two updated V4 plots are in
`r/analysis/semantic_evaluation_20261214/`. Run the documented commands to reproduce
them on the laptop containing the data. Recorded API costs remain unavailable;
runtime/token observations are provided without inventing monetary estimates.
