# Printing Methodology

**Name:** printing-methodology

## Purpose and Applicability
Design multi-sample, multi-layer liquid deposition workflows onto flat paper substrates, including droplet sizing, drying pauses, overprinting sequences, replicates, and controls.

## Procedural Rules
1. **Droplet volume and release:**
   - Each print job specifies a droplet volume within the pipette's effective printing range (`p20_min_volume_ul` to `p20_max_volume_ul - print.air_gap_ul`).
   - Preserve laboratory-owned release geometry (`z_mm`, `air_gap_ul`, `air_gap_height_mm`, `push_out_ul`, `blow_out`, `post_dispense_delay_s`).
2. **Multi-layer deposition & drying:**
   - When a print job requires $L > 1$ layers per spot, deposit layer by layer and insert the requested drying interval (`drying_interval_s`) between layers so droplets absorb or dry before subsequent drops land.
   - When $L = 1$, no inter-layer drying pause is needed.
3. **Overprinting sequence:**
   - Order print jobs explicitly from stage 1 (base layers and controls) to stage 2 (overprints and reference spots).
   - If an inter-stage drying wait is requested before overprinting begins, place that wait (`pre_stage_delay_s`) **once on the first job of the overprint stage** (leaving `0` on subsequent jobs in that same stage so the wait is not repeated).
4. **Replicates and controls:**
   - List every replicate destination position explicitly in each print job's `positions` list so spatial placement is unambiguous.
   - Keep negative controls (solvent blanks) and single-component reference spots on dedicated positions separate from overprinted test spots.
5. **Contamination prevention:**
   - Never share a print tip between different sample wells; use `per_liquid` tip management.
