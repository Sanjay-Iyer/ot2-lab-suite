---
name: nanoparticle-characterization
title: Characterizing Nanostars — Formation, Morphology, Stability and SERS Performance
domain: scientific_library
category: nanoparticle_synthesis
description: >-
  Which measurements establish particle formation (UV-vis), nanostar morphology (TEM/SEM),
  composition (EDX/XPS), stability (extinction over time, zeta potential) and SERS
  performance; why colour or simulation is not proof.
keywords: [characterization, verify, confirm, UV-vis, extinction, LSPR, colour, TEM, SEM, EDX, zeta potential, stability, quality control, evidence]
use_when:
  - Confirming that nanoparticles or nanostars formed
  - Choosing measurements for synthesis or SERS work
  - Judging colour, spectra or a simulation as evidence
related_skills: [nanostar-synthesis-sop, nanostar-troubleshooting, sers-fundamentals, replicates-and-reproducibility, experimental-controls]
references: [Deriu2025, Deriu2022, Yuan2012, Phiri2019, Langer2020]
validation_status: established_principles
---

# Nanoparticle characterization

## 1. What each measurement establishes

| Question | Method | What it shows | What it cannot show |
|---|---|---|---|
| Did plasmonic particles form? | UV-vis extinction (cuvette or plate reader) | A plasmon band; its position (λmax), width and intensity | Shape unambiguously; star vs. mixture of spheres and aggregates |
| What shape and size? | TEM or SEM | Branch number/length, core size, fraction of stars vs. spheres (morphological yield) | Ensemble behaviour unless enough particles are counted |
| What composition? | EDX (STEM), XPS | Au/Ag content; oxidation state (XPS) | Bulk uniformity from few particles |
| Is the colloid stable? | Extinction vs. time; zeta potential (ELS) | Coagulation (falling, broadening, shifting band); surface charge | Mechanism of instability |
| Hydrodynamic size? | DLS | Rough indicator of aggregation | Accurate size of anisotropic, branched particles (DLS assumes spheres) |
| Does it enhance Raman? | SERS of a reporter vs. reporter without nanoparticles | Signal gain under identical acquisition | Enhancement factor without careful normalization (`sers-fundamentals`) |
| How many particles? | Extinction with a known coefficient; NTA | Approximate concentration (Deriu2025 reports ≈0.055 nM as synthesized) | — |

## 2. Reference expectations (seedless AuAg method)

- Colour: teal (Deriu2022). Extinction maximum around 700 nm (Deriu2025).
- Instruments in the references: UV-vis 400–900 nm (Deriu2022) or 200–900 nm (Deriu2025) in
  1 cm quartz cuvettes; TEM at 200 kV; ELS for ζ.
- As synthesized: ζ ≈ −20 mV and rapid coagulation; with optimized citrate ≈ −35 mV
  (Deriu2022). Rule of thumb cited there: |ζ| < 25 mV is unstable.
- Batch reproducibility: Deriu2022 recommends measuring λmax before SERS, accepting batches
  within ±15 nm, or pooling batches.
- Reference spheres from the same chemistry (less ascorbic acid) are bright pink (Deriu2022).

## 3. Practical UV-vis guidance

- Measure at a fixed time after initiation; record that time.
- Dilute so the peak absorbance is within the instrument's linear range, and report the
  dilution; use the same solvent as a blank (including any stabilizer).
- Plate readers use short, volume-dependent path lengths; compare only spectra taken with the
  same plate type and volume, or correct for path length.
- Report λmax, the full width at half maximum (FWHM) and absorbance at λmax and at a fixed
  wavelength (e.g. the laser wavelength). A broad band extending into the NIR suggests
  branched particles; a narrow band near 520–550 nm suggests spheres; loss of intensity with
  a rising long-wavelength tail suggests aggregation.

## 4. Colour and simulation are not proof

- Colour is a screening cue: aggregates, mixtures and other shapes can also look blue/teal.
- A successful protocol simulation, a matching command log or a completed robot run shows the
  liquid handling executed as written. It does not show that nanostars formed, what their
  composition is, or that they enhance Raman signals. Report such outcomes as "executed" or
  "simulated", never as "nanostars synthesized" without measurements.
- When no characterization instrument is available, say which claims remain unverified.

## 5. Minimum evidence for a claim

| Claim | Minimum evidence |
|---|---|
| "Plasmonic particles formed" | Extinction band in the visible/NIR |
| "Nanostars formed" | Electron microscopy showing branched particles (with yield if possible) plus extinction |
| "Composition is AuAg alloy" | EDX/XPS |
| "Stable for X hours" | Extinction (and ideally ζ) measured over X hours |
| "Substrate enhances Raman" | Reporter on substrate vs. reporter alone, same substrate type and acquisition, replicated spots |
| "Condition A is better than B" | Replicated, independently synthesized samples with variability reported |
