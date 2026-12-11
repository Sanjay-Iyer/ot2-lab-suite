# Silver-assisted seedless nanostar synthesis: simulation adaptation

Reference: https://pubs.acs.org/doi/10.1021/acs.jpcc.5c01965, section 2.2 (2025).
The source uses water, gold chloride, silver nitrate and ascorbic acid, with vortex
mixing before and after reduction. It used glass vials wrapped in foil. Diluted
working stocks, a different vessel, pipette mixing and paper deposition are adaptations,
not experimentally validated equivalents. Never claim morphology or SERS enhancement.

For the requested room-temperature, seedless screening method, complete one tube's
ordered steps before starting another: water addition, gold-precursor addition,
silver-precursor addition, precursor premixing, rapid ascorbic-acid addition, immediate
post-addition mixing, then finish the programmed reaction interval. No PVP, citrate,
gold seeds, heater activation or cooling hold is part of this selected adaptation.
Use the scientist's matrix and configured stock concentrations; conserve total volume.

Explicit simulation convention (not a conversion from vortex time): precursor mix
5 repetitions of 15 uL, then a 10-second programmed delay; ascorbic acid in one liquid
dispense; immediately mix 10 repetitions of 15 uL, then a 20-second programmed delay.
Represent each operation as an ordered add/mix/delay step. Set single_dispense=true
for the reducing-agent addition and reuse_previous_tip=true on its following mix.
This uses a fresh reaction-specific reduction tip; it must never return to reagent
stock after touching the reaction. The precursor premix uses a separate tube-specific
tip. The configured synthesis air gap is zero so up to 20 uL can be added at once.

Report these as commanded operations. Pipette cycles plus delays are not 10/20-second
vortex mixing, nor measured elapsed reaction kinetics. After synthesis, track each
product through all requested dilutions and deposition jobs. Quantify stock usage,
dead-volume reserves, tube/well occupancy and unique tip demand before simulation.
