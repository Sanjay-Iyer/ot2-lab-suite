---
name: working-stock-preparation
title: Preparing Stock and Working Solutions
domain: scientific_library
category: nanoparticle_synthesis
description: >-
  Preparing primary stocks from solids and diluted working stocks: mass and dilution
  calculations, choosing a working concentration, volume to prepare including dead volume,
  on- vs off-deck preparation, freshness, light, labels.
keywords: [stock solution, working stock, intermediate dilution, weigh, molar mass, dilute stock, fresh, storage, light sensitive, dead volume, how much to prepare, label]
use_when:
  - A reagent must be diluted so its transfer fits the pipette range
  - Planning how much of each solution to prepare and when
related_skills: [reaction-scaling, pipette-volume-management, resource-planning, reagent-functions, contamination-management]
references: [Deriu2025, Deriu2022, LabConfig]
validation_status: established_principles
---

# Stock and working-solution preparation

## 1. Definitions

- **Primary stock**: made from the solid reagent at a convenient, accurately known
  concentration (the literature stocks: 10 mM HAuCl4, 10 mM AgNO3, 100 mM ascorbic acid).
- **Working stock**: a dilution of a primary stock chosen so that the transfer volume in the
  reaction is within the pipette range (`reaction-scaling` §4). It carries water into the
  reaction, which is subtracted from the balancing water.
- An intermediate stock's concentration must be **known and recorded**; it becomes the
  C_stock used in every later calculation.

## 2. From solid

mass (mg) = C (mM) × V (mL) × MW (g/mol) / 1000

| Reagent | Formula | MW (g/mol) | Example: 10 mL at 10 mM |
|---|---|---|---|
| Tetrachloroauric(III) acid trihydrate | HAuCl4·3H2O | 393.83 | 39.38 mg |
| Silver nitrate | AgNO3 | 169.87 | 16.99 mg |
| L-Ascorbic acid | C6H8O6 | 176.12 | 17.61 mg (100 mM in 10 mL: 176.1 mg) |
| Trisodium citrate dihydrate | Na3C6H5O7·2H2O | 294.10 | 29.41 mg |

Use the molar mass of the form actually weighed (hydrate versus anhydrous). HAuCl4 is
hygroscopic, so mass-based concentrations can be slightly high in water content; for
critical work verify concentration independently. Use volumetric glassware; the references
cleaned flasks with aqua regia and used HPLC-grade or ultrapure water (Deriu2025, Deriu2022)
— follow the laboratory's chemical-safety procedures for any such cleaning.

## 3. From a primary stock

V_stock = C_working × V_working / C_stock;  V_water = V_working − V_stock.
Example: 2.0 mL of 1.0 mM AgNO3 from 10 mM → 0.20 mL stock + 1.80 mL water.

## 4. How much to prepare

V_prepare ≥ (number of uses × volume per use) + source dead volume + margin.

- Source dead volume depends on the vessel and aspirate height, not only on volume. In the
  8 × 20 mL vial rack used in this repository's configurations, the vial bore is 28 mm, so
  500 µL is only ≈0.8 mm deep; a 4 mm aspirate height needs ≈2.5 mL in the vial, and the
  configurations reserve 2.6 mL per vial (LabConfig). Check the dead volume in the active
  configuration.
- A 96-well plate well (≈6.9 mm bore) holds ≈2.6 mm of liquid per 100 µL; small on-deck
  preparations are feasible there but the configured plate dead volume and maximum fill apply.
- Prepare one batch of each working stock for all reactions that will be compared, so stock
  preparation error is common to all of them rather than a hidden variable.

## 5. Off-deck versus on-deck preparation

| | Off-deck (manual, volumetric) | On-deck (pipette into a plate well or tube) |
|---|---|---|
| Accuracy | Best for mL volumes | Limited by small-volume pipetting; many transfers for large volumes |
| Cost | Operator time | Tips, robot time, deck positions |
| Traceability | Must be recorded by the operator | Recorded in the protocol |
| Use when | Primary stocks and large working stocks | Small, experiment-specific intermediates (e.g. 250 µL of 1 mM from 10 mM: 25 µL + 225 µL water) |

An on-deck intermediate must be prepared and mixed before anything withdraws from it, and
must hold all downstream withdrawals plus its dead volume.

## 6. Freshness, storage and light

| Reagent | Practice | Basis |
|---|---|---|
| Ascorbic acid | Prepare the same day, just before use; keep covered | Oxidizes in air/light — **[Principle]**, no time limit stated in the references |
| AgNO3 | Store dark (amber or foil-wrapped); avoid chloride contamination | Light-sensitive; AgCl formation |
| HAuCl4 | Store dark; avoid metal spatulas | Light-sensitive, corrosive |
| Reaction vessels | The literature wrapped vials in foil | Deriu2025, Deriu2022 |

Record for each solution: identity, concentration, solvent, preparer, preparation date and
time, source lot, and parent stock for working stocks. A working stock prepared on a
different day is a different reagent batch — keep it constant within a comparison.

## 7. Common errors

- Using the primary-stock concentration in calculations after switching to a working stock.
- Forgetting the working stock's water in the balancing-water calculation.
- Preparing exactly the consumed volume and running dry because of dead volume.
- Using a stale ascorbic acid solution (spheres or incomplete reduction).
- Preparing the dilution in the wrong vessel position — every source position must match the
  plan.
