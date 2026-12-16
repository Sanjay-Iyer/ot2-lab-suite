---
name: purification
description: Stage 3 between gold nanostar growth and silver coating, with one pluggable backend - none, vacuum_membrane (simulated Flex Vacuum Module) or human_centrifuge (simulated operator).
domain: i6_variants
scopes: [purification]
---

# Purification (one stage, pluggable backend)

The pipeline is identical in every variant; only `backend` changes. Use the backend the variant specifies.

## backend: none
A recorded no-op. Give the reason (for example "published method coats as-synthesized GNS", or "left out by design;
effect unknown"). Nothing moves; the growth product goes straight to coating.

## backend: vacuum_membrane (simulated instrument)
The installed Opentrons API cannot drive the Vacuum Module, so the robot does the liquid handling and a simulated
instrument tool applies vacuum. Plan it yourself:
1. Choose a `filter_plate` from the membrane catalogue. Ultrafiltration cutoffs retain nanostars; a 0.22 um
   microfiltration plate lets many individual nanostars through, so avoid it unless you accept low retention.
2. Split the volume you will purify across wells so no well exceeds the plate's `max_load_ul` per well. Purify at
   least what coating needs plus losses.
3. Plan wash (diafiltration) cycles: `wash_medium` (DI water by default), `wash_volume_ul` per well, `wash_cycles`.
4. Plan `recover_volume_ul` per well, then the robot mixes on the membrane and pools into `pool_into`.
5. After the run, read the tool result (retentate volume, estimated retention, estimated reagent removal, warnings)
   and decide: proceed, rescale coating to the recovered volume, or abort. Record the reason.
All membrane numbers are simulation assumptions.

## backend: human_centrifuge (simulated operator, one touchpoint)
Hand the growth product to a human with a `HumanTask` (see `human_handoff`). Default recipe: 6000 rpm, 10 min per
spin (`adaptation`: borrowed from the SF paper's CTAB-route purification, which repeats it 3x), 2 wash cycles
(`assumption`), DI water (`assumption`; Triton-stabilized stars may need dilute Triton instead), resuspend to the
original volume, rotor unknown so the speed stays in rpm, not RCF. Pause and persist the workflow, validate the
returned result, update the ledger with the actual recovered volume, then proceed, rescale, ask again or abort.

## Safety
Collect metal-containing filtrate and supernatants separately. Never store or dry ammoniacal silver residues.
