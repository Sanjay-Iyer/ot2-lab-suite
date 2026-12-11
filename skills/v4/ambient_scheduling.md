# Ambient reaction scheduling

Use mode per_reaction_ambient with an explicit ambient temperature interval and no
thermal setpoint. Complete each reaction's ordered steps before the next reaction.
Do not dispense reducing agent across a batch and postpone all post-reduction mixing.
Represent every pipette mix and pause explicitly; a delay cannot stand in for mixing.
The next liquid operation after rapid reduction is its same-tip reaction mix.

Prepare dependent plate-source dilutions after their source well is prepared. Finish
all nanoparticle base jobs before the requested pre-reporter drying pause and reporter
overprints. Set pre_stage_delay_s only on the first job of that stage. Inter-layer
drying is separate from the final final_drying_s hold. Simulation checks these command
sequences; it does not establish wall-clock timing or chemical growth kinetics.
