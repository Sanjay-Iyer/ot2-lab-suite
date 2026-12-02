# Labware and Spatial Organization

**Name:** labware-spatial-organization

## Purpose and Applicability
Allocate physical labware locations across the heating block, preparation plate, and printing substrate systematically, preventing address collisions and invalid coordinates.

## Addressing Conventions
1. **Heater aluminum block (24-tube block):**
   - Valid tube addresses: rows `A`–`D`, columns `1`–`6` (`A1`–`D6`, 24 tubes maximum).
   - Allocate multi-condition synthesis batches sequentially in row-major order (e.g., `A1`–`A6`, then `B1`–`B6`, ...) unless the scientist specifies exact tube positions.
   - Never assign two reactions to the same heater tube.
2. **96-well preparation plate:**
   - Valid well addresses: rows `A`–`H`, columns `1`–`12` (`A1`–`H12`).
   - Group distinct stock series into dedicated columns or contiguous blocks (for example, one column per stock family, with controls clearly placed at the end of a column or in a reserved column).
   - Never assign two prepared samples to the same plate well.
3. **96-position paper substrate:**
   - Valid spot addresses: rows `A`–`H`, columns `1`–`12` (`A1`–`H12`).
   - Distinguish **independent sample spots** (must not collide) from **intentional multi-stage overprints** (where a second component is deliberately deposited onto an existing base spot).
   - Keep replicate positions geometrically consistent and clearly mapped to their source sample.
4. **Source vial rack:**
   - Reagent vials live in fixed rack positions defined by the instrument configuration; refer to liquids by their configured material names rather than reassigning rack vials.
