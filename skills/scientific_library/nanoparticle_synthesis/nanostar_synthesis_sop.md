---
name: nanostar-synthesis-sop
title: Gold–Silver Nanostar Synthesis SOP (seedless, aqueous, room temperature)
domain: scientific_library
category: nanoparticle_synthesis
description: >-
  Reference procedure for seedless gold-silver nanostars from water, HAuCl4, AgNO3 and
  ascorbic acid: verified literature recipe, proposed OT-2 formulation, per-step timing and
  mixing, fixed vs variable steps, reusable template.
keywords: [gold nanostars, gold-silver nanostars, AuAg, seedless, HAuCl4, AgNO3, ascorbic acid, chemicals, recipe, procedure, protocol, SOP, reagent amounts, nanoparticle synthesis, SERS substrate]
use_when:
  - Making nanostars or choosing reference amounts, stocks and addition sequence
  - Generating a robotic synthesis plan or protocol
  - Checking which steps are fixed and which may vary
related_skills: [synthesis-method-selection, reagent-functions, reagent-order-and-timing, reaction-scaling, working-stock-preparation, robotic-synthesis-adaptation, time-sensitive-reactions, mixing-strategies, nanoparticle-characterization, nanostar-troubleshooting]
references: [Deriu2025, Deriu2022, He2015, Cheng2012, Yuan2012, Phiri2019]
validation_status: proposed_robotic_adaptation
---

# Gold–silver nanostar synthesis SOP

**Status labels used below.** **[Literature]** = taken from the verified methods of the cited
paper. **[Computed]** = arithmetic on literature values. **[Proposed]** = a robotic
adaptation designed for this laboratory and not experimentally validated. **[Principle]** =
general chemistry. Nothing in this SOP has been validated on this laboratory's OT-2;
a successful simulation shows only that the commands are executable.

## A. Scientific objective

- **Product.** Colloidal, surfactant-free gold–silver nanostars: particles with a core and
  several sharp branches ("spikes"). Deriu2022 describes them as bimetallic AuAg nanostars
  whose gold and silver are alloyed and in the metallic state (XPS); Deriu2025 calls them
  "seedless, surfactant-free gold nanostars" and, elsewhere, gold–silver nanostars. Gold is
  the main constituent; silver is the minor component (precursor molar ratio Au:Ag = 18:1).
  **[Literature]**
- **Why for SERS.** The sharp tips concentrate the electromagnetic field of the localized
  surface plasmon resonance (LSPR), and the LSPR of this formulation lies in the red/near-IR
  (maximum extinction around 700 nm, Deriu2025), close to the common 785 nm Raman
  excitation. He2015 (via Deriu2022) selected these reagent ratios because they gave the
  longest branches, most uniform spike density and highest SERS enhancement at 785 nm.
  The particles carry few adsorbed species, so analytes can reach the metal surface.
  **[Literature]**
- **Mechanism class.** Chemical reduction of Au(III) (and Ag(I)) by ascorbic acid in water,
  with silver acting as the shape director that drives anisotropic (branched) growth. See
  `nanostar-formation-mechanism`.
- **Seeded or seedless.** **Seedless**: nucleation and growth happen in the same vessel after
  one bolus of reducing agent. No citrate seeds, no surfactant (no CTAB, PVP or Triton), no
  added acid. **[Literature]**

Do not substitute another nanostar chemistry (citrate-seeded, PVP/HCl, HEPES, silver-coated,
pure silver) into this SOP; they are different methods. See `synthesis-method-selection`.

## B. Reference formulation

### B.1. Literature formulation (one batch, ≈1.04 mL)

Source: Deriu2025 §2.2, identical to Deriu2022 §2.2.1, which follows He2015 and the
original seedless route of Cheng2012. Literature batch volume: 1 mL water plus 44 µL of
reagents = **1044 µL** **[Computed]**. Vessel: as-received glass vials wrapped in aluminum
foil. Water: HPLC grade (Deriu2025) or ultrapure (Deriu2022).

| Chemical | Formula | Stock conc. | Volume added | Molar quantity [Computed] | Final conc. in 1044 µL [Computed] | Function |
|---|---|---|---|---|---|---|
| Water (HPLC grade / ultrapure) | H2O | — | 1000 µL | — | — | Solvent; sets dilution |
| Tetrachloroauric(III) acid trihydrate | HAuCl4·3H2O | 10 mM (10⁻² M) | 36 µL | 360 nmol | 0.3448 mM | Gold precursor (main metal) |
| Silver nitrate | AgNO3 | 10 mM (10⁻² M) | 2 µL | 20 nmol | 19.16 µM | Shape director; minor alloy component |
| L-Ascorbic acid | C6H8O6 | 100 mM (10⁻¹ M) | 6 µL | 600 nmol | 0.5747 mM | Reducing agent; triggers the reaction |

Derived ratios **[Computed]**: Au:Ag = 18:1; Au:ascorbic acid = 3:5 (ascorbic acid/Au =
1.667). Ascorbic acid supplies 2 electrons per molecule (1200 nmol e⁻) against 1100 nmol e⁻
needed to reduce all Au(III) to Au(0) (3 e⁻ each) and all Ag(I) to Ag(0) (1 e⁻ each): a ≈9 %
excess.

Reported product: teal colloid (Deriu2022); about 0.055 nM nanostars with maximum
extinction around 700 nm (Deriu2025). As synthesized the particles are colloidally unstable
(rapid coagulation, ζ ≈ −20 mV); Deriu2022 stabilizes them with a small anion added after
synthesis (see Step 8). **[Literature]**

Same-chemistry morphology control: Deriu2022 §2.2.2 prepared reference AuAg **nanospheres**
"in an analogous way" with 4 µL instead of 6 µL of 100 mM ascorbic acid (Au:ascorbic acid
9:10, below the amount needed to reduce all metal), giving a bright pink colloid.
**[Literature]** This is useful as a shape control in SERS experiments.

### B.2. Why the literature batch is not run as written on this OT-2

**[Proposed]**, using the instrument configuration in this repository (always re-check the
configuration supplied in the current session):

- The P20 single-channel pipette transfers ≤20 µL per aspiration. The 2 µL silver addition
  is below the laboratory's configured minimum in some configurations (a conservative 4 µL
  minimum is used in recent synthesis configurations; the hardware's nominal minimum is
  1 µL, where accuracy is only ±15 %, OpentronsP20).
- 1000 µL of water needs ≥50 P20 transfers per reaction, and a 15–20 µL pipette mix in
  1 mL moves only 1.5–2 % of the volume per cycle — a poor substitute for vortexing.
- The configured reaction vessels are polypropylene 1.5 mL snap-cap tubes in an aluminum
  block, not foil-wrapped glass vials.

### B.3. Proposed OT-2 reference formulation (261 µL, literature ÷ 4)

All final concentrations and molar ratios are identical to B.1. Silver nitrate and ascorbic
acid are delivered as 10-fold diluted **working stocks** so that every transfer is between
4 and 20 µL and the reducing agent fits in one dispense. **[Proposed]**

| Chemical | Working stock | Volume | Molar quantity | Final conc. in 261 µL | Transfers (P20, no air gap) |
|---|---|---|---|---|---|
| Water | — | 232 µL | — | — | balanced chunks of ≤20 µL (e.g. 12 × 19.33 µL) |
| HAuCl4 | 10 mM (literature stock) | 9 µL | 90 nmol | 0.3448 mM | 1 |
| AgNO3 | 1.0 mM (10× dilution of 10 mM) | 5 µL | 5 nmol | 19.16 µM | 1 |
| Ascorbic acid | 10 mM (10× dilution of 100 mM, fresh) | 15 µL | 150 nmol | 0.5747 mM | exactly 1 (single bolus) |
| **Total** | | **261 µL** | | | |

Check: 232 + 9 + 5 + 15 = 261 µL; 90/261 = 0.3448 mM; 5/261 = 19.16 µM; 150/261 =
0.5747 mM; Au:Ag:ascorbic acid = 18:1:30. **[Computed]**

Known differences from the literature that need experimental validation: diluted ascorbic
acid and silver stocks (the local concentration where the bolus lands is 10× lower), pipette
mixing instead of vortexing, polypropylene tube instead of foil-wrapped glass, smaller volume
(different surface-to-volume ratio and mixing hydrodynamics), and longer intervals between
additions. If the configured air gap, minimum volume, tube capacity or dead volume differ,
recompute with `reaction-scaling` and `pipette-volume-management`; do not round.

## C. Step-by-step procedure (one reaction)

Steps 1–4 may be organized across several tubes as described in Section D; Steps 4–7 are
done for one tube at a time.

### Step 0 — Preparation (before the first reaction)
1. Step: 0. 2. Operation: prepare stocks and working stocks; label vessels; record lot numbers.
3. Reagents: all. 4. Concentrations: as in B.1/B.3. 5. Volumes: total demand plus source dead
volume (see `resource-planning`, `working-stock-preparation`). 6. Order: before any reaction.
7–9. Mixing/waiting: mix each prepared solution thoroughly; prepare ascorbic acid last and
use it the same day. 10. Temperature: room temperature. 11. Timing sensitivity: ascorbic acid
solutions degrade (oxidize) on standing — prepare fresh **[Principle; the references do not
state a time limit]**. 12. Expected change: none (clear colourless solutions; HAuCl4 pale
yellow). 13. Purpose: known, reproducible concentrations. 14. If wrong: every downstream
concentration and ratio is wrong; a degraded reducing agent can shift morphology toward
spheres or leave gold unreduced. Protect AgNO3 and HAuCl4 from light.

### Step 1 — Dispense water
1. 1. 2. Dispense the solvent into the clean, empty reaction vessel. 3. Water. 4. —.
5. Literature 1000 µL; proposed 232 µL, or V_water = V_total − Σ V_reagents.
6. First. 7–9. No mixing needed; no waiting requirement. 10. Room temperature.
11. Not time-sensitive. 12. None. 13. Water first means the small precursor additions are
diluted immediately and land in a defined volume. 14. Too little or too much water changes
every final concentration in proportion; forgetting water leaves concentrated precursors
that react very differently on reduction.

### Step 2 — Add the gold precursor
1. 2. 2. Add HAuCl4. 3. HAuCl4. 4. 10 mM. 5. Literature 36 µL; proposed 9 µL (or
C_final × V_total / C_stock). 6. After water, before ascorbic acid. 7. Literature: no mixing
until after silver is added. 8–9. No separate wait. 10. Room temperature. 11. Low, but
record the time. 12. Very pale yellow solution. 13. Supplies the metal that forms the
particles. 14. Wrong amount changes particle number, size and the Au:Ag and Au:ascorbic
acid ratios that control branching.

### Step 3 — Add the silver precursor
1. 3. 2. Add AgNO3. 3. AgNO3. 4. Literature 10 mM; proposed 1.0 mM working stock. 5.
Literature 2 µL; proposed 5 µL. 6. After water; before ascorbic acid. Deriu2025 lists HAuCl4
then AgNO3 and adds both before the vortex; a requirement on the relative order of these two
additions is not stated. 7. Mix together with Step 4. 8–9. Proceed to premixing promptly.
10. Room temperature. 11. **Moderate**: keep the interval from silver addition to ascorbic
acid addition short and identical for every reaction (the literature interval is the 10 s
vortex). In related acidified chloride systems, Ag⁺ added too early precipitated AgCl and
no stars formed (Yuan2012). 12. No visible change. 13. Silver directs anisotropic growth; its
ratio to gold tunes branch length and number. 14. Omitting silver gives spheres or rods
(Yuan2012, Phiri2019); too much or too little shifts the LSPR and branch morphology;
inconsistent delays add an uncontrolled variable.

### Step 4 — Premix the precursors
1. 4. 2. Homogenize water + HAuCl4 + AgNO3. 3. Mixture. 4–5. —. 6. After Step 3, before
Step 5. 7. **Literature: vortex 10 s.** **[Proposed]** P20 pipette mixing with a
tube-specific tip, e.g. 5 cycles of ≈15 µL in the 261 µL formulation, mixing near the bottom
of the liquid. 8. Pipette cycles are not equivalent to 10 s of vortexing (see
`mixing-strategies`); at 3 µL/s one 15 µL cycle takes ≈10 s of plunger motion. 9. Add the
reducing agent as soon as premixing ends. 10. Room temperature. 11. Moderate (see Step 3).
12. None visible. 13. Reduction must start in a uniform precursor solution; gradients give
locally different Ag:Au and ascorbic acid:Au ratios and therefore mixed morphologies.
14. Inadequate premixing → heterogeneous particles, broad LSPR, poor reproducibility.
Never return the premix tip to a stock.

### Step 5 — Add the reducing agent (reaction initiation)
1. 5. 2. Add ascorbic acid **all at once** (one aspiration, one dispense). 3. Ascorbic acid.
4. Literature 100 mM; proposed 10 mM fresh working stock. 5. Literature 6 µL; proposed 15 µL.
6. **Always last.** 7–8. Mixing starts immediately in Step 6. 9. No delay between Step 5 and
Step 6. 10. Room temperature. 11. **Critical — this operation starts the reaction.** Every
later time is measured from here. 12. Within seconds the colourless solution darkens and
turns blue-green (teal); related seedless and seeded star syntheses report colour change
within seconds and completion within about 30 s to 2 min (Yuan2012, Phiri2019).
13. Ascorbic acid reduces Au(III) and Ag(I); a single fast bolus produces a burst of
nucleation and fast growth, which favours branched (kinetically controlled) particles. In a
related system, dropwise ascorbic acid addition gave spheres (Yuan2012).
14. Slow, split or dropwise addition → spheres or mixed shapes; wrong concentration → wrong
ascorbic acid:Au ratio (Deriu2022 obtained spheres with two-thirds of the ascorbic acid);
adding ascorbic acid to several tubes before mixing any → each tube has a different, longer
unmixed period. Do not split this addition; if it exceeds the single-transfer capacity, raise
the working-stock concentration (see `reaction-scaling`).
**[Proposed]** Use a fresh, reaction-specific tip; dispense into the liquid or close to its
surface so the bolus enters the reaction rather than clinging to the wall; keep the same tip
for Step 6 and discard it afterwards (it must never re-enter a stock).

### Step 6 — Mix immediately after initiation
1. 6. 2. Homogenize the reacting solution. 3. —. 4–5. —. 6. Immediately after Step 5, with
no intervening operation (no tip change, no other tube). 7. **Literature: vortex 20 s.**
**[Proposed]** pipette mixing with the same tip used for Step 5, e.g. 10 cycles of ≈15 µL.
8. Record the commanded cycles and the estimated elapsed time; do not report them as 20 s of
vortexing. 9. None. 10. Room temperature. 11. **Critical (seconds).** 12. Colour develops to
teal/blue. 13. Distributes the reducing agent before local nucleation dominates, so all
particles grow under similar conditions. 14. Late or weak mixing → broad size/shape
distribution, more spheres, poor batch-to-batch reproducibility.

### Step 7 — Complete the reaction undisturbed
1. 7. 2. Hold. 4–5. —. 6. After Step 6. 7. None. 8–9. Literature gives no hold after the
20 s vortex. **[Proposed]** a short, recorded hold (for example ≥1 min) before any
withdrawal, identical for all reactions. 10. Room temperature; record ambient temperature;
the temperature module stays off. 11. Moderate. 12. Stable teal colour. 13. Lets growth
finish before liquid is removed. 14. Withdrawing during growth changes what is sampled.

### Step 8 — Stabilize or use promptly (literature option)
1. 8. 2. Add a small-anion stabilizer, or process without delay. 3. Deriu2022: trisodium
citrate (or carbonate, acetate, tartrate) from a 1 M stock. 4. 1 M. 5. "An aliquot"; the
main text compares stabilizers at 0.96 mM final (≈1 µL of 1 M per ≈1.04 mL **[Computed]**;
exact volumes are in SI Table S1, not verified). 6. After synthesis. 7. Vortex 5 s. 8–9.
Deriu2022 incubated stabilized colloids ≥12 h at room temperature before use. 10. Room
temperature. 11. **Time-sensitive**: unstabilized nanostars coagulate within hours.
12. Colour remains teal. 13. Raises |ζ| (−17 → −35 mV with citrate) and extends shelf life
(citrate <1 month; carbonate ≥4 months, Deriu2022). 14. No stabilizer → aggregation and
drifting LSPR; bulky stabilizers (CTAB) reduce SERS ≈100-fold relative to small anions
(Deriu2022). Deriu2025 instead used as-synthesized particles concentrated by centrifugation
(2320 g) for in-solution SERS. A stabilizer is an additional reagent: include it only when
the experiment calls for it and keep it identical across compared samples.

### Step 9 — Record and hand off
Record for every reaction: sample identifier, vessel, stock lots and preparation times,
volumes, the timestamp of Step 5, commanded mixing, hold, ambient temperature, visual colour,
and the time from Step 5 to every downstream use (dilution, printing, measurement). Product
age is a variable; keep it equal across compared conditions or randomize it
(`replicates-and-reproducibility`).

## D. Critical procedural requirements

| Requirement | Type | Basis |
|---|---|---|
| Ascorbic acid is added last, after gold and silver are in solution | Mandatory | Literature sequence; ascorbic acid triggers reduction |
| Ascorbic acid is added as one bolus (one dispense), never split or dropwise | Mandatory | Literature ("all at once"); Yuan2012 (dropwise → spheres) |
| Mixing starts immediately after the ascorbic acid addition, in the same tube | Mandatory | Literature (vortex directly after) |
| Steps 4–7 are completed for one reaction before another reaction is initiated | Mandatory for the robotic adaptation | Each reaction needs its own initiation-to-mixing history; one pipette cannot mix several tubes at once |
| Interval from silver addition to ascorbic acid addition is short and identical across reactions | Strongly recommended | Literature 10 s; related systems are sensitive to Ag⁺ timing |
| Water and HAuCl4 may be dispensed to all tubes in a batch before any premix | Allowed (recommended for efficiency) | Unreduced precursors in water are not reacting; record times |
| Silver may be batch-added only if the silver-to-reduction interval is kept equal; otherwise add it per reaction just before premixing | Recommended | Keeps a possible timing variable constant |
| Same stock lots, total volume, vessel type, mixing settings, light protection and ambient temperature for all compared reactions | Mandatory for valid comparisons | Controlled variables |
| Ag:Au ratio, ascorbic acid:Au ratio, gold concentration, stabilizer identity/concentration | May be varied | See `nanostar-parameter-optimization` |
| Diluted working stocks, pipette mixing, plastic tubes, other volumes, delays, temperature control, added acid or buffers | Deviations needing validation | Not in the literature method |

## E. Expected results and characterization

- **Appearance.** Teal colloid (Deriu2022); in related syntheses the colour develops within
  seconds (Yuan2012, Phiri2019). Pink or red suggests
  spheres; grey/black flocs or a clear solution with dark deposits suggest aggregation; a
  colourless or yellow solution means no reduction. Colour is a screening cue only.
- **Optical.** Broad extinction band with maximum around 700 nm (Deriu2025). Deriu2022
  recommends measuring the LSPR maximum before SERS and accepting batches within ±15 nm of
  each other, or pooling batches.
- **Formation.** UV-vis extinction (plate reader or cuvette) confirms that plasmonic particles
  formed and tracks stability over time.
- **Morphology.** Only electron microscopy (TEM/SEM) establishes branching, spike length and
  the fraction of stars versus spheres; EDX/XPS establishes composition.
- **SERS performance.** Compare reporter spectra with and without nanostars on the same
  substrate under identical acquisition (see `sers-fundamentals`, `experimental-controls`).
- **Limits.** Colour, a plausible extinction peak and a successful robot simulation do not,
  separately or together, establish nanostar morphology, alloy composition or SERS
  enhancement. See `nanoparticle-characterization`.

## F. Reusable SOP template

Fill every field explicitly; derive volumes with `reaction-scaling`; validate with
`pipette-volume-management` and `resource-planning`. Do not leave a field implied.

```yaml
synthesis_template:
  method: seedless_silver_assisted_gold_nanostar   # see synthesis-method-selection
  basis: literature_formulation_B1                 # or a stated, justified deviation
  target_reaction_volume_ul: <V_total>
  reagent_stocks:              # concentration actually in the source vessel
    gold_precursor:    {identity: HAuCl4,        stock_mM: <C>, prepared: <date/time>}
    silver_precursor:  {identity: AgNO3,         stock_mM: <C>, prepared: <date/time>}
    reducing_agent:    {identity: ascorbic acid, stock_mM: <C>, prepared: <same day>}
    solvent:           {identity: water, grade: <HPLC/ultrapure>}
    stabilizer:        null | {identity: <anion>, stock_mM: <C>}
  target_final_concentrations:  # the chemistry; volumes are derived from these
    gold_mM: <C>
    silver_uM: <C>
    reducing_agent_mM: <C>
  number_of_reactions: <n>
  sample_identifiers: [<id>, ...]   # unique, traceable to vessel and downstream uses
  addition_sequence: [water, gold_precursor, silver_precursor, premix, reducing_agent, immediate_mix, hold]
  per_reaction_volumes_ul: {water: <>, gold: <>, silver: <>, reducing_agent: <>}
  single_dispense: [reducing_agent]
  mixing:
    premix:           {method: pipette, cycles: <n>, volume_ul: <v>, tip: tube_specific}
    post_initiation:  {method: pipette, cycles: <n>, volume_ul: <v>, tip: same_as_reducing_agent, start: immediate}
  timing:
    batchable_steps: [water, gold_precursor]          # silver only with equal intervals
    per_reaction_steps: [premix, reducing_agent, immediate_mix, hold]
    hold_after_mix_s: <t>
    record: [initiation_timestamp, time_to_each_downstream_use]
  temperature: {mode: ambient, record_c: true}      # temperature module inactive
  light_protection: <how>
  labware: {reaction_vessel: <labware + positions>, sources: <rack + positions>, tips: <racks>}
  downstream: [stabilize?, dilute?, deposit?, characterize?]
  validation_status: proposed_robotic_adaptation
```

Generating a new experiment means changing the template fields and recomputing — not writing
a new SOP. State every deviation from B.1 and why it is needed.
