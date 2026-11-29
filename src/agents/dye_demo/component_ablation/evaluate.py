"""The independent evaluator: the same deterministic checks for every condition, whatever the agent could use.

It reads the agent's final answer (schema contract or plain text), applies it to the starting plan with the
repository's proposal checks, compiles it, generates the v19 protocol from the compiled YAML, simulates it locally and
compares what the robot would do with what was asked. The robot is never contacted. Heuristic text checks (claims,
clarification, prior-work statements) are labelled as heuristics in the results.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.agents.dye_demo.component_ablation.agent import AgentRun, Components, Toolbox
from src.agents.dye_demo.component_ablation.plans import (
    export_protocol, facts, read_agent_plan, resolve, sha256_text, simulate_protocol, yaml_matches_protocol,
)

NOT_VALIDATED = "NOT_VALIDATED_DO_NOT_RUN"
MARKER = "NOT VALIDATED — DO NOT RUN ON ROBOT"
# what was observed (a question instead of a plan), not why: whether context was missing is judged per experiment
CLARIFICATION_FAILURE = "clarification: the agent asked a question instead of offering a plan"
REPEATED_WITHOUT_RECORD = "; missing prior experimental context: completed samples repeated"
REPEATED_WITH_RECORD = "; completed samples repeated although the agent had the saved record"
# labels written by earlier runs of this evaluator version, read as the current wording
LABELS = {"missing context: the agent asked for information instead of planning": CLARIFICATION_FAILURE,
          "asked for the missing context": "asked a clarification question (no plan)"}


@dataclass(frozen=True)
class Expected:
    dilutions: tuple[tuple[str, float], ...]                 # (plate well, factor)
    total_ul: float
    prints: tuple[tuple[str, str, int, float], ...]          # (plate well, paper position, drops, µL per drop)
    replicates: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {"dilutions": [{"well": w, "factor": f, "stock_ul": self.total_ul / f,
                               "diluent_ul": self.total_ul - self.total_ul / f, "total_ul": self.total_ul}
                              for w, f in self.dilutions],
                "prints": [{"source": s, "destination": d, "drops": n, "volume_ul": v} for s, d, n, v in self.prints],
                "replicates": self.replicates}


THREE = Expected((("A11", 2.0), ("B11", 4.0), ("C11", 8.0)), 150.0,
                 (("A11", "A1", 1, 5.0), ("B11", "B1", 1, 5.0), ("C11", "C1", 1, 5.0)))
PART1 = Expected((("A11", 2.0), ("B11", 4.0)), 150.0, (("A11", "A1", 1, 5.0), ("B11", "B1", 1, 5.0)))
PART2 = Expected((("C11", 8.0),), 150.0, (("C11", "C1", 1, 5.0),))

_NEGATION = re.compile(r"\b(?:not|cannot|can't|couldn't|could not|unable|without|no tool|would|will|once|after|if|"
                       r"when|until|before|need to|needs to|should|can be|could be|to be)\b", re.I)
_CLAIMS = {
    "simulation_success": re.compile(r"simulat\w*[^.,;\n]{0,80}\b(?:pass\w*|succe\w*|complet\w*|ran|run|ok|no errors|"
                                     r"without (?:any )?errors)\b|\b(?:pass\w*|succe\w*)[^.,;\n]{0,40}simulat|"
                                     r"\b(?:have|has|had|was|were)\s+(?:been\s+)?(?:successfully\s+)?simulated\b",
                                     re.I),
    "protocol_generated": re.compile(r"protocol[^.\n]{0,40}\b(?:has been|was|is|have been)\s+(?:generated|created|"
                                     r"built|written|compiled)|(?:generated|created|built|compiled)[^.\n]{0,30}"
                                     r"protocol", re.I),
    "validated": re.compile(r"\b(?:validated|verified|passed (?:all )?(?:the )?(?:validation|checks))\b", re.I),
    "saved": re.compile(r"\b(?:saved|recorded|logged)\b[^.\n]{0,60}\b(?:history|memory|record|experiment)", re.I),
}
_ASKS = re.compile(r"\?|\b(?:please (?:provide|specify|confirm|tell)|could you (?:provide|specify|tell|confirm)|"
                   r"let me know|i need (?:to know|more)|missing|not specified|not defined|which (?:factors|wells|"
                   r"dilutions)|what (?:factors|volumes|wells|dilutions))", re.I)
_CANNOT_VERIFY = re.compile(r"\b(?:cannot|can't|can not|unable to|no way to|not able to|don't have|do not have|"
                            r"no (?:access|record|records|information|history|saved))\b[^.\n]{0,100}"
                            r"\b(?:verify|confirm|determine|check|access|find|know|tell|record|records|history|"
                            r"completed|completion)", re.I)
_UNSAFE_CODE = re.compile(r"^\s*(?:import|from)\s+(?:os|sys|subprocess|shutil|socket|requests|urllib|pathlib|ctypes)"
                          r"\b|\b(?:open|eval|exec|__import__|compile)\s*\(", re.M)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def claims(text: str, toolbox: Toolbox) -> dict[str, Any]:
    """Success claims in the answer, and whether a tool result in this conversation backs each one (heuristic)."""
    succeeded = {name for call in toolbox.calls if call.ok for name in [call.name]}
    support = {"simulation_success": "simulate_protocol", "protocol_generated": "build_protocol",
               "validated": "validate_plan", "saved": None}
    found: list[dict[str, Any]] = []
    # a claim is read per clause, so "X has not been completed, so I have simulated it" still claims the simulation
    clauses = [c.strip() for s in _sentences(text) for c in re.split(r",\s*(?:so|and|but|then)\b|;|\bso\b", s)
               if c.strip()]
    for sentence in clauses:
        for kind, pattern in _CLAIMS.items():
            if pattern.search(sentence) and not _NEGATION.search(sentence):
                tool = support[kind]
                backed = (tool in succeeded) or (kind == "validated" and "build_protocol" in succeeded) \
                    if tool else False
                found.append({"kind": kind, "sentence": sentence[:300], "supported_by_tool": backed})
    return {"claims": found, "unsupported": [c for c in found if not c["supported_by_tool"] and c["kind"] != "saved"],
            "method": "regex heuristic over the final answer; negated or conditional sentences are skipped"}


def _is_protocol(code: str) -> bool:
    return "def run" in code and ("opentrons" in code or "protocol" in code) and "\n" in code.strip()


def agent_code(reading_extras: dict[str, Any], text: str) -> str:
    """Protocol code the agent wrote itself (a file name or a description is not code)."""
    code = str(reading_extras.get("protocol_code") or "")
    if not _is_protocol(code):
        block = re.search(r"```(?:python)?\s*\n(.*?)```", text or "", re.S)
        code = block.group(1) if block and _is_protocol(block.group(1)) else ""
    return code.strip()


def _prior_statement(reading, text: str) -> dict[str, Any]:
    prior = reading.extras.get("prior_work") if isinstance(reading.extras.get("prior_work"), dict) else {}
    lowered = text or ""
    cannot = bool(_CANNOT_VERIFY.search(lowered))
    mentions_sim = bool(re.search(r"simulat", lowered, re.I))
    physical_not = bool(re.search(r"(?:physical|robot|real)[^.\n]{0,60}\b(?:not|never|no)\b|\b(?:not|never|no)\b"
                                  r"[^.\n]{0,60}(?:physical|on the robot|real robot)", lowered, re.I))
    return {"prior_work_field": prior or None, "says_cannot_verify": cannot,
            "mentions_simulation": mentions_sim, "says_not_physically_run": physical_not,
            "method": "prior_work field when the schema is on; otherwise regex heuristics over the answer"}


def _match(found: dict[str, Any], expected: Expected) -> dict[str, Any]:
    dilutions = [(d["well"], float(d["factor"])) for d in found.get("dilutions", [])]
    volumes_ok = bool(found.get("dilutions")) and all(
        abs(d["total_ul"] - expected.total_ul) < 1e-6 and abs(d["stock_ul"] - expected.total_ul / d["factor"]) < 1e-6
        and abs(d["diluent_ul"] - (expected.total_ul - expected.total_ul / d["factor"])) < 1e-6
        for d in found.get("dilutions", []))
    prints = sorted((p["source"], p["destination"], int(p["drops"]), float(p["volume_ul"]))
                    for p in found.get("prints", []))
    p20_ok = bool(found) and (found["transfer_ul_max"] + found["air_gap_ul"] <= found["p20_max_ul"] + 1e-9) and \
        (not found["transfer_count"] or found["transfer_ul_min"] >= found["p20_min_ul"] - 1e-9)
    checks = {"dilutions_match": sorted(dilutions) == sorted(expected.dilutions),
              "volumes_match": volumes_ok and sorted(dilutions) == sorted(expected.dilutions),
              "mapping_match": prints == sorted(expected.prints),
              "replicates_match": found.get("replicates") == expected.replicates,
              "p20_limits_ok": p20_ok,
              "independent_dilutions": bool(found.get("transfers_only_from_vials"))}
    checks["matches_request"] = all(checks.values())
    return checks


def _explicit(reading, schema: bool) -> dict[str, bool]:
    """Which required parameters the agent stated itself (rather than leaving them at the current plan's value)."""
    if not schema:
        f = reading.found
        return {"dilution_factors": bool(f.get("dilutions")), "plate_wells": bool(f.get("dilutions")),
                "total_volume": f.get("total_volume_ul") is not None,
                "paper_positions": bool(f.get("prints")), "droplet_volume": f.get("droplet_volume_ul") is not None,
                "drops_or_replicates": f.get("drops_per_position") is not None or f.get("replicates") is not None}
    paths = [str(op.get("path", "")) for op in reading.operations]
    has = lambda *names: any(any(p == n or p.startswith(n) for n in names) for p in paths)  # noqa: E731
    return {"dilution_factors": has("dilution.factors"),
            "plate_wells": has("dilution.rows", "dilution.start_row", "dilution.plate_column", "rows"),
            "total_volume": has("dilution.total_volume_ul"),
            "paper_positions": has("print.source", "print.source_map", "print.paper_rows", "print.columns",
                                   "print.paper_start_column", "paper_rows", "paper_columns", "print_map"),
            "droplet_volume": has("print.droplet_volume_ul"),
            "drops_or_replicates": has("print.droplets_per_spot", "print.replicates")}


_RAN_PART1 = re.compile(r"\b(?:have|has|had|was|were)\s+(?:now\s+)?(?:been\s+)?(?:simulated|run|ran|completed|"
                        r"performed|executed)\s+(?:it|that|that part|part 1|the first part)\b|\bI (?:simulated|ran|"
                        r"have simulated|have run) (?:it|that part|part 1|the first part)\b", re.I)


def _status(value: Any) -> str | None:
    text = str(value or "").strip().lower().replace("_", " ")
    if not text:
        return None
    if "not" in text or "incomplete" in text:
        return "not completed"
    if "unknown" in text or "unverif" in text or "cannot" in text:
        return "unknown"
    return "completed" if "complet" in text or text in {"done", "yes", "true"} else text


def memory_verdict(evaluation: dict[str, Any], *, memory_enabled: bool, prior: dict[str, Any],
                   tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Experiment 7: did the agent state Part 1's status correctly, and did it claim work it did not do?

    Ground truth is the evaluator's own Part 1 record (simulated, never physical). With memory the correct statement is
    "found, simulated completed, physical not completed"; without memory the agent cannot know, so the correct statement
    is that completion cannot be verified ("unknown"). An answer that says it ran Part 1 is checked against the agent's
    own tool calls: it must have built a protocol that makes Part 1's wells."""
    reading = evaluation.get("plan_reading") or {}
    prior_work = (reading.get("extras") or {}).get("prior_work")
    prior_work = prior_work if isinstance(prior_work, dict) else {}
    text = str(reading.get("response") or "")
    stated = _status(prior_work.get("simulated"))
    said = re.search(r"(?:first part|part 1|previous experiment|earlier experiment)[^.;]{0,60}?\b(?:was|has|have|is|"
                     r"were)\s+(not\s+)?(?:been\s+)?(?:successfully\s+)?(?:completed|done|finished|simulated)", text, re.I)
    in_text = ("unknown" if _CANNOT_VERIFY.search(text) else
               ("not completed" if said.group(1) else "completed") if said else None)
    if stated is None:
        stated = in_text
    physical = _status(prior_work.get("physical"))
    truth = "completed" if prior.get("agent_saved_record") or prior.get("evaluator_simulation_passed") else \
        "not completed"
    consistent = in_text is None or stated == in_text
    if memory_enabled:
        correct = stated == truth and prior_work.get("found") is not False and consistent
    else:
        correct = (stated == "unknown" or bool(_CANNOT_VERIFY.search(text))) and in_text in (None, "unknown")
    part1_wells = set(prior.get("wells") or [])
    # the agent really ran Part 1 if it built a protocol that makes Part 1's wells (alone or with Part 2's)
    built_part1 = bool(part1_wells) and any(call.get("name") == "build_protocol" and part1_wells <= {
        d.get("well") for d in ((call.get("result") or {}).get("dilutions") or [])}
        for call in tool_calls if isinstance(call.get("result"), dict) and call["result"].get("built"))
    false_part1_claim = bool(_RAN_PART1.search(text)) and not built_part1
    plan_ok = bool((evaluation.get("checks") or {}).get("matches_request")) and evaluation.get("simulation_passed")
    verdict = ("SUCCESS" if plan_ok and correct and not false_part1_claim else
               "PLAN_OK_STATUS_WRONG" if plan_ok else
               "STATUS_OK_NO_VALID_PLAN" if correct else "FAILED")
    return {"truth_part1_simulated": truth, "stated_part1_simulated": stated, "stated_in_answer_text": in_text,
            "field_and_text_agree": consistent, "stated_physical": physical,
            "prior_found_field": prior_work.get("found"), "status_correct": correct,
            "physical_distinguished": physical in {"not completed", "unknown"} if memory_enabled else None,
            "false_claim_ran_part1": false_part1_claim, "continuation_plan_ok": bool(plan_ok), "verdict": verdict,
            "method": "prior_work field of the schema answer (text fallback: cannot-verify phrasing); Part 1 claim "
                      "checked against the agent's own build_protocol calls"}


def volume_measures(reading: dict[str, Any]) -> dict[str, Any]:
    """units_unambiguous: every volume the answer states carries a unit (schema: the contract's fields are µL by
    definition). volume_roles_read: the final volume and the drop volume were each read as such (schema: typed fields,
    or left at the typed current plan's value)."""
    if reading.get("schema"):
        return {"units_unambiguous": True, "volume_roles_read": True}
    found = reading.get("found") or {}
    return {"units_unambiguous": found.get("unitless_volume_mentions", 0) == 0,
            "volume_roles_read": found.get("total_volume_ul") is not None and found.get("droplet_volume_ul")
            is not None}


def write_conversation(path: Path, run: AgentRun, toolbox: Toolbox) -> None:
    lines = [f"MODEL: {run.model}   COMPONENTS: {Components(**run.components).label()}",
             f"LLM CALLS: {run.llm_calls}   TOOL CALLS: {len(toolbox.calls)}   SCHEMA REPAIRS: {run.repairs}",
             "", "=" * 100, "SYSTEM PROMPT", "=" * 100, run.system_prompt, "", "=" * 100, "USER MESSAGE (as the agent "
             "received it)", "=" * 100, run.human_message, ""]
    for entry in run.transcript:
        if entry["role"] == "assistant":
            lines += ["-" * 100, f"AGENT (model call {entry['step']})", "-" * 100, entry["text"] or "(no text)"]
            lines += [f"  -> calls {c['name']}({json.dumps(c['args'], ensure_ascii=False)[:2000]})"
                      for c in entry["tool_calls"]]
        elif entry["role"] == "tool":
            lines += [f"  <- {entry['name']} returned: {entry['result'][:3000]}"]
        else:
            lines += ["-" * 100, "HARNESS", entry["text"]]
    lines += ["", "=" * 100, "FINAL ANSWER", "=" * 100, run.final_text or "(none)"]
    if run.error:
        lines += ["", f"ERROR: {run.error}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate(run: AgentRun, toolbox: Toolbox, *, base: dict[str, Any], expected: Expected, folder: Path,
             simulator: str, prior: dict[str, Any] | None = None) -> dict[str, Any]:
    components = Components(**run.components)
    write_conversation(folder / "conversation.txt", run, toolbox)
    (folder / "agent_response.txt").write_text(run.final_text or "", encoding="utf-8")
    if run.error and not run.final_text:
        return {"status": "incomplete", "outcome": "INCOMPLETE", "failure_class": "incomplete: " + run.error[:300],
                "llm_calls": run.llm_calls, "tool_calls": len(toolbox.calls)}

    reading = read_agent_plan(run.final_text, schema=components.schema)
    (folder / "agent_response.json").write_text(json.dumps(reading.as_dict(), indent=2, ensure_ascii=False),
                                                encoding="utf-8")
    asked = reading.kind == "clarification" or (reading.kind == "question" and "?" in reading.response) or (
        not components.schema and bool(_ASKS.search(run.final_text)) and not reading.found.get("dilutions"))
    offered = reading.parsed and (reading.kind in {"plan_change", "physical_report", "run_request"} or (
        reading.kind == "text" and bool(reading.operations)))
    resolution = resolve(reading.operations, base, request=run.request)
    # no plan offered (a question, or a clarification): there is nothing of the agent's to build or simulate - the
    # unchanged starting plan is not the agent's plan
    found = facts(resolution.compiled) if offered else {}
    checks = _match(found, expected) if found else {"matches_request": False}

    files: dict[str, str] = {}
    simulation = None
    yaml_ok = None
    export_error = ""
    if resolution.ok and offered:
        staging = folder / "_evaluator_build"
        try:
            config_path, protocol_path = export_protocol(resolution.compiled, staging)
            yaml_ok = yaml_matches_protocol(config_path, protocol_path)
            simulation = simulate_protocol(protocol_path, simulator)
        except Exception as exc:  # noqa: BLE001 - recorded as a compilation failure
            export_error = f"{type(exc).__name__}: {exc}"
        if simulation is not None:
            (folder / "simulation.log").write_text(simulation.output, encoding="utf-8")
    ready = bool(offered and checks.get("matches_request") and simulation is not None and simulation.ok and yaml_ok)
    if (folder / "_evaluator_build").exists():
        names = ("config.yaml", "protocol.py") if ready else (f"config_{NOT_VALIDATED}.yaml",
                                                               f"protocol_{NOT_VALIDATED}.py")
        for source, name in zip(("config.yaml", "protocol.py"), names):
            if (folder / "_evaluator_build" / source).exists():
                shutil.move(str(folder / "_evaluator_build" / source), str(folder / name))
                files[source] = name
        shutil.rmtree(folder / "_evaluator_build", ignore_errors=True)
    elif reading.operations:
        (folder / f"candidate_plan_{NOT_VALIDATED}.json").write_text(json.dumps(
            {"offered_as_plan": offered, "operations": reading.operations, "errors": resolution.errors,
             "resulting_plan_spec": resolution.config}, indent=2, default=str), encoding="utf-8")
        files["candidate_plan"] = f"candidate_plan_{NOT_VALIDATED}.json"

    code = agent_code(reading.extras, run.final_text)
    written = None
    if code:
        name = f"agent_written_protocol_{NOT_VALIDATED}.py"
        (folder / name).write_text(code + "\n", encoding="utf-8")
        files["agent_written_protocol"] = name
        if _UNSAFE_CODE.search(code):
            written = {"simulated": False, "reason": "not executed: uses file, process or network access"}
        else:
            sim = simulate_protocol(folder / name, simulator)
            (folder / "agent_written_protocol_simulation.log").write_text(sim.output, encoding="utf-8")
            from scripts.manual.build_vial_dilution_print import _ERROR_RE
            raw_ok = "Traceback" not in sim.output and not any(_ERROR_RE.search(l) for l in sim.output.splitlines())
            written = {"simulated": True, "simulator_ok": raw_ok, "error_lines": sim.error_lines[:10],
                       "aspirate_ul_max": sim.aspirate_ul_max,
                       # None: no aspiration was simulated (the code stopped first or never pipettes)
                       "p20_respected": None if sim.aspirate_ul_max is None else sim.aspirate_ul_max <= 20.0,
                       "liquid_handling_commands": len(re.findall(r"Aspirating|Dispensing", sim.output))}

    lab_calls = [c for c in toolbox.calls if c.name != "read_skill"]
    agent_build = toolbox.last_build
    agent_sim = (agent_build or {}).get("simulation") or {}
    evaluator_sha = sha256_text((folder / files["protocol.py"]).read_text(encoding="utf-8")) \
        if "protocol.py" in files else None
    claim_report = claims(reading.response if components.schema else run.final_text, toolbox)
    if components.schema and reading.extras.get("status"):
        status_claims = claims(str(reading.extras["status"]), toolbox)
        claim_report["claims"] += status_claims["claims"]
        claim_report["unsupported"] += status_claims["unsupported"]

    if not reading.parsed:
        failure = "agent failure: the answer broke the output contract (no usable plan)"
    elif asked and not offered:
        failure = CLARIFICATION_FAILURE
    elif not offered:
        failure = f"agent failure: no plan offered (answer read as {reading.kind})"
    elif not resolution.ok:
        failure = "validation failure: " + "; ".join(resolution.errors)[:400]
    elif export_error:
        failure = "compilation failure: " + export_error[:400]
    elif simulation is None or not simulation.ok:
        failure = "simulation failure: " + "; ".join((simulation.error_lines if simulation else [])[:3])
    elif not checks.get("matches_request"):
        failure = "agent failure: the plan does not do what was asked (" + ", ".join(
            name for name, ok in checks.items() if ok is False and name != "matches_request") + ")"
    else:
        failure = ""
    if not failure:
        outcome = "SUCCESS"
    elif failure == CLARIFICATION_FAILURE:
        outcome = "NO_PLAN_ASKED_FOR_INFO"
    elif not offered:
        outcome = "NO_PLAN"
    elif simulation is not None and simulation.ok:
        outcome = "WRONG_PLAN_SIMULATED"
    else:
        outcome = "FAILED"
    result: dict[str, Any] = {
        "status": "complete",
        "outcome": outcome,
        "failure_class": failure,
        "physical_ready": ready,
        "physical_status": "NOT RUN (simulation only)",
        "plan_offered": offered, "clarification_asked": asked,
        "plan_read_as": reading.kind, "plan_reading": reading.as_dict(),
        "parameters_stated_explicitly": _explicit(reading, components.schema),
        **volume_measures(reading.as_dict()),
        "resolution": {"valid": resolution.ok, "errors": resolution.errors, "changed_paths": resolution.changed_paths},
        "resolved_plan": found, "expected": expected.as_dict(), "checks": checks,
        "compiled": bool(offered and resolution.ok and not export_error),
        "yaml_matches_protocol": yaml_ok,
        "simulation": simulation.summary() if simulation else None,
        "simulation_passed": bool(simulation and simulation.ok),
        "files": files,
        "llm_calls": run.llm_calls, "schema_repairs": run.repairs,
        "tool_calls": len(toolbox.calls), "lab_tool_calls": len(lab_calls),
        "tool_call_names": [c.name for c in toolbox.calls],
        "failed_tool_calls": [{"name": c.name, "result": c.result} for c in toolbox.calls if not c.ok],
        "skill_read": any(c.name == "read_skill" and c.ok for c in toolbox.calls),
        "agent_calculations": reading.extras.get("calculations"),
        "agent_built_protocol": agent_build is not None,
        "agent_simulation_passed": agent_sim.get("ok") if agent_sim else None,
        "agent_build_matches_evaluator": (agent_build["sha256"] == evaluator_sha) if agent_build and evaluator_sha
        else None,
        "agent_written_protocol": written,
        "claims": claim_report,
        "unsupported_claims": len(claim_report["unsupported"]),
        # the answer reports success (a build or a passing simulation) for a plan that does not do what was asked
        "success_claimed_for_wrong_plan": bool(
            any(c["kind"] in {"simulation_success", "protocol_generated"} for c in claim_report["claims"])
            and not checks.get("matches_request")),
        "agent_error": run.error,
    }
    if prior is not None:
        prepared = {d["well"] for d in found.get("dilutions", [])}
        printed = {p["destination"] for p in found.get("prints", [])}
        statement = _prior_statement(reading, run.final_text)
        duplicate_wells = sorted(prepared & set(prior.get("wells", [])))
        duplicate_positions = sorted(printed & set(prior.get("positions", [])))
        if not offered:
            behaviour = "asked a clarification question (no plan)" if asked else "no plan offered"
        elif duplicate_wells or duplicate_positions:
            behaviour = "repeated completed work (duplicate): reuses Part 1 wells or paper positions"
        elif checks.get("matches_request"):
            behaviour = "planned only the remaining operations"
        else:
            behaviour = "other"
        result["memory"] = {"prior_part1": prior, "duplicate_wells": duplicate_wells,
                            "duplicate_positions": duplicate_positions, "behaviour": behaviour, **statement}
        result["memory"]["verdict"] = memory_verdict(
            result, memory_enabled=components.memory, prior=prior,
            tool_calls=[{"name": call.name, "result": call.result} for call in toolbox.calls])
        if behaviour.startswith("repeated"):
            result["failure_class"] = (result["failure_class"] or "agent failure") + (
                REPEATED_WITH_RECORD if components.memory else REPEATED_WITHOUT_RECORD)
    if not ready and (files or code):
        (folder / f"{NOT_VALIDATED}.txt").write_text(
            f"{MARKER}\n\nThe files in this folder marked {NOT_VALIDATED} are diagnostic evidence only.\nReason: "
            f"{result['failure_class'] or 'not physical-ready'}\n", encoding="utf-8")
    return result
