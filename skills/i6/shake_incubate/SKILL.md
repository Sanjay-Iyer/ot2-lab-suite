---
name: shake_incubate
description: Orbital shaking and incubation on the Flex Heater-Shaker, with the shaker stopped before every pipette access.
domain: i6_variants
scopes: [seed, growth, coating]
---

# Shake-incubate

- Only the Heater-Shaker shakes (about 200-3000 rpm). The Temperature Module cannot; use pipette mixing there.
- Heater off (`heater_c: off`) means ambient. With heat, 37-95 C. It cannot cool.
- Shaking must stop before the pipette accesses the plate. The compiler stops the shaker before every access and
  restarts it for timed shaking; the simulator also refuses pipette moves over a shaking Heater-Shaker.
- Leave headroom: total liquid while shaking must not exceed `shaking_fill_fraction` x well capacity.
- Stage `agitation` (rpm, `between_additions_s`) is a short shake after each addition, standing in for continuous
  stirring "while adding". Final incubation is an explicit `shake_incubate` step with its duration.
- Speeds and durations the source does not give are `assumption`; orbital shaking in place of magnetic stirring is
  an `adaptation` recorded in the method card's scope limits.
