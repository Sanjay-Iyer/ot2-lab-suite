# Liquid Handling

**Name:** liquid-handling

## Purpose and Applicability
Apply safe, physically accurate pipetting practices for single-channel pipettes, including volume limits, air-gap transfer splitting, mixing, and tip contamination control.

## Hardware & Transfer Rules
1. **Effective transfer capacity:**
   - A pipette's single-transfer liquid capacity is bounded by:
     $$V_{\text{max,liquid}} = V_{\text{pipette,max}} - V_{\text{air\_gap}}$$
   - Transfers larger than $V_{\text{max,liquid}}$ are split deterministically into equal or balanced chunks, ensuring no remainder chunk falls below $V_{\text{pipette,min}}$.
   - Never request a non-zero liquid transfer below $V_{\text{pipette,min}}$.
2. **Contamination-free tip discipline:**
   - Use **`per_liquid`** (or **`new_tip_every_transfer`**) whenever an experiment handles multiple distinct reagents, stocks, or sample identities.
   - Under `per_liquid`:
     - Dispensing common reagents above liquid level into clean tubes can share one tip per reagent, while **mixing** each reaction tube requires a dedicated tip per tube so reactions never cross-contaminate.
     - Each distinct dilution stock and each distinct print source well gets its own tip.
   - Reserve `single_tip` only when explicitly requested or when cross-carryover is explicitly acceptable.
3. **Mixing:**
   - Mix reaction tubes after the final reagent addition and mix multi-component dilution wells after stock addition.
   - Single-component wells (such as pure solvent blanks or undiluted stock) do not require mixing.
4. **Preserve instrument-owned parameters:**
   - Do not alter lab-owned hardware calibration values (deck slots, pipette mount, heights, air-gap sizes, push-out, blow-out, flow rates, or safety bounds) unless explicitly instructed.
