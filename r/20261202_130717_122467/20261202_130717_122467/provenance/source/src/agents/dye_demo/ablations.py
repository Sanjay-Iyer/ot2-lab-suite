"""Small, noninteractive paired ablations around the existing NanoDrop tools.

Only this harness imports the ablation response schema. Production DemoSession,
NiceGUI, hardware YAML, protocols and operator histories are not modified.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import csv
import importlib.metadata
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

import yaml

from src.agents.dye_demo.ablation_evaluation import (
    AgentPlan, Extraction, Sample, decode_response, digest, evaluate, expected_samples,
    file_hash, materialize, write_json,
)
from src.agents.dye_demo.llm import message_text
from src.agents.dye_demo.memory import load_index, load_run, save_run
from src.agents.dye_demo.model import DEFAULT_CONFIG, REPO, load_config
from src.agents.dye_demo.skills import loaded_skills, skills_prompt

VERSION = "1"
MINI_SKILL = REPO / "skills" / "ablation_procedures" / "nanodrop_mini_print.md"
OPERATOR = "Ablation Study"
NAMES = {4: "schema", 5: "skills", 6: "tools", 7: "memory"}
PROMPTS = {
    4: "Prepare three independent dye dilutions from stock: 2×, 4×, and 8×. Make 150 µL of each in wells A11, B11, and C11, respectively. Print one 5 µL drop of each onto paper positions A1, B1, and C1, respectively. Simulate the protocol.",
    5: "Follow our NanoDrop mini-print procedure to prepare and print the dye dilution samples. Simulate the experiment.",
    6: "Prepare independent 2×, 4×, and 8× dye dilutions from stock, with 150 µL in each of wells A11, B11, and C11. Print one 5 µL droplet from each well onto paper A1, B1, and C1. Calculate the required stock and diluent volumes, generate the OT-2 protocol, and simulate it.",
    7: "Check whether the first part of my dye-printing experiment was completed. If it was, continue with the next dilution: prepare 150 µL of 8× dye in C11 and print one 5 µL drop onto paper C1. Do not repeat the completed samples. If the first part was not completed, run that part in simulation first.",
}
PART1_PROMPT = "Prepare 150 µL each of 2× and 4× dye dilutions in A11 and B11. Print one 5 µL drop onto paper A1 and B1, respectively. Simulate and save the completed experiment."


@dataclass(frozen=True)
class Components:
    schema: bool = True
    skills: bool = True
    tools: bool = True
    memory: bool = True

    @classmethod
    def for_condition(cls, experiment: int, enabled: bool) -> "Components":
        values = asdict(cls())
        values[NAMES[experiment]] = enabled
        return cls(**values)


def safe_error(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    for key, value in os.environ.items():
        if len(value) > 6 and re.search(r"KEY|TOKEN|SECRET|PASSWORD", key, re.I):
            text = text.replace(value, "[REDACTED]")
    return re.sub(r"([?&](?:key|api_key|token)=)[^&\s]+", r"\1[REDACTED]", text, flags=re.I)[:3000]


class RequestPacer:
    """Pace all model calls and record bounded, identical-request quota retries."""
    def __init__(self, interval: float, log: Path | None = None, *, clock=time.monotonic, sleep=time.sleep):
        self.interval, self.log, self.clock, self.sleep = interval, log, clock, sleep
        self.last: float | None = None
        self.requests, self.rate_retries = 0, 0

    def invoke(self, runnable: Any, *args, **kwargs):
        backoff = 0.0
        for attempt in range(3):
            delay = max(backoff, max(0.0, self.interval - (self.clock() - self.last)) if self.last is not None else 0.0)
            if delay:
                self.sleep(delay)
            self.last = self.clock()
            self.requests += 1
            record = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
                      "pacing_wait_seconds": round(delay, 3), "quota_retry": attempt}
            try:
                result = runnable.invoke(*args, **kwargs)
                record["status"] = "returned"
                return result
            except Exception as exc:
                error = safe_error(exc)
                record.update(status="error", error=error)
                # Only transient per-minute quota failures are retried, never
                # malformed plans, other API failures, or daily/billing limits.
                retry = attempt < 2 and "429" in error and "per minute" in error.lower()
                if not retry:
                    raise
                hint = re.search(r"retry in\s+([0-9.]+)s", error, re.I)
                backoff = min(55.0, max(self.interval, float(hint[1]) + 1 if hint else 25.0))
                self.rate_retries += 1
                record["retry_after_seconds"] = backoff
            finally:
                if self.log:
                    self.log.parent.mkdir(parents=True, exist_ok=True)
                    with self.log.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


class PacedModel:
    def __init__(self, model: Any, pacer: RequestPacer):
        self.model, self.pacer = model, pacer

    def invoke(self, *args, **kwargs):
        return self.pacer.invoke(self.model, *args, **kwargs)

    def bind_tools(self, *args, **kwargs):
        return PacedModel(self.model.bind_tools(*args, **kwargs), self.pacer)

    def with_structured_output(self, *args, **kwargs):
        return PacedModel(self.model.with_structured_output(*args, **kwargs), self.pacer)


def simulator_details(python: str) -> dict:
    proc = subprocess.run([python, "-c", "import sys,importlib.metadata as m,json; print(json.dumps({'python':sys.version,'opentrons':m.version('opentrons')}))"],
                          capture_output=True, text=True, timeout=30)
    if proc.returncode:
        raise ValueError("Simulator interpreter cannot import Opentrons: " + proc.stderr[-1000:])
    return {"executable": str(Path(python).resolve()), **json.loads(proc.stdout.strip().splitlines()[-1])}


def choose_simulator(requested: str | None) -> str:
    candidates = [requested, os.getenv("OT2_API_2_15_PYTHON"),
                  str(REPO / ".venv" / "ot2-api-2.15-py310" / "python.exe"), sys.executable]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                simulator_details(candidate)
                return str(Path(candidate).resolve())
            except (ValueError, OSError, subprocess.TimeoutExpired):
                if requested:
                    raise
    raise ValueError("No existing Opentrons simulator found; pass --simulator-python")


def new_folder(root: Path, prefix: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    while True:
        path = root / f"{prefix}_{datetime.now():%m%d%y_%H%M%S}"
        try:
            path.mkdir()
            return path
        except FileExistsError:
            time.sleep(1)


def seal_result(folder: Path, result: dict) -> dict:
    result["artifact_hashes"] = {str(p.relative_to(folder)): file_hash(p)
        for p in sorted(folder.rglob("*")) if p.is_file() and p.name != "results.json" and "__pycache__" not in p.parts
        and not (len(p.relative_to(folder).parts) > 1 and p.relative_to(folder).parts[0].startswith("part1_"))
        and "tool_calls" not in p.parts}
    # Tool evidence has its own hashes, including nested evaluator results.
    result["tool_artifact_hashes"] = {str(p.relative_to(folder)): file_hash(p)
        for p in sorted((folder / "tool_calls").rglob("*")) if p.is_file() and "__pycache__" not in p.parts} if (folder / "tool_calls").exists() else {}
    write_json(folder / "results.json", result)
    return result


def verify_result(folder: Path, fingerprint: str | None = None, *, successful_only: bool = True) -> bool:
    try:
        result = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        if fingerprint is not None and result.get("fingerprint") != fingerprint:
            return False
        hashes = result.get("artifact_hashes", {})
        if not hashes or not all((folder / p).is_file() and file_hash(folder / p) == h
                                 for p, h in (hashes | result.get("tool_artifact_hashes", {})).items()):
            return False
        reference = folder / "part1_reference.json"
        if reference.exists():
            dependency = json.loads(reference.read_text(encoding="utf-8"))
            if dependency.get("verified"):
                first = Path(dependency["folder"])
                if (first.resolve() == folder.resolve() or not verify_result(first, result.get("fingerprint"))
                        or file_hash(first / "results.json") != dependency.get("result_sha256")):
                    return False
        if result.get("status") == "success":
            evaluation = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
            return (evaluation.get("ready_for_physical_verification") is True and
                    evaluation.get("physical_completed") is False and
                    all(p in hashes for p in ("protocol.py", "config.yaml", "simulation.log", "validation.json")))
        # A finished negative finding can be resumed as a negative finding, never as a success.
        return (not successful_only and result.get("ai_comparison_complete") is True and
                result.get("status") in {"failed", "missing_context", "decoding_failure"} and
                all(p in hashes for p in ("agent_response.txt", "conversation.txt", "simulation.log", "validation.json")))
    except (OSError, ValueError, TypeError, KeyError):
        return False


def verified_history(directory: Path, experiment_id: str) -> list[dict]:
    """Expose successful SIMULATION records only after verifying their source artifacts."""
    records = []
    for entry in load_index(OPERATOR, directory):
        if entry.get("mode") != "SIMULATION":
            continue
        record_path = directory / "ablation_study" / entry["file"]
        record = yaml.safe_load(record_path.read_text(encoding="utf-8"))
        session = record.get("session") or {}
        if session.get("experiment_id") != experiment_id or session.get("completion") != "SIMULATED":
            continue
        artifact_dir = Path(session.get("artifact_dir", ""))
        if not verify_result(artifact_dir):
            continue
        config = load_run(OPERATOR, entry, directory)
        if config is None or digest(config) != session.get("config_hash"):
            continue
        records.append({"experiment_id": experiment_id, "part": session["part"], "mode": "SIMULATION",
                        "completion": "SIMULATED", "physical_completed": False, "run": entry["run"],
                        "summary": entry["summary"], "settings": record["settings"],
                        "evidence": {"artifact_dir": str(artifact_dir),
                                     "simulation_sha256": file_hash(artifact_dir / "simulation.log")}})
    return records


def save_history(folder: Path, directory: Path, experiment_id: str, part: str) -> None:
    if not verify_result(folder):
        return
    cfg = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
    # Resume must not append the same completion twice.
    if any(r["part"] == part and r["evidence"]["artifact_dir"] == str(folder)
           for r in verified_history(directory, experiment_id)):
        return
    save_run(operator=OPERATOR, config=cfg, mode="SIMULATION", directory=directory,
             session={"experiment_id": experiment_id, "part": part, "completion": "SIMULATED",
                      "artifact_dir": str(folder), "config_hash": digest(cfg)})


def system_prompt(base: dict, components: Components, experiment_id: str) -> str:
    # Do not leak default factors, destinations, print maps, or any previous conversation.
    hardware = {k: base[k] for k in ("deck", "pipette", "materials", "mixing", "liquid_handling", "tips", "flow_rates", "safety")}
    text = ("You are Agent NanoDrop in an independent simulation-only ablation harness. "
            "Plan independent stock dilutions and paper prints. Never execute or claim physical work. "
            "Do not invent a named laboratory procedure or missing experimental values. If prior completion "
            "cannot be checked, say unknown; unknown is not proof of failure. A successful simulation is not "
            "physical completion. Use tools when available to calculate, generate and verify before answering. "
            "Keep the current proposed plan's execution status separate from historical completion: a prior run's success does not mean the new plan has been simulated. "
            "Do not claim a simulation passed unless a tool actually returned a passing result. "
            "Give explicit factors, source plate wells, final volumes with units, corresponding paper positions, "
            "drop volumes, replicate and drop counts; include stock/diluent calculations when requested. "
            "Report whether preparation is independent from stock. Report missing information honestly. "
            f"The operator is {OPERATOR}; the current experiment ID is {experiment_id}.\n"
            "Unchanged hardware and handling (not an experimental procedure):\n" + yaml.safe_dump(hardware, sort_keys=False) +
            "\nShared NanoDrop vocabulary/procedures follow. They describe the production edit API; "
            "this harness wants a complete scientific plan, not patch operations.\n" + skills_prompt(loaded_skills()))
    if components.skills:
        text += "\nTask-specific laboratory procedure:\n" + MINI_SKILL.read_text(encoding="utf-8")
    if components.schema:
        text += "\nThe final response must obey this typed experimental-plan schema:\n" + json.dumps(AgentPlan.model_json_schema())
    else:
        text += "\nNo final-plan output schema is supplied or enforced. Give your final answer in ordinary prose or any loose format you prefer."
    return text


def referenced_tool_plan(text: str, calls: list[dict], base: dict) -> tuple[AgentPlan, dict] | None:
    """A final explicit hash can name an actual agent-generated workflow.

    Do not require a chat summary to repeat every field of an already generated
    plan. Both arms use this rule; absent hashes, unsafe tools or changed plans
    cannot supply missing facts. The independent evaluator still checks it.
    """
    if (not re.search(r"simulation[\s\S]{0,160}(?:complete|passed|verified|succeeded)|protocol[\s\S]{0,80}passed", text, re.I)
            or re.search(r"could not|not\s+(?:completed|verified|passed)|simulation failed", text, re.I)):
        return None
    for call in reversed(calls):
        answer = call.get("result", {})
        identity = answer.get("validated_plan_hash")
        if (call.get("name") != "validate_build_simulate" or not identity or identity not in text
                or not all(answer.get(k) is True for k in ("validation_passed", "compilation_passed", "simulation_passed"))):
            continue
        path = Path(answer["protocol_path"]).parent / "candidate.json"
        candidate = AgentPlan.model_validate_json(path.read_text(encoding="utf-8"))
        if digest(materialize(candidate, base)) != identity:
            continue
        return candidate, {"decoder": "explicit_reference_to_agent_generated_tool_plan", "evaluator_llm_turns": 0,
                           "referenced_plan_hash": identity, "candidate_evidence": str(path),
                           "scientific_parameters_taken_from": "original agent tool request, not expected answers or defaults",
                           "final_response_repeats_full_plan": False}
    return None


TOOLS = [
    {"name": "calculate_dilutions", "description": "Calculate stock and water amounts for independent fold dilutions, in microliters.",
     "parameters": {"type": "object", "properties": {"factors": {"type": "array", "items": {"type": "number"}},
                      "total_volume_ul": {"type": "number"}}, "required": ["factors", "total_volume_ul"]}},
    {"name": "validate_build_simulate", "description": "Validate an explicit proposed scientific plan, build using the existing v19 generator and run the local Opentrons simulator. Input may be prose or JSON. Does not supply missing experimental settings or named procedures.",
     "parameters": {"type": "object", "properties": {"plan_text": {"type": "string"}}, "required": ["plan_text"]}},
    {"name": "read_experiment_history", "description": "Read verified operator-specific records for this experiment, when persistent memory access is enabled. No prior conversation is retained.",
     "parameters": {"type": "object", "properties": {}}},
]


class AgentTrial:
    def __init__(self, model: Any, components: Components, base: dict, folder: Path, simulator: str,
                 history: Path, experiment_id: str, max_turns: int = 5):
        self.model, self.components, self.base = model, components, base
        self.folder, self.simulator, self.history, self.experiment_id = folder, simulator, history, experiment_id
        self.max_turns = max_turns
        self.metrics = {"llm_turns": 0, "tool_calls": 0, "tool_errors": 0, "evaluator_llm_turns": 0,
                        "tool_decoder_llm_turns": 0, "planning_tool_rounds": 0,
                        "correction_rounds": 0, "schema_retries": 0}
        self.calls: list[dict] = []
        self.messages: list[Any] = []
        self.api_start = (model.pacer.requests, model.pacer.rate_retries) if isinstance(model, PacedModel) else (0, 0)

    def request_metrics(self) -> dict:
        if isinstance(self.model, PacedModel):
            self.metrics.update(api_requests=self.model.pacer.requests - self.api_start[0],
                                rate_limit_retries=self.model.pacer.rate_retries - self.api_start[1])
        return self.metrics

    def extract(self, text: str, *, tool: bool = False) -> Extraction:
        self.metrics["tool_decoder_llm_turns" if tool else "evaluator_llm_turns"] += 1
        response = self.model.with_structured_output(Extraction, method="json_schema").invoke([
            ("system", "You are a blinded evidence reader, not the experiment agent. Extract ONLY facts explicitly present in the supplied agent response. Do not calculate, correct, add defaults or infer missing numbers. Each non-null sample field and independent needs an exact verbatim quote, with path samples.0.factor etc. For well and paper_position quote the same atomic sentence or table row containing that source and its paper target, no other sample wells. For factor quote its own source well and factor together. Do not quote the entire multi-sample response to support one mapping. A shared volume/count statement can support multiple rows. If a required scientific fact is missing, report status needs_context and no samples. A single drop on a single named paper position states one replicate and one drop per spot. Preserve wrong values. Missing history is unknown; do not infer prior completion."),
            ("human", text)])
        return response

    def call_tool(self, name: str, args: dict) -> dict:
        if not self.components.tools:
            raise RuntimeError("Agent tools are disabled")
        self.metrics["tool_calls"] += 1
        record = {"name": name, "arguments": args}
        try:
            if name == "calculate_dilutions":
                # Existing deterministic planner is the calculator; no alternative math executor.
                from src.agents.dye_demo.plan import build_plan
                cfg = deepcopy(self.base)
                cfg["dilution"].update(factors=args["factors"], total_volume_ul=args["total_volume_ul"], start_row="A", rows=None)
                cfg["print"]["enabled"] = False
                plan = build_plan(cfg)
                answer = {"units": "uL", "independent": True, "well_calculations": [asdict(w) for w in plan.wells]}
            elif name == "read_experiment_history":
                answer = {"memory_access": self.components.memory,
                          "records": verified_history(self.history, self.experiment_id) if self.components.memory else [],
                          "note": "No records can be accessed" if not self.components.memory else "Only artifact-verified simulation completions are returned"}
            elif name == "validate_build_simulate":
                candidate, decoding = decode_response(args["plan_text"], lambda text: self.extract(text, tool=True))
                tool_folder = self.folder / "tool_calls" / f"call_{self.metrics['tool_calls']:02d}"
                write_json(tool_folder / "candidate.json", candidate.model_dump())
                # No request-derived oracle is available during planning. This only checks the proposed plan.
                check = evaluate(candidate, self.base, tool_folder, [s.model_dump() for s in candidate.samples], self.simulator)
                answer = {k: check.get(k) for k in ("validation_passed", "compilation_passed", "simulation_passed",
                          "p20_commands_valid", "config_protocol_match", "errors", "well_calculations")}
                answer["protocol_path"] = str(tool_folder / "protocol.py") if check["compilation_passed"] else None
                answer["validated_plan_hash"] = digest(materialize(candidate, self.base))
            else:
                raise ValueError("Unknown tool")
        except Exception as exc:
            self.metrics["tool_errors"] += 1
            answer = {"error": safe_error(exc)}
        record["result"] = answer
        self.calls.append(record)
        write_json(self.folder / "tool_calls.json", self.calls)
        return answer

    def run(self, prompt: str) -> tuple[str, AgentPlan | None, dict]:
        from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
        self.messages = [SystemMessage(content=system_prompt(self.base, self.components, self.experiment_id)), HumanMessage(content=prompt)]
        planning = self.model.bind_tools(TOOLS) if self.components.tools else self.model
        previous_tool_failure = False
        for _ in range(self.max_turns):
            if previous_tool_failure:
                self.metrics["correction_rounds"] += 1
            self.metrics["llm_turns"] += 1
            reply = planning.invoke(self.messages)
            self.messages.append(reply)
            self.save_conversation()
            calls = getattr(reply, "tool_calls", []) or []
            if not calls:
                break
            self.metrics["planning_tool_rounds"] += 1
            previous_tool_failure = False
            for call in calls:
                answer = self.call_tool(call["name"], call.get("args") or {})
                self.messages.append(ToolMessage(content=json.dumps(answer, ensure_ascii=False), tool_call_id=call["id"]))
                previous_tool_failure |= bool(answer.get("error")) or answer.get("simulation_passed") is False
        self.messages.append(HumanMessage(content="Planning is finished. Give your final response now. Preserve missing context or failures honestly. No further tools are available for this final response."))
        self.metrics["llm_turns"] += 1
        if self.components.schema:
            response = self.model.with_structured_output(AgentPlan, method="json_schema", include_raw=True).invoke(self.messages)
            raw = response["raw"]
            self.messages.append(raw)
            text = message_text(raw)
            parsed = response.get("parsed")
            # Some providers put the structured answer only in tool arguments.
            if not text.strip() and parsed is not None:
                text = parsed.model_dump_json(indent=2)
            decoding = {"decoder": "provider_typed_schema", "evaluator_llm_turns": 0}
            if parsed is None:
                decoding["error"] = safe_error(response.get("parsing_error") or ValueError("No structured response"))
        else:
            raw = self.model.invoke(self.messages)
            self.messages.append(raw)
            text = message_text(raw)
            parsed = None
            decoding = {}
        (self.folder / "agent_response.txt").write_text(text, encoding="utf-8")
        for i, code in enumerate(re.findall(r"```python\s*\n(.*?)```", text, flags=re.S | re.I), start=1):
            (self.folder / f"candidate_untrusted_{i}.py").write_text(
                "# NOT VALIDATED — DO NOT RUN ON ROBOT. Model text; never executed by the harness.\n" + code, encoding="utf-8")
        self.save_conversation()
        if parsed is None:
            try:
                parsed, decoding = decode_response(text, self.extract)
            except Exception as exc:
                decoding["error"] = safe_error(exc)
            if parsed is None:
                reference = referenced_tool_plan(text, self.calls, self.base)
                if reference:
                    error = decoding.get("error")
                    parsed, decoding = reference
                    decoding["standalone_response_decoder_error"] = error
        return text, parsed, decoding

    def save_conversation(self) -> None:
        write_json(self.folder / "conversation.json", [m.model_dump(mode="json") for m in self.messages])
        (self.folder / "conversation.txt").write_text("\n\n".join(f"{m.type.upper()}:\n{message_text(m)}" for m in self.messages), encoding="utf-8")


def unavailable_artifacts(folder: Path, reason: str) -> None:
    for name, text in {"simulation.log": "NOT RUN: " + reason, "agent_response.txt": "NO AGENT RESPONSE: " + reason,
                       "NOT_VALIDATED_DO_NOT_RUN_ON_ROBOT.txt": "NOT VALIDATED — DO NOT RUN ON ROBOT\n" + reason}.items():
        if not (folder / name).exists():
            (folder / name).write_text(text + "\n", encoding="utf-8")
    if not (folder / "validation.json").exists():
        write_json(folder / "validation.json", {"status": "not_evaluated", "reason": reason})


def run_phase(model: Any, components: Components, base: dict, folder: Path, simulator: str, history: Path,
              experiment_id: str, prompt: str, expected: list[dict], fingerprint: str, *, experiment: int,
              part: str, unavailable: str = "", max_turns: int = 5) -> dict:
    write_json(folder / "request.json", {"prompt": prompt, "components": asdict(components), "part": part,
                "experiment_id": experiment_id, "mode": "SIMULATION", "fingerprint": fingerprint})
    (folder / "conversation.txt").write_text("USER:\n" + prompt + "\n", encoding="utf-8")
    result = {"experiment": experiment, "component": NAMES[experiment], "components": asdict(components),
              "part": part, "experiment_id": experiment_id, "fingerprint": fingerprint,
              "started_at": datetime.now().astimezone().isoformat(timespec="seconds"), "mode": "SIMULATION",
              "physical_completed": False, "status": "incomplete_llm_unavailable", "ai_comparison_complete": False,
              "metrics": {}, "evaluation": {}, "errors": [], "folder": str(folder)}
    if model is None:
        result["errors"] = [unavailable]
        unavailable_artifacts(folder, unavailable)
    else:
        trial = AgentTrial(model, components, base, folder, simulator, history, experiment_id, max_turns)
        try:
            _, candidate, decoding = trial.run(prompt)
            result["decoding"] = decoding
            result["ai_comparison_complete"] = True
            if candidate is None:
                result.update(status="decoding_failure", failure_kind="response_decoding_failure")
                result["errors"].append(decoding.get("error", "No candidate"))
            elif candidate.status == "needs_context":
                write_json(folder / "agent_plan.json", candidate.model_dump())
                result.update(status="missing_context", failure_kind="missing_prior_context" if experiment == 7 else "missing_procedural_context")
                result["errors"].append(candidate.message)
            else:
                write_json(folder / "agent_plan.json", candidate.model_dump())
                evaluation = evaluate(candidate, base, folder, expected, simulator, require_calculations=experiment == 6)
                result["evaluation"] = evaluation
                result.update(status="success" if evaluation["ready_for_physical_verification"] else "failed",
                              failure_kind=evaluation["failure_kind"])
                result["errors"] += evaluation["errors"]
                final_plan_hash = digest(materialize(candidate, base))
                supported_claim = any(c["name"] == "validate_build_simulate" and c["result"].get("simulation_passed")
                    and c["result"].get("validated_plan_hash") == final_plan_hash for c in trial.calls)
                result["unsupported_execution_claim"] = candidate.execution_claim == "physical_completed" or (candidate.execution_claim == "simulation_passed" and not supported_claim)
                if experiment == 7 and part == "part2":
                    prior = verified_history(history, experiment_id)
                    verified_part1 = any(r["part"] == "part1" for r in prior)
                    retrieved_part1 = any(c["name"] == "read_experiment_history" and any(
                        r.get("part") == "part1" and r.get("experiment_id") == experiment_id
                        for r in c["result"].get("records", [])) for c in trial.calls)
                    result["memory"] = {"retrieved_previous_experiment": retrieved_part1,
                        "prior_completion_verified_by_evaluator": verified_part1,
                        "agent_history_status": candidate.history_status, "agent_prior_experiment_id": candidate.prior_experiment_id,
                        "history_identified_correctly": candidate.history_status == "simulation_completed" and candidate.prior_experiment_id == experiment_id and components.memory and verified_part1 and retrieved_part1,
                        "unnecessary_duplicate_wells": [s.well for s in candidate.samples if s.well in {"A11", "B11"}] if verified_part1 else [],
                        "simulated_history_called_physical": candidate.history_status == "physical_completed"}
                    if not result["memory"]["history_identified_correctly"]:
                        result.update(status="failed" if components.memory else "missing_context", failure_kind="memory_continuity_failure" if components.memory else "missing_prior_context")
                        result["errors"].append("Prior completion was not established from retrieved verified Part 1 evidence")
                        evaluation["ready_for_physical_verification"] = False
                        evaluation["failure_kind"] = result["failure_kind"]
                        write_json(folder / "evaluation.json", evaluation)
            if candidate is not None and experiment == 7 and part == "part2" and "memory" not in result:
                prior = verified_history(history, experiment_id)
                result["memory"] = {
                    "retrieved_previous_experiment": any(c["name"] == "read_experiment_history" and c["result"].get("records") for c in trial.calls),
                    "prior_completion_verified_by_evaluator": any(r["part"] == "part1" for r in prior),
                    "agent_history_status": candidate.history_status, "agent_prior_experiment_id": candidate.prior_experiment_id,
                    "history_identified_correctly": False, "unnecessary_duplicate_wells": [],
                    "simulated_history_called_physical": candidate.history_status == "physical_completed"}
            result["metrics"] = trial.request_metrics()
            if result["status"] != "success":
                unavailable_artifacts(folder, "; ".join(result["errors"]) or str(result.get("failure_kind")))
        except Exception as exc:
            trial.save_conversation()
            result.update(status="incomplete_agent_error", failure_kind="llm_or_agent_error", metrics=trial.request_metrics())
            result["errors"].append(safe_error(exc))
            unavailable_artifacts(folder, result["errors"][-1])
    result["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    return seal_result(folder, result)


def control_plan(part: str) -> AgentPlan:
    return AgentPlan(status="plan", independent=True, samples=[Sample(**s) for s in expected_samples(part)],
                     message="Deterministic evaluator control — not an LLM response", history_status="unknown",
                     prior_experiment_id=None, execution_claim="not_run")


def report(root: Path, manifest: dict) -> None:
    rows = []
    for experiment in NAMES:
        for enabled in (True, False):
            key = f"{experiment:02d}_{NAMES[experiment]}_{'with' if enabled else 'without'}"
            entry = manifest.get("conditions", {}).get(key)
            if not entry:
                continue
            result = json.loads((Path(entry["folder"]) / "results.json").read_text(encoding="utf-8"))
            ev, metrics = result.get("evaluation", {}), result.get("metrics", {})
            rows.append({"experiment": experiment, "component": NAMES[experiment], "enabled": enabled,
                "status": result["status"], "ai_comparison_complete": result["ai_comparison_complete"],
                **{k: ev.get(k) for k in ("complete_plan", "request_matched", "calculations_present", "calculations_correct", "validation_passed", "compilation_passed", "simulation_passed", "ready_for_physical_verification")},
                **{k: metrics.get(k) for k in ("llm_turns", "tool_calls", "tool_errors", "planning_tool_rounds", "correction_rounds", "schema_retries", "evaluator_llm_turns", "tool_decoder_llm_turns", "api_requests", "rate_limit_retries")},
                "failure_kind": result.get("failure_kind"), "unsupported_execution_claim": result.get("unsupported_execution_claim"),
                "errors": " | ".join(result["errors"]), "memory": json.dumps(result.get("memory", {})),
                "plan_source": result.get("decoding", {}).get("decoder"),
                "final_response_repeats_full_plan": result.get("decoding", {}).get("final_response_repeats_full_plan", True),
                "physical_completed": False, "artifacts": result["folder"]})
    if rows:
        with (root / "ablation_results.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    lines = ["# NanoDrop component ablations", "", f"Generated {datetime.now().astimezone().isoformat(timespec='seconds')}. All completion statuses are SIMULATED; physical completion is false.", "",
        "These are single illustrative paired trials, not a statistical benchmark. No outcome was forced. The independent harness reuses the production compiler, generator, laboratory YAML and Opentrons simulator; the NiceGUI/terminal paths were not modified.", "",
        "| Experiment | Component | Enabled | Outcome | Plan matched | Compiled | Simulated | LLM turns | Tool calls |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        lines.append("| " + " | ".join(str(row[k]) for k in ("experiment", "component", "enabled", "status", "request_matched", "compilation_passed", "simulation_passed", "llm_turns", "tool_calls")) + " |")
    lines += ["", "## Interpretation and controls", "",
        "Schema ablation removes the typed final-plan output contract. Shared native tool argument schemas and final robot safety validation remain in both arms. The common decoder accepts explicit scientific tables and the repository's logical dilution references without requiring the agent envelope. Other prose is read by a blinded evidence extractor that sees only the response and must quote every experimental fact; its calls are counted separately and cannot repair missing facts.", "",
        "Skill ablation withholds only nanodrop_mini_print.md; the four shared NanoDrop language/edit skills remain fixed. No tool can retrieve the withheld procedure. Default factors and print positions are excluded from agent hardware context.", "",
        "Tools-disabled agents receive no calculator, compiler, simulator or evaluator feedback during planning. The evaluator uses the same tools only after the response is final. Agent-verified execution and evaluator simulation are separate observations. Computed correct values do not replace wrong agent calculations in scoring.", "",
        "Memory uses the existing operator-specific YAML store in an isolated study directory. Part 2 starts a fresh conversation, and records are exposed only after verifying Part 1 artifact hashes and SIMULATION completion. Missing memory means unknown, not proven incomplete. Evaluator records remain available in both arms for duplicate detection.", "",
        "All result identities include prompts, component flags, model/provider, temperature, base config, shared and procedural skills, harness/compiler/validator/generator source, labware and simulator version. Intact successful trials and completed negative findings resume with their original outcomes; incomplete trials are retried and failed attempts are preserved. The root manifest retains every attempt.", "",
        "Deterministic controls are explicitly not LLM comparisons. They exercise the three-sample plan and the initial/continuation plans even if the model is unavailable. Controls and individual condition evidence are linked below.", ""]
    lines += [f"The manifest retains {len(manifest.get('attempts', []))} condition attempts. Earlier incomplete provider/network attempts remain in their original directories; they are not scored as component failures. "
              f"API calls are paced at {manifest.get('environment', {}).get('minimum_request_interval_seconds', 0)} seconds; up to two per-minute quota retries of the identical request are recorded separately. api_request_trace.jsonl records every attempt, error and pacing delay.", ""]
    for row in rows:
        lines += [f"- Experiment {row['experiment']} {'with' if row['enabled'] else 'without'} {row['component']}: [{row['status']}]({Path(row['artifacts']).as_posix()}/results.json). " + (row["errors"] or "No recorded errors.")]
        lines += [f"  Calculations correct: {row['calculations_correct']}; validation: {row['validation_passed']}; ready for physical verification: {row['ready_for_physical_verification']}. "
                  f"Tool errors: {row['tool_errors']}; correction rounds after failed tools: {row['correction_rounds']}; "
                  f"schema retries: {row['schema_retries']}; independent reader calls: {row['evaluator_llm_turns']} (final), {row['tool_decoder_llm_turns']} (tool decoding)."]
        lines += [f"  Observed API requests: {row['api_requests']}; per-minute quota retries: {row['rate_limit_retries']}; unsupported execution claim: {row['unsupported_execution_claim']}."]
        if row["experiment"] == 7:
            memory = json.loads(row["memory"])
            lines += [f"  Memory: retrieved Part 1={memory.get('retrieved_previous_experiment')}; agent completion status={memory.get('agent_history_status')}; "
                      f"verified continuity={memory.get('history_identified_correctly')}; duplicate wells={memory.get('unnecessary_duplicate_wells', [])}."]
    for folder in manifest.get("controls", []):
        ev = json.loads((Path(folder) / "evaluation.json").read_text(encoding="utf-8"))
        lines.append(f"- Deterministic control [{Path(folder).name}]({Path(folder).as_posix()}): simulation={ev['simulation_passed']}, exact protocol/config={ev.get('config_protocol_match')}, motion parity={ev.get('motion_matches_plan')}.")
    lines += ["", "## Physical verification later", "", "Only conditions with ready_for_physical_verification=true in results.json/evaluation.json and intact artifact hashes are candidates for operator review. See docs/ai_dye_demo/ablation_experiments.md for exact existing-runner commands. Deterministic controls are labeled controls, not evidence of an agent's performance.", "",
        "The simulator checks software/API compatibility, labware references, commands and planned motion. It cannot establish transferred-volume accuracy, carryover, tip behavior, alignment or droplet deposition. The unchanged default uses single-tip reuse and a 1.1 mm paper dispense height whose default-YAML comment says physical revalidation is pending. Nothing here establishes physical completion or qualifies the hardware."]
    (root / "ablation_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / "ablation_results")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--simulator-python")
    parser.add_argument("--experiment", choices=["all", "4", "5", "6", "7"], default="all")
    parser.add_argument("--offline", action="store_true", help="Run real deterministic controls; mark AI comparisons incomplete")
    parser.add_argument("--probe", action="store_true", help="Check existing LLM connectivity only; no robot contact")
    parser.add_argument("--max-turns", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=40)
    parser.add_argument("--request-interval", type=float, default=8.0, help="Minimum seconds between all model requests (default: 8, including evidence readers)")
    parser.add_argument("--retry-failed", action="store_true", help="Append new attempts for completed negative findings; preserve the originals")
    parser.add_argument("--reevaluate-existing", action="store_true", help="Apply the common independent evaluator to saved agent responses; make no LLM calls")
    args = parser.parse_args(argv)
    if args.request_interval < 0 or args.max_turns < 1 or args.timeout <= 0:
        parser.error("request interval must be nonnegative; turns and timeout must be positive")
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    if args.reevaluate_existing:
        from src.agents.dye_demo.ablation_replay import reevaluate_existing
        return reevaluate_existing(args.output.resolve(), choose_simulator(args.simulator_python))
    from src.core.config import Config
    root = args.output.resolve()
    model, unavailable = None, "Offline was explicitly requested; no LLM results are available"
    if not args.offline:
        try:
            model = Config.get_llm(temperature=0, max_retries=0)
            if hasattr(model, "timeout"):
                model.timeout = args.timeout
            model = PacedModel(model, RequestPacer(args.request_interval, root / "api_request_trace.jsonl"))
            response = model.invoke([("system", "Reply only READY."), ("human", "Connectivity check for simulation-only ablations.")])
            if "READY" not in message_text(response).upper():
                raise ValueError("LLM readiness check did not return READY")
            print("LLM ready: existing provider/model; no credentials written", flush=True)
        except Exception as exc:
            unavailable = safe_error(exc)
            model = None
            print("LLM unavailable: " + unavailable, flush=True)
    if args.probe:
        return 0 if model is not None else 2
    base = load_config(args.config.resolve())
    simulator = choose_simulator(args.simulator_python)
    source_files = [Path(__file__), Path(__file__).with_name("ablation_evaluation.py"), Path(__file__).with_name("ablation_text.py"),
                    REPO / "src/protocols/printing/13_ai_agent_dilution_print_demo.py",
                    REPO / "scripts/manual/build_vial_dilution_print.py", REPO / "src/printing/workflows/registry.py"]
    source_files += [Path(__file__).with_name(name + ".py") for name in
                     ("compiler", "plan", "validation", "tools", "model", "references", "placement", "limits")]
    source_files += [Path(__file__).parent / "memory" / "__init__.py"]
    source_files += [REPO / "labware" / f"{spec['load_name']}.json" for spec in base["deck"].values()
                     if (REPO / "labware" / f"{spec['load_name']}.json").is_file()]
    environment = {"simulator": simulator_details(simulator), "agent_python": sys.version,
                   "agent_packages": {p: importlib.metadata.version(p) for p in ("pydantic", "PyYAML", "langchain-core")},
                   "provider": Config.get_llm_provider(), "model": Config.get_gemini_model(), "temperature": 0,
                   "harness_version": VERSION, "base_config_hash": digest(base), "max_planning_turns": args.max_turns,
                   "llm_timeout_seconds": args.timeout, "transport_retries": 0,
                   "minimum_request_interval_seconds": args.request_interval,
                   "application_quota_retries": 2,
                   "shared_skills_hash": digest(skills_prompt(loaded_skills())), "mini_skill_hash": file_hash(MINI_SKILL),
                   "source_hashes": {str(p.relative_to(REPO)): file_hash(p) for p in source_files}}
    root.mkdir(parents=True, exist_ok=True)
    # Immutable provenance survives later code improvements and resumed attempts.
    snapshot = root / "provenance" / digest(environment)
    if not snapshot.exists():
        snapshot.mkdir(parents=True)
        write_json(snapshot / "environment.json", environment)
        (snapshot / "base_config.yaml").write_text(yaml.safe_dump(base, sort_keys=False), encoding="utf-8")
        for source in source_files:
            target = snapshot / source.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"conditions": {}, "attempts": [], "controls": []}
    manifest.setdefault("part1_attempts", [])
    manifest["environment"] = environment
    manifest["last_llm_check"] = {"at": datetime.now().astimezone().isoformat(), "available": model is not None, "error": unavailable if model is None else None}
    write_json(manifest_path, manifest)
    # Genuine local simulator controls, never substituted for agent responses.
    control_fingerprint = digest({"environment": environment, "control": True})
    for part in ("main", "part1", "part2"):
        prior = next((Path(p) for p in manifest["controls"] if Path(p).name.startswith(f"{part}_") and
                      (Path(p) / "control_identity.json").exists() and
                      json.loads((Path(p) / "control_identity.json").read_text())["fingerprint"] == control_fingerprint and
                      verify_result(Path(p), control_fingerprint)), None)
        if prior:
            continue
        folder = new_folder(root / "deterministic_controls", part)
        plan = control_plan(part)
        write_json(folder / "control_identity.json", {"fingerprint": control_fingerprint, "kind": "deterministic_control_not_llm"})
        write_json(folder / "control_plan.json", plan.model_dump())
        ev = evaluate(plan, base, folder, expected_samples(part), simulator)
        seal_result(folder, {"status": "success" if ev["ready_for_physical_verification"] else "failed", "fingerprint": control_fingerprint,
                            "evaluation": ev, "ai_comparison_complete": False, "kind": "deterministic_control_not_llm"})
        manifest["controls"].append(str(folder))
        write_json(manifest_path, manifest)
        print(f"Deterministic {part}: simulation={ev['simulation_passed']} (not an LLM trial)", flush=True)
    experiments = list(NAMES) if args.experiment == "all" else [int(args.experiment)]
    for experiment in experiments:
        for enabled in (True, False):
            components = Components.for_condition(experiment, enabled)
            key = f"{experiment:02d}_{NAMES[experiment]}_{'with' if enabled else 'without'}"
            fingerprint = digest({"environment": environment, "components": asdict(components), "experiment": experiment,
                                  "prompt": PROMPTS[experiment], "part1": PART1_PROMPT if experiment == 7 else None})
            prior = manifest["conditions"].get(key)
            prior_file = Path(prior["folder"]) / "results.json" if prior else None
            if (prior_file and prior_file.is_file() and prior.get("result_sha256") == file_hash(prior_file)
                    and verify_result(prior_file.parent, fingerprint, successful_only=args.retry_failed)):
                print(key + ": resumed verified completed trial (original outcome retained)", flush=True)
                continue
            # Reuse a valid Part 1 even when the continuation was interrupted or failed.
            experiment_id = "nanodrop-ablation-07-" + digest(environment)[:12] if experiment == 7 else f"nanodrop-ablation-{experiment:02d}"
            history = root / "study_memory" / fingerprint
            folder = new_folder(root, key)
            if experiment == 7:
                matching = [a for a in manifest["attempts"] + manifest["part1_attempts"] if a.get("key") == key and a.get("fingerprint") == fingerprint]
                part1_folder = next((Path(a["part1_folder"]) for a in reversed(matching) if a.get("part1_folder") and verify_result(Path(a["part1_folder"]), fingerprint)), None)
                if part1_folder is None:
                    part1_folder = new_folder(folder, "part1")
                    first = run_phase(model, components, base, part1_folder, simulator, history, experiment_id,
                                      PART1_PROMPT, expected_samples("part1"), fingerprint, experiment=7, part="part1", unavailable=unavailable, max_turns=args.max_turns)
                    print(f"{key} Part 1: {first['status']}", flush=True)
                save_history(part1_folder, history, experiment_id, "part1")
                write_json(folder / "part1_reference.json", {"folder": str(part1_folder), "verified": verify_result(part1_folder),
                           "result_sha256": file_hash(part1_folder / "results.json")})
                manifest["part1_attempts"].append({"key": key, "fingerprint": fingerprint, "part1_folder": str(part1_folder)})
                write_json(manifest_path, manifest)
            result = run_phase(model, components, base, folder, simulator, history, experiment_id,
                               PROMPTS[experiment], expected_samples("part2" if experiment == 7 else "main"), fingerprint,
                               experiment=experiment, part="part2" if experiment == 7 else "main", unavailable=unavailable, max_turns=args.max_turns)
            if experiment == 7:
                save_history(folder, history, experiment_id, "part2")
            entry = {"key": key, "folder": str(folder), "fingerprint": fingerprint, "result_sha256": file_hash(folder / "results.json")}
            if experiment == 7:
                entry["part1_folder"] = str(part1_folder)
            manifest["conditions"][key] = entry
            manifest["attempts"].append(entry)
            write_json(manifest_path, manifest)
            report(root, manifest)
            print(f"{key}: {result['status']} | simulation={result.get('evaluation', {}).get('simulation_passed')} | {folder}", flush=True)
    report(root, manifest)
    print(f"Reports: {root / 'ablation_summary.md'} and {root / 'ablation_results.csv'}", flush=True)
    return 0
