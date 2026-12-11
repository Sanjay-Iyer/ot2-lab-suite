---
name: paper-substrate-preparation
title: Paper-Based SERS Substrate Preparation Workflow
domain: scientific_library
category: sers
description: >-
  Workflow for paper SERS substrates: colloid preparation and dilution, paper choice,
  nanoparticle layers with drying, reporter overprinting, final drying, Raman measurement;
  why deposition order matters; literature vs proposed OT-2 steps.
keywords: [paper, paper substrate, paper-based SERS, cellulose, filter paper, substrate preparation, printing, spot, overprint, drying, multilayer, deposition order, SERS substrate fabrication]
use_when:
  - Turning a colloid into SERS-active paper spots
  - Deciding deposition order, drying and overprinting
  - Choosing paper and controls
related_skills: [nanoparticle-deposition, raman-reporter-preparation, sers-fundamentals, experimental-controls, sers-troubleshooting, factorial-experimental-design]
references: [YuWhite2010, RestainoWhite2019, Deriu2025, Deriu2022, LabRaman, LabConfig]
validation_status: proposed_robotic_adaptation
---

# Paper-based SERS substrate preparation

**[Literature]** Paper is a porous, flexible, inexpensive SERS support: cellulose fibres
wick liquid, retain nanoparticles and allow swab/dip sampling (RestainoWhite2019). Printing
nanoparticles onto cellulose, with printed hydrophobic barriers to confine the sample, gave
sensitive SERS arrays (YuWhite2010). **[Proposed]** The OT-2 drop-printing conditions below
(drop volumes, layers, delays, positions) are this laboratory's adaptation and have not been
validated as an optimized method.

## 1. Workflow

1. **Nanoparticle suspension.** Use a characterized batch (λmax recorded,
   `nanoparticle-characterization`). Decide whether to use it as synthesized, stabilized
   (Deriu2022) or concentrated by centrifugation and resuspension (Deriu2025 used 2320 g to
   reach 0.077 nM). Record age at deposition; keep it equal across compared samples. Remix
   gently before withdrawal (particles settle/aggregate).
2. **Dilution.** Prepare each dilution independently or as a recorded series
   (`reaction-scaling` §6) in water or a matched vehicle; mix after adding the colloid.
   Dilution changes particle concentration *and* (unless compensated) deposited amount.
3. **Paper selection.** Use one paper lot for a comparison. Consider: purity (fillers such as
   carbonate add strong Raman bands — this lab's papers show a band near 1095 cm⁻¹), optical
   brighteners and fluorescence (on this lab's handheld 785 nm system, white paper fluoresced
   several times more than off-white; LabRaman), thickness and wicking (spot spread),
   flatness on the deck. Run blank-paper spectra first.
4. **Nanoparticle deposition.** Drop volume, number of layers and positions set the deposited
   amount and spot structure (`nanoparticle-deposition`).
5. **Multilayer deposition.** Repeat drops at the same position. Each additional drop re-wets
   the spot and can carry previously deposited particles outward.
6. **Drying between layers.** Wait until the previous drop has absorbed/dried to the intended
   state; insufficient drying makes the next drop spread wider (larger, more dilute spot).
   Keep the interval identical for all spots; ambient humidity and temperature change drying
   time — record them.
7. **Raman reporter preparation.** Prepare reporter dilutions (`raman-reporter-preparation`).
8. **Reporter overprinting.** After the nanoparticle layers have dried (an inter-stage
   wait), deposit the reporter onto the same positions. Keep reporter drop volume ≤ the
   nanoparticle spot footprint so reporter does not wick beyond the particles.
9. **Final drying.** Dry all spots for the same, recorded time before measurement.
10. **Raman characterization.** Same instrument settings for all spots; several points per
    spot (or a map); check for detector saturation; subtract a same-paper reference before
    comparing (LabRaman; `sers-troubleshooting`).

## 2. Why the order of deposition matters

| Order | Expected behaviour (principles; system-dependent) |
|---|---|
| Nanoparticles first, reporter overprinted | Reporter meets immobilized particles; adsorption happens on paper; wicking can carry some reporter past the particle region; reproducible geometry |
| Reporter first, nanoparticles on top | Reporter partly binds cellulose and may not reach the metal surface; particles land on a reporter-treated area |
| Premixed in solution, then deposited | Adsorption in solution at a controlled time; cationic reporters can aggregate negatively charged particles (more hot spots, more variability); common in colloidal SERS |

Order is therefore an experimental factor. Keep it fixed across compared samples, or vary it
deliberately as a factor with controls for each order.

## 3. Controls on every substrate

Blank paper, matched vehicle, reporter without nanoparticles (at each reporter
concentration), nanoparticles without reporter, nanoparticles with reporter, and optionally a
morphology control — on the same paper lot, deposited and dried identically
(`experimental-controls`).

## 4. Proposed OT-2 printing conditions (lab-owned, from the active configuration)

- Drop volume within the pipette range minus the print air gap; the configured release
  geometry (height above paper, air gap, push-out, blow-out, post-dispense delay) is lab-owned
  and should not be changed unless requested (LabConfig).
- One position per spot on a 96-position (9 mm pitch) paper layout; spots must not overlap
  after spreading — leave empty positions between spots if drops spread widely (measure spot
  size on the paper in use).
- Tips: a separate tip per printed source (sample or reporter dilution).
- Schedule: all nanoparticle base layers (with inter-layer drying) → one inter-stage wait →
  reporter overprints → final drying.
- A simulated print job confirms geometry and volumes only, not spot quality or SERS activity.
