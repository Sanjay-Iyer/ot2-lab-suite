---
name: temperature_hold
description: Hold a reaction vessel or reagent at a set temperature on the Flex Temperature Module GEN2 or Heater-Shaker, with optional pipette mixing as a stirring substitute.
domain: i6_variants
scopes: [seed, growth, coating]
---

# Temperature hold

## Module choice (check against the deck config, never assume)
- Temperature Module GEN2 (`cold_block`, `cold_plate`): about 4-95 C, no mixing. Use it for ice-bath holds, cold
  reagents such as NaBH4, and every sub-ambient step. Where the source says to stir, use pipette mixing
  (`pipette_mix: true`, an `adaptation`).
- Heater-Shaker (`heater_shaker`): heats from about 37 C to 95 C, or runs at ambient with the heater off
  (`setpoint_c: off`). It cannot cool; a setpoint below ambient on it is invalid.
- Record why a module was chosen when the source's equipment differs (for example a 4 C bath becoming the
  Temperature Module).

## Parameters
`module`, `setpoint_c` (number or `off`), `hold_s` (time at temperature after it is reached), `pipette_mix`.
Setting a Temperature Module waits for the setpoint. Heater-Shaker heating waits for the setpoint before the timed
step. Hold durations the source does not give are labelled `assumption`.

## Timing
Holds advance the planning clock. A product with a lifetime (Route T seed: 3 h) is checked against this clock when it
is used.
