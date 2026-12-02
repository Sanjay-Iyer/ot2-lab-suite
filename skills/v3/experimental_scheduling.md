# Experimental Scheduling

**Name:** experimental-scheduling

## Purpose and Applicability
Coordinate sequential robotic liquid-handling operations with shared thermal stages, incubation holds, and inter-layer drying pauses on a single-pipette automated platform.

## Scheduling Principles
1. **Sequential robotic execution:**
   - A single-pipette liquid handler performs one pipetting transfer at a time; it cannot execute independent liquid transfers simultaneously.
   - Organize multi-condition batches as sequential pipetting followed by shared passive operations (batch heating, cooling, or drying holds).
2. **Coordinated batch heating:**
   - A single temperature module heats all tubes in its aluminum block to the same temperature simultaneously.
   - Complete **all** reagent additions and per-tube mixing across the batch *before* ramping the heater to the target temperature.
   - Hold at the target temperature for the full heating duration, deactivate the heater, and execute any requested cooling or incubation wait *before* aspirating from any synthesized tube.
3. **Staged printing and drying:**
   - When printing multiple layers onto a substrate, complete each layer pass and apply the requested drying delay between consecutive layers.
   - When a workflow overprints a second material (e.g., an analyte or dye) onto a base layer (e.g., nanoparticles), schedule **all base-layer jobs and any inter-stage wait before** scheduling the overprint jobs.
4. **Thermal and timing bounds:**
   - Confirm requested temperatures fall within the hot plate's configured `[min_temperature_c, max_temperature_c]` range and durations are strictly positive and within maximum allowed bounds.
