---
name: factorial-experimental-design
title: Factorial and Screening Experimental Design
domain: scientific_library
category: experimental_design
description: >-
  Designing informative experiments: independent, dependent and controlled variables,
  factorial and OFAT designs, interactions, confounding, randomization, blocking,
  constrained designs, separating dilution, amount and layer effects.
keywords: [experimental design, DOE, factorial, fractional factorial, OFAT, screening, factor, level, independent variable, response, interaction, confounding, randomization, blocking]
use_when:
  - Designing conditions to learn how variables affect a result
  - Checking a matrix can separate the effects of interest
  - Fitting a design to limited resources
related_skills: [experimental-controls, replicates-and-reproducibility, nanostar-parameter-optimization, resource-planning, nanoparticle-deposition]
references: [Langer2020]
validation_status: established_principles
---

# Factorial experimental design

## 1. Executable versus informative

An *executable* experiment runs without errors. An *informative* experiment can distinguish
the hypotheses it is meant to test: each effect of interest is varied independently of the
others, everything else is held constant or randomized, controls show what the signal would be
without the factor, and replication shows whether differences exceed noise. Check both.

## 2. Variables

- **Independent variables (factors)**: what you deliberately change, each at chosen
  **levels** (e.g. Ag:Au ratio at 3 levels).
- **Dependent variables (responses)**: what you measure (LSPR λmax, TEM branch length,
  SERS band intensity, spot-to-spot CV).
- **Controlled variables**: held constant (volume, stocks, timing, temperature, substrate lot,
  acquisition settings).
- **Nuisance variables**: vary but are not of interest (run order, product age, paper position,
  day). Randomize or block them.
- **Confounding**: two variables change together, so their effects cannot be separated
  (e.g. every high-silver sample made first and printed oldest).

## 3. Designs

| Design | Runs | Strength | Weakness |
|---|---|---|---|
| One-factor-at-a-time (OFAT) | Σ levels around a baseline | Simple; good first screen near a reference | Misses interactions; baseline-dependent |
| Full factorial | Π levels (e.g. 3 × 3 = 9) | Estimates all main effects and interactions | Grows quickly |
| Fractional factorial | Subset of a 2-level factorial | Screens many factors cheaply | Some effects aliased with interactions |
| Center/anchor points | Reference condition repeated | Detects curvature and drift; links blocks | Costs replicates |

An **interaction** exists when the effect of one factor depends on another's level (e.g. silver
matters more at high reducing-agent ratio). Only designs that combine levels can detect it.

## 4. Randomization and blocking

- Randomize the order of syntheses and depositions so time-dependent drifts (reagent aging,
  temperature, product age) do not line up with a factor.
- When something cannot be randomized (separate days, stock batches, paper sheets, runs),
  **block**: put a complete set (or a balanced subset plus a common reference condition) in
  each block, and analyse block as a factor.
- Spatial placement on plates/paper is also a nuisance variable (edge drying, handling order).

## 5. Separating deposition-related factors (SERS on paper)

Five factors are easily confounded:

| Factor | What it changes |
|---|---|
| Nanoparticle composition / morphology | Enhancement per particle |
| Nanoparticle dilution | Particle concentration in each drop |
| Deposited amount | Particles per spot = concentration × drop volume × number of drops/layers |
| Reporter concentration | Molecules available per spot |
| Number of printed layers | Amount, and also spot structure (re-wetting, redistribution, drying history) |

Design consequences:
- Varying dilution alone also varies deposited amount. To separate "concentration in the drop"
  from "amount deposited", include combinations with **equal deposited amount** reached in
  different ways (e.g. a 2× more dilute suspension printed in twice the layers vs. the
  undiluted suspension once). If the responses match, amount dominates; if not, drop
  concentration or layering matters.
- Compare morphologies at equal particle amount (or equal metal amount / equal extinction at
  the laser wavelength), stating which normalization was used.
- Vary reporter concentration at fixed substrate to obtain a response curve, and include
  reporter-only spots at each reporter concentration (`experimental-controls`).
- Different reporter concentrations are different conditions, not replicates.

## 6. Resource-constrained design

1. Rank questions; drop factors that do not serve the main question.
2. Prefer fewer factors with replication over many factors without it.
3. Use 2 levels to screen, more levels only for factors that matter.
4. Use fractional designs or blocks with shared reference conditions when capacity is short.
5. Check tubes, tips, wells, positions and time (`resource-planning`) before finalizing.

## 7. Design checklist

- [ ] Question and hypotheses written down.
- [ ] Factors, levels, responses and controlled variables listed.
- [ ] No unintended confounding (order, age, position, block).
- [ ] Controls and replicates included.
- [ ] Analysis planned (what comparison answers the question).
- [ ] Fits resources; deviations from the ideal design stated.
