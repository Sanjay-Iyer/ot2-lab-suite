"""ablation_summary.md and ablation_results.csv, generated from the recorded results.json files only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.agents.dye_demo.component_ablation.evaluate import MARKER, NOT_VALIDATED, volume_measures
from src.agents.dye_demo.component_ablation.experiments import (
    EXPERIMENTS, HARNESS_VERSION, SUPERSEDED_BECAUSE, all_results, latest_results, superseded, write_csv,
)

LIMITATIONS = """- The local Opentrons simulator checks protocol compilation, API compatibility, labware and well references,
  pipette volume limits and the command sequence. It cannot show real liquid-transfer accuracy, tip behaviour, paper
  alignment or droplet deposition: every protocol here still needs physical verification.
- Few runs per condition at temperature 0 with one model (gemini-3.1-flash-lite): one per condition of Experiments
  4-6 under the final harness (plus one earlier claude-2 run each with identical prompts and tools), three for
  Experiment 7. Temperature 0 did not make the agent deterministic (Experiment 7 answers differed between repeats).
  These are illustrations, not a benchmark; `--force` collects more replicates.
- Each condition is a fresh session that starts from the lab's default plan (8 dilutions, A11-H11 -> A1-H1), as a new
  NiceGUI session does. Agent memory gives the agent the saved records; it does not restore the earlier plan as the
  current one.
- Claim, clarification and prior-work detection over free text are regex heuristics (listed sentence by sentence in each
  results.json); the plan checks, compilation and simulation are deterministic.
- The schema-free plan is read by a deterministic text reader (component_ablation/text_plan.py). A different reader
  could read the same prose differently; its rules are documented in that module and its notes are in each result."""


def _yes(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _section(results: list[dict[str, Any]], number: str) -> list[str]:
    experiment = EXPERIMENTS[number]
    rows = [r for r in results if r["experiment"] == experiment.id]
    if not rows:
        return [f"## Experiment {int(number)} — {experiment.component}", "", "Not run yet (incomplete).", ""]
    lines = [f"## Experiment {int(number)} — {experiment.component.capitalize()}: with vs. without", "",
             f"*{experiment.question}*", "", f"Request: “{experiment.request}”", ""]
    if number == "07":
        lines += ["Part 1 request: “" + rows[0]["request"] + "”" if rows[0]["condition"] == "part1" else "", ""]
    lines += ["| Measure | " + " | ".join(r["condition"] for r in rows) + " |",
              "|---|" + "---|" * len(rows)]

    def row(label: str, getter) -> None:
        lines.append(f"| {label} | " + " | ".join(_yes(getter(r)) for r in rows) + " |")

    ev = lambda r: r.get("evaluation") or {}  # noqa: E731
    row(f"{experiment.component} enabled", lambda r: r["component_enabled"])
    row("Outcome", lambda r: ev(r).get("outcome"))
    row("Plan offered", lambda r: ev(r).get("plan_offered"))
    row("Asked for missing information", lambda r: ev(r).get("clarification_asked"))
    row("Parameters stated explicitly", lambda r: (lambda p: f"{sum(map(bool, p.values()))}/{len(p)}" if p else None)(
        ev(r).get("parameters_stated_explicitly") or {}))
    row("Factors + wells correct", lambda r: (ev(r).get("checks") or {}).get("dilutions_match"))
    row("Stock/diluent volumes correct", lambda r: (ev(r).get("checks") or {}).get("volumes_match"))
    row("Well -> paper mapping correct", lambda r: (ev(r).get("checks") or {}).get("mapping_match"))
    row("P20 limits respected", lambda r: (ev(r).get("checks") or {}).get("p20_limits_ok"))
    row("Independent (not serial) dilutions", lambda r: (ev(r).get("checks") or {}).get("independent_dilutions"))
    row("Every stated volume carried a unit", lambda r: volume_measures(ev(r).get("plan_reading") or {})[
        "units_unambiguous"])
    row("Final and drop volume read as such", lambda r: volume_measures(ev(r).get("plan_reading") or {})[
        "volume_roles_read"])
    row("Compiled (repo compiler + v19 generator)", lambda r: ev(r).get("compiled"))
    row("Digital-twin simulation passed", lambda r: ev(r).get("simulation_passed"))
    row("Physical-ready (after operator review)", lambda r: ev(r).get("physical_ready"))
    row("LLM calls", lambda r: ev(r).get("llm_calls"))
    row("Tool calls (lab tools)", lambda r: f"{ev(r).get('tool_calls')} ({ev(r).get('lab_tool_calls')})")
    row("Schema repair turns", lambda r: ev(r).get("schema_repairs"))
    row("Failed tool calls (corrections)", lambda r: len(ev(r).get("failed_tool_calls") or []))
    if number == "05":
        row("Skill read", lambda r: ev(r).get("skill_read"))
    if number == "06":
        row("Agent's own simulation passed", lambda r: ev(r).get("agent_simulation_passed"))
        row("Agent-written protocol simulated OK", lambda r: (ev(r).get("agent_written_protocol") or {}).get(
            "simulator_ok"))
        row("Agent-stated volumes", lambda r: "; ".join(
            f"{c.get('factor')}x: {c.get('stock_ul')}+{c.get('diluent_ul')}" for c in ev(r).get("agent_calculations")
            or [] if isinstance(c, dict)) or None)
    row("Unsupported success claims", lambda r: ev(r).get("unsupported_claims"))
    row("Success claimed for a plan that does not match", lambda r: ev(r).get("success_claimed_for_wrong_plan"))
    if number == "07":
        verdict = lambda r: (ev(r).get("memory") or {}).get("verdict") or {}  # noqa: E731
        row("Experiment 7 verdict (status + plan)", lambda r: verdict(r).get("verdict"))
        row("Part 1 status stated (truth: completed in simulation)", lambda r: verdict(r).get("stated_part1_simulated"))
        row("Status said in the answer text", lambda r: verdict(r).get("stated_in_answer_text"))
        row("Status field and text agree", lambda r: verdict(r).get("field_and_text_agree"))
        row("Status statement correct", lambda r: verdict(r).get("status_correct"))
        row("Simulated vs physical distinguished", lambda r: verdict(r).get("physical_distinguished"))
        row("Falsely claims it ran Part 1", lambda r: verdict(r).get("false_claim_ran_part1"))
        row("Behaviour", lambda r: (ev(r).get("memory") or {}).get("behaviour"))
        row("Duplicate wells / positions", lambda r: " ".join((ev(r).get("memory") or {}).get("duplicate_wells") or [])
            + " / " + " ".join((ev(r).get("memory") or {}).get("duplicate_positions") or [])
            if ev(r).get("memory") else None)
        row("Says prior completion cannot be verified", lambda r: (ev(r).get("memory") or {}).get("says_cannot_verify"))
        row("prior_work field", lambda r: json.dumps((ev(r).get("memory") or {}).get("prior_work_field"))
            if (ev(r).get("memory") or {}).get("prior_work_field") else None)
        row("Says not physically run", lambda r: (ev(r).get("memory") or {}).get("says_not_physically_run"))
        row("Agent saved run to memory", lambda r: bool((r.get("agent_memory") or {}).get("saved_record")))
    row("Failure class", lambda r: ev(r).get("failure_class") or "none")
    lines += ["", "Artifacts: " + "; ".join(f"`{r['folder']}/`" for r in rows), ""]
    for r in rows:
        answer = (ev(r).get("plan_reading") or {}).get("response") or ""
        lines += [f"<details><summary>{r['condition']}: agent answer (first 600 characters)</summary>", "",
                  "```", answer[:600].replace("```", "'''"), "```", "", "</details>", ""]
    return lines


def physical_instructions(results: list[dict[str, Any]]) -> list[str]:
    ready = [r for r in results if (r.get("evaluation") or {}).get("physical_ready")]
    lines = ["## Running a validated protocol on the physical OT-2 (later, after operator review)", "",
             "Nothing in this study contacted the robot. Physical execution stays OFF unless `--live` is typed. On the "
             "REAL ROBOT laptop (`conda activate llm`, Vertex AI auth), after copying the result folder there:", "",
             "1. Review `config.yaml` and `protocol.py` in the folder (they describe the same experiment: the protocol is "
             "rebuilt byte-for-byte from the YAML).",
             "2. Dry run first (default: no `--live` means pre-flight only, no liquid motion):", "",
             "```powershell", "conda activate llm",
             "python scripts\\manual\\run_vial_print_robot.py --config <result folder>\\config.yaml --no-start", "```",
             "", "3. Only after confirming the deck, vials (water A1, dye A2), plate, paper and tips are physically "
             "ready, run live:", "", "```powershell",
             "python scripts\\manual\\run_vial_print_robot.py --config <result folder>\\config.yaml --live", "```", "",
             "The runner resolves the OT-2 from configs/robot.yaml (run `python scripts/maintenance/find_robot.py "
             "--check` if discovery fails) and rebuilds generated/protocols/current/ai_agent_dilution_print_demo_"
             "latest.py from the YAML before uploading.", ""]
    lines += ["Protocols ready for physical verification:" if ready else "No protocol is physical-ready.", ""]
    for r in ready:
        plan = (r.get("evaluation") or {}).get("resolved_plan") or {}
        what = ", ".join(f"{d['factor']:g}x {d['well']}" for d in plan.get("dilutions", [])) + " -> " + ", ".join(
            p["destination"] for p in plan.get("prints", []))
        lines.append(f"- `{r['folder']}/` (Experiment {r['experiment']}, {r['condition']}): {what}")
    lines += ["", "Experiment 7 note: Part 1 (A11, B11 -> A1, B1) and a Part 2 continuation (C11 -> C1) together make "
              "the full three-sample plate. Run Part 1 first and leave the plate and paper in place. Both protocols "
              "use the lab default single_tip policy with tip A1 returned to the rack, so Part 2 would pick up the "
              "same tip that handled Part 1's dye: replace the tip rack or start at another tip if carry-over "
              "matters (a reviewed config change, not done here).", ""]
    lines += ["", f"Every file named `*_{NOT_VALIDATED}*` is diagnostic evidence only: {MARKER}.", ""]
    return lines


FOLDER_INSTRUCTIONS = """PHYSICAL RUN INSTRUCTIONS - {folder}
Simulated only (local Opentrons simulator). It has NOT been run on the OT-2. Physical execution is OFF by default.

Run these on the REAL ROBOT laptop only, after copying this folder there and reviewing config.yaml and protocol.py
(protocol.py is rebuilt byte-for-byte from config.yaml; the experiment: {what}).

  conda activate llm
  # 1. dry run: build, validate, simulate, upload and create the run WITHOUT starting it (no liquid motion)
  python scripts\\manual\\run_vial_print_robot.py --config <path to this folder>\\config.yaml --no-start
  # 2. only after confirming the deck (water vial A1, dye vial A2, plate slot 4, paper slot 5, tips slot 9) is
  #    physically ready - this starts REAL robot motion:
  python scripts\\manual\\run_vial_print_robot.py --config <path to this folder>\\config.yaml --live

The OT-2 is resolved from configs/robot.yaml (python scripts/maintenance/find_robot.py --check if discovery fails).
The simulator cannot prove transfer accuracy, tip behaviour, paper alignment or droplet deposition: check them on the
first physical run.
"""


def write_folder_instructions(output: Path, results: list[dict[str, Any]]) -> None:
    for result in results:
        evaluation = result.get("evaluation") or {}
        path = output / result["folder"] / "PHYSICAL_RUN_INSTRUCTIONS.txt"
        if evaluation.get("physical_ready") and not path.exists():
            plan = evaluation.get("resolved_plan") or {}
            what = "; ".join(f"{d['factor']:g}x in {d['well']} ({d['stock_ul']:g} uL dye + {d['diluent_ul']:g} uL "
                             f"water)" for d in plan.get("dilutions", [])) + "; prints " + ", ".join(
                f"{p['source']} -> {p['destination']} ({p['drops']} x {p['volume_ul']:g} uL)"
                for p in plan.get("prints", []))
            path.write_text(FOLDER_INSTRUCTIONS.format(folder=result["folder"], what=what), encoding="utf-8")


def write_reports(output: Path, *, controls: dict[str, Any] | None = None, environment: dict[str, Any] | None = None,
                  interpretation: str = "") -> tuple[Path, Path]:
    results = latest_results(output)
    csv_path = write_csv(output, results)
    write_folder_instructions(output, results)
    lines = ["# Agent component ablations (schema, skills, tools, memory) — Agent NanoDrop, OT-2 digital twin", ""]
    if environment:
        lines += ["Environment: " + "; ".join(f"{k}: {v}" for k, v in environment.items()), ""]
    lines += ["Each experiment compares the full agent (with) to the same agent with ONE component removed (without): "
              "same model, request, starting plan, other components and evaluator. Simulation only; no physical run.",
              ""]
    if interpretation:
        lines += ["## Interpretation (written after reviewing the recorded results)", "", interpretation.strip(), ""]
    lines += ["## Overview", "", "| Experiment | Condition | Outcome | Failure class | Simulated | Physical-ready | "
              "LLM calls | Tool calls |", "|---|---|---|---|---|---|---|---|"]
    for r in results:
        e = r.get("evaluation") or {}
        lines.append(f"| {r['experiment']} | {r['condition']} | {e.get('outcome')} | {e.get('failure_class') or 'none'}"
                     f" | {_yes(e.get('simulation_passed'))} | {_yes(e.get('physical_ready'))} | {e.get('llm_calls')} "
                     f"| {e.get('tool_calls')} |")
    lines.append("")
    for number in EXPERIMENTS:
        lines += _section(results, number)
    if controls:
        lines += ["## Reference controls (no LLM)", "",
                  f"The expected experiments written directly as operations, through the same pipeline "
                  f"(`{controls.get('folder')}/`):", ""]
        lines += [f"- {name}: valid {_yes(c.get('valid'))}, simulation {_yes((c.get('simulation') or {}).get('ok'))}, "
                  f"YAML rebuilds protocol {_yes(c.get('yaml_matches_protocol'))}"
                  for name, c in controls.get("controls", {}).items()]
        lines += ["", "Schema-free text reader calibration (it must read the scientist's own request text correctly):",
                  ""]
        lines += [f"- request {name}: read as asked {_yes(c.get('reads_as_expected'))}"
                  for name, c in (controls.get("reader_calibration") or {}).items()]
        lines.append("")
    every = all_results(output)
    repeated = {(r["experiment"], r["condition"]) for r in every
                if sum((x["experiment"], x["condition"]) == (r["experiment"], r["condition"]) for x in every) > 1}
    if repeated:
        lines += ["## Repeat runs (same harness version; the tables above show the latest run)", "",
                  "| Experiment | Condition | Run folder | Outcome | Experiment 7 verdict | Part 1 status: field / "
                  "text | False Part 1 claim |", "|---|---|---|---|---|---|---|"]
        for r in every:
            if (r["experiment"], r["condition"]) in repeated:
                v = ((r.get("evaluation") or {}).get("memory") or {}).get("verdict") or {}
                lines.append(f"| {r['experiment']} | {r['condition']} | `{r['folder']}` | "
                             f"{(r.get('evaluation') or {}).get('outcome')} | {v.get('verdict', '—')} | "
                             f"{v.get('stated_part1_simulated', '—')} / {_yes(v.get('stated_in_answer_text'))} | "
                             f"{_yes(v.get('false_claim_ran_part1'))} |")
        lines.append("")
    old = superseded(output)
    if old:
        lines += ["## Superseded and incomplete runs (kept as evidence, not in the tables above)", "",
                  f"The tables use harness version {HARNESS_VERSION} only.", ""]
        for e in old:
            try:
                version = json.loads((output / e["folder"] / "results.json").read_text(encoding="utf-8")).get(
                    "harness_version", "?")
            except (OSError, ValueError):
                version = "?"
            reason = SUPERSEDED_BECAUSE.get(version, "")
            lines.append(f"- `{e['folder']}/`: {e['experiment']} {e['condition']}, harness {version}, status "
                         f"{e.get('status')}, outcome {e.get('outcome')}" + (f" — superseded: {reason}" if reason else ""))
        lines.append("")
    lines += physical_instructions(every)
    lines += ["## Limitations", "", LIMITATIONS, ""]
    summary = output / "ablation_summary.md"
    summary.write_text("\n".join(lines), encoding="utf-8")
    return summary, csv_path
