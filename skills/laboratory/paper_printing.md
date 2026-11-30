# Paper printing

**Name:** paper-printing

## Purpose and applicability
Configure deposition of requested sample liquids onto paper using the existing deterministic NanoDrop protocol generator.

## Required information
Prepared source samples, source-to-paper mapping, droplet volume with units, drops per position, replicate count and sufficient available liquid. Instrument-specific release settings come from configuration, not the scientific skill.

## Scientific principles
Required liquid per sample is droplet volume multiplied by drops per position and the number of requested placements, including replicates. Repeated drops at one position and replicate positions are distinct concepts. Retain the exact requested source-to-destination associations.

## Procedural guidance
Extract the requested deposition specification and associate each source with its destinations. Check the complete plan for sufficient prepared volume and supported replicate placement. Set the scientific print fields using set_experiment_plan, then inspect validation output. Retain configured print height, air gap, release/push-out, blowout and post-dispense delay. Use generate_protocol and simulate_protocol rather than inventing an alternate executable path.

## Relevant tools and dependencies
set_experiment_plan; validate_current_configuration; generate_protocol; simulate_protocol. Depends on sample-mapping and liquid-transfer guidance; usable with previously prepared samples where the backend supports that mode.

## Constraints and error handling
The current backend uses one droplet volume per run. Do not silently substitute a different drop volume, paper position or sample when a request is unsupported. Treat simulation as software evidence only; it does not establish physical deposition accuracy or quality.
