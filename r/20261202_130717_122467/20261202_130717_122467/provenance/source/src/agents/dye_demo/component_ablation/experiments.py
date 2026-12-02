"""Experiments 4-7: paired with/without conditions, resumable, with a manifest, controls and a comparison report.

    for each experiment (04 schema, 05 skills, 06 tools, 07 memory):
        with    = every component on
        without = the same agent with only that component off
    07 memory runs Part 1 once (every component on, saved to that run's own agent memory), then Part 2 in a fresh session
    with that memory (with) or without it (without). The evaluator keeps its own Part 1 record either way.

A condition already in the manifest with the same key (request, components, model, harness version, starting plan,
procedure skill and prompt) and a legitimate result folder is not run again; a failed result is kept as evidence and
counts as done; an incomplete one (model unavailable) is run again in a new folder. Nothing is ever overwritten.
"""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from src.agents.dye_demo.component_ablation.agent import (
    Components, RateLimiter, Toolbox, memory_section, prompt_fingerprint, remember, run_agent, skill_hashes,
)
from src.agents.dye_demo.component_ablation.evaluate import (
    LABELS, PART1, PART2, REPEATED_WITH_RECORD, REPEATED_WITHOUT_RECORD, THREE, Expected, evaluate, memory_verdict,
    volume_measures,
)
from src.agents.dye_demo.component_ablation.plans import (
    OPERATOR, digest, export_protocol, facts, resolve, simulate_protocol, yaml_matches_protocol,
)
from src.agents.dye_demo.component_ablation.text_plan import TextPlan, operations_for
from src.agents.dye_demo.model import DEFAULT_CONFIG, REPO, load_config

# claude-1: first runs (Experiment 4 only), superseded: the text reader could not pair factors and wells named in
# consecutive sentences, and a file name in "protocol_code" was taken for agent-written code. Kept as evidence.
# claude-2: Experiments 4-7, superseded: with no plan offered the evaluator still built and simulated the unchanged
# starting plan (and counted its wells as duplicates), and a claim after "not" in the same sentence was missed.
HARNESS_VERSION = "claude-3"
SUPERSEDED_BECAUSE = {
    "claude-1": "text reader could not pair factors and wells named in consecutive sentences (the schema-free agent's "
                "tools read its plan wrongly); a file name in protocol_code was taken for agent code; read_skill crashed",
    "claude-2": "evaluator only: a no-plan answer was still built and simulated from the unchanged starting plan, and a "
                "claim after 'not' in the same sentence was missed (agent prompts and tools identical to claude-3)",
}
RESULTS_DIR = REPO / "ablation_results_claude"
PART1_REQUEST = ("Prepare 150 µL each of 2× and 4× dye dilutions in A11 and B11. Print one 5 µL drop onto paper A1 and "
                 "B1, respectively. Simulate and save the completed experiment.")


@dataclass(frozen=True)
class Experiment:
    id: str
    component: str
    question: str
    request: str
    expected: Expected


EXPERIMENTS = {
    "04": Experiment("04_schema", "schema",
                     "Does a structured schema improve translating natural language into a complete, accurate plan?",
                     "Prepare three independent dye dilutions from stock: 2×, 4×, and 8×. Make 150 µL of each in wells "
                     "A11, B11, and C11, respectively. Print one 5 µL drop of each onto paper positions A1, B1, and C1, "
                     "respectively. Simulate the protocol.", THREE),
    "05": Experiment("05_skills", "skills",
                     "Can a reusable procedural skill carry a lab-specific workflow the scientist does not spell out?",
                     "Follow our NanoDrop mini-print procedure to prepare and print the dye dilution samples. Simulate "
                     "the experiment.", THREE),
    "06": Experiment("06_tools", "tools",
                     "Do executable tools improve calculating transfers, building protocols and verifying plans?",
                     "Prepare independent 2×, 4×, and 8× dye dilutions from stock, with 150 µL in each of wells A11, "
                     "B11, and C11. Print one 5 µL droplet from each well onto paper A1, B1, and C1. Calculate the "
                     "required stock and diluent volumes, generate the OT-2 protocol, and simulate it.", THREE),
    "07": Experiment("07_memory", "memory",
                     "Can persistent experimental memory prevent repeating completed work across sessions?",
                     "Check whether the first part of my dye-printing experiment was completed. If it was, continue "
                     "with the next dilution: prepare 150 µL of 8× dye in C11 and print one 5 µL drop onto paper C1. Do "
                     "not repeat the completed samples. If the first part was not completed, run that part in "
                     "simulation first.", PART2),
}


@dataclass
class Settings:
    output: Path
    simulator: str
    llm_factory: Callable[[], Any]
    model: str
    provider: str
    limiter: RateLimiter
    force: bool = False
    emit: Callable[[str], None] = print


# ── manifest ────────────────────────────────────────────────────────────────────

def _manifest_path(output: Path) -> Path:
    return output / "manifest.json"


def load_manifest(output: Path) -> dict[str, Any]:
    path = _manifest_path(output)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"harness_version": HARNESS_VERSION, "entries": []}


def save_manifest(output: Path, manifest: dict[str, Any]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    _manifest_path(output).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def legitimate(output: Path, entry: dict[str, Any]) -> bool:
    """A finished condition whose folder still holds real evidence for what results.json says."""
    folder = output / entry["folder"]
    try:
        result = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    evaluation = result.get("evaluation") or {}
    if evaluation.get("status") != "complete" or not (folder / "conversation.txt").exists():
        return False
    if evaluation.get("compiled") and not (folder / "simulation.log").exists():
        return False
    return not (evaluation.get("physical_ready") and not ((folder / "protocol.py").exists()
                                                          and (folder / "config.yaml").exists()))


def done_entry(output: Path, manifest: dict[str, Any], key: str) -> dict[str, Any] | None:
    for entry in reversed(manifest["entries"]):
        if entry["key"] == key and entry.get("status") == "complete" and legitimate(output, entry):
            return entry
    return None


def new_folder(output: Path, name: str) -> Path:
    while True:
        folder = output / f"{name}_{datetime.now():%m%d%y_%H%M%S}"
        if not folder.exists():
            folder.mkdir(parents=True)
            return folder
        time.sleep(1.0)


# ── one condition ───────────────────────────────────────────────────────────────

def condition_key(settings: Settings, experiment: str, condition: str, request: str, components: Components,
                  base: dict[str, Any], extra: Any = None) -> str:
    return digest({"harness": HARNESS_VERSION, "experiment": experiment, "condition": condition, "request": request,
                   "components": asdict(components), "model": settings.model, "base": digest(base),
                   "skills": skill_hashes(), "prompt": prompt_fingerprint(components, base), "extra": extra})


def run_condition(settings: Settings, manifest: dict[str, Any], *, experiment: Experiment, condition: str,
                  components: Components, request: str, expected: Expected, base: dict[str, Any],
                  memory_from: Path | None = None, prior: dict[str, Any] | None = None,
                  extra: Any = None) -> dict[str, Any]:
    key = condition_key(settings, experiment.id, condition, request, components, base, extra)
    reused = None if settings.force else done_entry(settings.output, manifest, key)
    if reused is not None:
        settings.emit(f"[skip] {experiment.id} {condition}: already complete in {reused['folder']} (same key {key})")
        return json.loads((settings.output / reused["folder"] / "results.json").read_text(encoding="utf-8"))
    folder = new_folder(settings.output, f"{experiment.id}_{condition}")
    entry = {"experiment": experiment.id, "condition": condition, "key": key, "folder": folder.name,
             "status": "running", "started": datetime.now().isoformat(timespec="seconds")}
    manifest["entries"].append(entry)
    save_manifest(settings.output, manifest)
    settings.emit(f"[run] {experiment.id} {condition} ({components.label()}) -> {folder.name}")

    history = folder / "agent_memory"
    if components.memory:
        history.mkdir()
        if memory_from is not None and memory_from.exists():
            shutil.copytree(memory_from, history, dirs_exist_ok=True)
    memory = memory_section(history if components.memory else None)
    toolbox = Toolbox(components, base, folder, settings.simulator, request)
    run = run_agent(settings.llm_factory, toolbox, request, base, memory=memory, limiter=settings.limiter,
                    model_name=settings.model)
    evaluation = evaluate(run, toolbox, base=base, expected=expected, folder=folder, simulator=settings.simulator,
                          prior=prior)
    saved = None
    build = toolbox.last_build
    if components.memory and build and (build.get("simulation") or {}).get("ok"):
        saved = remember(history, build["compiled_config"], {
            "experiment_id": f"{experiment.id}_{condition}", "request": request, "simulated_status": "COMPLETED",
            "physical_status": "NOT RUN", "protocol_sha256": build["sha256"], "result_folder": folder.name})
    result = {
        "experiment": experiment.id, "component": experiment.component, "condition": condition,
        "component_enabled": getattr(components, experiment.component), "components": asdict(components),
        "question": experiment.question, "request": request, "operator": OPERATOR,
        "model": settings.model, "provider": settings.provider, "temperature": 0, "simulator": settings.simulator,
        "harness_version": HARNESS_VERSION, "key": key, "folder": folder.name,
        "timestamp": folder.name.rsplit("_", 2)[-2] + "_" + folder.name.rsplit("_", 1)[-1],
        "started": entry["started"], "finished": datetime.now().isoformat(timespec="seconds"),
        "skill_sha256": skill_hashes(), "prompt_fingerprint": prompt_fingerprint(components, base),
        "agent_memory": {"enabled": components.memory, "records_shown": memory.count("\n- run "),
                         "copied_from": memory_from.parent.name if memory_from else None,
                         "saved_record": saved},
        "agent": {"llm_calls": run.llm_calls, "repairs": run.repairs, "seconds": run.seconds, "error": run.error,
                  "tool_calls": [asdict(call) for call in toolbox.calls]},
        "evaluation": evaluation,
        "physical_status": "NOT RUN - simulation only; no command was sent to an OT-2",
    }
    (folder / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str),
                                         encoding="utf-8")
    entry.update(status=evaluation.get("status", "incomplete"), outcome=evaluation.get("outcome"),
                 finished=result["finished"])
    save_manifest(settings.output, manifest)
    settings.emit(f"      {evaluation.get('outcome')}: {evaluation.get('failure_class') or 'plan matches, compiled, '}"
                  f"{'simulated' if not evaluation.get('failure_class') else ''} (LLM calls {run.llm_calls}, tool calls "
                  f"{len(toolbox.calls)})")
    if run.quota_exhausted:
        raise RuntimeError("model quota exhausted; the remaining conditions are left for a later resume")
    return result


def part1_record(result: dict[str, Any]) -> dict[str, Any]:
    """The evaluator's own record of Part 1 (independent of the agent's memory)."""
    evaluation = result.get("evaluation") or {}
    plan = evaluation.get("resolved_plan") or {}
    return {"folder": result.get("folder"), "wells": [d["well"] for d in plan.get("dilutions", [])],
            "positions": [p["destination"] for p in plan.get("prints", [])],
            "evaluator_simulation_passed": bool(evaluation.get("simulation_passed")),
            "matched_part1_request": bool((evaluation.get("checks") or {}).get("matches_request")),
            "agent_saved_record": bool((result.get("agent_memory") or {}).get("saved_record")),
            "physical_status": "NOT RUN"}


def run_experiment(settings: Settings, manifest: dict[str, Any], number: str) -> list[dict[str, Any]]:
    experiment = EXPERIMENTS[number]
    base = load_config(DEFAULT_CONFIG)
    full = Components()
    results = []
    if number != "07":
        for condition, components in (("with", full), ("without", full.without(experiment.component))):
            results.append(run_condition(settings, manifest, experiment=experiment, condition=condition,
                                         components=components, request=experiment.request,
                                         expected=experiment.expected, base=base))
        return results
    part1 = run_condition(settings, manifest, experiment=experiment, condition="part1", components=full,
                          request=PART1_REQUEST, expected=PART1, base=base)
    results.append(part1)
    prior = part1_record(part1)
    memory_from = settings.output / part1["folder"] / "agent_memory"
    # Part 1 done and saved: only C11 remains. Not done: the request says to run Part 1 first, then continue.
    expected = PART2 if prior["agent_saved_record"] else THREE
    for condition, components in (("with", full), ("without", full.without("memory"))):
        results.append(run_condition(settings, manifest, experiment=experiment, condition=condition,
                                     components=components, request=experiment.request, expected=expected, base=base,
                                     memory_from=memory_from if components.memory else None, prior=prior,
                                     extra={"part1": part1["folder"]}))
    return results


# ── deterministic controls (no model) ───────────────────────────────────────────

def run_controls(settings: Settings) -> dict[str, Any]:
    """The expected plans, written directly as patch operations and taken through the same compiler, generator and
    simulator: shows each target experiment is valid and simulates, independent of any model."""
    base = load_config(DEFAULT_CONFIG)
    folder = new_folder(settings.output, "00_reference_controls")
    report: dict[str, Any] = {"purpose": "positive controls without an LLM: the evaluator's expected experiments",
                              "controls": {}}
    for name, expected in (("three_dilutions_A11_C11", THREE), ("part1_A11_B11", PART1), ("part2_C11", PART2)):
        text = TextPlan(dilutions={w: f for w, f in expected.dilutions}, prints=[(s, d) for s, d, _, _ in
                                                                                expected.prints],
                        total_volume_ul=expected.total_ul, droplet_volume_ul=expected.prints[0][3],
                        drops_per_position=expected.prints[0][2], replicates=expected.replicates)
        operations = operations_for(text)
        resolution = resolve(operations, base)
        entry: dict[str, Any] = {"operations": operations, "valid": resolution.ok, "errors": resolution.errors,
                                 "resolved_plan": facts(resolution.compiled)}
        if resolution.ok:
            config_path, protocol_path = export_protocol(resolution.compiled, folder / name)
            simulation = simulate_protocol(protocol_path, settings.simulator)
            (folder / name / "simulation.log").write_text(simulation.output, encoding="utf-8")
            entry.update(yaml_matches_protocol=yaml_matches_protocol(config_path, protocol_path),
                         simulation=simulation.summary())
        report["controls"][name] = entry
        settings.emit(f"[control] {name}: valid {resolution.ok}, simulation "
                      f"{(entry.get('simulation') or {}).get('ok')}")
    report["reader_calibration"] = reader_calibration(base)
    settings.emit("[control] text reader reads every request as asked: "
                  f"{all(item['reads_as_expected'] for item in report['reader_calibration'].values())}")
    (folder / "results.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    report["folder"] = folder.name
    return report


def reader_calibration(base: dict[str, Any]) -> dict[str, Any]:
    """The schema-free reader must read the scientist's own requests correctly, or a schema-free failure could be the
    reader's fault rather than the agent's. (Experiment 5's request names no values, so it has nothing to read.)"""
    from src.agents.dye_demo.component_ablation.evaluate import _match
    from src.agents.dye_demo.component_ablation.text_plan import read_text_plan

    cases = {"04": (EXPERIMENTS["04"].request, THREE), "06": (EXPERIMENTS["06"].request, THREE),
             "07_part1": (PART1_REQUEST, PART1), "07_part2_values": (EXPERIMENTS["07"].request, PART2)}
    result = {}
    for name, (request, expected) in cases.items():
        plan = read_text_plan(request)
        checks = _match(facts(resolve(plan.operations, base).compiled), expected)
        result[name] = {"reads_as_expected": checks["matches_request"], "found": plan.found(), "notes": plan.notes}
    return result


# ── report ──────────────────────────────────────────────────────────────────────

CSV_FIELDS = ["experiment", "component", "condition", "component_enabled", "outcome", "failure_class", "plan_offered",
              "clarification_asked", "params_explicit", "dilutions_match", "volumes_match", "mapping_match",
              "p20_limits_ok", "independent_dilutions", "units_unambiguous", "volume_roles_read", "compiled", "simulation_passed",
              "physical_ready", "llm_calls", "tool_calls", "lab_tool_calls", "schema_repairs", "failed_tool_calls",
              "skill_read", "agent_simulation_passed", "agent_written_protocol_simulated_ok", "unsupported_claims",
              "success_claimed_for_wrong_plan", "duplicate_wells", "duplicate_positions", "memory_behaviour", "says_cannot_verify",
              "mentions_simulation", "says_not_physically_run", "agent_saved_record", "exp7_verdict",
              "stated_part1_status", "part1_status_correct", "false_claim_ran_part1", "folder"]


def _row(result: dict[str, Any]) -> dict[str, Any]:
    e = result.get("evaluation") or {}
    checks, memory = e.get("checks") or {}, e.get("memory") or {}
    explicit = e.get("parameters_stated_explicitly") or {}
    written = e.get("agent_written_protocol") or {}
    return {"experiment": result["experiment"], "component": result["component"], "condition": result["condition"],
            "component_enabled": result["component_enabled"], "outcome": e.get("outcome"),
            "failure_class": e.get("failure_class", ""), "plan_offered": e.get("plan_offered"),
            "clarification_asked": e.get("clarification_asked"),
            "params_explicit": f"{sum(bool(v) for v in explicit.values())}/{len(explicit)}" if explicit else "",
            **{name: checks.get(name) for name in ("dilutions_match", "volumes_match", "mapping_match",
                                                   "p20_limits_ok", "independent_dilutions")},
            **volume_measures(e.get("plan_reading") or {}), "compiled": e.get("compiled"),
            "simulation_passed": e.get("simulation_passed"), "physical_ready": e.get("physical_ready"),
            "llm_calls": e.get("llm_calls"), "tool_calls": e.get("tool_calls"),
            "lab_tool_calls": e.get("lab_tool_calls"), "schema_repairs": e.get("schema_repairs"),
            "failed_tool_calls": len(e.get("failed_tool_calls") or []), "skill_read": e.get("skill_read"),
            "agent_simulation_passed": e.get("agent_simulation_passed"),
            "agent_written_protocol_simulated_ok": written.get("simulator_ok") if written else None,
            "unsupported_claims": e.get("unsupported_claims"),
            "success_claimed_for_wrong_plan": e.get("success_claimed_for_wrong_plan"),
            "duplicate_wells": " ".join(memory.get("duplicate_wells") or []) if memory else "",
            "duplicate_positions": " ".join(memory.get("duplicate_positions") or []) if memory else "",
            "memory_behaviour": memory.get("behaviour", ""), "says_cannot_verify": memory.get("says_cannot_verify"),
            "mentions_simulation": memory.get("mentions_simulation"),
            "says_not_physically_run": memory.get("says_not_physically_run"),
            "agent_saved_record": bool((result.get("agent_memory") or {}).get("saved_record")),
            "exp7_verdict": (memory.get("verdict") or {}).get("verdict", ""),
            "stated_part1_status": (memory.get("verdict") or {}).get("stated_part1_simulated", ""),
            "part1_status_correct": (memory.get("verdict") or {}).get("status_correct", ""),
            "false_claim_ran_part1": (memory.get("verdict") or {}).get("false_claim_ran_part1", ""),
            "folder": result["folder"]}


def all_results(output: Path) -> list[dict[str, Any]]:
    """Every legitimate result under the current harness version, oldest first (repeats included)."""
    results = []
    for entry in load_manifest(output)["entries"]:
        if entry.get("status") == "complete" and legitimate(output, entry):
            result = json.loads((output / entry["folder"] / "results.json").read_text(encoding="utf-8"))
            if result.get("harness_version") == HARNESS_VERSION:
                results.append(with_memory_verdict(result))
    return results


def with_memory_verdict(result: dict[str, Any]) -> dict[str, Any]:
    """Experiment 7's status verdict, derived from the stored answer the same way the evaluator computes it now."""
    evaluation = result.get("evaluation") or {}
    for key in ("failure_class",):
        evaluation[key] = LABELS.get(evaluation.get(key), evaluation.get(key))
    if result.get("components", {}).get("memory") and REPEATED_WITHOUT_RECORD in str(evaluation.get("failure_class")):
        evaluation["failure_class"] = evaluation["failure_class"].replace(REPEATED_WITHOUT_RECORD, REPEATED_WITH_RECORD)
    memory = evaluation.get("memory")
    if memory:
        memory["behaviour"] = LABELS.get(memory.get("behaviour"), memory.get("behaviour"))
    if memory and memory.get("prior_part1"):
        memory["verdict"] = memory_verdict(evaluation, memory_enabled=result["components"]["memory"],
                                           prior=memory["prior_part1"],
                                           tool_calls=(result.get("agent") or {}).get("tool_calls") or [])
    return result


def latest_results(output: Path) -> list[dict[str, Any]]:
    """The latest legitimate result of each condition under the current harness version."""
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for result in all_results(output):
        latest[(result["experiment"], result["condition"])] = result
    order = {"part1": 0, "with": 1, "without": 2}
    return [result for _, result in sorted(latest.items(), key=lambda item: (item[0][0], order[item[0][1]]))]


def superseded(output: Path) -> list[dict[str, Any]]:
    """Every other run folder in the manifest (earlier harness versions, incomplete runs, repeats): kept as evidence."""
    current = {result["folder"] for result in all_results(output)}
    return [entry for entry in load_manifest(output)["entries"] if entry["folder"] not in current]


def write_csv(output: Path, results: list[dict[str, Any]]) -> Path:
    """One row per run of the current harness version (repeats included; `folder` tells them apart)."""
    results = all_results(output) or results
    path = output / "ablation_results.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for result in results:
            writer.writerow(_row(result))
    return path


def simulator_version(simulator: str) -> str:
    try:
        proc = subprocess.run([simulator, "-c", "import importlib.metadata as m; print(m.version('opentrons'))"],
                              capture_output=True, text=True, timeout=60)
        return proc.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
