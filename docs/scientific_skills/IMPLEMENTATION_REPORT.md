# Scientific skills library — implementation report

Date: 11 December 2026 · Library version `scientific-library-1.0.0` · Simulation laptop only.
Nothing in this work contacted, configured or ran the physical OT-2.

## 1. What was built

A library of 25 Markdown skills in `skills/scientific_library/`, covering four areas:

- seedless gold–silver nanostar synthesis;
- adapting that synthesis to this laboratory's OT-2;
- experimental design;
- paper-based SERS, including Raman reporter overprinting.

The library is served to the ablation agent through the existing `list_skills` and `read_skill` tools. It is opt-in: set `ABLATION_SKILL_LIBRARY=scientific`. Without that setting, every existing study, skill library, protocol and configuration behaves exactly as before.

## 2. Files

**Created**

| Path | Purpose |
|---|---|
| `skills/scientific_library/INDEX.md` | Central index: evidence labels, the 25 skills, intent routing |
| `skills/scientific_library/<category>/README.md` (×4) | Category overviews (not skills; the loader skips them) |
| `skills/scientific_library/<category>/*.md` (×25) | The skills |
| `src/agents/dye_demo/component_ablation/scientific_library.py` | Registry: frontmatter parsing, `catalog()`, `validate()`, deterministic `search()` |
| `scripts/maintenance/scientific_skills.py` | Read-only CLI: `check`, `list [--json]`, `search`, `show` |
| `tests/test_scientific_skill_library.py` | 47 tests: metadata, loading, isolation, leakage guards, arithmetic, discovery |
| `docs/scientific_skills/IMPLEMENTATION_REPORT.md` | This report |
| `docs/scientific_skills/llm_discovery_smoke_test_20261211.json` | LLM discovery smoke-test record |

**Modified**: `src/agents/dye_demo/component_ablation/skill_library.py` only. The change is an opt-in hook, applied only when `ABLATION_SKILL_LIBRARY=scientific`:

- `SKILLS`, `INDEX`, `STUDY_VERSION` and `DEPENDENCIES` switch to the scientific library.
- `list_catalog()` returns `scientific_library.catalog()`.
- `component_hashes()` adds `scientific_library.py` to the implementation hashes.

`system_prompt()`, the tool definitions, schemas, evaluators, request sets, protocols and configurations were not changed.

## 3. Directory tree

```
skills/scientific_library/
├── INDEX.md
├── nanoparticle_synthesis/
│   ├── README.md
│   ├── nanostar_synthesis_sop.md          nanostar-synthesis-sop
│   ├── synthesis_method_selection.md      synthesis-method-selection
│   ├── nanostar_formation_mechanism.md    nanostar-formation-mechanism
│   ├── reagent_functions.md               reagent-functions
│   ├── reagent_order_and_timing.md        reagent-order-and-timing
│   ├── reaction_scaling.md                reaction-scaling
│   ├── working_stock_preparation.md       working-stock-preparation
│   ├── nanostar_parameter_optimization.md nanostar-parameter-optimization
│   ├── characterization.md                nanoparticle-characterization
│   ├── nanostar_troubleshooting.md        nanostar-troubleshooting
│   └── references.md                      scientific-references
├── laboratory_automation/
│   ├── README.md
│   ├── robotic_synthesis_adaptation.md    robotic-synthesis-adaptation
│   ├── time_sensitive_reactions.md        time-sensitive-reactions
│   ├── pipette_volume_management.md       pipette-volume-management
│   ├── mixing_strategies.md               mixing-strategies
│   ├── contamination_management.md        contamination-management
│   └── resource_planning.md               resource-planning
├── experimental_design/
│   ├── README.md
│   ├── factorial_experimental_design.md   factorial-experimental-design
│   ├── experimental_controls.md           experimental-controls
│   └── replicates_and_reproducibility.md  replicates-and-reproducibility
└── sers/
    ├── README.md
    ├── sers_fundamentals.md               sers-fundamentals
    ├── paper_substrate_preparation.md     paper-substrate-preparation
    ├── nanoparticle_deposition.md         nanoparticle-deposition
    ├── raman_reporter_preparation.md      raman-reporter-preparation
    └── sers_troubleshooting.md            sers-troubleshooting
```

The repository already has skill folders such as `skills/v3/` and `skills/v4/`; this library follows the same flat Markdown convention. The prompt's suggested `skills/INDEX.md` became `skills/scientific_library/INDEX.md`, because `skills/` already holds a `SKILLS_INDEX.md` and several other loaders. File names follow the prompt's suggested layout. Skill names are kebab-case; the one renamed file is `characterization.md`, whose skill is `nanoparticle-characterization`.

## 4. Skill metadata and descriptions

Every skill has YAML frontmatter with these fields:

- `name`, `title`, `domain: scientific_library`, `category`;
- `description` (≤260 characters);
- `keywords`;
- `use_when` (≤3 items);
- `related_skills`, `references`;
- `validation_status`.

`validation_status` takes one of four values:

- `literature_verified`: checked against the cited methods section.
- `established_principles`: textbook science or engineering.
- `proposed_robotic_adaptation`: designed for this OT-2 and **not experimentally validated**.
- `lab_specific_guidance`: this laboratory's configuration or observations.

Within a skill, inline tags such as **[Literature]**, **[Proposed]** and **[Computed]** mark the evidence for individual sections. `INDEX.md` gives a one-line "covers" description of every skill. The distribution of statuses is:

| Status | Skills |
|---|---|
| literature_verified (2) | synthesis-method-selection, scientific-references |
| proposed_robotic_adaptation (4) | nanostar-synthesis-sop, robotic-synthesis-adaptation, mixing-strategies, paper-substrate-preparation |
| established_principles (19) | all other skills |

`lab_specific_guidance` is not used as a whole-skill status. Inside principle skills, laboratory-specific and OT-2-specific content is marked in one of three ways:

- a section heading, such as "Proposed OT-2 conditions" in nanoparticle-deposition;
- an inline evidence tag;
- a `LabConfig` or `LabRaman` citation.

Marking is not uniform across every paragraph. `python scripts/maintenance/scientific_skills.py list` prints each skill's status.

The SOP has the requested sections:

- **A.** Objective.
- **B.1** Literature table. **B.2** Why the literature batch is not run as written on this OT-2. **B.3** Proposed OT-2 formulation.
- **C.** Steps 0–9, each described in the 14 requested fields.
- **D.** Critical requirements.
- **E.** Expected results and characterization.
- **F.** Reusable YAML template.

Both troubleshooting skills use the requested seven-part structure. `reaction-scaling` gives the equations and worked examples; no precomputed matrices are included.

## 5. Discovery and retrieval (progressive disclosure)

1. **Discover.**
   - In v3/v4-style configurations, `list_skills` returns `scientific_library.catalog()`. That is name, category, description, keywords and use_when for the 25 skills (16,869 characters), with no bodies and no citations.
   - In the original modular configuration, `list_skills` is not bound. Instead, the existing harness places `INDEX.md` in the prompt, but **only when the skills component is enabled**.
2. **Retrieve.** `read_skill(name)` returns one skill body, through the existing `retrieve()` with its allowlist and SHA-256 hashing. Names outside the library are refused. That includes paths, `INDEX`, and the v4 `nanoparticle-synthesis` skill.
3. **Expand.** Each skill lists `related_skills`, which the agent may retrieve next. Each skill is self-contained; `DEPENDENCIES` is empty, so nothing is auto-concatenated.

**Isolation of the without-skills condition** relies on three facts:

- With `components["skills"] = False`, `list_skills` and `read_skill` are not bound.
- The system prompt and tool set are byte-identical with and without `ABLATION_SKILL_LIBRARY=scientific`. This holds for the modular and synthesis_v4 request sets, and was tested.
- No library content is placed in the system prompt, schemas, tool descriptions or validation messages.

The other skill loaders (`src/agents/dye_demo/skills`, `src/labware/skills.py`, `src/printing/skills.py`) only glob `skills/*/SKILL.md`. The library has no `SKILL.md` files, so they cannot see it (tested).

**Turning it on** for an ablation run on this simulation laptop: set the variable in the same shell before starting the runner, for example `$env:ABLATION_SKILL_LIBRARY = "scientific"`, alongside the study's existing `ABLATION_REQUEST_SET`.

## 6. Sources and the selected reference

The primary procedure was verified in the full text of two papers:

- **Deriu & Fabris 2025**, *J. Phys. Chem. C* 129, 10163 ([10.1021/acs.jpcc.5c01965](https://doi.org/10.1021/acs.jpcc.5c01965)), §2.2 Synthesis of Nanostars.
- **Deriu, Bracho & McCord 2022**, *J. Phys. Chem. C* 126, 2023 ([10.1021/acs.jpcc.1c08145](https://doi.org/10.1021/acs.jpcc.1c08145)), §2.2.1. Its stabilizer, shelf-life and reproducibility findings were also read.

Both follow He et al. 2015 ([10.1088/2040-8978/17/11/114013](https://doi.org/10.1088/2040-8978/17/11/114013)) and Cheng et al. 2012 ([10.1039/C1JM13937A](https://doi.org/10.1039/C1JM13937A)). This is an aqueous, room-temperature, seedless, surfactant-free silver-assisted Au–Ag route using only water, HAuCl4, AgNO3 and ascorbic acid.

- Supporting papers checked at full-methods level: Yuan 2012 and Phiri 2019 (mechanism, Ag+ role, addition speed).
- Read in part: Fales 2014 (silver-coated stars).
- Recorded at metadata level only: the rest (Cheng 2012, He 2015, Atta 2019, Xie 2007, Kumar 2008, Garcia-Leis 2013, the reviews, and the paper-SERS papers).

`scientific-references` records the check level and sections for every source. Silver-assisted, bimetallic, silver-coated and pure-silver nanostars are distinguished in `synthesis-method-selection`. Recipes from different papers are never merged without a label.

## 7. Literature formulation and proposed OT-2 adaptation

| | Literature (Deriu2025 §2.2 / Deriu2022 §2.2.1) | Proposed OT-2 (÷4) |
|---|---|---|
| Water | 1000 µL | 232 µL |
| HAuCl4 | 36 µL of 10 mM | 9 µL of 10 mM |
| AgNO3 | 2 µL of 10 mM | 5 µL of 1.0 mM (10× working stock) |
| Ascorbic acid | 6 µL of 100 mM, "all at once" | 15 µL of 10 mM (fresh 10× working stock), one bolus |
| Total | 1044 µL | 261 µL |
| Final Au / Ag / AA | 0.3448 mM / 19.16 µM / 0.5747 mM | identical |
| Mixing | vortex 10 s after Au+Ag; vortex 20 s after AA | pipette premix; immediate tube-specific pipette mix (proposed, not equivalent to vortexing) |
| Vessel | foil-wrapped glass vial | 1.5 mL polypropylene snap-cap tube in the aluminum block (configured) |

The two formulations share molar ratios: Au:Ag 18:1 and Au:AA 3:5. Expected literature outcome:

- a teal colloid, about 0.055 nM, with maximum extinction near 700 nm;
- as synthesized, ζ ≈ −20 mV, and the colloid coagulates without a stabilizer added after synthesis;
- stabilized colloids incubated for 12 h or more before use, and a ±15 nm LSPR batch tolerance.

The 4 µL ascorbic acid variant (pink spheres) is documented as a morphology control.

The OT-2 values were derived from three facts:

- the P20 range (1–20 µL nominal; a 4 µL configured minimum in recent synthesis configurations);
- the zero synthesis air gap;
- the aluminum-block tube capacity (1000 µL, 100 µL dead volume).

## 8. Assumptions

- Concentration-preserving scaling (same final concentrations and ratios) preserves morphology at 261 µL. This is plausible but not shown.
- Making the 10× AgNO3 and ascorbic acid working stocks fresh does not change the chemistry. Ascorbic acid is time-sensitive, so the skills require it to be fresh.
- A pipette premix plus an immediate post-trigger pipette mix can substitute for vortexing. This is the largest uncertainty.
- Polypropylene tubes, rather than glass, have no material effect. The skills recommend checking this.
- Hardware numbers come from this repository's configurations as of December 2026. The skills tell the agent that the configuration supplied in the session takes precedence.

## 9. Unverified parameters

- Supporting Information of both Deriu papers was not read. Stabilizer volumes (Deriu2022 Table S1), TEM yield and size distributions are therefore not reproduced.
- Synthesis temperature is not stated beyond "room temperature" in the sections read.
- Cheng2012 and He2015 were not read directly. Their claims are reported as Deriu2022 describes them.
- P20 accuracy figures come from a search summary of the Opentrons pipette table, not a direct page read.
- The "reaction within seconds" timescale is drawn from Yuan2012 and Phiri2019, which describe related syntheses, not this exact recipe.

## 10. Limitations

- No OT-2 nanostar or paper-SERS procedure here has been validated physically. A successful simulation shows that commands execute, not that nanostars or SERS enhancement result.
- Paper-SERS guidance mixes general literature with this laboratory's own observations (`raman/` analyses: the carbonate filler band near 1095 cm⁻¹, cellulose near 1375 cm⁻¹, integration-time normalization, detector saturation). Those observations are cited as `LabRaman`, not as literature.
- `search()` is a lexical ranker for maintenance and tests. The agent chooses skills from the catalog itself.

**Integration side effects to know about**

- `skill_library.py` changed, so its implementation hash changed. Existing control references will no longer match the hash, and the harness will ask for matching controls to be re-collected. This also applies to v3/v4 runs without the opt-in. Note that `skill_library.py` was already modified by the uncommitted v4 work.
- `scripts/experiments/validate_ablation_digital_twin.py` checks for the v4 `nanoparticle-synthesis` skill. That check will fail if it is run with `ABLATION_SKILL_LIBRARY=scientific`. Run it without the opt-in.

## 11. Tests and results (conda env `ai`, simulation laptop)

| Check | Result |
|---|---|
| `tests/test_scientific_skill_library.py` (47 tests) | 47 passed |
| `scientific_skills.py check` (`validate()`: unique names and titles, categories, statuses, cross-references, reference keys, backticked mentions, index ↔ files) | 25 skills, 0 problems |
| Targeted existing tests: modular, synthesis v2/v3/v4, standardized, component, control-reference ablation tests; dye-demo, printing, standard-printing and labware skill tests 390 passed (16 files, 5 min 17 s), 0 failed |
| Generated protocols / experiment history / vision outputs | unchanged (hash snapshot before and after) |

The new tests cover:

- metadata and a concise catalog;
- other loaders ignoring the library;
- default libraries unchanged without the opt-in (default, v3, v4);
- opt-in retrieval and refusal of foreign names;
- byte-identical no-skills prompt and tools;
- leakage guards: no well/position IDs, no sample IDs such as D01, no "Experiment X" labels, smoke questions absent;
- SOP and scaling arithmetic;
- discovery ranking.

To make the leakage guard strict, the SOP's subsections were relabelled B.1–B.3; they had been B1–B3, which look like well IDs.

## 12. Example retrieval traces

**Tool-level trace** (`ABLATION_SKILL_LIBRARY=scientific`, `ABLATION_REQUEST_SET=synthesis_v4`):

```
list_skills -> scientific-library-1.0.0, 25 entries, 16,869 chars
read_skill('pipette-volume-management') -> found, 4,392 chars, sha e1268d280621…
   related_skills: reaction-scaling, working-stock-preparation, robotic-synthesis-adaptation, resource-planning, contamination-management
read_skill('paper-substrate-preparation') -> found, 5,922 chars, sha 66c5f286d72c…
read_skill('nanoparticle-synthesis') -> found=False (v4 skill not reachable)
```

**LLM discovery smoke test.** gemini-3.1-flash-lite at temperature 0, given only the catalog and one question, asked which skills to read first. About 3.7k input tokens per question. Full record: `llm_discovery_smoke_test_20261211.json`.

| Question | Skills chosen |
|---|---|
| Chemicals required | nanostar-synthesis-sop, reagent-functions, synthesis-method-selection |
| Why order matters | reagent-order-and-timing, nanostar-formation-mechanism, nanostar-synthesis-sop |
| Scale to another volume | reaction-scaling, working-stock-preparation, nanostar-synthesis-sop |
| Volume below pipette minimum | pipette-volume-management, reaction-scaling, working-stock-preparation |
| Initiate several before mixing | reagent-order-and-timing, time-sensitive-reactions, nanostar-synthesis-sop |
| Parameters for morphology | nanostar-parameter-optimization, nanostar-formation-mechanism, nanostar-synthesis-sop, factorial-experimental-design |
| Paper-based SERS substrate | paper-substrate-preparation, nanoparticle-deposition, raman-reporter-preparation, sers-fundamentals |
| Weak Raman signal | sers-troubleshooting, sers-fundamentals, nanoparticle-characterization, paper-substrate-preparation |

All eight picks are appropriate. The deterministic `search()` ranks the expected skill first, or tied for first, for every question. The one tie is pipette-volume-management with reaction-scaling, for the below-minimum question.

These are discovery smoke tests, not the ablation benchmark, and none of the questions appears in the skills. Discovery was checked; answer quality after reading was not scored.

## 13. Validation recommendations (before relying on the robotic adaptation)

1. **Manual baseline.** Make the literature recipe by hand at 1044 µL with vortexing; record UV-vis (λmax, FWHM, colour) at 30 min and at 12 h or more.
2. **Manual scaled version.** Make the 261 µL formulation by hand with working stocks and vortexing. This isolates the effect of scale and working stocks.
3. **Mixing comparison.** Make the same 261 µL formulation by hand, but with pipette mixing only, to isolate the effect of the mixing method. Then a robotic simulation, then a supervised robotic run on the real-robot laptop, only after explicit confirmation.
4. **Acceptance criteria.** λmax within ±15 nm of the manual batch, no pink or sphere-like spectrum, and TEM on at least one batch per method for branching and yield.
5. **Reproducibility.** Make at least three independent batches per method on different days, with fresh ascorbic acid.
6. **Paper SERS.** Run blank paper, reporter-only and nanostar-only controls, compare counts per second, and check detector saturation before comparing signals.
7. **Library review.** Read the Deriu SI (Table S1) and Cheng2012/He2015 full text, then upgrade or correct the metadata-level statements.
