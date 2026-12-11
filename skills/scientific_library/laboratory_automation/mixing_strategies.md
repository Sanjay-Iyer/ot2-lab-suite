---
name: mixing-strategies
title: Mixing Strategies — Vortex, Stirring, Shaking and Pipette Mixing
domain: scientific_library
category: laboratory_automation
description: >-
  Vortexing, stirring, orbital shaking and pipette mixing compared; why pipette cycles are
  not equivalent to a vortex time; choosing mix volume, cycles, height and timing on a P20;
  validating robotic mixing against the manual method.
keywords: [mixing, vortex, stirring, shaking, pipette mixing, mix cycles, mix volume, homogenize, premix, mixing efficiency, equivalent, gradient]
use_when:
  - Translating a vortex or stirring step into robot operations
  - Choosing pipette mix settings
  - Explaining why robotic mixing may change the result
related_skills: [robotic-synthesis-adaptation, time-sensitive-reactions, nanostar-synthesis-sop, nanostar-parameter-optimization, contamination-management]
references: [Deriu2025, Yuan2012, Phiri2019, LabConfig]
validation_status: proposed_robotic_adaptation
---

# Mixing strategies

## 1. Methods compared

| Method | How it mixes | Typical character | Available on this deck? |
|---|---|---|---|
| Vortex | Rapid orbital motion of the whole vessel creates a vortex through the full volume | Intense, whole-volume, seconds (literature: 10 s premix, 20 s after reduction) | No |
| Magnetic stirring | Spinning bar drives continuous circulation | Continuous during additions (Yuan2012: 700 rpm; Phiri2019: "mild") | No |
| Orbital shaking | Plate/tube moved on an orbit | Gentler; depends on fill and speed; needs a shaker module | Not in the current configurations |
| Pipette mixing | Repeated aspirate/dispense of part of the liquid | Local jet; each cycle moves V_mix/V_total of the volume; speed limited by flow rate | Yes |

## 2. Why pipette cycles ≠ vortex seconds

- **Volume fraction.** A 15 µL stroke moves ≈6 % of 261 µL, ≈3 % of 500 µL, and 1.5 % of
  1 mL per cycle. A vortex moves the entire volume continuously.
- **Intensity.** At 3 µL/s (configured flow rate) liquid leaves a 20 µL tip slowly; the jet
  produces limited turbulence. A vortex produces strong shear everywhere.
- **Timing.** One 15 µL cycle takes ≈10 s at 3 µL/s; ten cycles ≈100 s. The reaction may
  finish nucleating within seconds (`nanostar-formation-mechanism` §1), long before mixing ends.
- **Geometry.** Mixing position (height in the tube), tube shape and fill height determine
  whether the whole column circulates.
There is no validated conversion between cycles and vortex time. Report pipette mixing as
"N cycles of V µL at Q µL/s" and never as "equivalent to X s vortexing".

## 3. Practical rules for pipette mixing (proposed)

- **Mix volume**: large relative to the reaction but leaving headroom in the tip (e.g. ≈75 % of
  pipette capacity: ≈15 µL on a P20), never more than the liquid available above the tip.
- **Reaction volume**: smaller reactions make the same mix volume a larger fraction — one reason
  to scale reactions down (balanced against dead volume and downstream needs).
- **Height**: aspirate near the bottom and dispense slightly higher (or vice versa) to circulate
  the column; avoid aspirating air (bubbles, foam) and splashing onto walls.
- **Timing**: start immediately after a trigger with the same tip that delivered it; the
  premix before a trigger should end immediately before the trigger.
- **Cycles**: enough to homogenize — validate rather than assume. Keep identical across all
  compared reactions.
- **Tips**: mixing contaminates the tip; use a vessel-specific tip and never return it to a
  stock (`contamination-management`).

## 4. Validating a robotic mixing step

1. Same stocks, same day: synthesize the reference condition manually with the published
   vortex steps and robotically with the proposed pipette mixing.
2. Compare UV-vis λmax and band width, replicate-to-replicate spread, and TEM shape yield.
3. Optionally vary cycles or mix volume to see whether the outcome is still changing (if more
   mixing changes the product, mixing is limiting).
4. A dye homogeneity test (e.g. add a small volume of coloured dye, mix, read absorbance at
   several heights) checks physical mixing but not chemistry.
Until such data exist, label the mixing step a proposed adaptation.

## 5. Mixing in other stages

- Dilutions: mix after adding the stock so the drawn aliquot has the intended concentration;
  single-component wells (pure solvent blanks) need no mixing.
- Colloids before printing or sampling: particles can settle or aggregate; gently remix before
  withdrawal, consistently for all samples.
