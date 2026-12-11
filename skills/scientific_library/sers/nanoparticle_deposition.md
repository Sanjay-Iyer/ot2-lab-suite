---
name: nanoparticle-deposition
title: Nanoparticle Deposition — Amount, Layers, Spot Formation and Drying
domain: scientific_library
category: sers
description: >-
  Depositing colloids on paper: deposited amount (concentration x drop volume x layers),
  areal density, spreading and coffee rings, multilayer re-wetting, inter-layer vs final
  drying, liquid demand per source.
keywords: [deposition, deposited amount, drop volume, droplet, layers, multilayer, spot size, spreading, coffee ring, areal density, drying interval, liquid demand]
use_when:
  - Calculating how much material ends up in each spot
  - Choosing drop volume, layers and drying intervals
  - Budgeting source volume for printing
related_skills: [paper-substrate-preparation, factorial-experimental-design, resource-planning, pipette-volume-management, sers-troubleshooting]
references: [YuWhite2010, RestainoWhite2019, Deriu2025, LabConfig]
validation_status: established_principles
---

# Nanoparticle deposition

## 1. Deposited amount

For one spot:

  amount = C × V_drop × N_drops (N_drops = drops per layer × layers at that position)

- C may be particle concentration (e.g. nM, from extinction), metal concentration (mM gold),
  or a relative concentration (dilution factor of the stock colloid). State which.
- Example (generic): a colloid diluted 2× from a 0.05 nM stock, 4 µL per drop, 2 layers →
  0.025 nM × 8 µL = 0.2 fmol of particles (≈1.2 × 10⁸ particles) in the spot.
- **Areal density** = amount / spot area. Spot area depends on paper, volume and drying; equal
  amounts in larger spots are more dilute on the surface. Measure spot diameters when density
  matters.

## 2. Spot formation on paper (principles)

- A drop wicks radially into the fibres; final spot size depends on volume, paper porosity
  and sizing, liquid surface tension (ethanol spreads more than water) and dispense height.
- Particles are filtered by fibres and can concentrate at the drying front (coffee-ring-like
  edge enrichment), so the centre and edge of a spot differ — sample several points.
- Printed hydrophobic barriers confine spots and concentrate material (YuWhite2010).

## 3. Multilayer deposition

- More layers increase deposited amount roughly additively, but each new drop re-wets the
  spot, redistributes particles and may enlarge the spot.
- Drying interval between layers controls this: longer intervals (closer to dry) reduce
  spreading and redistribution; very short intervals behave like one larger drop.
- Inter-layer drying (between layers at a position) is distinct from the inter-stage wait
  (after all base layers, before overprinting) and from final drying (before measurement).
  Plan each explicitly; do not substitute one for another.
- When printing many positions, schedule layer passes across positions (layer 1 at all
  positions, then layer 2…) so each position's inter-layer time is similar; if drying
  intervals are programmed per position, consider the time other positions add.

## 4. Separating dilution, amount and layers

Changing dilution changes both drop concentration and amount; changing layers changes both
amount and spot structure. Include matched-amount combinations (e.g. 2× diluted × 2 layers vs
undiluted × 1 layer) to tell them apart (`factorial-experimental-design` §5).

## 5. Liquid demand per source

  required = V_drop × N_drops × positions × replicates + dead volume (+ withdrawals for other uses)

Account for every layer and replicate; a source well or tube used for printing and for
further dilutions must cover both (`resource-planning`).

## 6. Proposed OT-2 conditions

Drop volume is limited by the pipette range minus the print air gap; release geometry and
push-out/blow-out are lab-owned settings in the active configuration (LabConfig). Use a
separate tip per source. Simulation confirms positions and volumes only; spot size,
uniformity and particle retention must be observed on paper.
