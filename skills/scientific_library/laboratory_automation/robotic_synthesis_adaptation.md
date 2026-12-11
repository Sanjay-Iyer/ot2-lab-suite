---
name: robotic-synthesis-adaptation
title: Translating a Manual Synthesis into OT-2 Liquid-Handling Operations
domain: scientific_library
category: laboratory_automation
description: >-
  Converting a bench procedure into OT-2 operations: reading hardware limits from the
  active configuration, mapping manual steps to pipette steps, vessels, positions, heights,
  flow rates, delays, and labelling the result as proposed.
keywords: [robot, automation, Opentrons, OT-2, liquid handler, manual to robotic, hardware limits, P20, labware, dispense height, flow rate, protocol generation, feasibility]
use_when:
  - Turning a published or manual procedure into robot steps
  - Checking feasibility with the configured pipette and labware
  - Explaining how a robotic version differs from the published method
related_skills: [nanostar-synthesis-sop, pipette-volume-management, mixing-strategies, time-sensitive-reactions, contamination-management, resource-planning, reaction-scaling]
references: [LabConfig, OpentronsP20, Deriu2025]
validation_status: proposed_robotic_adaptation
---

# Robotic synthesis adaptation

## 1. Read the hardware from the active configuration

Never assume Opentrons capabilities; robots differ in pipettes, tips, modules and labware.
Take the limits from the instrument configuration supplied in the session. For reference,
this repository's AI-agent synthesis configurations (LabConfig, December 2026) specify:

| Item | Configured value (re-check in the session) |
|---|---|
| Pipette | P20 Single-Channel GEN2, nominal 1–20 µL |
| Configured transfer minimum | 1 µL in some configurations, a conservative 4 µL in recent synthesis configurations |
| Air gaps | Dilution ≈1 µL, printing ≈1.5 µL, synthesis 0 µL (an air gap consumes pipette capacity) |
| Flow rates | 3 µL/s aspirate and dispense (lab-owned; slower than Opentrons defaults) |
| Tips | 20 µL tips, 96 per rack |
| Reagent sources | 8 × 20 mL vials in a custom rack (28 mm bore); ≈2.6 mL reserved per vial |
| Reaction vessels | NEST 1.5 mL snap-cap tubes in a 24-position aluminum block on a Temperature Module GEN2 (configured capacity 1000 µL, dead volume 100 µL, 4–95 °C) |
| Dilution plate | 96-well, 360 µL wells (configured maximum fill ≈340 µL) |
| Print substrate | Flat paper on a 96-position (9 mm pitch) layout |

Robot-level facts (apiLevel, run path, single-nozzle rules) are in `ot2-robot-profile` of the
repository, not in this library. Lab-owned settings (heights, air gaps, flow rates, push-out,
blow-out, deck slots) are not changed unless the scientist asks; propose changes instead.

## 2. Map manual operations to robot operations

| Manual operation | Robotic equivalent | Equivalent? |
|---|---|---|
| Pipette X µL with a hand pipette | Aspirate/dispense; split if > capacity | Yes within range; accuracy differs at small volumes |
| Add a volume below the minimum | Prepare a working stock (`reaction-scaling` §4) | Concentration-preserving; adds a preparation step |
| Add "all at once" | One aspiration and one dispense; never split | Bolus speed set by the dispense flow rate (15 µL at 3 µL/s ≈5 s) |
| Vortex N s | Pipette mixing (cycles × volume) | **No** — different mixing physics (`mixing-strategies`) |
| Stir continuously | Not available on a static deck | No |
| Wait N s | Programmed delay | Delay ≠ elapsed time between events (`time-sensitive-reactions`) |
| Glass vial wrapped in foil | Polypropylene tube in an aluminum block | Different surface and light exposure |
| Room temperature | Module inactive, ambient recorded | Ambient is not controlled |
| Visual check of colour | Not available | Operator or camera only |

## 3. Procedure for adapting a method

1. Extract the verified recipe: final concentrations, order, timing, mixing, vessel,
   temperature (`nanostar-synthesis-sop`, `scientific-references`).
2. Choose a reaction volume that fits the vessel (above dead volume plus downstream needs,
   below capacity) and gives useful mixing (mix volume a meaningful fraction of the reaction).
3. Compute volumes (`reaction-scaling`); introduce working stocks where needed.
4. Check each transfer (`pipette-volume-management`): minimum, capacity minus air gap, single
   dispense requirements, source liquid depth versus aspirate height.
5. Assign tips (`contamination-management`) and positions (sources, vessels, destinations).
6. Order operations: batch only steps before the trigger; complete trigger → mix → hold per
   reaction (`time-sensitive-reactions`).
7. Estimate elapsed times and consumables (`resource-planning`).
8. Express each operation explicitly (add, mix, delay with volumes, tips and positions) in the
   plan interface the session provides; validate and simulate with the provided tools.
9. Report every deviation from the published method and label the protocol a **proposed
   robotic adaptation**.

## 4. Positions and heights (principles)

- Dispensing shared reagents **above** the liquid (no contact) allows one tip to serve
  several clean vessels; dispensing **into** liquid or mixing contaminates the tip.
- A trigger reagent should enter the bulk liquid promptly; a drop left on the wall or
  surface reacts late. If the configured dispense height is high, consider whether the
  trigger addition needs a lower, in-liquid position and the same tip for the following mix.
- Mixing near the vessel bottom moves the full liquid column; very low aspiration risks
  drawing air or touching the bottom.
- Aspirate height must be below the liquid surface: check depth (volume / cross-section),
  not just volume (`working-stock-preparation` §4).

## 5. What a successful simulation means

The simulator checks commands, labware, volumes against pipette limits and deck geometry.
It does not model chemistry, mixing quality, timing accuracy, liquid properties, evaporation
or particle formation. A simulated protocol is an executable *proposal*.
