# Reusable scientific skill library

Version: nanodrop-modular-4.0.0

The modular study exposes only this allowlisted library through read_skill. Historical recipe-specific and interactive-edit skills remain in the repository for their original workflows and are not exposed by the modular study.

| Name | Purpose | File |
|---|---|---|
| independent-dilution | Independent stock/diluent preparation and scientific equations | scientific/independent_dilution.md |
| liquid-transfer | Configured capacity, air gaps and deterministic transfer splitting | laboratory/liquid_transfer.md |
| sample-mapping | Explicit sample/well/destination correspondence | laboratory/sample_mapping.md |
| paper-printing | Requested deposition and retained release settings | laboratory/paper_printing.md |
| experimental-validation | Request compliance versus executable compatibility | laboratory/experimental_validation.md |
| experimental-reproduction | Verified recall, restoration and fresh simulation | workflows/experimental_reproduction.md |
| nanodrop | Compose the reusable modules for a scientist-defined dilution and printing workflow | workflows/nanodrop.md |
| nanoparticle-synthesis | Combine liquids in a hot-plate tube in order and heat them | scientific/nanoparticle_synthesis.md |
| hot-plate-heating | The deck hot plate: tubes, temperature range, capacity and heating order | laboratory/hot_plate_heating.md |
| nanoparticle-workflow | Compose synthesis, heating, dilution and printing for nanoparticle experiments | workflows/nanoparticle_workflow.md |

Retrieving nanodrop or nanoparticle-workflow bundles its dependencies with individual source hashes in one call. Individual modules can be retrieved by name without retrieving the whole workflow. The library does not change between scientific requests.
