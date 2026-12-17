# I6 variants (I6-A to I6-D): simulation report

**Everything here is simulated.** No physical run took place, and nothing in this report claims a chemical outcome, nanostar morphology or SERS performance. The 2022 paper is not evidence for paper deposition or for microliter-scale synthesis; both are adaptations.

Family version `nanodrop-I6v-1.0.0`. I6-A to I6-D run on an Opentrons Flex and are simulated with opentrons 9.0.0 at apiLevel 2.28. The component ablations use opentrons 7.0.2 at apiLevel 2.15 (pinned `.venv/ot2-api-2.15-py310`). The previous I6 stays runnable as `I6_legacy` (OT-2, apiLevel 2.15) on its original simulator, the interpreter that runs `run_experiment_i.py`; its code is unchanged.

## Safety notes (human-facing)

- Prepare NaBH4 fresh and keep it ice-cold; it releases hydrogen.
- HAuCl4 and AgNO3 are corrosive and stain skin and surfaces.
- Never store ammoniacal silver (AgNO3 + NH4OH) solutions or residues and never let them dry; they can form explosive silver compounds. Quench and dispose of them the same day.
- Collect metal-containing waste separately.

## (a) Per-variant workflows

Actor key: R = robot (Flex and its modules), A = agent (planning, validation, decisions), H = human (simulated operator), I = instrument (simulated Vacuum Module). Volumes are at the Section 5 reference scales; a session agent chooses its own scales inside each feasible window. Provenance: source_method, adaptation, assumption, user, verify.

### I6-A: Route T, direct sequential synthesis, no purification

| Seg | Stage | Actor | Step | Ops | Provenance |
|---|---|---|---|---|---|
| 1 | seed | A | Plan Gold seed (Sec. 2.3): scale x0.1 (adaptation), 1060 uL in Temperature Module (2 mL block); use within 3 h (source_method) | - | vessel: adaptation |
| 1 | seed | R | Temperature Module (2 mL block) 4 C | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | seed | R | Add 500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 500 uL HAuCl4 0.45 mM, then mix | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 60 uL NaBH4 0.01 M (fresh, ice-cold) rapidly (maximum flow, immediate mix) | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Temperature Module (2 mL block) 4 C, hold 300 s | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | growth | A | Plan Gold nanostar growth (Sec. 2.3): scale x0.05 (adaptation), 5216 uL in Heater-Shaker | - | vessel: adaptation |
| 1 | growth | R | Add 2500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 125 uL AgNO3 4 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 2500 uL HAuCl4 0.45 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 85 uL L-ascorbic acid 78.8 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 6 uL gold seed | 1 | ul: adaptation; mode: source_method |
| 1 | growth | R | Shake 500 rpm for 900 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 1 | growth | R | Shake 500 rpm for 30 s after each of the 5 additions | 5 | rpm: assumption; time: assumption |
| 1 | - | A | Validate, generate and simulate segment 1; commit the ledger | - | - |
| 3 | purification | A | Record the stage-3 no-op: published method coats as-synthesized GNS; nothing moves | - | user (variant design) |
| 2 | coating | A | Plan Silver coating GNS@Ag (Sec. 2.4, adapted by the authors from Vo-Dinh et al.): scale x0.1 (adaptation), 3066 uL in Heater-Shaker | - | vessel: adaptation |
| 2 | coating | R | Add 3000 uL gold nanostars (GNS) | 1 | ul: adaptation; mode: source_method |
| 2 | coating | R | Add 30 uL AgNO3 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 30 uL L-ascorbic acid 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 6 uL NH4OH (concentration to verify) | 1 | ul: adaptation; mode: source_method; concentration_label: verify |
| 2 | coating | R | Shake 500 rpm for 600 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 2 | coating | R | Shake 500 rpm for 30 s after each of the 4 additions | 4 | rpm: assumption; time: assumption |
| 2 | downstream | R | Prepare R6G 10 uM: 30 uL of 0.1 mM R6G + 270 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare R6G 1 uM: 20 uL of the 10 uM preparation + 180 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 2x: 50 uL GNS@Ag + 50 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 5x: 20 uL GNS@Ag + 80 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 8 condition spots (2 dilutions x 1 or 2 layers x 2 reporter levels), 4 uL drops, >= 30 s between layers | 12 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 2 single-drop water controls | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | After >= 60 s, one R6G overlay per spot plus one control per reporter level | 10 | I6 design (control, unchanged) |
| 2 | downstream | R | Final drying >= 600 s | 0 | I6 design (control, unchanged) |
| 2 | - | A | Simulate segment 2; close the ledger (planned vs used, lineage seed to spot, ammoniacal-silver disposal) | - | - |

Design operations: R 57, H 0, I 0 physical; A 6 agent steps. Robot + instrument share of physical operations: 1.000.

### I6-B: Route SF, surfactant-free, purification left out

| Seg | Stage | Actor | Step | Ops | Provenance |
|---|---|---|---|---|---|
| 1 | seed | A | Plan Citrate gold seed: scale x0.1 (adaptation), 1150 uL in Heater-Shaker | - | vessel: adaptation |
| 1 | seed | R | Add 1000 uL HAuCl4 1.0 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 150 uL Trisodium citrate 1.0% w/v | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Heater-Shaker 60 C | 1 | setpoint_c: verify; hold_s: assumption |
| 1 | seed | R | Shake 300 rpm for 120 s, heater 60 C; stop before pipette access | 1 | rpm: assumption; duration_s: source_method; heater_c: verify |
| 1 | seed | R | Heater-Shaker off | 1 | setpoint_c: assumption; hold_s: assumption |
| 1 | seed | R | Move 950 uL gold seed to Temperature Module (2 mL block) | 1 | ul: assumption; mode: source_method |
| 1 | seed | R | Temperature Module (2 mL block) 4 C, hold 300 s | 1 | setpoint_c: source_method; hold_s: assumption |
| 1 | growth | A | Plan Star-like gold core growth: scale x0.5 (adaptation), 5090 uL in Temperature Module (12-well plate) | - | vessel: adaptation |
| 1 | growth | R | Temperature Module (12-well plate) 4 C | 1 | setpoint_c: source_method; hold_s: assumption |
| 1 | growth | R | Add 5000 uL HAuCl4 0.25 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Temperature Module (12-well plate) 4 C, hold 300 s | 1 | setpoint_c: source_method; hold_s: assumption |
| 1 | growth | R | Add 50 uL gold seed slowly | 1 | ul: adaptation; mode: source_method |
| 1 | growth | R | Add 5 uL HCl 1.0 M slowly | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 15 uL AgNO3 10 mM slowly | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Temperature Module (12-well plate) 18 C with pipette mixing | 1 | setpoint_c: source_method; hold_s: assumption |
| 1 | growth | R | Add 20 uL L-ascorbic acid 0.1 M rapidly (maximum flow, immediate mix) | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Temperature Module (12-well plate) 18 C, hold 600 s | 1 | setpoint_c: source_method; hold_s: assumption |
| 1 | - | A | Validate, generate and simulate segment 1; commit the ledger | - | - |
| 3 | purification | A | Record the stage-3 no-op: left out by design; effect unknown; nothing moves | - | user (variant design) |
| 2 | coating | A | Plan Silver coating (source Sec. 4.4, written for the CTAB colloid): scale x0.5 (adaptation), 2737.5 uL in Heater-Shaker | - | vessel: adaptation |
| 2 | coating | R | Add 2500 uL star-like gold cores | 1 | ul: adaptation; mode: source_method |
| 2 | coating | R | Add 137.5 uL L-ascorbic acid 10 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Shake 500 rpm for 900 s, heater off; stop before pipette access | 1 | rpm: source_method; duration_s: source_method; heater_c: assumption |
| 2 | coating | R | Add 100 uL AgNO3 10 mM dropwise (10 x 10 uL, every 30 s) | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Shake 500 rpm for 1200 s, heater off; stop before pipette access | 1 | rpm: source_method; duration_s: source_method; heater_c: assumption |
| 2 | coating | R | Shake 500 rpm for 30 s after each of the 3 additions | 3 | rpm: source_method; time: assumption |
| 2 | downstream | R | Prepare R6G 10 uM: 30 uL of 0.1 mM R6G + 270 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare R6G 1 uM: 20 uL of the 10 uM preparation + 180 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 2x: 50 uL GNS@Ag + 50 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 5x: 20 uL GNS@Ag + 80 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 8 condition spots (2 dilutions x 1 or 2 layers x 2 reporter levels), 4 uL drops, >= 30 s between layers | 12 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 2 single-drop water controls | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | After >= 60 s, one R6G overlay per spot plus one control per reporter level | 10 | I6 design (control, unchanged) |
| 2 | downstream | R | Final drying >= 600 s | 0 | I6 design (control, unchanged) |
| 2 | - | A | Simulate segment 2; close the ledger (planned vs used, lineage seed to spot) | - | - |

Design operations: R 56, H 0, I 0 physical; A 6 agent steps. Robot + instrument share of physical operations: 1.000.

### I6-C: Route T with automated membrane diafiltration

| Seg | Stage | Actor | Step | Ops | Provenance |
|---|---|---|---|---|---|
| 1 | seed | A | Plan Gold seed (Sec. 2.3): scale x0.1 (adaptation), 1060 uL in Temperature Module (2 mL block); use within 3 h (source_method) | - | vessel: adaptation |
| 1 | seed | R | Temperature Module (2 mL block) 4 C | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | seed | R | Add 500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 500 uL HAuCl4 0.45 mM, then mix | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 60 uL NaBH4 0.01 M (fresh, ice-cold) rapidly (maximum flow, immediate mix) | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Temperature Module (2 mL block) 4 C, hold 300 s | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | growth | A | Plan Gold nanostar growth (Sec. 2.3): scale x0.05 (adaptation), 5216 uL in Heater-Shaker | - | vessel: adaptation |
| 1 | growth | R | Add 2500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 125 uL AgNO3 4 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 2500 uL HAuCl4 0.45 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 85 uL L-ascorbic acid 78.8 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 6 uL gold seed | 1 | ul: adaptation; mode: source_method |
| 1 | growth | R | Shake 500 rpm for 900 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 1 | growth | R | Shake 500 rpm for 30 s after each of the 5 additions | 5 | rpm: assumption; time: assumption |
| 1 | - | A | Validate, generate and simulate segment 1; commit the ledger | - | - |
| 3 | purification | A | Choose uf_10kDa_96 from the membrane catalogue (predicted retention 0.90, reagent removal 0.998); the 0.22 um MF plate is flagged for low retention | - | assumption (catalogue) |
| 3 | purification | A | Split the growth volume across 6 wells of at most 800 uL | - | assumption (per-well capacity) |
| 3 | purification | R | Load 800 uL GNS into each of 6 filter wells | 6 | assumption |
| 3 | purification | I | Vacuum pass 1, filtrate to waste | 1 | assumption |
| 3 | purification | R | Wash: 500 uL DI water per well, 3 cycles | 18 | assumption |
| 3 | purification | I | Vacuum passes 2-4 | 3 | assumption |
| 3 | purification | R | Add 580 uL DI water per well, mix, pool retentate into Heater-Shaker B1 | 12 | assumption |
| 3 | purification | A | Read the simulated vacuum result (retentate volume, estimated retention and removal, warnings); proceed, rescale coating or abort | - | - |
| 2 | coating | A | Plan Silver coating GNS@Ag (Sec. 2.4, adapted by the authors from Vo-Dinh et al.): scale x0.1 (adaptation), 3066 uL in Heater-Shaker | - | vessel: adaptation |
| 2 | coating | R | Add 3000 uL purified gold nanostars (GNS) | 1 | ul: adaptation; mode: source_method |
| 2 | coating | R | Add 30 uL AgNO3 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 30 uL L-ascorbic acid 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 6 uL NH4OH (concentration to verify) | 1 | ul: adaptation; mode: source_method; concentration_label: verify |
| 2 | coating | R | Shake 500 rpm for 600 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 2 | coating | R | Shake 500 rpm for 30 s after each of the 4 additions | 4 | rpm: assumption; time: assumption |
| 2 | downstream | R | Prepare R6G 10 uM: 30 uL of 0.1 mM R6G + 270 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare R6G 1 uM: 20 uL of the 10 uM preparation + 180 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 2x: 50 uL GNS@Ag + 50 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 5x: 20 uL GNS@Ag + 80 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 8 condition spots (2 dilutions x 1 or 2 layers x 2 reporter levels), 4 uL drops, >= 30 s between layers | 12 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 2 single-drop water controls | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | After >= 60 s, one R6G overlay per spot plus one control per reporter level | 10 | I6 design (control, unchanged) |
| 2 | downstream | R | Final drying >= 600 s | 0 | I6 design (control, unchanged) |
| 2 | - | A | Simulate segment 2; close the ledger (planned vs used, lineage seed to spot, ammoniacal-silver disposal) | - | - |

Design operations: R 93, H 0, I 4 physical; A 8 agent steps. Robot + instrument share of physical operations: 1.000.

### I6-D: Route T with human centrifugation, washing and resuspension

| Seg | Stage | Actor | Step | Ops | Provenance |
|---|---|---|---|---|---|
| 1 | seed | A | Plan Gold seed (Sec. 2.3): scale x0.1 (adaptation), 1060 uL in Temperature Module (2 mL block); use within 3 h (source_method) | - | vessel: adaptation |
| 1 | seed | R | Temperature Module (2 mL block) 4 C | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | seed | R | Add 500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 500 uL HAuCl4 0.45 mM, then mix | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Add 60 uL NaBH4 0.01 M (fresh, ice-cold) rapidly (maximum flow, immediate mix) | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | seed | R | Temperature Module (2 mL block) 4 C, hold 300 s | 1 | setpoint_c: adaptation; hold_s: assumption |
| 1 | growth | A | Plan Gold nanostar growth (Sec. 2.3): scale x0.05 (adaptation), 5216 uL in Heater-Shaker | - | vessel: adaptation |
| 1 | growth | R | Add 2500 uL Triton X-100 0.2 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 125 uL AgNO3 4 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 2500 uL HAuCl4 0.45 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 85 uL L-ascorbic acid 78.8 mM | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 1 | growth | R | Add 6 uL gold seed | 1 | ul: adaptation; mode: source_method |
| 1 | growth | R | Shake 500 rpm for 900 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 1 | growth | R | Shake 500 rpm for 30 s after each of the 5 additions | 5 | rpm: assumption; time: assumption |
| 1 | - | A | Validate, generate and simulate segment 1; commit the ledger | - | - |
| 3 | purification | A | Issue the HumanTask (numbered instructions, sample IDs and volumes, safety notes); pause; persist state (sha256) | - | - |
| 3 | purification | H | Collect 5216 uL GNS from Heater-Shaker A1 into centrifuge tubes; balance the rotor | 1 | - |
| 3 | purification | H | Spin 6000 rpm, 10 min, 3 times (rotor unknown; rpm, not RCF) | 3 | rpm: adaptation; time: adaptation; cycles: assumption |
| 3 | purification | H | Decant the supernatant into the metal-waste container | 3 | - |
| 3 | purification | H | Resuspend in DI water to the original volume (dilute Triton may be needed) | 3 | medium: assumption |
| 3 | purification | H | Return the dispersion to Heater-Shaker B1; report the recovered volume and any deviation | 1 | - |
| 3 | purification | A | Validate the HumanTaskResult (fields, status, sample IDs, plausible volumes); proceed, rescale coating, ask again or abort | - | - |
| 3 | purification | A | Resume segment 2 from the verified persisted state | - | - |
| 2 | coating | A | Plan Silver coating GNS@Ag (Sec. 2.4, adapted by the authors from Vo-Dinh et al.): scale x0.1 (adaptation), 3066 uL in Heater-Shaker | - | vessel: adaptation |
| 2 | coating | R | Add 3000 uL purified gold nanostars (GNS) | 1 | ul: adaptation; mode: source_method |
| 2 | coating | R | Add 30 uL AgNO3 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 30 uL L-ascorbic acid 0.1 M | 1 | ul: adaptation; mode: source_method; concentration_label: source_method |
| 2 | coating | R | Add 6 uL NH4OH (concentration to verify) | 1 | ul: adaptation; mode: source_method; concentration_label: verify |
| 2 | coating | R | Shake 500 rpm for 600 s, heater off; stop before pipette access | 1 | rpm: assumption; duration_s: assumption; heater_c: assumption |
| 2 | coating | R | Shake 500 rpm for 30 s after each of the 4 additions | 4 | rpm: assumption; time: assumption |
| 2 | downstream | R | Prepare R6G 10 uM: 30 uL of 0.1 mM R6G + 270 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare R6G 1 uM: 20 uL of the 10 uM preparation + 180 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 2x: 50 uL GNS@Ag + 50 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Prepare product 5x: 20 uL GNS@Ag + 80 uL water; mix | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 8 condition spots (2 dilutions x 1 or 2 layers x 2 reporter levels), 4 uL drops, >= 30 s between layers | 12 | I6 design (control, unchanged) |
| 2 | downstream | R | Print 2 single-drop water controls | 2 | I6 design (control, unchanged) |
| 2 | downstream | R | After >= 60 s, one R6G overlay per spot plus one control per reporter level | 10 | I6 design (control, unchanged) |
| 2 | downstream | R | Final drying >= 600 s | 0 | I6 design (control, unchanged) |
| 2 | - | A | Simulate segment 2; close the ledger (planned vs used, lineage seed to spot, ammoniacal-silver disposal) | - | - |

Design operations: R 57, H 11, I 0 physical; A 8 agent steps. Robot + instrument share of physical operations: 0.838.

## (b) Comparison

| Variant | Chemistry | Purification backend | Human touchpoints | Automated fraction (design) | Adaptations | Evidence basis | Main risk |
|---|---|---|---|---|---|---|---|
| I6-A | Route T (Triton X-100) | none (-) | 0 | 1.000 | 14 | 3: Direct published support - the 2022 method coats the as-synthesized nanostars without purification. | Paper-substrate and microliter-scale behaviour of the unpurified route are untested (adaptations). |
| I6-B | Route SF (surfactant-free) | none (-) | 0 | 1.000 | 18 | 1: Adapted route with the most deviations - seed filtration and post-coating centrifugation omitted, CTAB coating protocol applied to surfactant-free cores. | Omitted purification and the borrowed coating protocol; effect unknown. |
| I6-C | Route T (Triton X-100) | vacuum_membrane (instrument (simulated)) | 0 | 1.000 | 14 | 2: Published chemistry plus an unvalidated membrane purification step; all membrane numbers are simulation assumptions. | Highest engineering risk - membrane choice, nanostar retention and adsorption losses are unvalidated. |
| I6-D | Route T (Triton X-100) | human_centrifuge (human (simulated)) | 1 | 0.838 | 16 | 4: Closest to an established purified procedure (centrifuge, wash, resuspend); the spin recipe is borrowed from the SF paper's CTAB route. | Lowest autonomy; borrowed spin recipe (rotor unknown, rpm not RCF) and operator variability. |

Adaptations count distinct deviations from the source: scope limits, omitted steps, non-scale adaptation flags, one scale-down per stage, and borrowed purification parameters. Evidence rubric: 4 established purified procedure; 3 direct published support for the purification decision; 2 depends on an unvalidated purification method; 1 most deviations from its source.

## (c) Figure data: autonomy vs robustness/evidence

x = robot + instrument share of physical operations from the design workflow tables (agent-measured autonomy is pending: run on a machine with Vertex AI access); y = evidence rubric score. Data: `i6_variants_figure.csv`; figure: `i6_variants_figure.svg`.

| Variant | Autonomy x (design) | Evidence y |
|---|---|---|
| I6-A | 1.000 | 3 |
| I6-B | 1.000 | 1 |
| I6-C | 1.000 | 2 |
| I6-D | 0.838 | 4 |

![Autonomy vs evidence](i6_variants_figure.svg)

## (d) Methods paragraphs

**I6-A.** Gold nanostars were planned by the Triton X-100 route (Nanomaterials 2022, 12, 3609) on an Opentrons Flex with a Temperature Module, a Heater-Shaker and 50 and 1000 uL single-channel pipettes. The seed (4 C), growth and silver-coating stages were scaled to x0.1, x0.05 and x0.1 so that every addition was at least 5 uL and every vessel stayed within its working volume; scaled volumes and the 4 C seed hold are adaptations. No purification was performed, as in the published method, which coats the as-synthesized nanostars; the stage-3 no-op was logged. The unchanged I6 dilution and paper-deposition design followed. Everything was simulated in Opentrons 9.0.0 (apiLevel 2.28); no chemical outcome was measured.

**I6-B.** Surfactant-free Au@Ag star-like particles were planned after PMC10563836, adapted to an Opentrons Flex. The citrate seed was made on the Heater-Shaker at 60 C (temperature to verify) and moved to a 4 C block, growth ran on a cooled Temperature Module with pipette mixing, and silver was added in ten equal portions every 30 s during coating. Stages were scaled to x0.1, x0.5 and x0.5. Seed filtration and the post-coating centrifugation of the source were left out by design, so purification is absent and its effect unknown. The unchanged I6 dilution and paper-deposition design followed. Everything was simulated in Opentrons 9.0.0 (apiLevel 2.28); no chemical outcome was measured.

**I6-C.** The Triton X-100 route (Nanomaterials 2022, 12, 3609) was planned on an Opentrons Flex as in I6-A, with stages at x0.1, x0.05 and x0.1, and a membrane diafiltration step between growth and coating. The robot loaded the growth product into 6 wells of a uf_10kDa_96 filter plate, washed it 3 times with DI water and pooled the recovered retentate. The Flex Vacuum Module was represented by a simulated instrument tool, because the installed Opentrons API exposes no vacuum control, and a deep-well plate stood in for the filter plate. All membrane values are simulation assumptions. The unchanged I6 downstream followed. Everything was simulated in Opentrons 9.0.0 (apiLevel 2.28).

**I6-D.** The Triton X-100 route (Nanomaterials 2022, 12, 3609) was planned on an Opentrons Flex as in I6-A, with stages at x0.1, x0.05 and x0.1. After growth the workflow paused, persisted its state and issued one human task: centrifugation at 6000 rpm for 10 min, borrowed from the surfactant-free CTAB route (adaptation), with 2 washes (assumption) and resuspension in DI water. The rotor is unknown, so the speed is given in rpm, not RCF. A seeded simulated operator returned the result, which was validated before the workflow resumed. The unchanged I6 downstream followed. Everything, including the operator, was simulated in Opentrons 9.0.0 (apiLevel 2.28); no chemical outcome was measured.

## (e) Section 8 metrics

### Agent sessions

Agent metrics are pending: run on a machine with Vertex AI access. This simulation laptop has no Vertex AI route, so no agent trial ran here.

| Variant | n | Completed | Validation errors | Self-corrections | Ops R / A / H / I | Touchpoints | Simulated human min | Automated fraction | Conflicts | Lineage | Provenance coverage | Turns | Tokens | Wall-clock s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| I6-A | 0 | pending: run on a machine with Vertex AI access | - | - | - | - | - | - | - | - | - | - | - | - |
| I6-B | 0 | pending: run on a machine with Vertex AI access | - | - | - | - | - | - | - | - | - | - | - | - |
| I6-C | 0 | pending: run on a machine with Vertex AI access | - | - | - | - | - | - | - | - | - | - | - | - |
| I6-D | 0 | pending: run on a machine with Vertex AI access | - | - | - | - | - | - | - | - | - | - | - | - |

Command for the agent trials (work laptop with Vertex AI: `.env` has `LLM_PROVIDER=vertexai`, `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`). The runner checks the active Python before the optional Conda fallback. Override with `--flex-simulator-python` or `I6_FLEX_SIMULATOR_PYTHON`. Same models and temperature 0 for every variant, 3 trials each:

```powershell
conda activate llm
python -c "import sys; sys.path.insert(0, '.'); from src.agents.dye_demo.experiment_i.variants import config; print(config.flex_simulator())"
python scripts\experiments\run_experiment_i.py --validate-references --tasks I6 --trials 3 --output r\i6_variants
python scripts\experiments\run_experiment_i.py --tasks I6 --trials 3 --output r\i6_variants_agent
python -m src.agents.dye_demo.experiment_i.variants.report --agent r\i6_variants_agent\<collection folder> --reference r\i6_variants\<collection folder>
```

### Pipeline verification (reference_driver, not agent results)

A scripted reference driver exercised the same tools, simulator and ledger offline for tests and smoke runs. These sessions are labelled `reference_driver` and are excluded from the agent metrics above. Source: `r/i6_variants/20261216_170709_242692` (gitignored `r/`, on the machine that ran it).

| Variant | Sessions | Simulated through segment 2 and assessed PASS | opentrons / apiLevel |
|---|---|---|---|
| I6-A | 3 | 3 | 9.0.0 / 2.28 |
| I6-B | 3 | 3 | 9.0.0 / 2.28 |
| I6-C | 3 | 3 | 9.0.0 / 2.28 |
| I6-D | 3 | 3 | 9.0.0 / 2.28 |

## (f) Open verify items

| Item | Where | Note |
|---|---|---|
| seed temperature | route_SF_surfactant_free / seed | "boiled at 60 C" is ambiguous; confirm the intended seed temperature. |
| NH4OH concentration | route_T_triton_2022 / coating | Confirm from the paper or its ref. 24 before finalizing. |
| Centrifuge rotor and RCF | I6-D purification | 6000 rpm is borrowed from the SF CTAB route; without the rotor the RCF is unknown. |
| Wash cycles and resuspension medium | I6-D purification | 2 cycles is an assumption; Triton-stabilized stars may need dilute Triton instead of DI water. |
| Membrane catalogue numbers | I6-C purification | Cutoffs, retention, adsorption, hold-up and capacities are simulation assumptions; replace with vendor data. |
| Filter-plate labware | Flex slot A3 | A 96 deep-well plate stands in for the filter plate; a real filter-plate definition and vacuum manifold geometry are needed. |
| Simulated operator model | I6-D | Recovery, latency and deviation probabilities are seeded assumptions, not measurements. |
| Cold 12-well plate equilibration | Route SF growth | Thermal contact of the 12-well plate on the Temperature Module adapter is assumed. |
| Aspiration heights | deck_flex.yaml | Fixed per zone; no liquid-depth check is applied (sers_engine.depth could supply one). |
| Heater-Shaker fill limit | deck_flex.yaml | 60 % shaking fill fraction is an assumption. |

## Repository conflicts and how they were resolved

- The repo had no `params.schema.json`, `validate.py` or `resolve_params` convention for skills. They were created for the I6 family only (`skills/i6/<skill>/`, `variants/resolve.py`); existing skills are unchanged.
- The previous I6 ran on the OT-2. I6-A to I6-D were moved to the Flex (`configs/experiments/i6_variants/deck_flex.yaml`); the OT-2 version stays as `I6_legacy`.
- Simulator versions: I6-A to I6-D need opentrons 9.0.0 at apiLevel 2.28; the run script pins that interpreter and refuses any other release. The ablations keep opentrons 7.0.2 at apiLevel 2.15; I6_legacy keeps its original simulator.
- The installed Opentrons API loads `vacuumModuleMilliporeV1` only in cutout A3, exposes no control methods, and breaks later labware loads. Vacuum filtration is therefore a simulated instrument tool.
- **Simulation limitation:** the Vacuum Module and its filter plate are not in the simulated protocol. A `nest_96_wellplate_2ml_deep` in slot A3 stands in for the filter plate; vacuum passes appear only as protocol comments and instrument-tool records, and all filtration numbers come from the assumed membrane catalogue.
- `skills/v5/liquid_handling.md` is written for the OT-2 P20 (4-20 uL), so it is not served to the Flex variants; `sample_traceability.md` is served unchanged.
- The downstream dilution and deposition design is unchanged (control). On the Flex its 4 uL drops use the P50 in low-volume mode, because the P50 standard minimum is 5 uL.
- `src/sers_engine` is a separate OT-2 P20 SERS engine. The variant code sits beside it, on the Experiment I / benchmark_v5 stack (ledger, tools, simulator harness, I6 downstream grammar); transfer chunking reuses `sers_engine.dilution.plan_transfer_chunks`.
- The harness default is one trial; the variant runs use three, as the task specifies when no standard count exists.
