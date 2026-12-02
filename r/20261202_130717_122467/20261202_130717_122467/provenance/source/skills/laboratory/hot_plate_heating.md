# Hot-plate heating

**Name:** hot-plate-heating

## Purpose and applicability
Use the deck's hot plate, a temperature-controlled block of small reaction tubes, to heat a reaction tube for a set time. Applies to any workflow that heats liquids on the deck.

## Required information
The hot plate's deck slot, tube layout, working temperature range, tube capacity and minimum working volume come from the instrument configuration. The scientist supplies the tube, temperature and time.

## Scientific principles
The module reaches its block temperature setpoint before the timed hold, then is switched off. This does not measure the liquid temperature or verify reaction completion. Additions use the configured height above the assumed liquid surface and fresh tips per reagent to reduce contamination; actual liquid clearance requires physical geometry verification. A tube needs at least its minimum working volume to be mixed and drawn from, and never more than its capacity.

## Procedural guidance
Choose only the tube the scientist names. Check that the summed additions lie between the minimum working volume and the capacity, and that the temperature lies within the configured range. Heating happens after every addition and the mix, and before any later dilution or printing step. When later steps draw the product from the tube, they must leave at least the minimum working volume in it; validate_current_configuration reports a plan that would not.

## Relevant tools and dependencies
validate_current_configuration reports hot-plate, volume and temperature problems. Compose with nanoparticle-synthesis.

## Constraints and error handling
The hot plate's position, block, heights, capacity and temperature range are laboratory-owned and are never changed by a plan. Report an out-of-range temperature or volume rather than adjusting it.
