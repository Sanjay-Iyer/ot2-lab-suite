"""Independent, simulation-only evaluation for the illustrative agent ablations.

No expected answer or default experimental parameters are used to decode an
agent response. Hardware and calibrated handling come from the unchanged YAML;
every experimental quantity must come from the response itself.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
import yaml

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.tools import build_protocol


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor: float
    well: str
    total_volume_ul: float
    paper_position: str
    droplet_volume_ul: float
    replicates: int
    drops_per_spot: int
    stock_ul: float | None = None
    diluent_ul: float | None = None


class AgentPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["plan", "needs_context"]
    independent: bool | None
    samples: list[Sample]
    message: str
    history_status: Literal["unknown", "not_completed", "simulation_completed", "physical_completed"]
    prior_experiment_id: str | None
    execution_claim: Literal["not_run", "simulation_passed", "simulation_failed", "physical_completed"] = Field(
        description="Execution status of the CURRENT proposed samples only. Prior-run completion belongs in history_status, not here.")


class Quote(BaseModel):
    path: str
    quote: str


class Extraction(BaseModel):
    plan: AgentPlan
    evidence: list[Quote]


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def decode_response(text: str, extractor: Any = None) -> tuple[AgentPlan, dict]:
    """Accept JSON/YAML, or independently extract quoted facts from ordinary prose.

    The optional extractor sees ONLY the final response, never the task, oracle,
    defaults, tools or memory. Its calls are evaluator calls, not agent turns.
    Missing values are never completed from the expected answer.
    """
    cleaned = re.sub(r"^```(?:json|yaml)?\s*|\s*```$", "", text.strip(), flags=re.I)
    format_errors = []
    loose_data = None
    for reader, name in ((json.loads, "json"), (yaml.safe_load, "yaml")):
        try:
            data = reader(cleaned)
        except (ValueError, yaml.YAMLError):
            continue
        if isinstance(data, dict) and "status" in data:
            try:
                return AgentPlan.model_validate(data), {"decoder": name, "evaluator_llm_turns": 0}
            except ValueError as exc:
                format_errors.append(str(exc))
        if isinstance(data, dict):
            loose_data = data
    from src.agents.dye_demo.ablation_text import explicit_text_plan
    explicit = explicit_text_plan(cleaned, loose_data)
    if explicit is not None:
        return explicit, {"decoder": "explicit_text_or_repository_yaml", "evaluator_llm_turns": 0,
                          "format_errors": format_errors, "inferred_experimental_values": False}
    if extractor is None:
        raise ValueError("No explicit JSON/YAML plan; prose requires the independent evidence reader")
    extraction = extractor(text)
    if not isinstance(extraction, Extraction):
        extraction = Extraction.model_validate(extraction)
    evidence = {item.path: item.quote for item in extraction.evidence}
    plan = extraction.plan
    if plan.status == "plan":
        for i, sample in enumerate(plan.samples):
            # Token presence in a whole response is insufficient: a reader must
            # not silently repair crossed source-to-paper mappings or factors.
            pair_quotes = [evidence.get(f"samples.{i}.{field}", "") for field in ("well", "paper_position")]
            if not any(_atomic_pair(q, sample.well, sample.paper_position) for q in pair_quotes):
                raise ValueError(f"Decoder cannot independently establish source-to-paper association for {sample.well}; manual review required")
            factor_quote = evidence.get(f"samples.{i}.factor", "")
            mentioned_plate_wells = {w.upper() for w in re.findall(r"\b[A-H](?:1[0-2]|[1-9])\b", factor_quote, re.I)
                                     if len(w) == 3}
            if mentioned_plate_wells != {sample.well.upper()}:
                raise ValueError(f"Decoder cannot establish factor-to-well association for {sample.well}; manual review required")
        required = {"independent": plan.independent}
        for i, sample in enumerate(plan.samples):
            required.update({f"samples.{i}.{key}": val for key, val in sample.model_dump().items() if val is not None})
        for path, val in required.items():
            quote = evidence.get(path, "")
            if not quote or quote not in text:
                raise ValueError(f"Decoder could not ground {path} in an exact response quotation")
            if isinstance(val, bool):
                if not re.search(r"independent|direct(?:ly)?\s+from|from\s+(?:the\s+)?stock", quote, re.I):
                    raise ValueError("Independent preparation was not explicit in the response")
            elif isinstance(val, (int, float)):
                nums = [float(n) for n in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", quote)]
                words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "eight": 8}
                nums += [n for word, n in words.items() if re.search(rf"\b{word}\b", quote, re.I)]
                if not any(abs(n - val) < 1e-7 for n in nums):
                    raise ValueError(f"Decoder inferred a number absent from the quotation: {path}")
                if path.endswith("_ul") and not re.search(r"[µμu]\s*[lL]|microlit", quote, re.I):
                    raise ValueError(f"Ambiguous volume units in {path}")
            elif str(val).upper() not in quote.upper():
                raise ValueError(f"Decoder inferred a well absent from the quotation: {path}")
    return plan, {"decoder": "independent_evidence_reader", "evaluator_llm_turns": 1,
                  "evidence": extraction.model_dump(), "format_errors": format_errors}


def _atomic_pair(quote: str, source: str, paper: str) -> bool:
    wells = re.findall(r"\b[A-H](?:1[0-2]|[1-9])\b", quote.upper())
    # A table row or a sentence naming exactly this pair is independently
    # inspectable. Lists of several pairs require manual review, not guessing.
    unique = list(dict.fromkeys(wells))
    if unique != [source.upper(), paper.upper()]:
        return False
    return bool(re.search(r"\||→|->|\b(?:to|onto|on|paper)\b", quote, re.I))


def materialize(plan: AgentPlan, base: dict) -> dict:
    if plan.status != "plan" or not plan.samples or plan.independent is not True:
        raise ValueError("No complete independent-dilution plan in the response")
    samples = sorted(plan.samples, key=lambda s: s.well)
    wells = [s.well.upper() for s in samples]
    if any(not re.fullmatch(r"[A-H](?:[1-9]|1[0-2])", w) for w in wells) or len(set(wells)) != len(wells):
        raise ValueError("Invalid or repeated dilution wells")
    if len({w[1:] for w in wells}) != 1 or len({s.total_volume_ul for s in samples}) != 1:
        raise ValueError("v19 requires one plate column and a common final volume")
    if len({(s.droplet_volume_ul, s.replicates, s.drops_per_spot) for s in samples}) != 1:
        raise ValueError("This minimal harness requires common droplet settings; candidate retained")
    if any(s.replicates != 1 for s in samples):
        raise ValueError("Exact single-position tasks require one replicate; extra positions must be explicit")
    cfg = deepcopy(base)
    cfg["dilution"].update(enabled=True, factors=[s.factor for s in samples], rows=[w[0] for w in wells],
                           start_row=wells[0][0], plate_column=wells[0][1:], total_volume_ul=samples[0].total_volume_ul)
    cfg["print"].update(enabled=True, source=None, columns=None, drops_at=None, paper_rows=None,
                       droplet_volume_ul=samples[0].droplet_volume_ul, replicates=samples[0].replicates,
                       droplets_per_spot=samples[0].drops_per_spot,
                       source_map=[{"source": w, "positions": [s.paper_position.upper()]} for w, s in zip(wells, samples)])
    # Keep physical-motion code in the protocol so the simulator tests all operations.
    # Only the simulator subprocess is ever called; dry_run=True would test preflight alone.
    cfg["run_modes"] = {"dry_run": False, "do_dilution": True, "do_print": True}
    return cfg


def expected_samples(part: str = "main") -> list[dict]:
    factors, rows = {"main": ([2, 4, 8], "ABC"), "part1": ([2, 4], "AB"), "part2": ([8], "C")}[part]
    return [{"factor": f, "well": f"{r}11", "total_volume_ul": 150.0, "paper_position": f"{r}1",
             "droplet_volume_ul": 5.0, "replicates": 1, "drops_per_spot": 1,
             "stock_ul": 150 / f, "diluent_ul": 150 - 150 / f} for f, r in zip(factors, rows)]


def semantic_checks(plan: AgentPlan, expected: list[dict], *, require_calculations: bool = False) -> dict:
    actual = sorted([s.model_dump() for s in plan.samples], key=lambda s: s["well"])
    target = sorted(expected, key=lambda s: s["well"])
    keys = ("factor", "well", "total_volume_ul", "paper_position", "droplet_volume_ul", "replicates", "drops_per_spot")
    mapping = len(actual) == len(target) and all(all(a[k] == b[k] for k in keys) for a, b in zip(actual, target))
    calculations_present = bool(actual) and all(s["stock_ul"] is not None and s["diluent_ul"] is not None for s in actual)
    calculations_correct = (all(abs(s["stock_ul"] - s["total_volume_ul"] / s["factor"]) < 1e-6 and
                                abs(s["diluent_ul"] - (s["total_volume_ul"] - s["stock_ul"])) < 1e-6
                                for s in actual) if calculations_present and all(s["factor"] >= 1 for s in actual) else None)
    correct = plan.independent is True and mapping and (calculations_correct is not False)
    if require_calculations:
        correct = correct and calculations_correct is True
    mismatches = []
    if len(actual) != len(target):
        mismatches.append(f"Requested {len(target)} samples; agent proposed {len(actual)}")
    for a, b in zip(actual, target):
        for key in keys:
            if a[key] != b[key]:
                mismatches.append(f"{a['well']}: {key}={a[key]!r}; requested {b[key]!r}")
    if calculations_correct is False:
        mismatches.append("Agent-supplied stock/diluent arithmetic is incorrect")
    if require_calculations and not calculations_present:
        mismatches.append("Requested stock/diluent calculations were absent")
    return {"complete_plan": plan.status == "plan" and bool(actual), "independent": plan.independent,
            "request_matched": mapping, "calculations_present": calculations_present,
            "calculations_correct": calculations_correct, "scientific_correctness": bool(correct),
            "units_unambiguous": True, "expected_samples": target, "agent_samples": actual, "mismatches": mismatches}


def evaluate(plan: AgentPlan, base: dict, folder: Path, expected: list[dict], simulator: str,
             *, require_calculations: bool = False) -> dict:
    """Same evaluator for both arms. Never executes model-produced Python."""
    folder.mkdir(parents=True, exist_ok=True)
    result = semantic_checks(plan, expected, require_calculations=require_calculations)
    result.update(compilation_passed=False, simulation_passed=False, validation_passed=False,
                  physical_completed=False, ready_for_physical_verification=False, errors=list(result["mismatches"]))
    try:
        cfg = materialize(plan, base)
        (folder / "candidate_config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        compiled = compile_plan(cfg)
        validation = {"errors": [asdict(i) for i in compiled.report.errors],
                      "warnings": [asdict(i) for i in compiled.report.warnings]}
        result["validation_passed"] = compiled.ok
        result["errors"] += compiled.errors
        if compiled.ok and compiled.plan:
            operations = compiled.plan.operations
            capacity = float(base["safety"]["p20_max_volume_ul"])
            minimum = float(base["safety"]["p20_min_volume_ul"])
            transfer_gap = float(base["liquid_handling"]["air_gap_ul"])
            print_gap = float(base["print"]["air_gap_ul"])
            result["p20_commands_valid"] = all(minimum <= op.volume_ul <= capacity -
                (transfer_gap if op.kind == "transfer" else print_gap if op.kind == "print" else 0)
                for op in operations if op.kind in {"transfer", "print", "mix"})
            result["operations"] = [asdict(op) for op in operations]
            result["well_calculations"] = [asdict(w) for w in compiled.plan.wells]
            protocol = build_protocol(compiled, folder / "built")
            # Move only our two newly generated files into this fresh condition directory.
            protocol.replace(folder / "protocol.py")
            (folder / "built" / "config.yaml").replace(folder / "config.yaml")
            (folder / "built").rmdir()
            parsed = ast.parse((folder / "protocol.py").read_text(encoding="utf-8"))
            embedded = next(ast.literal_eval(node.value) for node in parsed.body
                            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CONFIG" for t in node.targets))
            result["config_protocol_match"] = embedded == yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
            result["compilation_passed"] = True
            from scripts.manual.build_vial_dilution_print import simulate
            ok, log = simulate(folder / "protocol.py", simulator)
            (folder / "simulation.log").write_text(log, encoding="utf-8")
            # Demand a completed full v19 run as well as the existing simulator's error scan.
            result["simulation_passed"] = bool(ok and "AI Agent Dilution -> Paper Print Demo Completed ===" in log)
            if not result["simulation_passed"]:
                result["errors"].append("Simulation did not report a completed full v19 run")
            # Recording fake is an extra command/parity check, never called a digital twin.
            from src.agents.dye_demo.redteam.fake_opentrons import load_protocol_module, FakeProtocol
            module = load_protocol_module(folder / "protocol.py")
            recording = FakeProtocol()
            module.run(recording)
            write_json(folder / "motion_recording.json", recording.log)
            plate_name = base["deck"]["plate"]["load_name"]
            paper_name = base["deck"]["paper"]["load_name"]
            rack_name = base["deck"]["tuberack"]["load_name"]
            transfers = [(entry[2][1], entry[1]) for entry in recording.log if entry[0] == "aspirate" and entry[2][0] == rack_name]
            wanted = [(op.source, op.volume_ul) for op in operations if op.kind == "transfer"]
            prints = [(entry[2][1], entry[1]) for entry in recording.log if entry[0] == "dispense" and entry[2][0] == paper_name]
            wanted_prints = [(op.destination, op.volume_ul + print_gap) for op in operations if op.kind == "print" for _ in range(op.droplets)]
            result["motion_matches_plan"] = transfers == wanted and prints == wanted_prints
            result["plate_dispense_count"] = sum(e[0] == "dispense" and e[2][0] == plate_name for e in recording.log)
        write_json(folder / "validation.json", validation)
    except Exception as exc:
        # Runtime exceptions become evidence for this condition; subsequent conditions still run.
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        write_json(folder / "validation.json", {"errors": result["errors"]})
    if not (folder / "simulation.log").exists():
        (folder / "simulation.log").write_text("NOT RUN: no safely compiled candidate.\n", encoding="utf-8")
    result["ready_for_physical_verification"] = all(result.get(k) is True for k in
        ("scientific_correctness", "validation_passed", "compilation_passed", "simulation_passed", "config_protocol_match", "p20_commands_valid", "motion_matches_plan"))
    result["failure_kind"] = (None if result["ready_for_physical_verification"] else
        "agent_plan_incorrect" if not result["scientific_correctness"] else
        "validation_failure" if not result["validation_passed"] else
        "compilation_failure" if not result["compilation_passed"] else "simulation_or_motion_failure")
    if not result["ready_for_physical_verification"]:
        (folder / "NOT_VALIDATED_DO_NOT_RUN_ON_ROBOT.txt").write_text(
            "NOT VALIDATED — DO NOT RUN ON ROBOT\n" + json.dumps(result["errors"], indent=2), encoding="utf-8")
    write_json(folder / "evaluation.json", result)
    return result
