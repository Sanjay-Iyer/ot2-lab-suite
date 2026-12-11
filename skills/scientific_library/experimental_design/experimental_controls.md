---
name: experimental-controls
title: Experimental Controls for Synthesis and SERS Experiments
domain: scientific_library
category: experimental_design
description: >-
  Controls for synthesis and paper SERS (blank paper, vehicle, reporter only, nanoparticles
  only, nanoparticles with reporter, morphology and reference controls) and how each
  isolates the SERS contribution.
keywords: [control, negative control, positive control, blank, blank paper, solvent blank, reporter only, dye only, nanoparticles only, background, reference, morphology control]
use_when:
  - Designing any experiment compared against no effect
  - Choosing control spots or reactions
  - Interpreting signal that may come from substrate, solvent or reporter
related_skills: [factorial-experimental-design, replicates-and-reproducibility, sers-fundamentals, sers-troubleshooting, paper-substrate-preparation]
references: [Deriu2022, LabRaman, Langer2020]
validation_status: established_principles
---

# Experimental controls

A control answers "what would I observe without the factor under test?" Each control must be
processed exactly like the test samples (same substrate lot, deposition path, drying, timing,
acquisition) except for the one component it omits.

## 1. Paper-SERS controls

| Control | Composition | What it isolates |
|---|---|---|
| Blank paper | Untreated substrate | Substrate Raman bands and fluorescence (cellulose, fillers) |
| Solvent / matched vehicle | Same liquid as samples (water, plus any stabilizer or synthesis by-products) printed identically | Effects of the liquid, salts and drying |
| Reporter without nanoparticles | Reporter at each tested concentration on bare paper | Normal Raman (and fluorescence) of the reporter on paper — the baseline for enhancement |
| Nanoparticles without reporter | Nanoparticle deposit, no reporter (or reporter solvent overprint) | Bands from particle surface species (stabilizer, ascorbate products), particle-induced background |
| Nanoparticles with reporter | The test condition | Total signal |
| Alternative morphology | Same-chemistry spheres (e.g. reduced ascorbic acid; Deriu2022) or another reference particle, matched in amount | Whether the star morphology matters |
| Synthesis-supernatant control (optional) | Particle-free supernatant after centrifugation | Contribution of dissolved species rather than particles |

**Enhancement attributable to the nanoparticles** = signal(NP + reporter) − signal(NP only),
compared with signal(reporter only) − signal(blank), all on the same substrate type and under
identical acquisition. Without the reporter-only control there is no baseline; without the
NP-only control a nanoparticle-derived band can be mistaken for reporter.

## 2. Synthesis controls

| Control | Purpose |
|---|---|
| Reagent blank (precursors + water, no reducing agent) | Detects contamination or spontaneous reduction |
| Reducing-agent blank (water + reducing agent) | Detects contaminating particles from water/vessels |
| Reference synthesis (literature formulation, manual vortex) | Benchmarks the robotic adaptation |
| Reference condition repeated across blocks/runs | Detects drift between runs or days |
| Morphology control (e.g. spheres from the same chemistry) | Separates shape from composition and surface chemistry |

## 3. Instrument and analysis controls (lab-specific, LabRaman)

- Measure all compared spots with locked acquisition settings or normalize by integration time
  (automatic integration changes exposure between scans).
- Subtract a same-paper reference spectrum before ranking; paper bands (e.g. a carbonate filler
  band near 1095 cm⁻¹ and cellulose near 1375–1380 cm⁻¹ on this lab's papers) otherwise dominate.
- Do not compare spots across different paper types without matched controls on each paper;
  fluorescence backgrounds differ strongly between papers.

## 4. Positive controls

A known SERS-active substrate or a previously characterized nanoparticle batch confirms that
the measurement can detect enhancement on the day; a failed positive control invalidates a
negative result.

## 5. Placement

Give controls their own dedicated positions, distributed across the substrate (not all at one
edge) so position effects do not masquerade as control differences.
