---
name: reaction-scaling
title: Reaction Scaling and Concentration Calculations
domain: scientific_library
category: nanoparticle_synthesis
description: >-
  Translating a recipe to a new volume or new stocks while preserving chemistry: moles,
  stock-to-final concentration, balancing water, unit conversion, mass balance, serial vs
  independent dilution, sub-minimum volumes. Worked examples.
keywords: [scale, scale down, scale up, different volume, total volume, final concentration, molarity, moles, stoichiometry, C1V1, balancing water, rounding, below pipette minimum, ratio]
use_when:
  - Making a reaction at a different total volume or with different stocks
  - Converting between stock, volume, moles and final concentration
  - A computed volume is below the minimum or above one transfer
related_skills: [working-stock-preparation, pipette-volume-management, nanostar-synthesis-sop, resource-planning, nanostar-parameter-optimization]
references: [Deriu2025, OpentronsP20]
validation_status: established_principles
---

# Reaction scaling and concentration calculations

The chemistry is defined by **final concentrations and molar ratios**, not by the volumes in a
recipe. Scale by recomputing volumes from target concentrations; never by editing volumes
independently.

## 1. Core equations

| Quantity | Equation | Units that work together |
|---|---|---|
| Molar quantity | n = C × V | mM × µL = nmol; µM × µL = pmol; M × L = mol |
| Final concentration of an addition | C_final = C_stock × V_add / V_total | |
| Volume to add | V_add = C_final × V_total / C_stock | |
| Dilution (same solute) | C₁ V₁ = C₂ V₂ | |
| Balancing solvent | V_solvent = V_total − Σ V_reagents (all non-solvent additions, including the diluent already inside working stocks) | |
| Molar ratio | r = n_A / n_B = (C_A,final / C_B,final) | unit-free |
| Concentration-preserving scale factor | s = V_total,new / V_total,ref; every V_add,new = s × V_add,ref at unchanged stocks | |

Assumes volumes are additive, which is adequate for dilute aqueous solutions. Always state
units; convert before combining (1 M = 1000 mM = 10⁶ µM; 1 mL = 1000 µL).

**Mass and volume balance check** — for every reagent: C_stock × V_add = C_final × V_total,
and Σ V_add + V_solvent = V_total exactly. Re-derive all ratios from the final numbers.

## 2. Procedure for a new reaction volume

1. From the reference recipe compute each reagent's final concentration (and the ratios).
2. Choose V_total,new. Check it against the vessel's capacity and dead volume, the volumes
   needed downstream, and mixing (smaller volumes make a fixed pipette mix volume a larger
   fraction of the reaction).
3. Compute V_add = C_final × V_total,new / C_stock for each reagent at the available stock.
4. Check each V_add against the transfer limits (`pipette-volume-management`):
   minimum ≤ V_add, and for single-dispense reagents (e.g. a reducing-agent bolus)
   V_add ≤ the single-transfer capacity (pipette maximum minus any air gap).
5. If a volume is out of range, change the **stock concentration** (prepare a working stock;
   §4), not the volume. Recompute.
6. Compute V_solvent last. Confirm V_solvent ≥ 0.
7. Run the balance check (§1) and confirm the ratios equal the reference ratios.

## 3. Why rounding a volume up is not acceptable

Raising a volume changes the moles delivered while the other reagents stay fixed, so the
molar ratios — which control morphology in nanostar synthesis — change.

Example (reference seedless nanostar recipe scaled to 500 µL, literature stocks): silver
needs 0.958 µL of 10 mM AgNO3 and ascorbic acid 2.874 µL of 100 mM. Rounding both up to a
4 µL minimum gives:
- silver: 80 µM instead of 19.16 µM (+318 %), Au:Ag falls from 18:1 to 4.3:1;
- ascorbic acid:Au rises from 1.67 to 2.32 (+39 %).
That is a different experiment, not the reference at 500 µL. The same applies to rounding
down, to silently splitting a single-bolus addition, and to "close enough" substitutions of
stock concentration. Small rounding to the pipette's command resolution (e.g. 9.58 → 9.6 µL,
+0.2 %) is acceptable if stated.

## 4. Choosing a working-stock concentration

For a reagent with fixed C_final and V_total, the stock concentration C_ws must put V_add
inside the allowed window:

  C_final × V_total / V_max ≤ C_ws ≤ C_final × V_total / V_min

(V_max = single-transfer capacity if the addition must be one dispense; otherwise any
volume may be split into valid chunks.) Within the window prefer:
- larger volumes (P20 accuracy ≈ ±15 % at 1 µL, ±2 % at 10 µL, ±1.5 % at 20 µL; OpentronsP20);
- a simple dilution factor from an existing stock (2×, 5×, 10×) so preparation is accurate;
- for a single bolus, a volume comfortably below V_max.
Then recompute V_solvent: a working stock carries its own water, so the balancing water drops.
See `working-stock-preparation` for preparing it.

## 5. Worked examples

**Example 1 — generic scaling.** A recipe adds 50 µL of 20 mM reagent X to make 1.00 mL.
C_final = 20 mM × 50 / 1000 = 1.0 mM. At 400 µL: V_add = 1.0 × 400 / 20 = 20 µL.

**Example 2 — reference nanostar recipe at 500 µL with a 4–20 µL P20 window.**
Reference finals (1044 µL batch): Au 0.3448 mM, Ag 19.16 µM, ascorbic acid 0.5747 mM.
- Gold, 10 mM stock: 0.3448 × 500 / 10 = 17.24 µL ✓.
- Silver: 10 mM needs 0.958 µL ✗ → window 0.479–2.39 mM; a 1.0 mM working stock (10×
  dilution) gives 9.58 µL ✓.
- Ascorbic acid (single bolus): 100 mM needs 2.87 µL ✗; window 14.4–71.8 mM; 10 mM would need
  28.7 µL ✗ (two dispenses); 20 mM (5× dilution) gives 14.37 µL ✓.
- Water: 500 − 17.24 − 9.58 − 14.37 = 458.81 µL (split into valid chunks).
- Check: Au:Ag = 172.4 nmol : 9.58 nmol = 18:1; ascorbic acid:Au = 287.4 : 172.4 = 1.67 ✓.
- Note the consequences: one 15 µL mix stroke is 3 % of 500 µL (weaker mixing than in a
  smaller reaction), and 459 µL of water costs ≥23 transfers.

A total volume that is a simple fraction of the reference batch (e.g. ÷4) gives round
volumes; the SOP's 261 µL adaptation uses that choice.

## 6. Independent versus serial dilution (for series of concentrations)

- **Independent**: each level is made directly from the stock (or one intermediate).
  Errors are independent; a mistake affects one level. Large factors may need volumes below
  the minimum → use one intermediate of known concentration.
- **Serial**: each level is made from the previous one. Uses less stock and reaches large
  factors with valid volumes, but relative errors compound down the series and a mistake
  propagates to every later level. The source of each level must be prepared and mixed
  before it is withdrawn.
- For dilution factor f and preparation volume V_prep: V_source = V_prep / f,
  V_diluent = V_prep − V_source; resulting concentration = C_source / f.
- Account for withdrawals: a level used as a source must still hold enough for its own uses
  plus its dead volume.

## 7. Do not precompute

Compute volumes for each new request from the target concentrations, available stocks and
the active instrument limits. Report the equations used and the check results with units.
