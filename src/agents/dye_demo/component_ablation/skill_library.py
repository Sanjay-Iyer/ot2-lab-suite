"""Agent-facing reusable skill discovery. No experiment IDs, recipes or evaluator imports."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.component_ablation.standardized_support import FinalAnswer, ScientificPlan, canonical, sha_file, digest

STUDY_VERSION = "nanodrop-modular-4.0.0"
INDEX = "skills/SKILLS_INDEX.md"
SKILLS = {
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
DEPENDENCIES = {"nanodrop": _DILUTION_MODULES,
                "nanoparticle-workflow": ("nanoparticle-synthesis", "hot-plate-heating", *_DILUTION_MODULES)}


def component_hashes() -> dict[str, Any]:
    """Reporting metadata only; no file contents or paths become agent history."""
    return {"skills": {path: sha_file(REPO / path) for path in (INDEX, *SKILLS.values())},
            "plan_schema": digest(ScientificPlan.model_json_schema()),
            "response_schema": digest(FinalAnswer.model_json_schema()),
            "implementation": {path: sha_file(REPO / path) for path in (
                "src/agents/dye_demo/component_ablation/standardized_agent.py",
                "src/agents/dye_demo/component_ablation/batch_runtime.py",
                "src/agents/dye_demo/component_ablation/batch_transport.py",
                "src/core/config.py",
                "src/agents/dye_demo/component_ablation/standardized.py",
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
                "src/protocols/printing/14_ai_agent_synthesis_dilution_print.py")}}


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
              "If required information, capability or history is unavailable, explain it rather than guessing.\n\n"
              "INSTRUMENT CONFIGURATION\n" + setup_lines(tools.initial) + "\n")
    if tools.resources:
        prompt += ("\nDIGITAL TWIN: successful simulations record virtual paper, tip and vessel usage across sessions. "
                   "Reloading a recipe never clears usage. Resource replacement is explicit and virtual only; "
                   "physical consumables are never changed.\n")
    if tools.components["skills"]:
        prompt += "\nPROCEDURAL SKILL INDEX\n" + (REPO / INDEX).read_text(encoding="utf-8")
    if tools.components["schema"]:
        prompt += ("\nSTRUCTURED PLAN INTERFACE\nset_experiment_plan takes a plan string containing JSON satisfying this schema. "
                   "It specifies representation, not the scientist's answer:\n" + canonical(ScientificPlan.model_json_schema()) +
                   "\nFINAL RESPONSE INTERFACE\nReturn one raw JSON object satisfying:\n" + canonical(FinalAnswer.model_json_schema()))
    else:
        prompt += ("\nPLAIN PLAN INTERFACE\nThe plan string is ordinary prose or a scientific table. State each factor-to-plate-well and "
                   "plate-well-to-paper-position association explicitly, preparation and drop volumes with units, drops per position and replicates. "
                   "Give an ordinary-language final response supported by actual tool evidence.\n")
    return prompt
