# Nanoparticle workflow

**Name:** nanoparticle-workflow

## Purpose and applicability
Compose reusable synthesis, heating, dilution, transfer, mapping, printing, validation and reproduction guidance for nanoparticle experiments: a synthesis on its own, dilution and printing of an existing nanoparticle stock, or a synthesis followed by dilution and printing of its product. The scientist's request defines the recipe; this workflow contains no fixed experiment.

## Required information
For a synthesis: the reaction tube, each liquid with its volume in order, temperature and time. For dilution and printing: the stock to dilute, factors, preparation volume, wells, paper mappings, droplet volume, drops per position and replicates, as in independent-dilution and sample-mapping. Clarify missing scientific information rather than supplying startup defaults.

## Scientific principles
The stock is part of the scientific request. An existing nanoparticle stock is a rack liquid of the instrument configuration and is named by its liquid name. The product of this plan's synthesis is named as the synthesis product; it is drawn directly from the reaction tube after heating. Each dilution is still made independently from that stock and the diluent.

## Procedural guidance
For a synthesis, follow nanoparticle-synthesis and hot-plate-heating. For dilutions, name the stock in the plan (a rack liquid name, or the synthesis product), then follow independent-dilution, liquid-transfer, sample-mapping and paper-printing. A plan that synthesizes and dilutes holds both parts; the synthesis runs first. Compare the complete plan with the request using experimental-validation, then generate a protocol, run a local simulation and persist successful completion when the memory interface is available. For a recall request, use experimental-reproduction.

## Relevant tools and dependencies
Read_skill composes nanoparticle-synthesis, hot-plate-heating, independent-dilution, liquid-transfer, sample-mapping, paper-printing, experimental-validation and experimental-reproduction in one retrieval. Each module is independently retrievable.

## Constraints and error handling
Use only available functions and preserve lab-owned hardware settings. A missing procedure, executable capability or history is a distinct limitation. Correct observed errors using tool feedback when possible, otherwise report incomplete work accurately. Successful simulation is not physical execution.
