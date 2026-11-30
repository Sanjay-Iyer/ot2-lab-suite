# Sample and plate mapping

**Name:** sample-mapping

## Purpose and applicability
Preserve the correspondence among scientific sample identities, dilution factors, preparation wells and optional downstream destinations. Applicable to dilution-only calibration preparation as well as printing workflows.

## Required information
Sample list, factors, preparation wells, requested downstream destinations and any explicit ordering, ranges or replicate placement. Obtain valid position geometry from the configured labware.

## Scientific principles
Each association is explicit: sample -> factor -> preparation well -> downstream destination. A list described as “respectively” preserves its stated ordering. Plate wells and paper positions are different namespaces even when their labels look alike.

## Procedural guidance
Expand only unambiguous, supported well ranges in their stated row/column direction. Preserve named nonadjacent positions and source-to-destination pairs; do not replace them with contiguous defaults. Check duplicate preparation wells, repeated destinations, missing sources, conflicting assignments and incomplete pairings. Represent the complete requested mapping in set_experiment_plan and inspect the resolved mapping returned by validation. Replicate counts must not be confused with dilution factors or drops stacked at one position.

## Relevant tools and dependencies
set_experiment_plan; validate_current_configuration. Compose with independent-dilution, paper-printing or another downstream workflow as needed.

## Constraints and error handling
The existing dilution backend places a series in one plate column with selectable rows; do not silently move a requested multi-column series. Use only mappings/replicate placements supported by the compiler. Ask for clarification when range direction, duplicate destinations or replicate placement changes scientific meaning.
