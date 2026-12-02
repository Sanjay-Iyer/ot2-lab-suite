# Nanoparticle Synthesis

**Name:** nanoparticle-synthesis

## Purpose and Applicability
Guide the planning of heated solution-phase nanoparticle syntheses in hot-plate aluminum block tubes, whether for a single reaction or a coordinated multi-condition batch.

## Scientific Principles
1. **Reagent addition order is chemically significant:**
   - Typically, diluent (solvent), stabilizing agents, and metal precursors are dispensed first so the precursor is uniformly dispersed and stabilized before nucleation begins.
   - The initiating or reducing agent is added last unless the scientist explicitly specifies another sequence.
   - Always preserve the scientist's exact requested addition order.
2. **Volume conservation:**
   - For each reaction vessel, the total reaction volume equals the sum of all individual reagent additions:
     $$V_{\text{total}} = \sum_i V_i$$
   - When a scientist specifies a target total reaction volume plus fixed and varied reagent volumes, compute the balancing solvent (water) volume as:
     $$V_{\text{solvent}} = V_{\text{total}} - \sum_{i \neq \text{solvent}} V_i$$
   - Verify that every calculated volume is non-negative (and `>=` pipette minimum if dispensed) and that $V_{\text{total}}$ lies strictly within `[dead_volume_ul, capacity_ul]` of the heater tube.
3. **Mixing after final addition:**
   - Each reaction tube must be mixed after its final reagent addition using the requested mixing repetitions and volume without cross-contaminating other tubes.
4. **Coordinated thermal profile:**
   - A single hot-plate aluminum block holds all tubes at the same temperature simultaneously. Organize all reactions in a batch to complete liquid additions and mixing *before* initiating heating, hold at the target temperature for the requested duration, deactivate the heater, and apply any requested post-heating cooling or incubation delay.

## Downstream Coupling
When synthesized products feed downstream dilutions, each product remains in its assigned heater tube (`heater:<vessel>`). Confirm that downstream withdrawals leave at least `dead_volume_ul` remaining in every drawn tube.
