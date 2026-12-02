# Resource Management

**Name:** resource-management

## Purpose and Applicability
Estimate reagent consumption, verify vessel capacity and dead-volume limits, check tip-rack budgets, and manage digital-twin consumable replacement during reproduction.

## Capacity & Consumption Checks
1. **Heater tube volume bounds:**
   - Every reaction tube must satisfy:
     $$\text{dead\_volume\_ul} \le V_{\text{reaction}} \le \text{capacity\_ul}$$
   - If downstream dilutions withdraw a total volume $V_{\text{draw}}$ from a synthesized heater tube, verify the remaining volume satisfies:
     $$V_{\text{reaction}} - V_{\text{draw}} \ge \text{dead\_volume\_ul}$$
2. **Plate well fill & draw balance:**
   - Every prepared plate well must satisfy $V_{\text{prep}} \le \text{max\_well\_fill\_ul}$.
   - Verify total print withdrawal from each plate well ($N_{\text{spots}} \times N_{\text{layers}} \times V_{\text{drop}}$) does not exceed the available volume in that well (leaving practical aspirate margin).
3. **Tip-rack budget:**
   - A standard tip rack holds 96 tips (`A1`–`H12`). Estimate tip usage from the active tip policy (`per_liquid`: one tip per reagent/stock + one mixing tip per reaction tube + one print tip per distinct print source well) and confirm total tips needed `<=` available tips.
4. **Digital-twin consumable replacement (reproduction sessions):**
   - Successful simulations consume virtual tips, paper positions, plate wells, and reaction tubes.
   - Restoring a saved configuration does **not** clear consumed virtual resources.
   - Before simulating a reproduced experiment, recall the completed record's exact prior printed positions and used tips (an empty list is valid if nothing was printed), then call `prepare_reproduction_resources` to explicitly mount fresh virtual consumables.
