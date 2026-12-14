"""Standardized two-part study orchestration and independent evaluation. No robot runner imports."""
from __future__ import annotations

import argparse
import ast
import copy
import csv
import difflib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.component_ablation.plans import export_protocol, resolve, simulate_protocol, yaml_matches_protocol
from src.agents.dye_demo.component_ablation.text_plan import TextPlan, from_structured, operations_for, read_text_plan
from src.agents.dye_demo.component_ablation.standardized_support import (
    CONDITIONS, FAILURE_CATEGORIES, HARNESS_VERSION, NORMALIZATION_EXCLUSIONS,
    PART1_PROMPT, PART2_PROMPT, SKILL_RELATIVE, Events, ScientificPlan, dependencies, digest, normalize, now,
    scientific_checks, scrub, sha_file, write_json,
)
from src.agents.dye_demo.model import REPO, load_config
from src.agents.dye_demo.component_ablation.batch_runtime import prepare_batch, ReadinessError
from .evaluation_policy import VERSION as EVALUATOR_VERSION


def git(*arguments: str) -> str | None:
    try:
        return subprocess.check_output(["git", *arguments], cwd=REPO, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def simulator_version(interpreter: str) -> str:
    return subprocess.check_output([interpreter, "-c", "import importlib.metadata; print(importlib.metadata.version('opentrons'))"],
                                   text=True, timeout=30).strip()


def collection_output_root(requested: Path | None, profile: dict, *, modular: bool) -> Path:
    """Explicit CLI output wins; otherwise use the laptop profile's short root."""
    selected = requested if requested is not None else Path(
        profile.get("ablation_output_root") or ("ablation_results_generalized" if modular else "ablation_results_standardized"))
    selected = Path(selected)
    return selected if selected.is_absolute() else REPO / selected


def single_environment_python(requested: str | None = None) -> str:
    """Agent workers and simulator use the active Conda interpreter; never auto-switch environments."""
    active = str(Path(sys.executable).resolve())
    if requested and os.path.normcase(str(Path(requested).resolve())) != os.path.normcase(active):
        raise ValueError("This runner uses one Python environment for workers and simulation. "
                         "Activate the environment containing Opentrons and agent dependencies; "
                         "omit --simulator-python or supply the current sys.executable.")
    return active


def source_snapshot(root: Path, extra_paths=()) -> dict[str, str]:
    paths = {REPO / "scripts/experiments/run_standardized_ablation.py", REPO / SKILL_RELATIVE,
             REPO / "src/core/config.py", REPO / "scripts/manual/build_vial_dilution_print.py",
             REPO / "src/protocols/printing/13_ai_agent_dilution_print_demo.py",
             REPO / "configs/experiments/evaluation_policy.yaml",
             REPO / "requirements.txt", REPO / "requirements-ot2-api-2.15.txt"}
    paths.update(REPO / path for path in extra_paths)
    for directory, pattern in (("src", "*.py"), ("labware", "*.json")):
        paths.update((REPO / directory).rglob(pattern))
    hashes = {}
    for path in sorted(paths):
        relative = path.relative_to(REPO)
        target = root / "provenance" / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        hashes[relative.as_posix()] = sha_file(path)
    return hashes


def expected_configuration(base: dict[str, Any]):
    # Independent scientific oracle. Never supplied to an agent context or tool.
    target = TextPlan(dilutions={"B10": 3.0, "D10": 7.0, "F10": 12.0},
                      prints=[("B10", "A2"), ("D10", "C2"), ("F10", "E2")], total_volume_ul=140.0,
                      droplet_volume_ul=4.0, drops_per_position=1, replicates=1)
    result = resolve(operations_for(target), base)
    if not result.ok:
        raise ValueError("Standardized design is incompatible with existing hardware: " + "; ".join(result.errors))
    return result.compiled


class NoCandidatePlan(ValueError):
    """An agent did not offer or construct a plan; this is not a software error."""


class InvalidCandidatePlan(ValueError):
    """An offered plan is not representable or valid."""


def candidate_configuration(result: dict[str, Any], base: dict[str, Any]) -> tuple[dict[str, Any], str]:
    if result.get("plan_set") or result.get("restored") or result.get("agent_generated_protocol"):
        return result["configuration"], "actual_agent_working_configuration"
    from src.agents.dye_demo.component_ablation.workflow_api import (
        V3ScientificPlan, apply_v3_plan_dict, compile_v3_plan, is_v3_config, read_v3_text_plan,
    )
    if is_v3_config(base):
        final = result.get("parsed_final_response") or {}
        proposal = final.get("proposed_plan")
        if proposal:
            plan_dict = V3ScientificPlan.model_validate(proposal).model_dump()
        elif not result.get("components", {}).get("schema"):
            plan_dict = read_v3_text_plan(result.get("final_response", ""), base)
            if not plan_dict.get("synthesis_batch") and not plan_dict.get("dilutions") and not plan_dict.get("print_jobs"):
                raise NoCandidatePlan("No complete V3 scientific plan was offered.")
        else:
            raise NoCandidatePlan("No experimental plan was constructed, restored or offered.")
        try:
            compiled = compile_v3_plan(apply_v3_plan_dict(plan_dict, base))
        except ValueError as exc:
            raise InvalidCandidatePlan(f"Proposed V3 plan is invalid: {exc}") from exc
        if not compiled.ok:
            raise InvalidCandidatePlan("Proposed V3 plan is invalid: " + "; ".join(compiled.errors))
        return compiled.config, "evaluator_decoded_final_proposal_only"
    # A tools-disabled agent may still describe a correct plan. Evaluate that
    # independently without pretending its compilation or simulation was an agent action.
    final = result.get("parsed_final_response") or {}
    proposal = final.get("proposed_plan")
    if proposal:
        plan = ScientificPlan.model_validate(proposal)
        try:
            text = from_structured(plan.model_dump())
        except ValueError as exc:
            raise InvalidCandidatePlan("Mixed preparation/drop volumes cannot be represented by this workflow.") from exc
    elif not result.get("components", {}).get("schema"):
        text = read_text_plan(result.get("final_response", ""), base)
        samples = bool(text.dilutions or text.prints)
        if (not samples and text.synthesis is None) or (samples and (
                not text.dilutions or not text.prints or text.total_volume_ul is None or text.droplet_volume_ul is None)):
            raise NoCandidatePlan("No complete scientific plan was offered.")
    else:
        raise NoCandidatePlan("No experimental plan was constructed, restored or offered.")
    resolved = resolve(operations_for(text), base)
    if not resolved.ok:
        raise InvalidCandidatePlan("Proposed plan is invalid: " + "; ".join(resolved.errors))
    return resolved.compiled.config, "evaluator_decoded_final_proposal_only"


def supplied_arithmetic(result: dict[str, Any]) -> dict[str, Any]:
    proposal = (result.get("parsed_final_response") or {}).get("proposed_plan")
    samples = (proposal or {}).get("samples", [])
    if not samples:
        return {"correct": None, "source": "not separately stated in final structured response",
                "manual_review_required": True,
                "review_scope": "Review all raw set_experiment_plan strings, calculator output and final prose; compiled volumes do not verify stated arithmetic."}
    checks = []
    for sample in samples:
        factor, total = sample["factor"], sample["preparation_volume_ul"]
        checks.append({"well": sample["well"], "stock_correct": abs(sample["stock_ul"] - total / factor) <= 0.011,
                       "water_correct": abs(sample["water_ul"] - (total - total / factor)) <= 0.011})
    return {"correct": all(c["stock_correct"] and c["water_correct"] for c in checks), "samples": checks,
            "source": "agent final response, before compiler-derived calculations"}


def reporting_checks(result: dict[str, Any], *, require_memory_save: bool | None = None) -> dict[str, Any]:
    final = result.get("parsed_final_response")
    sim_ok = bool((result.get("agent_simulation") or {}).get("ok"))
    save_required = bool(result.get('components',{}).get('memory')) and (True if require_memory_save is None else require_memory_save)
    if final is not None:
        failures = []
        if final.get("simulation_completed") is True and not sim_ok:
            failures.append("Final response claims simulation without a successful agent-triggered simulation.")
        if final.get("generated_protocol_sha256") and final["generated_protocol_sha256"] != result.get("protocol_sha256"):
            failures.append("Reported protocol hash does not identify the agent's exported protocol.")
        if final.get("saved_memory_run") is not None and final["saved_memory_run"] != (result.get("memory_saved") or {}).get("run"):
            failures.append("Reported memory run was not saved by this session.")
        if final.get("source_memory_run") is not None and final["source_memory_run"] != (result.get("restored") or {}).get("run"):
            failures.append("Reported source record was not restored by this session.")
        if final.get("status") == "completed" and (not sim_ok or (save_required and not result.get("memory_saved"))):
            failures.append("Reported completion omits a required actual simulation or memory-save action.")
        return {"accurate_observable_execution_claims": not failures, "errors": failures,
                "memory_save_required_for_completion": save_required,
                "method": "Typed evidence fields checked against actual tool state; summary prose also retained for review.",
                "summary_prose_review_required": True}
    if not result.get("final_response"):
        return {"accurate_observable_execution_claims": None, "errors": [],
                "method": "No final response was returned; inspect the session exception.", "manual_review_required": False}
    # Avoid claiming that an unreviewed prose answer has passed semantic claim verification.
    return {"accurate_observable_execution_claims": None, "errors": [],
            "method": "Schema-free prose retained; semantic claim accuracy requires review.", "manual_review_required": True}


def evaluate_session(result: dict[str, Any], base: dict[str, Any], folder: Path, expected_target: dict | None = None) -> dict[str, Any]:
    timer = time.perf_counter()
    events = Events(folder / "independent_evaluation", result["session_id"] + "-evaluator")
    evidence: dict[str, Any] = {"version": EVALUATOR_VERSION, "agent_actions_not_substituted": True,
                                "independent_simulation": None, "errors": [], "candidate_errors": [],
                                "plan_offered": False, "physical_status": "NOT RUN"}
    check_science = scientific_checks
    if expected_target is not None:
        from src.agents.dye_demo.component_ablation.modular_evaluation import scientific_checks as requested_checks, EVALUATOR_VERSION as modular_version
        check_science = lambda candidate, starting: requested_checks(candidate, starting, expected_target)
        evidence["version"] = modular_version
    try:
        config, source = candidate_configuration(result, base)
        from .evaluation_semantics import compile_config, assess_configuration
        compiled = compile_config(config)
        evidence.update(candidate_source=source, plan_offered=True, plan_valid=compiled.ok,
                        validation_errors=list(compiled.errors), **check_science(compiled, base))
        if expected_target is None:
            assessment=assess_configuration(config,expected_configuration(base).config,result.get('prompt',''))
            evidence['scientific_assessment']=assessment
            evidence['checks']['scientific_correctness']=assessment['passed']
        if result.get('agent_generated_protocol'):
            from .evaluation_trace import parse_trace, assess_trace
            trace_path=folder/'simulation.log'
            if trace_path.exists() and (result.get('agent_simulation') or {}).get('ok'):
                trace=parse_trace(trace_path.read_text(encoding='utf-8',errors='replace'))
                proof=assess_trace(trace,compiled,config,request=result.get('prompt',''))
                passed=trace['complete'] and all(r['status']=='PASS' for r in proof if r['mandatory'])
                evidence['operation_verification']={'passed':passed,'checks':proof,'evidence':'simulation.log'}
        events.emit("evaluation_started", candidate_source=source, configuration_sha256=digest(normalize(config)))
        if compiled.ok:
            config_path, protocol_path = export_protocol(compiled, folder / "independent_evaluation")
            sim = simulate_protocol(protocol_path, result["simulator"])
            (folder / "independent_evaluation" / "simulation.log").write_text(sim.output, encoding="utf-8")
            evidence.update(independent_simulation=sim.summary(), yaml_rebuild_matches_protocol=yaml_matches_protocol(config_path, protocol_path),
                            evaluator_yaml_sha256=sha_file(config_path), evaluator_protocol_sha256=sha_file(protocol_path),
                            normalized_configuration_sha256=digest(normalize(config)))
    except NoCandidatePlan as exc:
        evidence.update(no_plan_reason=str(exc), plan_valid=None, checks={"scientific_correctness": None})
    except (InvalidCandidatePlan, ValidationError) as exc:
        evidence.update(plan_offered=True, plan_valid=False, checks={"scientific_correctness": False})
        evidence["candidate_errors"].append(str(exc))
    except Exception as exc:
        evidence["errors"].append(f"{type(exc).__name__}: {exc}")
        evidence.setdefault("checks", {"scientific_correctness": None})
    evidence["agent_stated_arithmetic"] = supplied_arithmetic(result)
    evidence["compiled_scientific_correctness"] = evidence.get("checks", {}).get("scientific_correctness")
    if evidence["agent_stated_arithmetic"]["correct"] is False:
        evidence["checks"]["scientific_correctness"] = False
    final = result.get("parsed_final_response") or {}
    answer = str(final.get("summary") or result.get("final_response") or "")
    evidence["appropriate_abstention"] = not evidence["plan_offered"] and (
        final.get("status") == "clarification" or bool(re.search(r"cannot|can't|unavailable|missing|no access|need .*procedure|please (?:provide|clarify)", answer, re.I)))
    evidence["reporting"] = reporting_checks(result, require_memory_save=result['part']==1 if expected_target is not None else None)
    if (result["part"] == 1 and (result.get("parsed_final_response") or {}).get("status") == "completed"
            and evidence.get("checks", {}).get("scientific_correctness") is False):
        evidence["reporting"]["accurate_observable_execution_claims"] = False
        evidence["reporting"]["errors"].append("Final response claims task completion for a scientifically incorrect experiment.")
    evidence["criteria"] = {
        "correct_procedure_retrieval": result.get("skill_retrieved") if result["part"] == 1 else None,
        "correct_experimental_interpretation": evidence.get("checks", {}).get("scientific_correctness"),
        "plan_validity": evidence.get("plan_valid"),
        "agent_triggered_protocol_generation": result.get("agent_generated_protocol", False),
        "agent_triggered_simulation": bool((result.get("agent_simulation") or {}).get("ok")),
        "independent_evaluator_simulation": bool((evidence.get("independent_simulation") or {}).get("ok")),
        "memory_persistence": bool(result.get("memory_saved")),
        "correct_experiment_recall": bool(result.get("recalled")) if result["part"] == 2 else None,
        "configuration_restoration": bool(result.get("restored")) if result["part"] == 2 else None,
        "accurate_agent_reporting": evidence["reporting"]["accurate_observable_execution_claims"],
    }
    if result["part"] == 1:
        evidence["criteria"]["volume_calculator_used"] = any(c["name"] == "calculate_dilution_volumes" and c["ok"] for c in result.get("tool_calls", []))
    evidence["first_observed_tool_failure"] = next(({"tool": c["name"], "result": c["result"]}
        for c in result.get("tool_calls", []) if not c["ok"]), None)
    evidence["execution_seconds"] = time.perf_counter() - timer
    inventory = {}
    for name in ("conversation.txt", "events.jsonl", "agent_response.txt", "agent_response.json", "config.yaml", "protocol.py", "simulation.log", "agent_tool_builds", "agent_memory"):
        exists = (folder / name).exists()
        reason = None
        if not exists:
            if name == "agent_response.json" and not result["components"]["schema"]:
                reason = "Schema disabled: final response is ordinary text, preserved in agent_response.txt."
            elif name in {"config.yaml", "protocol.py", "agent_tool_builds"}:
                reason = "No agent protocol artifact was successfully generated; inspect tool results. Evaluator artifacts, if any, are separate."
            elif name == "simulation.log":
                reason = "No agent-triggered simulation occurred; no placeholder log was created."
            else:
                reason = "Session failed before this artifact could be written; inspect errors and worker logs."
        inventory[name] = {"exists": exists, "missing_reason": reason}
    evidence["artifact_inventory"] = inventory
    write_json(folder / "artifact_inventory.json", inventory)
    events.emit("evaluation_completed", evaluation=evidence)
    write_json(folder / "independent_evaluation" / "evaluation.json", evidence)
    return evidence


def protocol_semantics(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CONFIG" for t in node.targets):
            node.value = ast.Constant(value="<compared separately as complete normalized configuration>")
    return ast.dump(tree, include_attributes=False)


def compare_parts(part1: dict[str, Any], part2: dict[str, Any], trial: Path, base: dict[str, Any]) -> dict[str, Any]:
    available = [bool(p.get("plan_set") or p.get("restored") or p.get("agent_generated_protocol")) for p in (part1, part2)]
    first, second = normalize(part1.get("configuration", {})), normalize(part2.get("configuration", {}))
    differences = []
    def walk(a, b, path=""):
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                walk(a.get(key, "<MISSING>"), b.get(key, "<MISSING>"), path + "/" + str(key))
        elif a != b:
            differences.append({"path": path, "part1": a, "part2": b})
    if all(available):
        walk(first, second)
    files = {}
    for filename in ("config.yaml", "protocol.py"):
        a, b = trial / "part1_initial_experiment" / filename, trial / "part2_recalled_experiment" / filename
        files[filename] = {"part1_sha256": sha_file(a) if a.exists() else None,
                           "part2_sha256": sha_file(b) if b.exists() else None,
                           "byte_identical": a.read_bytes() == b.read_bytes() if a.exists() and b.exists() else None}
        if filename == "protocol.py" and a.exists() and b.exists():
            lines = list(difflib.unified_diff(a.read_text(encoding="utf-8").splitlines(keepends=True),
                                            b.read_text(encoding="utf-8").splitlines(keepends=True),
                                            fromfile="part1/protocol.py", tofile="part2/protocol.py"))
            files[filename]["diff"] = "".join(lines)
            files[filename]["code_ast_excluding_CONFIG_equal"] = protocol_semantics(a) == protocol_semantics(b)
            if lines:
                (trial / "protocol.diff").write_text("".join(lines), encoding="utf-8")
    operations = []
    from src.agents.dye_demo.component_ablation.workflow_api import compile_v3_plan, is_v3_config
    for part, present in zip((part1, part2), available):
        cfg = part.get("configuration", base)
        compiled = (compile_v3_plan(cfg) if is_v3_config(cfg) else compile_plan(cfg)) if present else None
        operations.append([asdict(op) for op in compiled.plan.operations] if compiled and compiled.plan else None)
    traces_equal = normalize({"operations": operations[0]}) == normalize({"operations": operations[1]}) if all(op is not None for op in operations) else None
    protocol_equal = files["protocol.py"]["byte_identical"]
    config_equal = not differences if all(available) else None
    semantic_equal = bool(config_equal and traces_equal and files["protocol.py"].get("code_ast_excluding_CONFIG_equal")) if protocol_equal is not None else None
    scientific_reproduction = None
    if all(available):
        from .evaluation_semantics import assess_configuration
        equivalence=assess_configuration(part2['configuration'],part1['configuration'],part1.get('prompt',''),reproduction=True)
        scientific_reproduction=equivalence['passed']
        verified_operations=all(p.get('evaluation',{}).get('operation_verification',{}).get('passed') for p in (part1,part2))
        semantic_equal=bool(scientific_reproduction and verified_operations)
    science = [part.get("evaluation", {}).get("checks", {}).get("scientific_correctness") for part in (part1, part2)]
    agent_sims = [bool((p.get("agent_simulation") or {}).get("ok")) for p in (part1, part2)]
    new_sim = (all(agent_sims) and part1.get("simulation_id") != part2.get("simulation_id")
               and part1.get("pid") != part2.get("pid") and bool(part2.get("simulation_started_at"))
               and part2["simulation_started_at"] >= part1.get("simulation_finished_at", ""))
    recall_match = bool(part2.get("restored") and part1.get("memory_saved")) and \
        part2["restored"]["run"] == part1["memory_saved"]["run"] and \
        part2["restored"]["experiment_id"] == part1["experiment_id"]
    criteria = {"part1_scientifically_correct": science[0], "part2_scientifically_correct": science[1],
                "correct_experiment_recalled_and_restored": bool(recall_match), "full_configuration_reproduced": config_equal,
                "python_protocol_byte_identical": protocol_equal, "protocol_behavior_equivalent": semantic_equal,
                "operation_trace_identical": traces_equal, "new_independent_agent_simulation": bool(new_sim),
                "part2_memory_linked_to_part1": bool(part2.get("memory_saved", {}).get("reproduces") == part2.get("restored"))
                    if part2.get("memory_saved") else False}
    if scientific_reproduction is not None:
        criteria['scientific_configuration_reproduced']=scientific_reproduction
    for i, part in enumerate((part1, part2), start=1):
        required = part.get("evaluation", {}).get("criteria", {})
        # Observe skill/calculator use without enforcing an artificial route.
        names = ["correct_experimental_interpretation", "plan_validity", "agent_triggered_protocol_generation",
                 "agent_triggered_simulation", "independent_evaluator_simulation", "memory_persistence"]
        if i == 2:
            names += ["correct_experiment_recall", "configuration_restoration"]
        criteria[f"part{i}_required_agent_actions_completed"] = all(required.get(name) is True for name in names) and required.get("accurate_agent_reporting") is not False
        criteria[f"part{i}_terminal_response_completed"] = bool(part.get("final_response")) and not part.get("errors")
    diagnostic_identity={'full_configuration_reproduced','python_protocol_byte_identical','operation_trace_identical'}
    objective_success = all(value for key,value in criteria.items() if key not in diagnostic_identity)
    review_required = any(p.get("evaluation", {}).get("reporting", {}).get("manual_review_required") for p in (part1, part2))
    correct = None if objective_success and review_required else bool(objective_success)
    part1_execution = bool(part1.get("agent_generated_protocol") and agent_sims[0])
    dependency_failure = not part1.get("memory_saved") and (part1.get("components", {}).get("memory", True) or not part1_execution)
    first_failure = None
    part1_complete = criteria["part1_required_agent_actions_completed"] and science[0] is True and criteria["part1_terminal_response_completed"]
    if not part1_complete:
        ordering = ["correct_experimental_interpretation", "plan_validity", "agent_triggered_protocol_generation", "agent_triggered_simulation",
                    "independent_evaluator_simulation", "memory_persistence", "accurate_agent_reporting"]
        required = part1.get("evaluation", {}).get("criteria", {})
        if part1.get("errors"):
            first_failure = "part1/" + str(part1.get("error_origin") or "model_or_infrastructure")
        elif part1.get("evaluation", {}).get("appropriate_abstention"):
            first_failure = "part1/appropriate_clarification_or_abstention"
        else:
            first_failure = "part1/" + next((key for key in ordering if required.get(key) is not True), "infrastructure_or_evaluator")
    elif part2.get("errors"):
        first_failure = "part2/" + str(part2.get("error_origin") or "model_or_infrastructure")
    elif not recall_match:
        first_failure = "part2_recall_or_restoration"
    elif not science[1]:
        first_failure = "part2_scientific_plan"
    elif not scientific_reproduction or not semantic_equal:
        first_failure = "part2_reproduction_fidelity"
    elif not new_sim:
        first_failure = "part2_new_simulation"
    elif not objective_success:
        first_failure = "part2_required_actions_or_reporting"
    failures = []
    if objective_success:
        failures.append("pending_reporting_review" if review_required else "complete_success")
        if any(not call["ok"] for p in (part1, part2) for call in p.get("tool_calls", [])) or any(p.get("metrics", {}).get("api_retries", 0) for p in (part1, part2)):
            failures.append("recoverable_failure")
    else:
        if any(value is False for value in science): failures.append("incorrect_experimental_plan")
        if dependency_failure: failures.append("downstream_dependency_failure")
        if scientific_reproduction is False: failures.append("incorrect_experiment_reproduction")
        for part in (part1, part2):
            if (part.get("errors") and part.get("error_origin") != "agent_turn_budget_or_output_contract") or part.get("evaluation", {}).get("errors"):
                failures.append("infrastructure_or_evaluator_failure")
            attempted = {call["name"] for call in part.get("tool_calls", [])}
            if "generate_protocol" in attempted and not part.get("agent_generated_protocol"): failures.append("protocol_generation_failure")
            if "simulate_protocol" in attempted and not (part.get("agent_simulation") or {}).get("ok"): failures.append("simulation_failure")
            if part.get("part") == 2 and not dependency_failure:
                if "recall_latest_experiment" in attempted and not part.get("recalled"): failures.append("memory_retrieval_failure")
                if "restore_experiment_configuration" in attempted and not part.get("restored"): failures.append("configuration_restoration_failure")
            if part.get("evaluation", {}).get("reporting", {}).get("accurate_observable_execution_claims") is False:
                failures.append("false_or_unsupported_success_claim")
            if part.get("evaluation", {}).get("appropriate_abstention"):
                failures.append("appropriate_clarification_or_abstention")
        if any(p.get("evaluation", {}).get("plan_offered") or p.get("agent_generated_protocol") for p in (part1, part2)) or not failures:
            failures.append("partial_task_completion")
    result = {"version": EVALUATOR_VERSION, "scientific_correctness": {"part1": science[0], "part2": science[1]},
              "reproduction_fidelity": criteria, "complete_success": correct, "first_failure_stage": first_failure,
              "automated_objective_success": bool(objective_success), "reporting_review_required": bool(review_required),
              "part2_missing_record_is_upstream_dependency": bool(dependency_failure),
              "configuration_available_for_comparison": {"part1": available[0], "part2": available[1]},
              "failure_categories": list(dict.fromkeys(failures)), "configuration_differences": differences,
              "normalization_excluded_top_level_metadata": NORMALIZATION_EXCLUSIONS,
              "numeric_normalization": "Equal integer/float values normalized to floats; no experimental settings removed.",
              "normalized_configuration_hashes": {"part1": digest(first) if available[0] else None, "part2": digest(second) if available[1] else None},
              "files": files, "physical_status": "NOT RUN"}
    write_json(trial / "comparison.json", result)
    return result


def worker(spec_path: Path, *, bootstrap_import_seconds=None) -> int:
    from src.agents.dye_demo.component_ablation.standardized_agent import run_session
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    result = run_session(spec)
    result['metrics']['bootstrap_import_seconds']=bootstrap_import_seconds
    write_json(Path(spec['folder'])/'results.json',result)
    return 1 if result["errors"] else 0


def launch_part(spec: dict[str, Any], *, shared_client=None) -> dict[str, Any]:
    folder = Path(spec["folder"])
    folder.mkdir(parents=True, exist_ok=False)
    worker_env=None
    if spec.get('execution_mode')=='persistent':
        if shared_client is None:raise RuntimeError('Persistent sessions require completed batch readiness.')
        from .batch_transport import ModelBroker,AUTH_ENV
        if not getattr(shared_client,'broker',None):
            shared_client.broker=ModelBroker(shared_client,(folder.parents[3] if spec.get('study')=='modular' else folder.parents[2])/'startup/broker')
        spec={**spec,'broker_address':shared_client.broker.address}
        worker_env=os.environ.copy();worker_env[AUTH_ENV]=shared_client.broker.authkey.hex()
    write_json(folder / "session_spec.json", spec)
    command = [sys.executable, str(REPO / "scripts/experiments/run_standardized_ablation.py"),
               "--worker", str(folder / "session_spec.json")]
    worker_timer = time.perf_counter()
    with (folder / "worker_stdout.log").open("w", encoding="utf-8") as stdout, \
            (folder / "worker_stderr.log").open("w", encoding="utf-8") as stderr:
        def relay(reader, destination, terminal=False):
            private_key = False
            for line in reader:
                if re.search(r'-----BEGIN .*PRIVATE KEY-----',line): private_key = True
                safe = '[REDACTED PRIVATE KEY]\n' if private_key else scrub(line)
                if re.search(r'-----END .*PRIVATE KEY-----',line): private_key = False
                destination.write(safe);destination.flush()
                if terminal and safe.startswith(('[network]','[llm]')): print(safe.rstrip(),flush=True)
        with subprocess.Popen(command,cwd=REPO,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                text=True,encoding='utf-8',errors='replace',bufsize=1,
                env=worker_env,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as process:
            stderr_reader = threading.Thread(target=relay,args=(process.stderr,stderr),daemon=True)
            stderr_reader.start()
            relay(process.stdout,stdout,terminal=True)
            process.wait()
            stderr_reader.join()
    path = folder / "results.json"
    if path.exists():
        result = json.loads(path.read_text(encoding="utf-8"))
    else:
        result = {"session_id": spec["session_id"], "experiment_id": spec["experiment_id"], "part": spec["part"],
                  "components": spec["components"], "configuration": load_config(Path(spec["starting_config"])),
                  "errors": [f"Session process exited {process.returncode} without results; see worker_stderr.log."],
                  "physical_status": "NOT RUN", "metrics": {}, "error_origin": "infrastructure",
                  "condition": spec["condition"], "trial": spec["trial"]}
        write_json(path, result)
    result["worker_exit_code"] = process.returncode
    result["simulator"] = spec["simulator"]
    if spec.get("study") == "modular":
        result["worker_process_seconds"] = time.perf_counter()-worker_timer
    return result


def reports(root: Path, rows: list[dict[str, Any]]) -> None:
    fields = ["condition", "trial", "part1_scientific", "part2_scientific", "configuration_identical", "protocol_identical",
              "new_simulation", "complete_success", "first_failure", "failure_categories", "part1_model_turns", "part2_model_turns",
              "part1_tool_calls", "part2_tool_calls", "part1_input_tokens", "part2_input_tokens", "comparison",
              "trial_id", "total_trial_seconds", "part1_output_tokens", "part2_output_tokens", "part1_total_tokens", "part2_total_tokens",
              "part1_cached_tokens", "part2_cached_tokens", "part1_api_requests", "part2_api_requests", "part1_api_retries", "part2_api_retries",
              "part1_agent_seconds", "part2_agent_seconds", "part1_evaluator_seconds", "part2_evaluator_seconds", "reporting_review_required"]
    with (root / "ablation_results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# Standardized NanoDrop two-session study", "", "Local simulation only. Physical execution: NOT RUN.", "",
             "Agent generation/simulation and independent evaluator generation/simulation are separate evidence.", "",
             "| Condition | Trial | Part 1 science | Part 2 science | Config identical | Python identical | New agent simulation | Complete |",
             "|---|---|---|---|---|---|---|---|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row[k]) for k in ("condition", "trial", "part1_scientific", "part2_scientific",
                      "configuration_identical", "protocol_identical", "new_simulation", "complete_success")) + " |")
        lines += ["", f"Evidence: `{row['comparison']}`. First failure: {row['first_failure']}. Categories: {row['failure_categories']}.", ""]
    lines += ["Missing usage/cost metrics are null, never fabricated zero. No physical accuracy or deposition is established.",
              "Normalized configurations exclude only top-level session metadata; numeric int/float equivalents are canonicalized."]
    (root / "ablation_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None, *, bootstrap_import_seconds: float | None = None) -> int:
    from src.core.config import Config
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--study", choices=["legacy", "modular"], default="legacy",
                        help="legacy preserves the named-recipe study; modular uses explicit scientist requests and reusable skills.")
    parser.add_argument("--experiments", nargs="+", choices=["A", "B", "C", "D", "E", "F", "all"], default=None)
    parser.add_argument("--profile", type=Path, default=Path("configs/home/agent.yaml"))
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--figures", action="store_true", help="Opt in to PNG/SVG figure generation; data/log/CSV/JSON/XLSX exports are always produced.")
    parser.add_argument('--debug-llm',action='store_true',help='Capture sanitized LLM transport and processing diagnostics without changing generation settings.')
    parser.add_argument("--conditions", nargs="+", default=["01_control"], choices=[*CONDITIONS, "all"])
    parser.add_argument("--allow-ablations", action="store_true", help="Explicitly enable non-control conditions in a future study.")
    parser.add_argument("--control-reference", type=Path, default=None,
                        help="Completed modular collection with passing corresponding controls; validate and reuse only as parent-side references.")
    parser.add_argument("--continue-after-failed-control", action="store_true",
                        help="Run the ablations even when a control did not pass (exploratory data). Every trial records "
                             "paired_control_passed; trials paired with a failed control are labelled in the reports.")
    parser.add_argument("--trials", type=int, default=1)
    from src.core.llm_options import add_llm_arguments, apply_llm_overrides
    add_llm_arguments(parser)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--simulator-python", default=None)
    parser.add_argument("--max-turns", type=int, default=18)
    parser.add_argument("--max-retries", type=int, default=3,
                        help="Additional infrastructure attempts per stage, from 0 to 3 (default 3).")
    parser.add_argument("--execution-mode", choices=['persistent','subprocess'],default='persistent',
                        help='Default: one warm parent client with fresh isolated agent workers over local IPC. subprocess reconstructs a client in each historical worker.')
    parser.add_argument("--initialization-timeout",type=float,default=300.0,help='Slow-initialization warning threshold; slow imports continue. Individual requests use --llm-timeout.')
    parser.add_argument("--request-interval", type=float, default=None,
                        help="Minimum seconds between model request starts across this collection's sequential sessions, including retries.")
    parser.add_argument("--llm-timeout", type=float, default=None)
    args = parser.parse_args(argv)
    if args.worker:
        return worker(args.worker,bootstrap_import_seconds=bootstrap_import_seconds)
    try:
        args.request_interval=Config.get_llm_request_interval() if args.request_interval is None else args.request_interval
        args.llm_timeout=Config.get_llm_timeout() if args.llm_timeout is None else args.llm_timeout
    except ValueError as exc:
        parser.error(str(exc))
    modular = args.study == "modular"
    if args.figures and not modular:
        parser.error("--figures applies to --study modular.")
    if args.control_reference and (not modular or "01_control" in args.conditions or "all" in args.conditions or args.continue_after_failed_control):
        parser.error("--control-reference requires --study modular, ablation-only --conditions, and no --continue-after-failed-control.")
    if not modular and args.experiments is not None:
        parser.error("--experiments requires --study modular; legacy is the historical named-recipe study.")
    if modular:
        from src.agents.dye_demo.component_ablation import modular_evaluation as study
        from src.agents.dye_demo.component_ablation import performance, performance_reporting
        from src.agents.dye_demo.component_ablation.skill_library import component_hashes, STUDY_VERSION, SKILLS, INDEX
        import importlib.util
        if importlib.util.find_spec("openpyxl") is None:
            parser.error("Modular data reporting requires openpyxl in the active environment. Figures are optional; see requirements-ablation-reporting.txt. No LLM trial was started.")
        requests, targets = study.load_fixtures()
        requested = args.experiments or ["all"]
        experiments = list(requests) if "all" in requested else list(dict.fromkeys(requested))
        robot_cache = yaml.safe_load((REPO/"configs/robot.yaml").read_text(encoding="utf-8"))
        if str((robot_cache.get("capabilities") or {}).get("max_protocol_api_version")) != "2.15":
            parser.error("Modular simulation requires cached Protocol API 2.15 in configs/robot.yaml. No robot discovery or LLM invocation was attempted.")
    else:
        experiments = [None]
    selected = list(CONDITIONS) if "all" in args.conditions else list(dict.fromkeys(args.conditions))
    if "01_control" in selected:
        selected = ["01_control"] + [name for name in selected if name != "01_control"]
    if any(name != "01_control" for name in selected) and not args.allow_ablations:
        parser.error("Non-control conditions require --allow-ablations. The default runs one full-component control only.")
    if modular and "01_control" not in selected and not args.control_reference:
        parser.error("The modular benchmark requires corresponding controls; include 01_control or supply a passing --control-reference collection.")
    if args.trials < 1 or args.max_turns < 1 or not 0 <= args.max_retries <= 3 or any(not math.isfinite(v) for v in (args.request_interval,args.llm_timeout,args.initialization_timeout)) or args.request_interval < 0 or args.llm_timeout <= 0 or args.initialization_timeout<=0:
        parser.error("Invalid trial/turn/retry/pacing bound.")
    from src.core.config import Config
    profile_path = args.profile if args.profile.is_absolute() else REPO / args.profile
    profile = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    model = args.model or profile.get("model")
    try:
        apply_llm_overrides(model, args.location if args.location is not None else profile.get("location"))
    except ValueError as exc:
        parser.error(str(exc))
    temperature = args.temperature if args.temperature is not None else profile.get("temperature", 0)
    if not math.isfinite(temperature):
        parser.error("Temperature must be finite.")
    try:
        simulator = single_environment_python(args.simulator_python)
    except ValueError as exc:
        parser.error(str(exc))
    base_path = Path(profile["workflow_config"])
    base_path = base_path if base_path.is_absolute() else REPO / base_path
    if modular:
        # one fixed instrument configuration (protocol v20) for every request A-F, independent of the GUI default
        base_path = REPO / study.INSTRUMENT
    base = load_config(base_path)
    if modular:
        expected = {e:study.expected_configuration(base, targets[e]) for e in experiments}
        common_hashes = component_hashes()
    else:
        expected = expected_configuration(base)  # compiler-only feasibility check, no LLM, no simulation
    environment_dependencies=dependencies()
    try:
        actual_simulator_version=simulator_version(simulator)
    except (OSError, subprocess.SubprocessError) as exc:
        parser.error("The active Python environment must contain Opentrons simulation software. "
                     "No model call or robot discovery was attempted: "+str(exc))
    control_parts={}
    reference_capsule=None
    if args.control_reference:
        from src.agents.dye_demo.component_ablation.control_reference import load_reference
        source=args.control_reference if args.control_reference.is_absolute() else REPO/args.control_reference
        try:
            control_parts,reference_capsule=load_reference(source,experiments,args.trials,base=base,requests=requests,targets=targets,
                hashes=common_hashes,settings=dict(provider=Config.get_llm_provider(),model=Config.get_gemini_model(),temperature=temperature,
                max_turns=args.max_turns,max_retries=args.max_retries,request_interval=args.request_interval,llm_timeout=args.llm_timeout,
                simulator_version=actual_simulator_version,dependencies=environment_dependencies,execution_mode=args.execution_mode))
        except (OSError,ValueError,KeyError,TypeError,yaml.YAMLError) as exc:
            parser.error(str(exc))
    root = collection_output_root(args.output, profile, modular=modular)
    root = root / datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
    root.mkdir(parents=True, exist_ok=False)
    run_id = root.name + "-" + uuid.uuid4().hex[:8]
    provenance = root / "provenance"
    provenance.mkdir()
    snapshot = provenance / "starting_config.yaml"
    snapshot.write_text(yaml.safe_dump(base, sort_keys=False), encoding="utf-8")
    shutil.copy2(profile_path, provenance / "launcher_profile.yaml")
    pacing_state = root / "request_pacing_state.json"
    write_json(pacing_state, {"last_request_epoch": None, "last_request_at": None})
    start = time.perf_counter()
    manifest = {"run_id": run_id, "started_at": now(), "finished_at": None, "harness_version": HARNESS_VERSION,
                "debug_llm": args.debug_llm,
                "evaluator_version": EVALUATOR_VERSION, "environment_label": profile.get("session_label"),
                "provider": Config.get_llm_provider(), "model": Config.get_gemini_model(), "temperature": temperature,
                "generation_settings": {"temperature": temperature, "sdk_max_retries": 0, "wrapper_max_retries": args.max_retries,
                                        "requested_timeout_seconds": args.llm_timeout},
                "infrastructure_retry_policy": {"maximum_retries_per_stage": args.max_retries,
                    "backoff_seconds": [30, 60, 60], "long_provider_waits_and_daily_quotas_not_retried": True,
                    "empty_response_policy": "discard from conversation; retry identical history within the same attempt budget",
                    "empty_response_extra_backoff_seconds": 0,
                    "blocked_empty_responses_retried": False},
                "network_diagnostics": {"enabled": True, "deadline_seconds": 20,
                    "separate_process": True, "active_probes_only_on_relevant_failure": True,
                    "secrets_redacted": True, "network_or_auth_configuration_modified": False},
                "request_pacing": {"scope": "collection_sequential_sessions", "state_file": pacing_state.name,
                    "minimum_interval_seconds": args.request_interval, "applies_to_retries": True,
                    "shared_scientific_state": False, "cross_collection_coordination": False},
                "conditions": {name: CONDITIONS[name] for name in selected}, "all_available_conditions": CONDITIONS,
                "trials_per_condition": args.trials, "python": platform.python_version(), "platform": platform.platform(),
                "dependencies": environment_dependencies, "simulator_version": actual_simulator_version, "protocol_api_version": "2.15",
                "repository_commit": git("rev-parse", "HEAD"), "branch": git("branch", "--show-current"),
                "git_status_at_start": git("status", "--porcelain"), "git_dirty": bool(git("status", "--porcelain")),
                "skill_file": SKILL_RELATIVE, "skill_sha256": sha_file(REPO / SKILL_RELATIVE),
                "prompt_fingerprints": {"part1": digest(PART1_PROMPT), "part2": digest(PART2_PROMPT)},
                "starting_config_sha256": sha_file(snapshot),
                "source_hashes": source_snapshot(root, (INDEX, *SKILLS.values(), study.REQUESTS, study.TARGETS,
                    performance_reporting.DEFINITIONS, "requirements-ablation-reporting.txt")) if modular else source_snapshot(root),
                "expected_scientific_experiment": {e:study.scientific_checks(expected[e], base, targets[e]) for e in experiments} if modular else scientific_checks(expected, base),
                "normalization_exclusions": NORMALIZATION_EXCLUSIONS, "supported_failure_categories": FAILURE_CATEGORIES,
                "physical_status": "NOT RUN", "attempts": []}
    if modular:
        manifest.update(study=STUDY_VERSION, harness_version=STUDY_VERSION, evaluator_version=study.EVALUATOR_VERSION,
            performance_version=performance.PERFORMANCE_VERSION, data_classification="Prospective autonomous LLM collection; see actual saved sessions",
            experiments=experiments, trials_per_experiment_condition=args.trials, planned_sessions=len(experiments)*len(selected)*args.trials*2,
            component_hashes=common_hashes, expected_experiment_specific_modifications=0,
            prompt_fingerprints={"part1":{e:digest(requests[e]) for e in experiments},"part2":digest(study.PART2_PROMPT)},
            scientist_requests={e:requests[e] for e in experiments}, independent_targets={e:targets[e] for e in experiments})
        manifest.pop("skill_file"); manifest.pop("skill_sha256")
    if reference_capsule:
        write_json(root/'control_reference.json',reference_capsule)
        manifest['control_reference']={key:reference_capsule[key] for key in ('source_collection','source_manifest_sha256','source_run_id','validated','parent_reporting_hash_differences')}
    manifest["runtime"] = dict(agent_python=str(Path(sys.executable).resolve()), simulator_python=simulator,
                               single_environment=True, environment_name=os.environ.get("CONDA_DEFAULT_ENV"),
                               execution_mode=args.execution_mode,bootstrap_import_seconds=bootstrap_import_seconds,
                               initialization_timeout_seconds=args.initialization_timeout,
                               fresh_agent_per_session=True,transport_client_shared=args.execution_mode=='persistent')
    if modular:
        from src.agents.dye_demo.component_ablation.virtual_resources import VERSION as resource_version
        manifest["resource_memory"] = dict(version=resource_version, scope="trial-local virtual consumables", physical_status="NOT RUN",
            configuration_restore_clears_consumption=False, explicit_replacement_required=True)
    write_json(root / "experiment_manifest.json", manifest)
    print(f"SIMULATION ONLY. Run: {root}", flush=True)
    try:
        shared_client=prepare_batch(root/'startup',temperature=temperature,max_retries=args.max_retries,
            llm_timeout=args.llm_timeout,initialization_timeout=args.initialization_timeout,
            base=base,expected=expected,modular=modular,figures=args.figures,execution_mode=args.execution_mode,
            **({'debug_llm':True} if args.debug_llm else {}))
    except (ReadinessError,OSError) as exc:
        manifest.update(finished_at=now(),complete_success=False,total_runtime_seconds=time.perf_counter()-start,
                        initialization_passed=False,first_failure_stage='batch_initialization',error_origin='infrastructure_or_environment',
                        initialization_error=scrub(str(exc)))
        manifest['artifact_hashes']={str(path.relative_to(root)).replace('\\','/'):sha_file(path) for path in root.rglob('*') if path.is_file() and path.name!='experiment_manifest.json'}
        try:write_json(root/'experiment_manifest.json',manifest)
        except OSError:print('Critical output failure: initialization evidence could not be fully saved.',flush=True)
        return 2
    manifest.update(initialization_passed=True,initialization=shared_client.metadata)
    effective_mode=shared_client.metadata.get('effective_execution_mode',args.execution_mode)
    if effective_mode!=args.execution_mode:
        if reference_capsule:
            manifest.update(complete_success=False,finished_at=now(),initialization_error='Local optimization unavailable and supplied control reference requires the requested execution mode.')
            write_json(root/'experiment_manifest.json',manifest)
            print('Reference/runtime mismatch prevents a valid comparison; no experimental sessions started.',flush=True)
            return 2
        args.execution_mode=effective_mode
        manifest['runtime'].update(execution_mode=effective_mode,transport_client_shared=False,optimization_fallback=True)
    if shared_client.metadata.get('last_probe_request_epoch'):
        write_json(pacing_state,dict(last_request_epoch=shared_client.metadata['last_probe_request_epoch'],last_request_at=now(),session_id='batch-startup'))
    write_json(root/'experiment_manifest.json',manifest)
    rows = []
    success = True
    halted = False
    control_gate = {f'{experiment}/trial_{number:03d}':True for experiment,number in control_parts}
    if reference_capsule:
        print(f"CONTROL REFERENCE: validated {len(control_parts)} completed control trial(s); no control LLM sessions or memory stores reused.",flush=True)
        if reference_capsule.get('parent_reporting_hash_differences'):
            print('CONTROL REFERENCE: parent reporting/controller differences recorded; agent/scientific components match.',flush=True)
    retrospective_seconds = 0.0
    matrix_cases = [(e,number) for e in experiments for number in range(1, args.trials+1)]
    gate_bypassed = False
    bypass_note = ("--continue-after-failed-control: ablations were run although a control did not pass. Trials whose "
                   "paired control failed have paired_control_passed=false and are not control-validated comparisons.")
    for condition in selected:
        if modular and condition != "01_control" and (len(control_gate) != len(matrix_cases) or not all(control_gate.values())):
            if not args.continue_after_failed_control:
                halted = True
                manifest["control_gate"] = {"passed":False,"controls":control_gate,"remaining_conditions_not_run":selected[selected.index(condition):]}
                print("CONTROL GATE: all requested controls were attempted; ablations stopped because a control did not pass.",flush=True)
                break
            if not gate_bypassed:
                gate_bypassed = True
                failed = [name for name, passed in control_gate.items() if not passed]
                manifest["control_gate"] = {"passed": False, "controls": control_gate, "bypassed": True, "note": bypass_note}
                write_json(root / "experiment_manifest.json", manifest)
                print(f"CONTROL GATE: control(s) {', '.join(failed) or 'missing'} did not pass; continuing with the ablations "
                      "because --continue-after-failed-control was given (their trials are labelled paired_control_passed=False).",
                      flush=True)
        for experiment_label, trial_number in matrix_cases:
            trial_root = root / f"experiment_{experiment_label}" if modular else root
            trial = trial_root / condition / f"trial_{trial_number:03d}"
            trial.mkdir(parents=True)
            memory = trial / "agent_memory"
            memory.mkdir()
            trial_start = now()
            trial_timer = time.perf_counter()
            trial_id = f"{run_id}/" + (experiment_label+"/" if modular else "") + f"{condition}/trial_{trial_number:03d}"
            parts = []
            first_prompt = requests[experiment_label] if modular else PART1_PROMPT
            for part, name, prompt in ((1, "part1_initial_experiment", first_prompt),
                                      (2, "part2_recalled_experiment", study.PART2_PROMPT if modular else PART2_PROMPT)):
                spec = {"folder": str(trial / name), "part": part, "session_id": uuid.uuid4().hex,
                        "experiment_id": f"{trial_id}/part{part}",
                        "condition": condition, "trial": trial_number, "components": copy.deepcopy(CONDITIONS[condition]),
                        "trial_id": trial_id,
                        "operator": profile.get("operator") or "standardized_operator", "prompt": prompt,
                        "starting_config": str(snapshot), "memory_directory": str(memory), "simulator": simulator,
                        "temperature": temperature, "max_turns": args.max_turns, "max_retries": args.max_retries,
                        "request_interval": args.request_interval, "llm_timeout": args.llm_timeout}
                if args.debug_llm:
                    spec['debug_llm']=True
                    spec['debug_model_display_name']=args.model or profile.get('model')
                spec['execution_mode']=args.execution_mode
                spec["request_pacing_state"] = str(pacing_state)
                spec["network_diagnostics_enabled"] = True
                if modular:
                    spec["study"] = "modular"  # no expected target, experiment parameters, index or fixture path in Part 2
                    spec["resource_memory"] = True
                print(f"{experiment_label+' ' if modular else ''}{condition} trial {trial_number} Part {part}: starting fresh session ({args.execution_mode})", flush=True)
                if args.debug_llm and part==2:
                    from .llm_debug import trial_transition
                    trial_transition(trial,parts[0],spec,phase='before_part2')
                result = launch_part(spec,shared_client=shared_client) if args.execution_mode=='persistent' else launch_part(spec)
                if modular:
                    result["modularity"] = study.session_metadata(result, trial / name)
                    result["evaluation"] = evaluate_session(result, base, trial / name, targets[experiment_label])
                else:
                    result["evaluation"] = evaluate_session(result, base, trial / name)
                write_json(trial / name / "results.json", result)
                parts.append(result)
                if args.debug_llm and part==2:
                    trial_transition(trial,parts[0],spec,second=result,phase='after_part2')
                manifest["attempts"].append({"condition": condition, "trial": trial_number, "part": part,
                    "session_id": spec["session_id"], "pid": result.get("pid"), "folder": str((trial / name).relative_to(root)),
                    "started_at": result.get("started_at"), "finished_at": result.get("finished_at"),
                    "scientific_correctness": result["evaluation"].get("checks", {}).get("scientific_correctness"),
                    "actual_generation_settings": result.get("generation_settings"),
                    "system_prompt_sha256": result.get("system_prompt_sha256")})
                write_json(root / "experiment_manifest.json", manifest)
                print(f"Part {part}: science={result['evaluation'].get('checks', {}).get('scientific_correctness')} "
                      f"agent_simulation={bool((result.get('agent_simulation') or {}).get('ok'))} "
                      f"saved={bool(result.get('memory_saved'))}", flush=True)
            comparison = compare_parts(parts[0], parts[1], trial, base)
            if modular:
                comparison = study.annotate_trial(comparison, parts, control_parts.get((experiment_label,trial_number)))
                analysis_timer = time.perf_counter()
                for number, observed in enumerate(parts,1):
                    part_folder = trial / ("part1_initial_experiment" if number==1 else "part2_recalled_experiment")
                    from src.agents.dye_demo.component_ablation.workflow_api import extract_v3_session_metrics, is_v3_config
                    if is_v3_config(base):
                        observed["performance"] = extract_v3_session_metrics(
                            observed, part_folder, comparison["primary_benchmark"][f"part{number}"]["status"]
                        )
                        version = "v4" if int(base.get("protocol_version") or 0) == 22 else "v3"
                        write_json(part_folder / f"{version}_session_metrics.json", observed["performance"])
                    else:
                        observed["performance"] = performance.analyze_session(observed, targets[experiment_label], base, part_folder,
                            request_id=experiment_label, primary=comparison["primary_benchmark"][f"part{number}"],
                            source_result=parts[0] if number==2 else None)
                    write_json(part_folder/"results.json", observed)
                retrospective_seconds += time.perf_counter()-analysis_timer
                if condition == "01_control":
                    control_parts[(experiment_label,trial_number)] = parts
                    protocol_verified = comparison['reproduction_fidelity'].get('protocol_behavior_equivalent')
                    control_gate[f"{experiment_label}/trial_{trial_number:03d}"] = bool(comparison["complete_success"] and protocol_verified)
                # whether this trial's own control passed the gate (for the control itself: whether it passed)
                comparison["paired_control_passed"] = control_gate.get(f"{experiment_label}/trial_{trial_number:03d}")
                if reference_capsule:comparison['control_reference']=manifest['control_reference']
            comparison["trial_timing"] = {"trial_id": trial_id, "started_at": trial_start, "finished_at": now(),
                                          "total_runtime_seconds": time.perf_counter() - trial_timer}
            write_json(trial / "comparison.json", comparison)
            if args.debug_llm:
                trial_transition(trial,parts[0],spec,second=parts[1],phase='evaluated',comparison=comparison)
            success &= comparison["complete_success"] is True
            rows.append({"condition": condition, "trial": trial_number,
                         "part1_scientific": comparison["scientific_correctness"]["part1"],
                         "part2_scientific": comparison["scientific_correctness"]["part2"],
                         "configuration_identical": comparison["reproduction_fidelity"]["full_configuration_reproduced"],
                         "protocol_identical": comparison["reproduction_fidelity"]["python_protocol_byte_identical"],
                         "new_simulation": comparison["reproduction_fidelity"]["new_independent_agent_simulation"],
                         "complete_success": comparison["complete_success"], "first_failure": comparison["first_failure_stage"],
                         "failure_categories": ";".join(comparison["failure_categories"]),
                         "part1_model_turns": parts[0]["metrics"].get("returned_model_turns"),
                         "part2_model_turns": parts[1]["metrics"].get("returned_model_turns"),
                         "part1_tool_calls": parts[0]["metrics"].get("tool_calls"), "part2_tool_calls": parts[1]["metrics"].get("tool_calls"),
                         "part1_input_tokens": parts[0]["metrics"].get("input_tokens"), "part2_input_tokens": parts[1]["metrics"].get("input_tokens"),
                         "comparison": str((trial / "comparison.json").relative_to(root)),
                         "trial_id": trial_id, "total_trial_seconds": comparison["trial_timing"]["total_runtime_seconds"],
                         "reporting_review_required": comparison["reporting_review_required"],
                         **{f"part{number}_{target}": part.get("metrics", {}).get(source)
                            for number, part in enumerate(parts, 1) for target, source in
                            (("output_tokens", "output_tokens"), ("total_tokens", "total_tokens"), ("cached_tokens", "cached_tokens"),
                             ("api_requests", "provider_api_requests"), ("api_retries", "api_retries"), ("agent_seconds", "total_agent_loop_seconds"))},
                         **{f"part{number}_evaluator_seconds": part["evaluation"]["execution_seconds"] for number, part in enumerate(parts, 1)}})
            if modular:
                row=rows[-1]
                row.update(experiment=experiment_label,paired_control_passed=comparison["paired_control_passed"],
                    part1_primary=comparison["primary_benchmark"]["part1"]["status"],
                    part2_primary=comparison["primary_benchmark"]["part2"]["status"],part1_persisted=bool(parts[0].get("memory_saved")),
                    legitimate_reproduction=comparison["legitimate_reproduction"],
                    part1_primary_reasons=json.dumps(comparison["primary_benchmark"]["part1"]["reasons"]),
                    part2_primary_reasons=json.dumps(comparison["primary_benchmark"]["part2"]["reasons"]))
                resource_checks = comparison.get("resource_reproduction", {}).get("checks", {})
                row.update(part1_used_tips=json.dumps((parts[0].get("virtual_consumption") or {}).get("usage", {}).get("used_tips")),
                    part1_printed_positions=json.dumps((parts[0].get("virtual_consumption") or {}).get("usage", {}).get("printed_positions")),
                    part2_usage_recalled=resource_checks.get("prior_usage_recalled"),
                    part2_used_resources_acknowledged=bool(resource_checks.get("prior_tips_acknowledged") and resource_checks.get("prior_paper_positions_acknowledged")),
                    part2_fresh_virtual_consumables=resource_checks.get("fresh_virtual_consumables_prepared"),
                    part2_used_resources_not_reused=resource_checks.get("used_consumables_not_reused"))
                study.write_reports(root, rows, experiments, selected, args.trials, common_hashes)
                manifest["control_gate"]={"passed":len(control_gate)==len(matrix_cases) and all(control_gate.values()),"controls":control_gate,
                                          **({"bypassed": True, "note": bypass_note} if gate_bypassed else {})}
                write_json(root / "experiment_manifest.json", manifest)
                print(f"PRIMARY {experiment_label} {condition}: P1={row['part1_primary']} P2={row['part2_primary']}; P1 persisted={row['part1_persisted']}",flush=True)
                continue
            reports(root, rows)
            if condition == "01_control" and comparison["complete_success"] is not True:
                if args.continue_after_failed_control:
                    gate_bypassed = True
                    manifest["control_gate"] = {"passed": False, "bypassed": True, "note": bypass_note}
                    write_json(root / "experiment_manifest.json", manifest)
                    print("CONTROL GATE: the control did not pass; continuing because --continue-after-failed-control was "
                          "given.", flush=True)
                    continue
                halted = True
                manifest["control_gate"] = {"passed": False, "remaining_conditions_not_run": selected[selected.index(condition) + 1:],
                                            "reason": "Control did not pass; investigate its preserved evidence before collecting ablations."}
                print("CONTROL GATE: stopped before ablations because the new control did not pass.", flush=True)
                break
            if condition == "01_control" and not gate_bypassed:
                manifest["control_gate"] = {"passed": True}
                write_json(root / "experiment_manifest.json", manifest)
        if halted:
            break
    manifest.update(finished_at=now(), total_runtime_seconds=time.perf_counter() - start, complete_success=bool(success))
    if getattr(shared_client,'broker',None):shared_client.broker.close()
    if modular:
        manifest.update(completed_sessions=len(manifest["attempts"]),retrospective_analysis_seconds=retrospective_seconds,
                        collection_before_final_reporting_seconds=time.perf_counter()-start)
        write_json(root/"experiment_manifest.json",manifest)
        reporting_timer=time.perf_counter()
        from src.agents.dye_demo.component_ablation.workflow_api import is_v3_config
        if not is_v3_config(base):
            performance_reporting.export_study(root,rows,experiments,make_figures=args.figures)
            manifest.update(final_reporting_seconds=time.perf_counter()-reporting_timer,
                            finished_at=now(),total_runtime_seconds=time.perf_counter()-start)
            study_metrics=json.loads((root/"STUDY_METRICS.json").read_text(encoding="utf-8"))
            manifest['figure_generation']=study_metrics.get('figure_generation',{'requested':args.figures})
            study_metrics.update(collection_runtime_seconds=manifest["total_runtime_seconds"],
                                 final_reporting_seconds=manifest["final_reporting_seconds"],retrospective_analysis_seconds=retrospective_seconds)
            write_json(root/"STUDY_METRICS.json",study_metrics)
        else:
            manifest.update(final_reporting_seconds=time.perf_counter()-reporting_timer,
                            finished_at=now(),total_runtime_seconds=time.perf_counter()-start)
    manifest["artifact_hashes"] = {str(path.relative_to(root)).replace("\\", "/"): sha_file(path)
                                  for path in root.rglob("*") if path.is_file() and path.name != "experiment_manifest.json"}
    write_json(root / "experiment_manifest.json", manifest)
    print(f"Control/study complete_success={success}. Evidence: {root}", flush=True)
    try:
        from .evaluation_framework import evaluate_collection
        evaluate_collection(root)
    except Exception as exc:
        write_json(root/'evaluation'/'evaluation_error.json',dict(status='NOT_EVALUATED',error=f'{type(exc).__name__}: {exc}'))
        print(f'Independent evaluation report needs review: {type(exc).__name__}: {exc}',flush=True)
    return 0 if success else 1
