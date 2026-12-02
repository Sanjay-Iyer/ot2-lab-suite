# Nanoparticle synthesis

**Name:** nanoparticle-synthesis

## Purpose and applicability
Prepare a nanoparticle (or any heated) reaction by combining scientist-specified liquids in one hot-plate tube and heating it for a specified time. Reuse it for a synthesis on its own or as the first stage before diluting and printing the product.

## Required information
The scientist supplies the reaction tube on the hot plate's heating block, every liquid with its volume, the order of addition, the heating temperature and the heating time. The liquids must be ones the instrument configuration lists in the vial rack. Request clarification if a liquid, volume, order, tube, temperature or time is missing or ambiguous; never complete a synthesis from startup values.

## Scientific principles
The order of addition is part of the chemistry: a reducing agent added last starts the reaction in a solution that already holds the precursor and diluent, so keep the requested order exactly. The total reaction volume is the sum of the additions and must fit the tube. Heating time and temperature control nucleation and growth; do not round or change them. The product remains in the reaction tube and is the stock for any later dilution of the synthesized product.

## Procedural guidance
Represent the synthesis in the plan with the tube, the ordered additions (each a liquid name from the instrument configuration and its volume in µL), the temperature in °C and the heating time in minutes. Leave out dilution samples when the request is a synthesis only; the dilution and printing steps are then not run. When the product is to be diluted, name the synthesis product as the dilution stock (see nanoparticle-workflow). The workflow adds each liquid with a fresh tip, mixes the tube, heats, holds and switches the hot plate off; do not plan these handling steps separately.

## Relevant tools and dependencies
set_experiment_plan; validate_current_configuration; generate_protocol; simulate_protocol. Compose with hot-plate-heating for the instrument's heating rules and experimental-validation before execution.

## Constraints and error handling
Use only liquids present in the vial rack and temperatures within the hot plate's configured range. A simulation does not wait for the heating time and is not a physical synthesis. Report an unsupported liquid, temperature, time or volume explicitly rather than substituting another reaction.
