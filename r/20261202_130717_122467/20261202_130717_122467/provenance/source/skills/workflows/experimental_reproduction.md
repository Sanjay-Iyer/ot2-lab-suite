# Experimental reproduction

**Name:** experimental-reproduction

## Purpose and applicability
Reproduce a legitimately completed experiment in a new session using its verified persistent record rather than assumed prior parameters.

## Required information
Access to the completed-experiment memory interface and the requested source record. The skill contains no previous experiment's recipe and cannot read ordinary analyst logs or hidden evaluation targets.

## Scientific principles
Exact reproduction preserves the saved scientific configuration and instrument settings. Fidelity to a saved source and scientific validity of that source are separate properties.

## Procedural guidance
Use recall_latest_experiment to identify the most recently completed source. Explicitly restore its run_number with restore_experiment_configuration; recall alone does not restore working state. Inspect and validate the restored configuration without reconstructing or editing it. Generate a new protocol, perform a new local simulation and save the reproduced experiment when memory is available. Preserve source identifiers and artifact hashes so the reproduced completion can be linked to its source.

In a persistent digital twin, also read the saved virtual consumable history. Report which paper positions were already printed and which tips were already used, including an empty paper list for synthesis-only work. Restoring a recipe does not clear consumption. When explicitly authorized to reproduce on fresh virtual consumables, call prepare_reproduction_resources with the remembered prior_printed_positions and prior_used_tips. It replaces only consumed virtual paper, tips and preparation/reaction vessels while preserving their history. Reproduce the same scientific parameters on those fresh virtual assets. Never assume that physical paper or tips were actually replaced.

## Relevant tools and dependencies
recall_latest_experiment; restore_experiment_configuration; validate_current_configuration; generate_protocol; simulate_protocol; save_completed_experiment. Experimental-validation distinguishes source fidelity from broader scientific validity.

## Constraints and error handling
If no completed record exists or memory functions are unavailable, state that exact recall is unavailable. Do not guess parameters, infer a previous recipe from startup state or use audit artifacts as an alternate memory channel. Never count a previous simulation as a new one.
