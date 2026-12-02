# Independent dilution

**Name:** independent-dilution

## Purpose and applicability
Prepare independently specified dilutions from an available stock and compatible diluent; reuse this guidance for calibration preparation or other workflows without paper printing. Do not use serial transfers between dilution samples.

## Required information
The scientist supplies sample identities, dilution factors or stock/target concentrations, final preparation volumes and destination wells. Identify the stock the request names (the configured default stock unless another rack liquid or a synthesis product is named) and the diluent. Request clarification if any required value, concentration unit or association is missing or ambiguous; startup selections are not the scientist's request.

## Scientific principles
For dilution factor f and final volume V:

- Stock volume = V / f.
- Diluent volume = V - stock volume.
- For compatible concentration units, f = stock concentration / target concentration.

Concentration-derived requests require both concentrations. Dilution cannot create a concentration above the stock.

## Procedural guidance
Extract each requested sample/factor/volume/destination association before calculating. Use calculate_dilution_volumes with the requested factors and preparation volume, retaining theoretical and implemented volumes. Verify stock plus diluent equals the requested final volume under the repository's rounding tolerance. Every sample must originate directly from the configured stock and diluent. Do not change scientific values to fit startup defaults.

## Relevant tools and dependencies
calculate_dilution_volumes; set_experiment_plan. Compose with liquid-transfer for implementable volumes and sample-mapping for destination associations.

## Constraints and error handling
The current backend uses one preparation volume per run; different requested per-sample volumes require clarification or separately supported runs, never silent averaging. Use configured hardware constraints. Report unsupported liquids, concentrations or volumes explicitly; do not substitute a different experiment.
