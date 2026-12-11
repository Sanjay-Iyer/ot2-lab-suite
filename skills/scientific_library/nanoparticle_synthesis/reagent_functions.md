---
name: reagent-functions
title: Reagent Functions in Nanostar and Related Nanoparticle Syntheses
domain: scientific_library
category: nanoparticle_synthesis
description: >-
  What each reagent does (HAuCl4, AgNO3, ascorbic acid, water, stabilizers, and HCl,
  citrate, PVP, HEPES, CTAB from other methods), the effect of changing or omitting it,
  stability and interactions.
keywords: [reagent role, function, purpose, silver nitrate, gold precursor, reducing agent, shape director, stabilizer, capping agent, citrate, PVP, omit reagent, light sensitive, why is it needed]
use_when:
  - Asked why a reagent is used or what happens if it is changed or left out
  - Checking reagent stability, storage or incompatibilities
  - Comparing reagent sets between methods
related_skills: [nanostar-formation-mechanism, nanostar-synthesis-sop, synthesis-method-selection, working-stock-preparation, contamination-management]
references: [Deriu2025, Deriu2022, Yuan2012, Phiri2019, Fales2014, Xie2007, Kumar2008]
validation_status: established_principles
---

# Reagent functions

Not every reagent belongs in every method. The reference seedless method
(`nanostar-synthesis-sop`) uses **only water, HAuCl4, AgNO3 and ascorbic acid**, plus an
optional post-synthesis stabilizer. The other reagents below belong to alternative methods
and must not be added to the reference method without treating the result as a new method.

## Core reagents of the reference method

### Water (solvent)
- **Function.** Dissolves precursors; its volume sets every final concentration.
- **Quality.** The references use HPLC-grade (Deriu2025) or ultrapure water (Deriu2022) and
  aqua-regia-cleaned volumetric glassware. Trace halides, metal ions, organics or particulates
  can act as unintended nucleation sites or shape-directing adsorbates. **[Principle]**
- **If changed.** Different water volume ⇒ all concentrations change proportionally. Tap or
  deionized water of unknown quality is an uncontrolled variable.

### Chloroauric acid, HAuCl4·3H2O (gold precursor)
- **Function.** Source of Au(III) (as AuCl4⁻); the main metal of the particles. Also
  contributes chloride and acidity (it is a strong acid).
- **Concentration effects.** More gold per reaction ⇒ more metal to grow: in seeded methods,
  larger particles (Yuan2012). In seedless methods, nucleation also changes, so size and
  shape are not simply proportional. Changing gold alone also changes the Au:Ag and ascorbic
  acid:Au ratios — hold the ratios constant if the intent is to change only concentration.
- **If omitted.** No gold particles.
- **Stability.** Hygroscopic, corrosive and light-sensitive; store solid dry and dark, avoid
  contact with metal spatulas; stock solutions are kept dark. **[Principle]**

### Silver nitrate, AgNO3 (shape director; minor alloy component)
- **Function.** Directs anisotropic (branched) growth; in the reference method silver ends up
  alloyed with gold (Deriu2022). See `nanostar-formation-mechanism` §4.
- **Concentration effects.** In a seeded system, more Ag⁺ (5 → 30 µM) gave longer, sharper,
  more numerous branches and a red-shifted plasmon with a plateau near 30 µM (Yuan2012). The
  reference uses Au:Ag = 18:1 (≈19 µM Ag⁺), the ratio He2015 selected for SERS (via
  Deriu2022). Effects outside tested ranges must be measured, not assumed.
- **If omitted.** Spheres and/or rods instead of stars (Yuan2012, Phiri2019).
- **Stability and interactions.** Light-sensitive (photoreduction to Ag); store dark.
  Precipitates as AgCl with chloride: in acidified chloride systems, early Ag⁺ addition
  prevented star formation (Yuan2012). Reduction of Ag⁺ by ascorbic acid is slow at low pH
  and faster at higher pH (Fales2014 raised pH with NH4OH to deposit silver shells).
  **[Literature / Principle]**

### L-Ascorbic acid, C6H8O6 (reducing agent; reaction trigger)
- **Function.** Two-electron reductant that converts Au(III) and Ag(I) to metal; its addition
  starts nucleation and growth.
- **Concentration and rate effects.** Below the stoichiometric need (ascorbic acid:Au < 1.5)
  reduction is incomplete; in the reference chemistry two-thirds of the standard dose gave
  spheres (Deriu2022). Yuan2012 found ratios of ≈1.5–2 gave the most red-shifted stars and
  higher ratios less spiky stars. Fast, single-bolus addition is required; dropwise addition
  gave spheres (Yuan2012).
- **If omitted.** No reduction, no particles (Phiri2019).
- **Stability.** Aqueous ascorbic acid oxidizes in air (faster with light, trace metals and
  higher pH) to dehydroascorbic acid, which does not reduce gold. Prepare fresh on the day of
  use and keep covered. **[Principle; the references do not state a time limit]**
- **By-products.** Dehydroascorbic acid and its degradation products remain in the colloid
  and can adsorb on particle surfaces. **[Principle]**

## Post-synthesis stabilizers (optional in the reference method)

As-synthesized reference nanostars are sparingly capped and coagulate within hours
(ζ ≈ −20 mV, Deriu2022). Deriu2022 compared small anions added after synthesis:

| Stabilizer | Effect reported in Deriu2022 |
|---|---|
| Trisodium citrate | ζ −35 mV at the optimized concentration; shelf life <1 month; weakly chemisorbed |
| Sodium carbonate | Shelf life ≥4 months at the tested concentration (≈2 weeks under the other tested condition) |
| Sodium acetate / disodium tartrate | Stabilizing; shelf life <1 month / <2 weeks |
| Sulfate, sulfite, nitrate, 1,3-propanedisulfonate | No stabilization (propanedisulfonate accelerated coagulation) |
| CTAB (He2015 original) | Stabilizing but ≈2 orders of magnitude lower SERS than the small-anion formulations |

Too much stabilizer raises ionic strength and can itself cause coagulation (Deriu2022). Any
stabilizer competes with the Raman reporter for the surface; keep it identical across
compared samples and include it in solvent controls.

## Reagents of alternative methods (do not mix into the reference method)

| Reagent | Method(s) | Function there |
|---|---|---|
| Hydrochloric acid | Yuan2012 (seeded), Phiri2019 (seedless) | Lowers pH, slows reduction, supplies chloride; red-shifts the plasmon. Nitric acid did not substitute. |
| Trisodium citrate | Seed synthesis in Yuan2012 and Fales2014 | Reduces and caps gold seeds at boiling temperature; later a stabilizer (Deriu2022) |
| PVP (polyvinylpyrrolidone) | Phiri2019 (added last), Kumar2008 (PVP/DMF) | Polymer capping/stabilization; can also direct shape; bulky layer may reduce SERS access |
| HEPES (Good's buffer) | Xie2007 | Acts as both reductant and shape director without silver |
| CTAB | He2015 work-up, Fales2014 work-up | Cationic surfactant stabilizer; forms a bilayer that hinders analyte access |
| Ammonium hydroxide | Fales2014 silver coating | Raises pH so ascorbic acid reduces Ag⁺ onto existing stars |
| Hydroxylamine | Pure silver nanostar syntheses (GarciaLeis2013 group; not verified here) | Reducing agent for silver |

## Interactions to check when planning

- Chloride (from HAuCl4 or HCl) + Ag⁺ → AgCl precipitate risk: keep Ag⁺–to–reduction time short.
- Ascorbic acid contaminating a gold or silver stock reduces it in the vial — never return a
  tip that touched ascorbic acid or a reaction to a precursor stock (`contamination-management`).
- Stabilizers and buffers change ionic strength and pH, which change both colloidal stability
  and reporter adsorption.
