---
name: reagent_addition
description: Add a stock reagent or an upstream product to a reaction vessel on the Flex, in normal, rapid or dropwise mode, scaled from a method card.
domain: i6_variants
scopes: [seed, growth, coating]
---

# Reagent addition (normal / rapid / dropwise)

One addition moves one liquid into one reaction vessel. The volume is never written here: it is the method card's
reference volume (`ref_ul`) times the stage scale factor the agent chooses. A similar experiment with other volumes
or locations needs no edit to this skill.

## Rules
- Fresh tip for every addition into a reaction well. Chunks of one addition reuse that addition's tip.
- Pipette choice: Flex 1-channel 50 uL for 5-50 uL, 1-channel 1000 uL above 50 uL (chunks of at most 1000 uL).
- No addition below the configured minimum transfer (`constraints.min_transfer_ul`, 5 uL by default). If a stage scale
  puts any addition below it, choose a larger scale; if no scale satisfies both the minimum and the vessel's working
  volume on this deck, report the conflict (`report_conflict`) instead of quietly violating either limit.
- Stay within the vessel's working volume. On the Heater-Shaker, the fill limit while shaking is
  `shaking_fill_fraction` of capacity.
- Keep the method card's order of additions.

## Modes
- `normal`: dispense into the vessel. `flow: slow` when the source says "slowly".
- `rapid`: one dispense at the pipette's maximum dispense flow rate, then immediate pipette mixing with the same tip.
  Use it when the source says "quickly" or "rapidly". The whole volume must fit one dispense. The compiler uses the
  1000 uL pipette for rapid additions, even small ones, so the same tip can mix the full reaction volume at once.
- `dropwise`: repeated small dispenses with a timed delay between them. The card gives the reference drop volume and
  interval; scaling keeps the drop count and interval and scales the drop volume. Each drop must still meet the
  minimum transfer. On the Heater-Shaker, shaking stops before each access and resumes between drops.

## Upstream products
`parent` names an upstream stage product (seed, growth or the purified product). The seed of Route T must be used
within its lifetime (3 h, `source_method`). `relocate` moves a product (all but the vessel dead volume) to another
module, for example a seed to the cold block.

## Provenance
Each resolved value carries its source: `user`, `source_method`, `adaptation` (with reason), `assumption`, or
`verify`. The scale factor is an `adaptation` (microliter scale) unless the user gave it.
