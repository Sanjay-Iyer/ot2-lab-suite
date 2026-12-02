# Sample Traceability

**Name:** sample-traceability

## Purpose and Applicability
Maintain unambiguous, end-to-end provenance linking every reagent, synthesized reaction tube, prepared plate well, and printed substrate spot across multi-stage workflows and recall sessions.

## Traceability Rules
1. **Unique sample identifiers:**
   - Assign every synthesized reaction and every prepared plate sample a clear, unique `sample_id` (descriptive of its role or condition).
   - Never reuse a `sample_id` for two different physical vessels or compositions.
2. **Explicit stage-to-stage links:**
   - **Synthesis → Dilution:** When diluting a synthesized reaction product, reference its exact heater tube (`heater:<vessel>`) or `sample_id` explicitly as the dilution `stock`.
   - **Dilution → Printing:** Every print job must reference the exact prepared plate `source_well` (and matching `sample_id`) feeding its substrate `positions`.
   - **Overprinting:** When a substrate position receives multiple print jobs (for example, a base sample followed by an overprint reagent), both jobs must list that exact substrate position explicitly in sequence order.
3. **Exact reproduction across sessions:**
   - When asked to reproduce a previously completed experiment in a fresh session:
     1. Call `recall_latest_experiment` to inspect the verified completed run record and its digital-twin consumable history.
     2. Call `restore_experiment_configuration` with the recalled `run_number` without modifying any scientific parameters.
     3. Prepare fresh virtual consumables via `prepare_reproduction_resources` using the exact recalled `prior_printed_positions` and `prior_used_tips`.
     4. Generate the protocol, run a fresh local simulation, and save if requested.
