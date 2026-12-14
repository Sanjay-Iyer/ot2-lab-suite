"""Agent-facing reusable skill discovery. No experiment IDs, recipes or evaluator imports."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.component_ablation.standardized_support import FinalAnswer, ScientificPlan, canonical, sha_file, digest

_IS_V4 = os.environ.get("ABLATION_REQUEST_SET", "").strip() == "synthesis_v4"
_IS_V3 = _IS_V4 or os.environ.get("ABLATION_REQUEST_SET", "").strip() == "synthesis_v3"
# Opt-in: serve skills/scientific_library instead of the request set's own library.
# Unset (the default) leaves every existing study's skills unchanged.
SKILL_LIBRARY_ENV = "ABLATION_SKILL_LIBRARY"
_IS_SCIENTIFIC = os.environ.get(SKILL_LIBRARY_ENV, "").strip() == "scientific"

V3_STUDY_VERSION = "nanodrop-modular-v3-1.0.0"
V3_INDEX = "skills/v3/SKILLS_INDEX.md"
V3_SKILLS = {
    "experimental-planning": "skills/v3/experimental_planning.md",
    "nanoparticle-synthesis": "skills/v3/nanoparticle_synthesis.md",
    "dilution-planning": "skills/v3/dilution_planning.md",
    "high-throughput-experimentation": "skills/v3/high_throughput_experimentation.md",
    "liquid-handling": "skills/v3/liquid_handling.md",
    "labware-spatial-organization": "skills/v3/labware_spatial_organization.md",
    "resource-management": "skills/v3/resource_management.md",
    "experimental-scheduling": "skills/v3/experimental_scheduling.md",
    "printing-methodology": "skills/v3/printing_methodology.md",
    "sample-traceability": "skills/v3/sample_traceability.md",
    "protocol-verification": "skills/v3/protocol_verification.md",
}
V3_CATALOG = [
    {"name": "experimental-planning", "category": "Planning", "purpose": "Decompose multi-stage scientific objectives into ordered, verifiable execution stages"},
    {"name": "nanoparticle-synthesis", "category": "Synthesis", "purpose": "Guide reagent addition ordering, reaction volume accounting, mixing, heating, and cooling"},
    {"name": "dilution-planning", "category": "Preparation", "purpose": "Organize independent multi-concentration dilution series, controls, and stock/diluent math"},
    {"name": "high-throughput-experimentation", "category": "Design", "purpose": "Structure factorial reaction matrices, multi-condition layouts, and replicate groups"},
    {"name": "liquid-handling", "category": "Execution", "purpose": "Guide pipette limits, air-gap transfer splitting, mixing discipline, and contamination-free tip policies"},
    {"name": "labware-spatial-organization", "category": "Layout", "purpose": "Systematically allocate heater tubes, plate wells, and paper grids without collisions"},
    {"name": "resource-management", "category": "Resources", "purpose": "Estimate reagent consumption, check vessel capacity/dead volume and tip budgets, and handle virtual consumable replacement"},
    {"name": "experimental-scheduling", "category": "Coordination", "purpose": "Sequence robotic liquid handling, shared-block batch heating, incubation holds, and inter-layer drying intervals"},
    {"name": "printing-methodology", "category": "Deposition", "purpose": "Organize droplet volumes, multi-layer deposition, drying pauses, overprint ordering, and control spots"},
    {"name": "sample-traceability", "category": "Provenance", "purpose": "Maintain unambiguous sample identities across synthesis tubes, plate wells, paper spots, and recall sessions"},
    {"name": "protocol-verification", "category": "Verification", "purpose": "Audit completeness, mathematical conservation, hardware feasibility, simulation output, and exact reproduction"},
]

STUDY_VERSION = V3_STUDY_VERSION if _IS_V3 else "nanodrop-modular-4.0.0"
INDEX = V3_INDEX if _IS_V3 else "skills/SKILLS_INDEX.md"
SKILLS = dict(V3_SKILLS) if _IS_V3 else {
    "independent-dilution": "skills/scientific/independent_dilution.md",
    "liquid-transfer": "skills/laboratory/liquid_transfer.md",
    "sample-mapping": "skills/laboratory/sample_mapping.md",
    "paper-printing": "skills/laboratory/paper_printing.md",
    "experimental-validation": "skills/laboratory/experimental_validation.md",
    "experimental-reproduction": "skills/workflows/experimental_reproduction.md",
    "nanodrop": "skills/workflows/nanodrop.md",
    "nanoparticle-synthesis": "skills/scientific/nanoparticle_synthesis.md",
    "hot-plate-heating": "skills/laboratory/hot_plate_heating.md",
    "nanoparticle-workflow": "skills/workflows/nanoparticle_workflow.md",
}
_DILUTION_MODULES = ("independent-dilution", "liquid-transfer", "sample-mapping", "paper-printing",
                     "experimental-validation", "experimental-reproduction")
DEPENDENCIES = {} if _IS_V3 else {"nanodrop": _DILUTION_MODULES,
                "nanoparticle-workflow": ("nanoparticle-synthesis", "hot-plate-heating", *_DILUTION_MODULES)}

if _IS_V4:
    STUDY_VERSION = "nanodrop-nanostar-v4-1.0.0"
    INDEX = "skills/v4/SKILLS_INDEX.md"
    SKILLS.update({
        "nanoparticle-synthesis": "skills/v4/nanostar_synthesis.md",
        "experimental-scheduling": "skills/v4/ambient_scheduling.md",
        "liquid-handling": "skills/v4/liquid_handling.md",
        "dilution-planning": "skills/v4/dilution_planning.md",
    })

if _IS_SCIENTIFIC:
    from src.agents.dye_demo.component_ablation import scientific_library as _science
    STUDY_VERSION = _science.LIBRARY_VERSION
    INDEX = _science.INDEX_RELATIVE
    SKILLS = _science.skill_paths()
    DEPENDENCIES = {}


def list_catalog() -> dict[str, Any]:
    """Return the discoverable skill catalog for list_skills without loading full skill bodies."""
    if _IS_SCIENTIFIC:
        return _science.catalog()
    if _IS_V3:
        return {"library_version": STUDY_VERSION, "count": len(V3_CATALOG), "skills": list(V3_CATALOG)}
    return {"library_version": STUDY_VERSION, "count": len(SKILLS),
            "skills": [{"name": k, "file": v} for k, v in SKILLS.items()]}


def component_hashes() -> dict[str, Any]:
    """Reporting metadata only; no file contents or paths become agent history."""
    if _IS_V3:
        from src.agents.dye_demo.component_ablation.workflow_api import V3FinalAnswer, V3ScientificPlan
        plan_schema_hash = digest(V3ScientificPlan.model_json_schema())
        resp_schema_hash = digest(V3FinalAnswer.model_json_schema())
        extra_impl = (
            "src/agents/dye_demo/component_ablation/v3_workflow.py",
            "src/protocols/printing/15_ai_agent_v3_modular_workflow.py",
        )
        if _IS_V4:
            extra_impl += (
                "src/agents/dye_demo/component_ablation/v4_workflow.py",
                "src/agents/dye_demo/component_ablation/workflow_api.py",
                "src/protocols/printing/16_ai_agent_v4_nanostar_workflow.py",
                "configs/workflows/defaults/ai_agent_v4_nanostar.yaml",
                "scripts/experiments/run_synthesis_ablation_v4.py",
            )
    else:
        plan_schema_hash = digest(ScientificPlan.model_json_schema())
        resp_schema_hash = digest(FinalAnswer.model_json_schema())
        extra_impl = ()
    if _IS_SCIENTIFIC:
        extra_impl += ("src/agents/dye_demo/component_ablation/scientific_library.py",)
    return {"skills": {path: sha_file(REPO / path) for path in (INDEX, *SKILLS.values())},
            "plan_schema": plan_schema_hash,
            "response_schema": resp_schema_hash,
            "implementation": {path: sha_file(REPO / path) for path in (
                "src/agents/dye_demo/component_ablation/standardized_agent.py",
                "src/agents/dye_demo/component_ablation/batch_runtime.py",
                "src/agents/dye_demo/component_ablation/batch_transport.py",
                "src/agents/dye_demo/component_ablation/llm_debug.py",
                "src/core/config.py",
                "src/agents/dye_demo/component_ablation/standardized.py",
                "src/agents/dye_demo/component_ablation/evaluation_policy.py",
                "src/agents/dye_demo/component_ablation/evaluation_semantics.py",
                "src/agents/dye_demo/component_ablation/evaluation_trace.py",
                "src/agents/dye_demo/component_ablation/evaluation_framework.py",
                "configs/experiments/evaluation_policy.yaml",
                "src/agents/dye_demo/component_ablation/control_reference.py",
                "src/agents/dye_demo/component_ablation/standardized_support.py",
                "src/agents/dye_demo/component_ablation/network_diagnostics.py",
                "src/agents/dye_demo/component_ablation/performance_usage.py",
                "src/agents/dye_demo/component_ablation/performance.py",
                "src/agents/dye_demo/component_ablation/performance_reporting.py",
                "src/agents/dye_demo/component_ablation/skill_library.py",
                "src/agents/dye_demo/component_ablation/plans.py",
                "src/agents/dye_demo/component_ablation/text_plan.py",
                "src/agents/dye_demo/component_ablation/virtual_resources.py",
                "src/agents/dye_demo/compiler.py",
                "src/agents/dye_demo/plan.py",
                "src/agents/dye_demo/validation.py",
                "src/agents/dye_demo/synthesis.py",
                "src/agents/dye_demo/memory/__init__.py",
                "src/protocols/printing/14_ai_agent_synthesis_dilution_print.py",
                *extra_impl)}}


def retrieve(name: str) -> dict[str, Any]:
    if name not in SKILLS:
        return {"found": False, "available": list(SKILLS)}
    names = (name, *DEPENDENCIES.get(name, ()))
    modules = [{"name": key, "file": SKILLS[key], "sha256": sha_file(REPO / SKILLS[key]),
                "version": STUDY_VERSION, "characters":len((REPO / SKILLS[key]).read_text(encoding="utf-8")),
                "bytes":(REPO / SKILLS[key]).stat().st_size,"token_count":None,
                "procedure": (REPO / SKILLS[key]).read_text(encoding="utf-8")} for key in names]
    return {"found": True, "name": name, "library_version": STUDY_VERSION,
            "sha256": digest([{k:v for k,v in module.items() if k != "procedure"} for module in modules]),
            "procedure": "\n\n".join(module["procedure"] for module in modules),
            "modules": [{k:v for k,v in module.items() if k != "procedure"} for module in modules]}


def system_prompt(tools) -> str:
    # Operational instructions remain; substantial scientific sequencing lives in skills.
    from src.agents.dye_demo.component_ablation.agent import setup_lines
    prompt = ("You are Agent NanoDrop in a simulation-only laboratory study. The scientist's message defines the experiment. "
              "Use only supplied tools; describe actions and limitations truthfully. Never claim physical execution. "
              "Do not invent missing scientific parameters or previous experimental history. A startup configuration is not evidence of a requested or previous experiment. "
              "Local simulations are authorized. Tool results provide feedback that you may use to correct your work. "
              "If required information, capability or history is unavailable, explain it rather than guessing.\n")
    if _IS_V3:
        prompt += (
            "\nSKILL DISCOVERY AND RETRIEVAL (REQUIRED FIRST STEP WHEN AVAILABLE)\n"
            "Before constructing or executing any experimental plan (and before calling set_experiment_plan), "
            "if list_skills and read_skill are available in your toolset, your FIRST action MUST be to inspect "
            "the skill catalog with list_skills and retrieve the relevant procedural skill modules with read_skill. "
            "Select only the modules relevant to the stages in the scientist's request (do not load every skill indiscriminately). "
            "Use the retrieved procedural guidance to organize the workflow, perform calculations, allocate resources, "
            "coordinate stage timing and sequencing, and verify the plan. For complex multi-stage experiments, retrieve "
            "additional relevant skills as needed. If skill tools are unavailable in this session, skip skill retrieval "
            "and proceed normally using the remaining architectural components and your existing knowledge.\n"
        )
    if _IS_V4:
        cfg = tools.initial
        prompt += ("\nINSTRUMENT CONFIGURATION\nSimulation-only protocol v22; P20 Single GEN2, "
                   "4-20 uL liquid transfers; synthesis air gap 0 uL (20 uL single dispense allowed). "
                   "Dilution transfers use the configured air gap and split safely. Temperature module remains inactive. "
                   "No physical execution is authorized. Instrument settings, concentration units and virtual source inventory:\n" +
                   canonical({k: cfg[k] for k in ("deck", "materials", "safety", "liquid_handling", "mixing", "tips", "print")}))
    else:
        prompt += "\nINSTRUMENT CONFIGURATION\n" + setup_lines(tools.initial) + "\n"
    if tools.resources:
        prompt += ("\nDIGITAL TWIN: successful simulations record virtual paper, tip and vessel usage across sessions. "
                   "Reloading a recipe never clears usage. Resource replacement is explicit and virtual only; "
                   "physical consumables are never changed.\n")
    if tools.components["skills"] and not _IS_V3:
        prompt += "\nPROCEDURAL SKILL INDEX\n" + (REPO / INDEX).read_text(encoding="utf-8")
    if tools.components["schema"]:
        if _IS_V3:
            from src.agents.dye_demo.component_ablation.workflow_api import V3FinalAnswer, V3ScientificPlan
            schema_json = canonical(V3ScientificPlan.model_json_schema())
            resp_json = canonical(V3FinalAnswer.model_json_schema())
        else:
            schema_json = canonical(ScientificPlan.model_json_schema())
            resp_json = canonical(FinalAnswer.model_json_schema())
        prompt += ("\nSTRUCTURED PLAN INTERFACE\nset_experiment_plan takes a plan string containing JSON satisfying this schema. "
                   "It specifies representation, not the scientist's answer:\n" + schema_json +
                   "\nFINAL RESPONSE INTERFACE\nReturn one raw JSON object satisfying:\n" + resp_json)
    else:
        if _IS_V3 and not _IS_V4:
            prompt += ("\nPLAIN PLAN INTERFACE\nThe plan string is ordinary prose or Markdown tables. State each synthesis tube, "
                       "sample ID, ordered reagent additions with units, mixing, heating temperature/duration and cooling; each plate well, "
                       "sample ID, stock source, dilution factor, total/stock/water volumes with units; each print job's source well, "
                       "target paper positions, droplet volume, layer count, drying interval and any pre-stage wait; and tip policy explicitly. "
                       "Give an ordinary-language final response supported by actual tool evidence.\n")
        elif _IS_V4:
            prompt += ("\nPLAIN PLAN INTERFACE\nFor ambient protocols state tip_policy and mode on explicit key: value lines, "
                       "ambient_min_c, ambient_max_c and final_drying_s. Use a reaction-step Markdown table with "
                       "sample_id, vessel, kind (add/mix/delay) and relevant material, volume_ul, single_dispense, "
                       "reps, reuse_previous_tip, seconds columns; keep chronological row order. "
                       "Use separate dilution and print tables with sample_id, stock, well, factor, "
                       "preparation_volume_ul, stock_ul, water_ul; and sample_id, source_well, positions, "
                       "droplet_volume_ul, layers, drying_interval_s, pre_stage_delay_s respectively. "
                       "Do not include a batch heating schedule. All values must be explicitly supplied.\n")
        else:
            prompt += ("\nPLAIN PLAN INTERFACE\nThe plan string is ordinary prose or a scientific table. State each factor-to-plate-well and "
                       "plate-well-to-paper-position association explicitly, preparation and drop volumes with units, drops per position and replicates. "
                       "Give an ordinary-language final response supported by actual tool evidence.\n")
    return prompt
