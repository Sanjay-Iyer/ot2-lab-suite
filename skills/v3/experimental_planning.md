# Experimental Planning

**Name:** experimental-planning

## Purpose and Applicability
Decompose any complex, multi-stage laboratory request into clear, ordered, verifiable execution stages before assigning labware or generating a protocol.

## Planning Framework
1. **Parse the scientific objective:** Separate the request into distinct physical stages:
   - *Stage 1 (Synthesis, if requested):* Reactions prepared in heating-block tubes, mixed, heated, and cooled/incubated.
   - *Stage 2 (Dilution & sample preparation, if requested):* Independent dilutions from rack stocks or synthesized products, plus any undiluted or solvent-only controls.
   - *Stage 3 (Deposition / printing, if requested):* Mapping prepared samples to substrate positions, droplet volumes, layer counts, drying intervals, and overprint sequences.
   - *Stage 4 (Verification & persistence):* Plan validation, protocol generation, local simulation, and saving completed records.
2. **Identify stage dependencies:**
   - Never schedule a dilution or print that draws from a synthesized sample before synthesis, heating, and cooling complete.
   - Never schedule an overprint layer before its underlying base layer and any required drying interval complete.
   - Omit stages the scientist did not request (for example, do not dilute or print during a synthesis-only run).
3. **Separate fixed vs. varied parameters:** List every constant parameter (total volume, fixed additives, temperature, tip policy) separately from every varied factor (concentrations, reagent ratios, droplet volumes, layers).
4. **Verify missing information:** Never invent scientific parameters from startup defaults. If a required parameter is genuinely absent and cannot be derived from conservation laws (such as water top-up to a requested total volume), report the limitation clearly.

## Related Skills
Compose with `high-throughput-experimentation` for multi-condition matrices, `experimental-scheduling` for timing and dependencies, and `protocol-verification` before simulation.
