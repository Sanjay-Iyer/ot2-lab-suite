# NanoDrop workflow

**Name:** nanodrop

## Purpose and applicability
Compose reusable dilution, transfer, mapping, printing, validation and reproduction guidance for scientist-defined stock/water experiments. The stock is the configured dye stock unless the request names another rack liquid. The scientist's request defines the recipe; this workflow contains no fixed experiment.

## Required information
Complete sample factors or concentrations, preparation volumes, preparation wells, source-to-paper mappings, droplet volumes, drops per position and replicates, plus the supplied instrument configuration. Clarify missing scientific information rather than supplying startup defaults.

## Scientific principles
Keep requested scientific values, reusable procedure, typed representation, deterministic execution, instrument settings and persistent state separate. No procedural guidance is an expected-answer oracle.

## Procedural guidance
For a new experiment, interpret the scientist's request using independent-dilution and sample-mapping. When the request dilutes a stock other than the configured default, name that rack liquid as the plan's stock. Obtain deterministic calculations and transfer checks using liquid-transfer. Configure printing using paper-printing. Compare the complete plan and resolved configuration against the request using experimental-validation. Generate a protocol, run a local simulation and persist successful completion when the memory interface is available. If persistence is unavailable, report the executed stage and the unsaved state separately.

For a recall request, use experimental-reproduction. Do not supply new scientific selections or reconstruct a recipe from this workflow.

## Relevant tools and dependencies
Read_skill composes the following reusable modules in one retrieval: independent-dilution, liquid-transfer, sample-mapping, paper-printing, experimental-validation and experimental-reproduction. Each module is independently retrievable and can be composed into another workflow; dilution and mapping do not require paper printing.

## Constraints and error handling
Use only available functions and preserve lab-owned hardware settings. A missing procedure, executable capability or history is a distinct limitation. Correct observed errors using tool feedback when possible, otherwise report incomplete work accurately. Successful simulation is not physical execution.
