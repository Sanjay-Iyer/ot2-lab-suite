---
name: time-sensitive-reactions
title: Scheduling Time-Sensitive Reactions on a Single-Pipette Robot
domain: scientific_library
category: laboratory_automation
description: >-
  Scheduling reactions that depend on what happens seconds or minutes after a trigger:
  schedule relative to the trigger, estimate elapsed time from transfers, mixing and moves,
  delay vs elapsed time, sequential vs batch processing.
keywords: [timing, scheduling, elapsed time, delay, sequential, batch, simultaneous, many samples at once, throughput, staggered, trigger, run time, duration estimate]
use_when:
  - Planning many reactions that each start with a trigger reagent
  - Asked whether several reactions can be started together
  - Estimating how long robot steps take
related_skills: [reagent-order-and-timing, mixing-strategies, robotic-synthesis-adaptation, resource-planning, replicates-and-reproducibility]
references: [LabConfig, Deriu2025, Yuan2012]
validation_status: established_principles
---

# Time-sensitive reactions

## 1. Principles

1. **Find the trigger** — the operation after which the reaction proceeds on its own
   (`reagent-order-and-timing` §1). Everything before it is staging; everything after it is
   time-critical.
2. **Schedule relative to the trigger.** Write each later event as "t seconds after the
   trigger", not as a position in a command list.
3. **No uncontrolled gap after a trigger.** The operation immediately following the trigger
   should be the one the method requires (usually mixing), with no tip change, move to another
   vessel, or unrelated step in between.
4. **Equal histories.** Every reaction that will be compared should experience the same
   intervals. If an interval cannot be made short, make it equal and record it.
5. **One pipette = one thing at a time.** A single-channel pipette cannot mix tube 2 while
   mixing tube 1. Reactions that need attention right after initiation must be initiated one
   at a time.

## 2. Programmed delay versus elapsed time

A programmed delay (e.g. "wait 20 s") adds 20 s on top of the time the surrounding commands
take. The elapsed time between two chemical events is the sum of every operation between
them:

  t_elapsed ≈ Σ (aspirate V/Q_asp + dispense V/Q_disp + mix cycles × V_mix × (1/Q_asp + 1/Q_disp)
              + moves + tip pick-up/drop + blow-out/touch-tip + programmed delays)

With this repository's configured 3 µL/s flow rates (LabConfig):
- one 15 µL dispense ≈5 s; one 15 µL mix cycle ≈10 s of plunger motion;
- 10 mix cycles of 15 µL ≈100 s — five times a 20 s vortex, and not equivalent to it;
- moves and tip changes add seconds each (measure on the instrument; the simulator does not
  give reliable durations).
Report commanded operations and an elapsed-time estimate; do not present a delay value as the
reaction time.

## 3. Sequential versus batch processing

| Pattern | When it is appropriate |
|---|---|
| **Batch** a step across all vessels | Steps before the trigger whose waiting does not change chemistry (solvent, stable precursors); post-reaction steps that are slow compared with the batch duration (e.g. drying, long incubations) |
| **Sequential** (complete one reaction's critical block before the next) | Trigger → immediate mix → hold; any step whose timing relative to the trigger matters |
| **Staggered** | Start reaction k at t₀ + k·Δ so that each reaction's later steps (e.g. sampling at 10 min) fall at the same relative time; requires Δ ≥ the duration of each reaction's critical block |

"Can many reactions be started at once?" — with one pipette, only if the method tolerates the
unmixed time this creates. For trigger-then-immediately-mix chemistries (such as the reference
nanostar synthesis), initiate them one at a time; batch only the pre-trigger steps.

## 4. Consequences of batch size

- Total time grows with the number of reactions; products made first are older when later
  steps begin. Product age becomes confounded with order unless order is randomized or blocked
  (`replicates-and-reproducibility`).
- Reagents that degrade (e.g. ascorbic acid in solution) are older for later reactions.
- Make all compared reactions in one run with common stocks when possible; if the batch is too
  long, block by run and include a reference condition in each block.

## 5. Planning checklist

- [ ] Trigger identified for each reaction.
- [ ] Operation after each trigger is the required one, with the same tip, no intervening step.
- [ ] Pre-trigger steps batched only where waiting is harmless; intervals recorded.
- [ ] Per-reaction critical blocks complete before the next trigger.
- [ ] Elapsed-time estimates for critical intervals, with flow rates and cycles shown.
- [ ] Product age at each downstream step known and balanced across conditions.
- [ ] Delays described as commanded delays, not as measured kinetics.
