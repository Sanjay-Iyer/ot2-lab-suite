# Scientific skills library

Version: scientific-library-1.0.0

Reusable scientific and laboratory knowledge for gold–silver nanostar synthesis, its
adaptation to the OT-2 liquid handler, experimental design, and paper-based SERS. Discover
skills from this index (or `list_skills`), then retrieve only the ones a question needs with
`read_skill(name)`. Combine several skills when a task spans synthesis, automation, design
and SERS. If no skill covers a question, say so rather than guessing.

The skills contain methods, principles, equations and one reference procedure. They do not
contain answers to particular experiments: adapt the reference procedure to each request's
objective, volumes, concentrations, hardware limits and resources, and compute values anew.

## Evidence labels

Each skill declares a `validation_status`, and sections are tagged where it matters:

| Status | Meaning |
|---|---|
| `literature_verified` | Checked against the cited paper's methods (see `scientific-references` for what was read) |
| `established_principles` | Textbook chemistry, physics, statistics or engineering practice |
| `proposed_robotic_adaptation` | Designed for this laboratory's OT-2 from literature and configuration; **not experimentally validated** |
| `lab_specific_guidance` | This laboratory's configuration or observations |

No OT-2 nanostar procedure in this library has been validated by a physical experiment.
Simulation success shows that commands execute, not that nanostars or SERS enhancement result.

## Skills

| Name | Category | Covers |
|---|---|---|
| nanostar-synthesis-sop | nanoparticle_synthesis | Reference seedless AuAg nanostar procedure: literature recipe, proposed OT-2 formulation, step details, constraints, template |
| synthesis-method-selection | nanoparticle_synthesis | Seedless vs seeded, silver-assisted vs bimetallic vs silver-coated vs silver nanostars; which to use |
| nanostar-formation-mechanism | nanoparticle_synthesis | Reduction, nucleation, growth, branching, role of silver, kinetics, shape–plasmon link |
| reagent-functions | nanoparticle_synthesis | What each reagent (and alternative-method reagent) does; effects of changing or omitting it |
| reagent-order-and-timing | nanoparticle_synthesis | Trigger identification, why order and delays matter, batch-adding pitfalls |
| reaction-scaling | nanoparticle_synthesis | Concentration-preserving scaling, stock/final calculations, below-minimum volumes, dilution math |
| working-stock-preparation | nanoparticle_synthesis | Preparing stocks and working stocks; amounts, freshness, light, on-/off-deck |
| nanostar-parameter-optimization | nanoparticle_synthesis | Parameters that tune morphology and optics; building a screening matrix |
| nanoparticle-characterization | nanoparticle_synthesis | UV-vis, TEM, EDX/XPS, zeta potential, SERS tests; what counts as evidence |
| nanostar-troubleshooting | nanoparticle_synthesis | Diagnosing colour, aggregation, morphology, reproducibility, order, timing, contamination, interruptions |
| scientific-references | nanoparticle_synthesis | Bibliography with DOIs and verification level |
| robotic-synthesis-adaptation | laboratory_automation | Manual-to-robot translation; hardware limits from configuration; positions, flow rates |
| time-sensitive-reactions | laboratory_automation | Scheduling after a trigger; elapsed vs programmed time; sequential vs batch |
| pipette-volume-management | laboratory_automation | Min/max volumes, air gaps, splitting, single dispenses, dead volume, capacity |
| mixing-strategies | laboratory_automation | Vortex vs stirring vs shaking vs pipette mixing; mixing settings and validation |
| contamination-management | laboratory_automation | Tip reuse rules, stock protection, vessels, water, blanks |
| resource-planning | laboratory_automation | Reagent, vessel, position, tip and time budgets; what to do when over capacity |
| factorial-experimental-design | experimental_design | Factors, responses, factorial/OFAT designs, confounding, randomization, separating deposition factors |
| experimental-controls | experimental_design | Synthesis and paper-SERS controls and what each isolates |
| replicates-and-reproducibility | experimental_design | Replicate types, sample identity and traceability, variability |
| sers-fundamentals | sers | LSPR, enhancement, hot spots, spacing, excitation wavelength, adsorption, enhancement factors |
| paper-substrate-preparation | sers | Paper SERS workflow, deposition order, overprinting, drying, controls |
| nanoparticle-deposition | sers | Deposited amount, layers, spot formation, drying intervals, liquid demand |
| raman-reporter-preparation | sers | Reporter choice, concentrations, solutions, usable bands on paper |
| sers-troubleshooting | sers | Weak/variable signals, substrate bands, fluorescence, saturation |

## Finding the right skills

Match the question's intent, not its wording; most tasks need two to four skills.

| Intent | Start with | Add when needed |
|---|---|---|
| Performing or planning the synthesis | nanostar-synthesis-sop | synthesis-method-selection, robotic-synthesis-adaptation |
| Purpose or effect of a chemical | reagent-functions | nanostar-formation-mechanism |
| Sequence of additions, waiting, adding a reagent to several vessels | reagent-order-and-timing | time-sensitive-reactions, mixing-strategies |
| New reaction size, stock strength, or a volume outside the pipette range | reaction-scaling | working-stock-preparation, pipette-volume-management, nanostar-synthesis-sop |
| Many reactions in one run; capacity, tips or run time | time-sensitive-reactions | resource-planning, contamination-management |
| Steering particle shape, branching or plasmon position | nanostar-parameter-optimization | nanostar-formation-mechanism, factorial-experimental-design |
| Designing an informative set of conditions | factorial-experimental-design | experimental-controls, replicates-and-reproducibility |
| Making paper SERS substrates, printing, overprinting reporters | paper-substrate-preparation | nanoparticle-deposition, raman-reporter-preparation, experimental-controls |
| Unexpected Raman results | sers-troubleshooting | sers-fundamentals, nanoparticle-characterization |
| Unexpected synthesis results | nanostar-troubleshooting | nanoparticle-characterization, reagent-order-and-timing |
| What proves a claim | nanoparticle-characterization | experimental-controls |
| Source of a value or claim | scientific-references | — |
| End-to-end synthesis → dilution → printing → measurement | nanostar-synthesis-sop | robotic-synthesis-adaptation, time-sensitive-reactions, resource-planning, paper-substrate-preparation, experimental-controls |

Hardware values in these skills describe this repository's configurations as of December
2026. The instrument configuration supplied in the session always takes precedence.
