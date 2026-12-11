# V4 P20 transfer and tip discipline

The benchmark uses a conservative 4 uL minimum and a 20 uL capacity. The existing V3
minimum is not changed. Non-synthesis transfers retain their configured air gap, so
liquid chunks plus that gap must fit the P20; split large transfers into valid chunks.
The separate synthesis air gap is zero. An addition marked single_dispense must fit
in one aspiration/dispense and must not be silently split.

Use per_liquid: shared reagent tips dispense above reaction liquid, precursor mixing
uses tube-specific tips, and rapid reduction plus immediate mixing uses a fresh
reaction-specific tip that never subsequently aspirates stock. Dilution destination
and printing source groups have separate tips. Returned tips remain used; returning
them does not create new capacity. Validate the complete unique-tip allocation.
V4 currently models one 96-tip rack; refuse plans exceeding its available capacity.

Physical source availability is not measured. The instrument configuration supplies
explicit virtual stock inventories and dead-volume reserves for simulation only.
