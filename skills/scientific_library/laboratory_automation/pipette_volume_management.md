---
name: pipette-volume-management
title: Pipette Volume Limits, Transfer Splitting and Liquid Availability
domain: scientific_library
category: laboratory_automation
description: >-
  Valid pipette transfers: configured minimum and maximum, capacity lost to air gaps,
  balanced splitting, single-dispense additions, small-volume accuracy, sub-minimum
  options, source depth, dead volume, vessel capacity, push-out.
keywords: [pipette minimum, too small volume, pipette maximum, capacity, P20, split transfer, single dispense, air gap, accuracy, dead volume, aspirate height, overfill, blow out]
use_when:
  - A volume is very small, very large or near a pipette limit
  - Splitting a transfer or deciding whether it may be split
  - Checking reachable source liquid and destination capacity
related_skills: [reaction-scaling, working-stock-preparation, robotic-synthesis-adaptation, resource-planning, contamination-management]
references: [OpentronsP20, LabConfig]
validation_status: established_principles
---

# Pipette volume management

## 1. Limits

- **Minimum** (V_min): the smallest liquid volume the laboratory allows per transfer. Use the
  configured value, which may be stricter than the hardware's nominal minimum (P20 nominal 1 µL;
  some configurations here use 4 µL).
- **Single-transfer liquid capacity**: V_cap = pipette maximum − air gap (for a P20 with a
  1 µL air gap: 19 µL; with no air gap: 20 µL).
- **Accuracy** degrades at small volumes (P20 GEN2 single-channel, manufacturer, water):
  ±15 % at 1 µL, ±2 % at 10 µL, ±1.5 % at 20 µL; precision ±5 %, ±1 %, ±0.8 % (OpentronsP20).
  Real reagents, slow flow rates and partially filled tips can be worse. Prefer transfers in
  the upper part of the range for reagents that control stoichiometry.

## 2. Splitting large transfers

For V > V_cap: number of chunks k = ceil(V / V_cap); use **balanced** chunks V/k so no chunk is
tiny (e.g. 232 µL with V_cap 20 → 12 × 19.33 µL, not 11 × 20 + 12). Every chunk must be
≥ V_min. Splitting is fine for solvent and for additions whose rate does not matter.

**Never split** an addition the method requires to be delivered at once (e.g. a reducing-agent
bolus). If it exceeds V_cap, increase its working-stock concentration so it fits
(`reaction-scaling` §4).

## 3. Below the minimum

Options, in order of preference:
1. A working stock at lower concentration so the volume rises into range (preserves the
   chemistry; `working-stock-preparation`).
2. A larger reaction volume (all volumes scale up together).
3. A pre-made master mix containing that reagent at a higher volume (only if premixing it with
   the other components is chemically acceptable for the method).
Never round the volume up, never silently drop the reagent, and never use a different stock
concentration without recalculating everything.

## 4. Source availability

- Reachable volume = volume in the source − dead volume. Dead volume depends on the vessel
  geometry and the aspirate height: the liquid depth (volume / cross-sectional area) must
  exceed the aspirate height. A 28 mm-bore 20 mL vial holds ≈0.8 mm per 500 µL; a 96-well
  well (≈6.9 mm bore) holds ≈2.6 mm per 100 µL.
- Required source volume = Σ withdrawals (including every printing layer and later dilutions)
  + dead volume. Check each source before simulation.

## 5. Destination capacity

Total liquid ≤ the configured maximum fill (or vessel capacity) — remember additions
from all stages and mixing headroom. A 1.5 mL tube with a configured 1000 µL capacity and 100 µL
dead volume leaves at most 900 µL withdrawable after synthesis.

## 6. Complete delivery

- Small dispenses can leave liquid in the tip. Push-out and blow-out settings (lab-owned) clear
  it; a plain dispense on a P20 may not (P20 default push-out is 0 in this repository's
  experience). Keep these settings unchanged unless asked; note them when small-volume accuracy
  matters.
- Air gaps protect against drips during moves but reduce capacity and add air to the
  dispense; the synthesis configurations use no air gap so the full 20 µL is available.

## 7. Checklist for each transfer

- [ ] V_min ≤ each chunk ≤ V_cap.
- [ ] Single-dispense additions fit in one transfer.
- [ ] Source depth > aspirate height after all prior withdrawals; dead volume respected.
- [ ] Destination total ≤ maximum fill.
- [ ] Tip use follows the contamination rules.
