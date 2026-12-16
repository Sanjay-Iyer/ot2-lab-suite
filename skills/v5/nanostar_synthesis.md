# Standardized ambient nanostar synthesis in V5

This simulation adaptation uses water, gold precursor, silver precursor and
ascorbic acid. It does not establish measured morphology or SERS enhancement.
Preserve the scientist's amounts using current stock concentrations and water
balance. Do not add seeds, citrate, PVP, heating or cooling to this selected method.

Complete each reaction before the next: water, gold, silver, precursor premix,
pre-reduction pause, one rapid reducing-agent dispense, immediate same-tip
post-reduction mix, then the reaction pause. Required standardized mixing is
exactly 5 repetitions of 15 uL before reduction and 10 repetitions of 15 uL after.
The associated programmed pauses are at least 10 and 20 seconds respectively;
longer pauses are allowed for a new design. Reproduction/modification must
preserve saved effective timing unless a timing change was requested.

Set single_dispense=true on reduction and reuse_previous_tip=true on its following
mix. Use a fresh reaction-specific reducing tip; it must never return to stock
after touching the reaction. Premixing uses a separate tube-specific tip. The
synthesis air gap is zero. Non-initiating additions may be split into consecutive
valid transfers; their allocation flags do not change the target composition.

Mix cycles and programmed pauses are commanded operations, not measured kinetics
or proven equivalents of vortex mixing. Track source usage, reserves and tips.
