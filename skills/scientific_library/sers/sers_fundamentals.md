---
name: sers-fundamentals
title: SERS Fundamentals — Plasmons, Hot Spots, Excitation and Adsorption
domain: scientific_library
category: sers
description: >-
  Principles of SERS: plasmon resonance, electromagnetic and chemical enhancement, hot
  spots at tips and gaps, shape, spacing and aggregation, excitation wavelength vs plasmon,
  resonance, reporter adsorption, enhancement factors.
keywords: [SERS, Raman, plasmon, LSPR, enhancement, hot spot, enhancement factor, tips, gap, aggregation, excitation wavelength, "785 nm", resonance, adsorption]
use_when:
  - Explaining why nanoparticles enhance Raman signals or why nanostars are used
  - Choosing excitation, particle type or reporter
  - Reasoning about surface chemistry, spacing or aggregation
related_skills: [paper-substrate-preparation, nanoparticle-deposition, raman-reporter-preparation, sers-troubleshooting, experimental-controls, nanostar-formation-mechanism]
references: [Langer2020, Hao2007, Deriu2022, Deriu2025, Fales2014, LabRaman]
validation_status: established_principles
---

# SERS fundamentals

Statements here are standard SERS theory (reviewed in Langer2020) unless a specific study is
cited. Magnitudes are typical ranges, not predictions for a particular substrate.

## 1. Raman scattering and why enhancement is needed

Raman scattering is inelastic light scattering that reports molecular vibrations as shifts
(cm⁻¹) from the laser line. It is intrinsically weak, so low-concentration molecules are
hard to detect on their own. SERS amplifies it by placing molecules in the strong local
fields near plasmonic metal nanostructures.

## 2. Localized surface plasmon resonance (LSPR)

Conduction electrons in gold or silver nanoparticles oscillate collectively when driven by
light at the resonance wavelength. The LSPR position depends on metal, size, shape and
surrounding medium. Spheres of gold resonate near 520 nm; branched nanostars have a
long-wavelength, tip-dominated mode (Hao2007) that red-shifts with longer, sharper branches.
The reference AuAg nanostars have maximum extinction around 700 nm (Deriu2025).

## 3. Enhancement mechanisms

- **Electromagnetic (dominant).** The local field enhances both the incoming laser field and
  the outgoing Raman field: EF ≈ |E(λ_laser)/E₀|² × |E(λ_Raman)/E₀|² ≈ |E/E₀|⁴. Ensemble
  enhancement factors are commonly 10⁴–10⁸; the highest values occur in "hot spots".
- **Chemical.** Charge transfer between molecule and metal and changes in polarizability;
  typically a much smaller factor and molecule-specific.
- **Distance dependence.** The field decays within nanometres of the surface; molecules must
  adsorb on or very near the metal. Capping layers increase that distance.

## 4. Hot spots, shape and spacing

- **Tips.** Sharp features concentrate the field (lightning-rod effect); nanostars have
  intrinsic hot spots at their tips, so they can enhance without aggregation (Fales2014's
  "nonaggregated SERS" concept).
- **Gaps.** Particles a few nanometres apart couple; fields in the gap can exceed those of an
  isolated particle by orders of magnitude.
- **Aggregation.** Controlled aggregation (salts, drying) creates gaps and raises signal but is
  heterogeneous, making intensity irreproducible from spot to spot. Excessive aggregation
  shifts and damps the plasmon and can lower signal.
- **Coatings.** A silver coating on gold stars raised off-resonance SERRS ≈10× at 785 nm until
  the gold tips were nearly embedded; more silver did not always help (Fales2014).

## 5. Excitation wavelength

- Enhancement is largest when the LSPR overlaps both the laser and the Raman-scattered
  wavelengths. At 785 nm, Stokes bands from 600 to 1650 cm⁻¹ appear at ≈824–902 nm, so a broad
  red/NIR plasmon is advantageous.
- NIR excitation (785 nm) reduces fluorescence backgrounds compared with visible lasers and is
  the excitation used by this laboratory's handheld Raman spectrometer (LabRaman) and in the
  reference papers' SERS work (Deriu2022, Deriu2025).
- **Resonance (SERRS).** If the reporter absorbs at the laser wavelength the signal gains an
  additional resonance enhancement (and often fluorescence). Crystal violet is off-resonance at
  785 nm (Deriu2022); comparisons between resonant and non-resonant reporters are not
  comparisons of substrate quality.

## 6. Adsorption and surface chemistry

- Signal requires the reporter to reach the surface: affinity (thiols bind strongly;
  amines and carboxylates weaker), charge (cationic dyes adsorb readily on negatively charged
  particles), concentration and time (Deriu2022 incubated 20 min; Deriu2025 equilibrated 2 min).
- Stabilizers, surfactants and synthesis by-products occupy the surface: Deriu2022 found
  small-anion stabilized nanostars gave ≈2 orders of magnitude higher SERS than CTAB-stabilized
  ones, and that the capping environment can matter more than morphology.
- Reporter bands from adsorbed molecules can shift slightly or change relative intensity
  relative to normal Raman (chemisorption); unchanged spectra suggest physisorption
  (Deriu2022, crystal violet).

## 7. Quantifying enhancement

- **Analytical enhancement factor (AEF)** = (I_SERS / c_SERS) / (I_Raman / c_Raman), for the same
  band, instrument and acquisition (used by Deriu2022). Simple, but depends on geometry and
  adsorption.
- Other definitions (per-molecule, single-molecule) need surface coverage estimates
  (Langer2020). State the definition used.
- Relative comparisons (substrate A vs. B) need identical substrate type, reporter amount,
  acquisition settings and controls (`experimental-controls`).

## 8. Things SERS intensity also depends on

Focus and sampling position, detector saturation, integration time, background from the
substrate (e.g. paper fluorescence and filler bands), photobleaching, and laser-induced
heating or reshaping of particles. See `sers-troubleshooting`.
