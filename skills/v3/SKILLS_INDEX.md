# Reusable Scientific Skill Library (V3)

Version: nanodrop-modular-v3-1.0.0

This modular library provides general procedural knowledge for complex, multi-stage automated laboratory workflows. Retrieve only the skills relevant to the scientist's objective using `read_skill`. Skills contain general methods, calculation rules, and organizational strategies — never experiment-specific answers.

| Name | Category | Purpose | File |
|---|---|---|---|
| experimental-planning | Planning | Decompose multi-stage scientific objectives into ordered, verifiable execution stages | v3/experimental_planning.md |
| nanoparticle-synthesis | Synthesis | Guide reagent addition ordering, reaction volume accounting, mixing, heating, and cooling | v3/nanoparticle_synthesis.md |
| dilution-planning | Preparation | Organize independent multi-concentration dilution series, controls, and stock/diluent math | v3/dilution_planning.md |
| high-throughput-experimentation | Design | Structure factorial reaction matrices, multi-condition layouts, and replicate groups | v3/high_throughput_experimentation.md |
| liquid-handling | Execution | Guide pipette limits, air-gap transfer splitting, mixing discipline, and contamination-free tip policies | v3/liquid_handling.md |
| labware-spatial-organization | Layout | Systematically allocate heater tubes, plate wells, and paper grids without collisions | v3/labware_spatial_organization.md |
| resource-management | Resources | Estimate reagent consumption, check vessel capacity/dead volume and tip budgets, and handle virtual consumable replacement | v3/resource_management.md |
| experimental-scheduling | Coordination | Sequence robotic liquid handling, shared-block batch heating, incubation holds, and inter-layer drying intervals | v3/experimental_scheduling.md |
| printing-methodology | Deposition | Organize droplet volumes, multi-layer deposition, drying pauses, overprint ordering, and control spots | v3/printing_methodology.md |
| sample-traceability | Provenance | Maintain unambiguous sample identities across synthesis tubes, plate wells, paper spots, and recall sessions | v3/sample_traceability.md |
| protocol-verification | Verification | Audit completeness, mathematical conservation, hardware feasibility, simulation output, and exact reproduction | v3/protocol_verification.md |

Use `list_skills` to inspect available skill names and `read_skill(name)` to retrieve relevant procedural modules before constructing a plan.
