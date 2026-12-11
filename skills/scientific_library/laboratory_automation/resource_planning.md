---
name: resource-planning
title: Resource Planning — Reagents, Vessels, Tips, Positions and Time
domain: scientific_library
category: laboratory_automation
description: >-
  Budgeting reagents (with dead volume), vessels, plate wells, paper positions, tips and
  run time before simulation, and options when a design exceeds a resource.
keywords: [resources, budget, consumption, tip count, tip rack, capacity, tubes, wells, paper positions, run time, inventory, too many samples, feasibility]
use_when:
  - Checking an experiment fits reagents, vessels, tips, positions and time
  - Calculating how much of each solution is needed
  - Reducing or splitting a design that is too large
related_skills: [pipette-volume-management, contamination-management, time-sensitive-reactions, factorial-experimental-design, working-stock-preparation]
references: [LabConfig]
validation_status: established_principles
---

# Resource planning

Plan resources from the explicit design (every reaction, dilution and deposition listed),
before generating a protocol.

## 1. Reagents

For each source: required = Σ (all withdrawals by all stages) + dead volume + margin.
- Withdrawals include every chunk of a split transfer, every dilution, every printing layer at
  every position, and every replicate.
- Dead volume depends on vessel and aspirate height (`pipette-volume-management` §4). In the
  configured 20 mL vials ≈2.6 mL is reserved per vial, so small demands are dominated by dead
  volume — prepare working stocks accordingly.
- Products are sources too: a synthesis tube must hold all downstream withdrawals plus its
  dead volume (e.g. 100 µL configured for 1.5 mL tubes).

## 2. Vessels, wells and positions

- Reaction vessels: count reactions (conditions × independent replicates + controls) against
  the positions available (24 in the configured aluminum block).
- Plate wells: count every dilution, intermediate and blank; check each well's total against
  the maximum fill.
- Paper positions: count every deposited spot including controls and replicates; keep test
  spots and controls on dedicated, non-overlapping positions; leave spacing if spots spread.
- Already-used positions (from earlier runs) are not available unless replaced.

## 3. Tips

Count unique tips under the contamination rules (`contamination-management`). A general
formula for one synthesis per vessel, with shared reagents dispensed above the liquid:

  tips_synthesis = (number of shared reagent tips) + n × (tips per reaction that contact liquid)

e.g. one tip each for water and precursor dispensing, plus one premix tip and one
trigger-and-mix tip per reaction → 2n + (number of shared reagents). Then add tips for
dilutions (per source and destination group) and printing (per source). Compare with the
tips available (96 per 20 µL rack) minus tips already used. If the count exceeds capacity,
do not silently reuse tips — reduce the design, split into runs, or request more racks.

## 4. Time

Estimate run time from transfers, mixing, moves, tip changes and programmed delays
(`time-sensitive-reactions` §2). Long runs age products and reagents unevenly; check whether
that matters for the design.

## 5. When the design does not fit

| Exceeded resource | Options (state the trade-off) |
|---|---|
| Reagent | Prepare more; reduce reaction or deposition volume; fewer replicates |
| Vessels/positions | Fewer conditions; fractional design; split into blocks with a shared reference condition |
| Tips | Fewer contact operations (more dispensing above liquid where safe); split runs; more racks |
| Time | Split into runs (blocked design); shorten non-critical delays |
Never meet a resource limit by violating a scientific constraint (rounding volumes, sharing tips
across samples, skipping controls) without telling the scientist.

## 6. Simulation inventory versus physical inventory

Virtual inventories in a simulation configuration are planning inputs, not measured volumes.
Before any physical run, the operator must confirm actual volumes, tips and positions.
