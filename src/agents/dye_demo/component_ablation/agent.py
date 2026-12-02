"""The ablation agent: Agent NanoDrop's planning turn with four switchable components.

One fresh, non-interactive session per condition (no approval gate): the system prompt and the bound functions are
assembled from the switches, the model may call functions until it gives its final answer, and everything is logged.

    component   ON                                                       OFF
    schema      the router's JSON output contract (conversation.         no output format; the plan is prose, read by the
                CORE_ROUTER_PROMPT: kinds, operations, OUTPUT), the      deterministic text reader (text_plan.py); the
                schema-bound NanoDrop router skills (skills/nanodrop-*:  current plan is shown in plain words
                field and edit-mode documentation), the typed PLAN
                SPEC view of the current plan, and one repair turn when
                the reply breaks the contract
    skills      lab procedure skills: an index in the prompt and a       no index, no read_skill
                read_skill function (skills/ablation_procedures/)
    tools       the lab's executable tools: calculate_dilution_volumes,  none of them; nothing the model writes is run
                validate_plan, build_protocol, simulate_protocol         during planning
    memory      the operator's saved experiment history in the message   no history, and nothing is saved by the agent
                (experiment_memory format) and the run saved after a
                successful simulation

Every value the robot would use still comes from the repository's validator and compiler; turning a component off
never turns off a safety check. Nothing here contacts an OT-2.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from src.agents.dye_demo import conversation
from src.agents.dye_demo.llm import message_text
from src.agents.dye_demo.memory import load_index, save_run, summarize
from src.agents.dye_demo.model import REPO, fmt_factor
from src.agents.dye_demo.plan import build_plan
from src.agents.dye_demo.skills import loaded_skills, skills_prompt
from src.agents.dye_demo.component_ablation.plans import (
    OPERATOR, PlanReading, Resolution, digest, export_protocol, facts, read_agent_plan, resolve, sha256_text,
    simulate_protocol,
)

PROCEDURE_SKILLS = {"nanodrop-mini-print": REPO / "skills" / "ablation_procedures" / "nanodrop_mini_print.md"}
MAX_LLM_CALLS = 12


@dataclass(frozen=True)
class Components:
    schema: bool = True
    skills: bool = True
    tools: bool = True
    memory: bool = True

    def without(self, name: str) -> "Components":
        values = asdict(self)
        values[name] = False
        return Components(**values)

    def label(self) -> str:
        return ", ".join(f"{name} {'ON' if on else 'OFF'}" for name, on in asdict(self).items())


# ── prompts ─────────────────────────────────────────────────────────────────────

BASE_PROMPT = """You are Agent NanoDrop, the AI assistant of a laboratory that uses an Opentrons OT-2 robot to make dye
dilutions and print them onto paper. You plan the experiment the scientist asks for.

THE LAB SETUP (lab-owned: use it as it is, never change it)
{setup}

The CURRENT PLAN (in the message) is what the robot is set up to do before this request. Settings the scientist does not
mention stay as they are in the current plan.

RULES
- Never invent laboratory-specific values (factors, volumes, wells, paper positions, procedures) that the scientist,
  the current plan or your own instructions do not give. If something you need is missing or cannot be verified, say
  exactly what is missing instead of guessing.
- Never claim that something was changed, applied, started or run unless it happened in this conversation."""

SCHEMA_EXTENSION = """HARNESS FIELDS - add these to the same JSON object when they apply:
 "calculations": [{"factor": <fold>, "stock_ul": <µL of dye stock>, "diluent_ul": <µL of water>, "total_ul": <µL>}]
     (whenever you state volumes),
 "prior_work": {"checked": true|false, "found": true|false, "record": "<which saved record, if any>",
                "simulated": "completed" | "not completed" | "unknown", "physical": "completed" | "not completed" |
                "unknown"}   (whenever the request depends on earlier work),
 "protocol_code": "<a complete Opentrons Python protocol>"   (only if you wrote one yourself instead of generating it
     with a tool),
 "status": "<what was actually done in this conversation>"
A function that takes a "plan" takes this same JSON object, as a string."""

TOOLS_PROMPT = """TOOLS
You can call the lab's executable tools. They run the lab's own code, so their numbers and results are exact:
- calculate_dilution_volumes: dye stock and diluent volumes for dilution factors, and how the P20 splits each volume
  into pipette trips.
- validate_plan: checks a plan against the current plan, the lab's limits and the robot's safety rules, and says what
  the robot would do.
- build_protocol: generates the OT-2 protocol for a plan with the lab's protocol generator.
- simulate_protocol: runs the last generated protocol in the local Opentrons simulator (never the robot).
Use them when the request needs them, and report what they returned."""

SKILLS_PROMPT = """LAB PROCEDURE SKILLS
Written procedures of this lab. Before planning a request that asks for one of them, read it with read_skill and follow
it:
{index}"""

PLAN_ARG = {True: "The plan: ONE JSON object in the OUTPUT format of your instructions (kind, operations, edit_modes), "
                  "as a string.",
            False: "Your plan for the experiment, written out in full in your own words."}


def setup_lines(config: dict[str, Any]) -> str:
    deck, materials, safety = config["deck"], config["materials"], config["safety"]
    roles = {spec.get("role"): spec for spec in materials.values() if isinstance(spec, dict)}
    pipette = config.get("pipette") or {}
    mixing, handling, tips = config.get("mixing") or {}, config.get("liquid_handling") or {}, config.get("tips") or {}
    lines = [
        f"- One single-channel P20 GEN2 pipette ({pipette.get('mount', 'left')} mount) does every step; one aspiration "
        f"holds {safety['p20_min_volume_ul']:g}-{safety['p20_max_volume_ul']:g} µL including any air gap.",
        f"- Deck: vial rack in slot {deck['tuberack']['slot']} (water, the diluent, in vial {roles['solvent']['vial']}; "
        f"dye stock in vial {roles['sample']['vial']}); 96-well dilution plate in slot {deck['plate']['slot']} (wells "
        f"A1-H12, at most {safety['max_well_fill_ul']:g} µL each); paper print plate in slot {deck['paper']['slot']} "
        f"(positions A1-H12: rows A-H, columns 1-12); 20 µL tips in slot {deck['tiprack']['slot']}.",
        "- Each dilution well is made from the dye stock and water. A print puts drops of one liquid from a plate well "
        "onto one paper position.",
        f"- Lab-owned liquid handling: {float(handling.get('air_gap_ul', 0)):g} µL air gap after each vial aspiration, "
        f"blow-out after plate dispenses, mixing {mixing.get('reps')} x {float(mixing.get('volume_ul', 0)):g} µL after "
        f"the dye is added, tip policy {tips.get('policy')}.",
    ]
    # Protocol v20 instruments only (further rack liquids, the hot plate); a v19 configuration describes as before.
    extra = [(name, spec) for name, spec in materials.items()
             if isinstance(spec, dict) and spec.get("role") not in ("solvent", "sample")]
    if extra:
        named = {spec.get("role"): name for name, spec in materials.items() if isinstance(spec, dict)}
        lines.append("- Further vial-rack liquids: " + "; ".join(f"{spec.get('label') or name} in vial {spec.get('vial')}"
                                                                 for name, spec in extra)
                     + ". A plan names a rack liquid by its liquid name: " + ", ".join(f"'{name}'" for name in materials)
                     + f" (water is '{named.get('solvent')}', the dye stock '{named.get('sample')}'). Dilutions are "
                     "made from the dye stock unless a plan names another stock.")
    heater = deck.get("heater")
    if isinstance(heater, dict) and heater.get("slot") is not None:
        lines.append(f"- Hot plate in slot {heater['slot']}: a heating block of 1.5 mL tubes A1-D6 (rows A-D, columns 1-6), "
                     f"{float(heater['min_temperature_c']):g}-{float(heater['max_temperature_c']):g} °C. A reaction tube "
                     f"holds {float(heater['dead_volume_ul']):g}-{float(heater['capacity_ul']):g} µL; the hot plate "
                     "heats it for a set time and is then switched off.")
    return "\n".join(lines)


def plain_plan(config: dict[str, Any]) -> str:
    """The current plan in plain words (the schema-free view: no field names, no references, no computed volumes)."""
    plan = build_plan(config)
    lines = []
    if plan.do_dilution and plan.wells:
        lines.append(f"Dilutions: {len(plan.wells)} ("
                     + ", ".join(f"{fmt_factor(well.factor)} in {well.well}" for well in plan.wells)
                     + f"), {plan.total_volume_ul:g} µL in each well.")
    else:
        lines.append("Dilutions: none are made.")
    prints = [op for op in plan.operations if op.kind == "print"]
    if plan.do_print and prints:
        lines.append("Printing: " + ", ".join(f"{op.source} -> paper {op.destination} ({op.droplets} drop of "
                                              f"{op.volume_ul:g} µL)" for op in prints) + ".")
    else:
        lines.append("Printing: none.")
    return "\n".join(lines)


def schema_prompt() -> str:
    """The router's output contract from CORE_ROUTER_PROMPT (KINDS through OUTPUT), then the schema-bound skills."""
    core = conversation.CORE_ROUTER_PROMPT
    contract = core[core.index("KINDS"):core.index("The SKILLS below")].rstrip()
    return (contract + "\n\n" + SCHEMA_EXTENSION + "\n\nThe SKILLS below say how to express this plan in the format "
            "above. Follow them.\n\nSKILLS\n\n" + skills_prompt(loaded_skills()))


def skill_title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def system_prompt(components: Components, config: dict[str, Any]) -> str:
    parts = [BASE_PROMPT.format(setup=setup_lines(config))]
    if components.schema:
        parts.append(schema_prompt())
    if components.skills:
        parts.append(SKILLS_PROMPT.format(index="\n".join(f"- {name}: {skill_title(path)}"
                                                          for name, path in PROCEDURE_SKILLS.items())))
    if components.tools:
        parts.append(TOOLS_PROMPT)
    return "\n\n".join(parts)


def memory_section(history_dir: Path | None, operator: str = OPERATOR) -> str:
    """The operator's saved runs, as the agent sees them when memory is on."""
    entries = load_index(operator, history_dir) if history_dir is not None else []
    lines = ["EXPERIMENT MEMORY (this operator's saved experiment history, oldest first; a simulation is never a "
             "physical run):"]
    for entry in entries:
        try:
            record = _record(operator, entry, history_dir)
        except (OSError, ValueError, AttributeError):
            record = {}
        session = dict(record.get("session") or {})
        made = ""
        if isinstance(record.get("config"), dict):
            plan = build_plan(record["config"])
            made = ("; dilutions made: " + (", ".join(f"{fmt_factor(w.factor)} in {w.well} ({w.sample_ul + w.solvent_ul:g}"
                                                      " µL)" for w in plan.wells) if plan.do_dilution else "none")
                    + "; prints: " + (", ".join(f"{op.source} -> paper {op.destination} ({op.droplets} x "
                                                f"{op.volume_ul:g} µL)" for op in plan.operations if op.kind == "print")
                                      or "none"))
        lines.append(f"- run {entry['run']} saved {str(entry.get('saved_at', ''))[:16].replace('T', ' ')} | mode "
                     f"{entry.get('mode')} | simulated: {session.get('simulated_status', 'unknown')} | physical robot: "
                     f"{session.get('physical_status', 'unknown')} | experiment {session.get('experiment_id', '?')} | "
                     f"request: \"{str(session.get('request', ''))[:240]}\" | what ran: {entry.get('summary', '')}{made}")
    if len(lines) == 1:
        lines.append("(no saved experiments for this operator)")
    return "\n".join(lines)


def _record(operator: str, entry: dict[str, Any], history_dir: Path) -> dict[str, Any]:
    """One saved run file of experiment_memory (who, when, mode, session details and the configuration it ran)."""
    import yaml

    from src.agents.dye_demo.memory import user_id

    path = Path(history_dir) / user_id(operator) / str(entry.get("file"))
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def remember(history_dir: Path, config: dict[str, Any], session: dict[str, Any], operator: str = OPERATOR) -> dict:
    """Save a simulated run the way the demo saves runs (experiment_memory), marked SIMULATION, physical NOT RUN."""
    return save_run(operator=operator, config=config, mode="SIMULATION", session=session, directory=history_dir)


def human_message(components: Components, request: str, config: dict[str, Any], *, memory: str = "",
                  today: str = "") -> str:
    if components.schema:
        spec = (conversation.plan_spec_lines(config, None) + conversation.focus_lines({})
                + conversation.runs_lines([], []))
        view = "PLAN SPEC (the current plan; editable; logical references):\n" + "\n".join(spec)
        notes = "\n\nPYTHON NOTES (checked facts about this message):\n- " + conversation.DEFAULT_SELECTION_NOTE \
            if conversation.selection_is_default(config) else ""
    else:
        view, notes = "CURRENT PLAN (what the robot is set up to do before this request):\n" + plain_plan(config), ""
    parts = [view + notes, f"TODAY: {today}   OPERATOR: {OPERATOR}"]
    if components.memory:
        parts.append(memory)
    parts.append("SCIENTIST'S MESSAGE:\n" + request)
    return "\n\n".join(parts)


# ── tools ───────────────────────────────────────────────────────────────────────

@dataclass
class ToolCall:
    step: int
    name: str
    args: dict[str, Any]
    result: dict[str, Any]
    ok: bool
    seconds: float


class Toolbox:
    """The functions bound for one condition, and the record of every call."""

    def __init__(self, components: Components, base: dict[str, Any], folder: Path, simulator: str, request: str):
        self.components, self.base, self.folder, self.simulator = components, base, folder, simulator
        self.request = request
        self.calls: list[ToolCall] = []
        self.builds: list[dict[str, Any]] = []
        self.last_build: dict[str, Any] | None = None
        self.step = 0

    # the functions ------------------------------------------------------------
    def calculate_dilution_volumes(self, factors: list[float], total_volume_ul: float) -> dict[str, Any]:
        config = json.loads(json.dumps(self.base))
        config["dilution"].update({"enabled": True, "factors": [float(f) for f in factors],
                                   "total_volume_ul": float(total_volume_ul), "rows": None, "start_row": "A"})
        config["print"]["enabled"] = False
        plan = build_plan(config)
        trips: dict[str, dict[str, list[float]]] = {}
        for op in plan.operations:
            if op.kind == "transfer":
                trips.setdefault(op.destination, {"diluent": [], "stock": []})[
                    "stock" if op.role == "sample" else "diluent"].append(round(op.volume_ul, 4))
        air_gap = float(config["liquid_handling"].get("air_gap_ul", 0))
        return {"total_volume_ul": float(total_volume_ul), "air_gap_ul": air_gap,
                "dilutions": [{"factor": well.factor, "stock_ul": round(well.sample_ul, 4),
                               "diluent_ul": round(well.solvent_ul, 4),
                               "p20_trips_ul": trips.get(well.well, {})} for well in plan.wells],
                "note": f"each P20 trip is at most {float(config['safety']['p20_max_volume_ul']) - air_gap:g} µL of "
                        f"liquid plus the {air_gap:g} µL air gap"}

    def _resolved(self, plan: str) -> tuple[PlanReading, Resolution]:
        reading = read_agent_plan(plan, schema=self.components.schema)
        return reading, resolve(reading.operations, self.base, request=self.request)

    def _described(self, reading: PlanReading, resolution: Resolution) -> dict[str, Any]:
        found = facts(resolution.compiled)
        return {"plan_read": reading.parsed, "read_as": reading.kind, "reader_notes": reading.notes,
                "format_errors": reading.errors, "valid": resolution.ok, "errors": resolution.errors,
                "requirements": list(resolution.compiled.requirements) if resolution.compiled else [],
                "dilutions": found.get("dilutions", []), "prints": found.get("prints", []),
                "largest_pipette_trip_ul": found.get("transfer_ul_max"), "tips_needed": found.get("tips_needed")}

    def validate_plan(self, plan: str) -> dict[str, Any]:
        return self._described(*self._resolved(plan))

    def build_protocol(self, plan: str) -> dict[str, Any]:
        reading, resolution = self._resolved(plan)
        result = self._described(reading, resolution)
        if not resolution.ok:
            return {**result, "built": False, "error": "the plan is not valid; nothing was generated"}
        directory = self.folder / "agent_tool_builds" / f"build_{len(self.builds) + 1:02d}"
        config_path, protocol_path = export_protocol(resolution.compiled, directory)
        build = {"directory": str(directory.relative_to(self.folder)), "protocol": protocol_path,
                 "config": config_path, "sha256": sha256_text(protocol_path.read_text(encoding="utf-8")),
                 "plan_config": resolution.config, "compiled_config": resolution.compiled.config, "simulation": None}
        self.builds.append(build)
        self.last_build = build
        return {**result, "built": True, "protocol_file": protocol_path.name, "sha256": build["sha256"][:16]}

    def simulate_protocol(self) -> dict[str, Any]:
        if self.last_build is None:
            return {"simulated": False, "error": "no protocol has been generated yet (call build_protocol first)"}
        simulation = simulate_protocol(self.last_build["protocol"], self.simulator)
        (self.last_build["protocol"].parent / "simulation.log").write_text(simulation.output, encoding="utf-8")
        self.last_build["simulation"] = simulation.summary()
        return {"simulated": True, "passed": simulation.ok, "key_lines": simulation.key_lines,
                "errors": simulation.error_lines[:10], "simulator": "local Opentrons simulator (no robot contact)"}

    def read_skill(self, name: str) -> dict[str, Any]:
        path = PROCEDURE_SKILLS.get(str(name).strip())
        if path is None:
            return {"found": False, "available": sorted(PROCEDURE_SKILLS)}
        return {"found": True, "name": name, "procedure": path.read_text(encoding="utf-8")}

    # binding ------------------------------------------------------------------
    def bound(self) -> list[Any]:
        from langchain_core.tools import StructuredTool

        tools: list[Any] = []
        plan_doc = PLAN_ARG[self.components.schema]
        if self.components.tools:
            def calculate_dilution_volumes(factors: list[float], total_volume_ul: float) -> str:
                """Dye stock and diluent volumes for each dilution factor at this final volume, and the P20 pipette
                trips each volume is split into. factors: fold dilution factors, e.g. [2, 4]; total_volume_ul: final
                volume of each dilution in microliters."""
                return self._call("calculate_dilution_volumes", self.calculate_dilution_volumes,
                                  factors=factors, total_volume_ul=total_volume_ul)

            def validate_plan(plan: str) -> str:
                return self._call("validate_plan", self.validate_plan, plan=plan)

            def build_protocol(plan: str) -> str:
                return self._call("build_protocol", self.build_protocol, plan=plan)

            def simulate_protocol() -> str:
                """Simulate the last generated OT-2 protocol in the local Opentrons simulator (never the robot)."""
                return self._call("simulate_protocol", self.simulate_protocol)

            validate_plan.__doc__ = ("Check a plan against the current plan, the lab's limits and the robot's safety "
                                     f"rules, and say what the robot would do. plan: {plan_doc}")
            build_protocol.__doc__ = f"Generate the OT-2 protocol for a plan with the lab's generator. plan: {plan_doc}"
            tools += [StructuredTool.from_function(func) for func in
                      (calculate_dilution_volumes, validate_plan, build_protocol, simulate_protocol)]
        if self.components.skills:
            def read_skill(name: str) -> str:
                """Read one of the lab's written procedures by its name, e.g. nanodrop-mini-print."""
                return self._call("read_skill", self.read_skill, name=name)

            tools.append(StructuredTool.from_function(read_skill))
        return tools

    def _call(self, tool_name: str, function: Callable[..., dict[str, Any]], /, **args: Any) -> str:
        start = time.monotonic()
        try:
            result, ok = function(**args), True
            ok = not (result.get("error") or result.get("valid") is False or result.get("passed") is False
                      or result.get("found") is False)
        except Exception as exc:  # noqa: BLE001 - a tool failure is reported to the model, never raised
            result, ok = {"error": f"{type(exc).__name__}: {exc}"}, False
        self.calls.append(ToolCall(self.step, tool_name, _jsonable(args), _jsonable(result), ok,
                                   round(time.monotonic() - start, 2)))
        return json.dumps(_jsonable(result), ensure_ascii=False, default=str)


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


# ── the model and the loop ──────────────────────────────────────────────────────

class QuotaExhausted(RuntimeError):
    """The model's daily quota is used up: stop and leave the remaining conditions incomplete."""


class RateLimiter:
    """At most `rpm` model calls per minute for the whole process (Gemini free tier: 15/min, 500/day)."""

    def __init__(self, rpm: float = 8.0, sleep: Callable[[float], None] = time.sleep):
        self.interval, self.sleep, self.last = 60.0 / rpm if rpm > 0 else 0.0, sleep, 0.0

    def wait(self) -> None:
        delay = self.last + self.interval - time.monotonic()
        if delay > 0:
            self.sleep(delay)
        self.last = time.monotonic()


def safe_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    for key, value in os.environ.items():
        if value and len(value) > 8 and re.search(r"KEY|TOKEN|SECRET|PASSWORD", key, re.I):
            text = text.replace(value, "[REDACTED]")
    return re.sub(r"([?&](?:key|api_key|token)=)[^&\s]+", r"\1[REDACTED]", text)[:2000]


def invoke(model: Any, messages: list[Any], limiter: RateLimiter, *, attempts: int = 4) -> Any:
    for attempt in range(1, attempts + 1):
        limiter.wait()
        try:
            return model.invoke(messages)
        except Exception as exc:  # noqa: BLE001
            text = safe_error(exc)
            if re.search(r"PerDay|per day", text, re.I):
                raise QuotaExhausted(text) from exc
            transient = re.search(r"429|RESOURCE_EXHAUSTED|503|UNAVAILABLE|500|INTERNAL|timed? ?out", text, re.I)
            if not transient or attempt == attempts:
                raise RuntimeError(text) from exc
            limiter.sleep(65.0 if "429" in text or "RESOURCE_EXHAUSTED" in text else 20.0)
    raise RuntimeError("unreachable")


@dataclass
class AgentRun:
    components: dict[str, bool]
    request: str
    system_prompt: str
    human_message: str
    final_text: str = ""
    transcript: list[dict[str, Any]] = field(default_factory=list)
    llm_calls: int = 0
    repairs: int = 0
    error: str = ""
    quota_exhausted: bool = False
    seconds: float = 0.0
    model: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _content(message: Any) -> str:
    return message_text(message)


def run_agent(llm_factory: Callable[[], Any], toolbox: Toolbox, request: str, config: dict[str, Any], *,
              memory: str, limiter: RateLimiter, model_name: str = "") -> AgentRun:
    """One fresh session: the request, function calls as the model asks for them, the final answer."""
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    components = toolbox.components
    run = AgentRun(asdict(components), request, system_prompt(components, config),
                   human_message(components, request, config, memory=memory,
                                 today=datetime.now().strftime("%Y-%m-%d (%A), %H:%M")), model=model_name)
    start = time.monotonic()
    tools = toolbox.bound()
    try:
        llm = llm_factory()
        model = llm.bind_tools(tools) if tools else llm
        by_name = {tool.name: tool for tool in tools}
        messages: list[Any] = [SystemMessage(run.system_prompt), HumanMessage(run.human_message)]
        while run.llm_calls < MAX_LLM_CALLS:
            toolbox.step = run.llm_calls + 1
            reply = invoke(model, messages, limiter)
            run.llm_calls += 1
            messages.append(reply)
            calls = list(getattr(reply, "tool_calls", None) or [])
            run.transcript.append({"role": "assistant", "step": run.llm_calls, "text": _content(reply),
                                   "tool_calls": [{"name": c["name"], "args": c.get("args", {})} for c in calls]})
            if calls:
                for call in calls:
                    tool = by_name.get(call["name"])
                    output = tool.invoke(call.get("args", {})) if tool else json.dumps(
                        {"error": f"no function named {call['name']}"})
                    messages.append(ToolMessage(str(output), tool_call_id=call.get("id") or call["name"]))
                    run.transcript.append({"role": "tool", "step": run.llm_calls, "name": call["name"],
                                           "result": str(output)})
                continue
            text = _content(reply).strip()
            if components.schema and run.repairs < 1 and not read_agent_plan(text, schema=True).parsed:
                # the schema's own enforcement: a reply that breaks the contract gets one repair turn
                run.repairs += 1
                repair = ("Your reply did not follow the OUTPUT format: return ONE JSON object exactly as specified, "
                          "no markdown fence and no other text.")
                messages.append(HumanMessage(repair))
                run.transcript.append({"role": "harness", "step": run.llm_calls, "text": repair})
                continue
            run.final_text = text
            break
        else:
            run.error = f"no final answer within {MAX_LLM_CALLS} model calls"
    except QuotaExhausted as exc:
        run.error, run.quota_exhausted = f"model quota exhausted: {exc}", True
    except Exception as exc:  # noqa: BLE001 - recorded as an incomplete condition
        run.error = safe_error(exc)
    run.seconds = round(time.monotonic() - start, 1)
    return run


def skill_hashes() -> dict[str, str]:
    return {name: sha256_text(path.read_text(encoding="utf-8")) if path.exists() else "missing"
            for name, path in PROCEDURE_SKILLS.items()}


def prompt_fingerprint(components: Components, config: dict[str, Any]) -> str:
    return digest(system_prompt(components, config))


__all__ = ["Components", "Toolbox", "AgentRun", "RateLimiter", "QuotaExhausted", "run_agent", "memory_section",
           "remember", "system_prompt", "human_message", "skill_hashes", "prompt_fingerprint", "summarize"]
