---
name: contamination-management
title: Contamination Management — Tips, Stocks, Vessels and Water
domain: scientific_library
category: laboratory_automation
description: >-
  Preventing cross-contamination and carryover: when tips may be reused, why a tip that
  touched a reaction or reductant never re-enters a stock, shared tips above liquid,
  per-sample tips, vessels, water quality, blanks.
keywords: [contamination, cross-contamination, carryover, tip reuse, new tip, same tip, tip policy, shared tip, stock contamination, clean glassware, water quality, blank]
use_when:
  - Deciding when tips can be reused or must be changed
  - Protecting stocks and samples through operation order
  - Suspecting contamination
related_skills: [pipette-volume-management, robotic-synthesis-adaptation, resource-planning, experimental-controls, nanostar-troubleshooting]
references: [Deriu2025, Deriu2022, LabConfig]
validation_status: established_principles
---

# Contamination management

## 1. Tip rules

| Situation | Tip rule | Why |
|---|---|---|
| Same clean reagent dispensed **above** the liquid into several clean vessels | One tip per reagent may serve all of them | No contact with the destination |
| Dispensing **into** liquid, or touching a vessel's contents | Tip is contaminated by that vessel | Liquid wicks onto the tip |
| Mixing a vessel | Use a tip dedicated to that vessel; discard after | Mixing guarantees contact |
| A trigger reagent (e.g. reducing agent) delivered and then mixed | Fresh, reaction-specific tip; same tip for the mix; then discard | Protects the trigger stock and the next reaction |
| A tip that has touched a reaction or the reducing agent | **Never** returns to a precursor or reagent stock | Reductant in a gold or silver stock reduces it in the vial and ruins every later reaction |
| Different samples, dilution sources or print sources | Separate tip per source | Carryover changes concentrations and sample identity |
| Returning tips to the rack | A returned tip is still used; it does not create new capacity | Avoid reuse by mistake |

Order operations so clean reagents go into empty or clean vessels first (water, then
precursors) and contaminating operations (mixing, trigger addition) come last for each vessel.

## 2. Stock protection

- Withdraw from stocks only with clean tips. Treat any doubt as contamination.
- Visual warning signs: a gold stock that darkens, turns pink/purple or shows particles has
  been reduced; a silver stock that greys or clouds has photoreduced or precipitated (AgCl).
- Keep caps or covers on sources when the configuration allows; minimize open time for
  ascorbic acid.

## 3. Vessels and water

- Use clean, particle-free vessels; residual metal particles act as seeds and change size and
  shape. The references cleaned glassware with aqua regia and used HPLC-grade/ultrapure water
  (Deriu2025, Deriu2022); follow the laboratory's chemical-safety rules for any cleaning.
- Single-use polypropylene tubes avoid cleaning residues but are a different surface from the
  literature's glass vials (unvalidated for this chemistry).
- Water of unknown quality is a variable: halides and metal ions alter nucleation.

## 4. Splashes, drips and aerosols

- Dispense slowly enough to avoid splashing; touch-off or blow-out settings are lab-owned.
- Air gaps reduce drips during moves over other vessels.
- Plan tip paths that avoid passing over open reagent stocks with a contaminated tip.

## 5. Detecting contamination

- **Reagent blank**: precursors and solvent without the trigger — should stay unchanged.
- **Solvent blank**: water handled through the same path — should be particle-free and give no
  Raman reporter signal.
- **Carryover check**: process a blank immediately after a concentrated sample with the same
  tip policy.
See `experimental-controls` for control design.
