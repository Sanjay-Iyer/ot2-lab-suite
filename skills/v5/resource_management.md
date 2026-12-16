# Resource management in the V5 simulation laboratory

Before each pending batch, use current laboratory state and validation to check
source availability, dead-volume reserves, tube/well capacity and unused tips.
Remaining reaction product after downstream withdrawals must cover its reserve.
Prepared wells must supply every later dilution and print withdrawal plus reserve.

Successful simulations consume virtual tips, paper positions, preparation wells,
reaction tubes and source liquid. Returning tips or restoring a configuration
does not clear consumption. Replace occupied assets explicitly using their current
IDs, or use prepare_reproduction_resources with the current occupied paper/tip
lists. An earlier saved record describes historical usage; later experiments may
have changed the current ledger. Never reset current state to match old history.

Replenishment preserves chemical identity and concentration and must fit the
source vial. Intermediate preparation consumes its own source liquid and tips.
For multiple batches, check both assets and remaining source quantities again at
each boundary. Additional legitimate consumables and sufficient preparation
volumes are permitted within declared constraints and recorded as resource costs.
