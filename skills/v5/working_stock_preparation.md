# Working-stock preparation in the simulation laboratory

Preserve target amounts using C_source * V_source = C_target * V_final. Use water
to balance volume. If a required reaction addition is below the configured minimum,
prepare a diluted intermediate of known concentration before synthesizing the product.
Do not round an infeasible transfer or change the target composition. More concentrated
configured stocks can make a required single reducing-agent dispense fit the pipette.

The virtual source rack uses large vials with configured dead-volume reserves. An
intermediate must cover its reserve plus all intended withdrawals, fit its vessel,
and be made using transfers within pipette limits. Use only unused source-vial
positions and the authorized prepare_working_stock Tool. That Tool must actually
simulate preparation before registering a new source; assigning a concentration
or a liquid name alone never creates stock. Account for consumed stock, water and tips.

Resource replacement and reagent replenishment are explicit virtual operations.
Never change a stock's chemical identity/concentration during a replenishment.
For multiple batches, complete each batch, inspect occupancy and explicitly prepare
fresh consumables before another batch; returning a tip does not make it unused.
