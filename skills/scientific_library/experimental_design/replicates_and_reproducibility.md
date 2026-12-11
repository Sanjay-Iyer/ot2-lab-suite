---
name: replicates-and-reproducibility
title: Replicates, Sample Identity and Reproducibility
domain: scientific_library
category: experimental_design
description: >-
  Technical vs independent synthesis replicates, how many, sample identity and traceability
  across tubes, wells and spots, sources of variability, pooling, product age, and
  reporting variability.
keywords: [replicate, technical replicate, independent replicate, repeat, reproducibility, variability, error bars, sample ID, traceability, pooling, batch-to-batch, statistics]
use_when:
  - Choosing how many and what kind of replicates
  - Naming and tracking samples through all stages
  - Judging whether a difference is real
related_skills: [factorial-experimental-design, experimental-controls, nanoparticle-characterization, sers-troubleshooting, time-sensitive-reactions]
references: [Deriu2022, Langer2020]
validation_status: established_principles
---

# Replicates and reproducibility

## 1. Kinds of replicates

| Kind | What is repeated | Captures | Does not capture |
|---|---|---|---|
| Measurement replicate | Re-measuring one spot | Instrument noise | Sample variability |
| Technical replicate | Several spots / wells from one synthesis or one dilution | Deposition and measurement variability | Synthesis variability |
| Independent synthesis replicate | Separate syntheses of the same condition (separate vessels, same or different stock batches) | Synthesis variability | Day/stock effects unless repeated across days |
| Experiment replicate | Whole experiment on another day with fresh stocks | Day-to-day and batch effects | — |

A claim about a *synthesis condition* needs independent synthesis replicates; many spots
from one tube are technical replicates and overstate certainty if treated as independent.
Different reporter concentrations or dilutions are different conditions, not replicates.

## 2. How many

- At least 3 independent units per condition to estimate variability; more when differences
  are small relative to noise.
- Technical replicates (e.g. 3 spots) reduce measurement/deposition noise within each
  independent unit; average them first, then compare units.
- When resources are short, keep fewer conditions with replication rather than many
  conditions without it (`factorial-experimental-design` §6).

## 3. Sources of variability to control

- Stock batches and ages (one batch per comparison; record lots).
- Synthesis order and product age at use — randomize or block; record initiation timestamps.
- Mixing and timing differences (keep commanded steps identical).
- Deposition position, drying time, humidity and paper lot.
- Raman acquisition (fixed settings; avoid detector saturation; focus/position).
- Deriu2022: inter-batch LSPR differences matter for SERS; measure λmax before use and accept
  batches within ±15 nm, or pool batches.

## 4. Pooling

Pooling several syntheses of one condition gives a homogeneous material for deposition
studies (reduces between-batch noise) but hides synthesis variability — use pooling when the
question concerns deposition or reporter effects, not when it concerns the synthesis itself.

## 5. Sample identification and traceability

- Give every physical unit a unique identifier that encodes nothing ambiguous (e.g. a
  condition code plus replicate number), and keep a table linking: identifier → condition
  values → reaction vessel → each dilution well (with source and factor) → each paper spot
  (with layers and overprints) → measurement files.
- Never infer a mapping from position order; state it explicitly in the plan.
- Record actual values (volumes, times) when they differ from intended values.

## 6. Reporting

Report mean ± standard deviation (or confidence interval) with n and the replicate type;
show individual points when n is small; state excluded samples and why; distinguish
"simulated/executed" from "measured".
