"""Plan handling shared by the agent's tools and the independent evaluator.

    agent text --read_agent_plan--> patch operations      (schema: conversation.parse_turn; no schema: text_plan)
               --resolve-------->  PlanSpec + CompiledPlan (ExperimentState.propose_patch/apply, compiler.compile_plan)
               --export_protocol-> config.yaml + protocol.py (the v19 generator, exactly as the robot runner builds it)
               --simulate_protocol-> local Opentrons simulator output (never the robot)

Every step is the repository's own code; nothing here can reach an OT-2.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.agents.dye_demo import conversation
from src.agents.dye_demo.compiler import CompiledPlan
from src.agents.dye_demo.llm import LLMError, extract_json
from src.agents.dye_demo.model import FieldError
from src.agents.dye_demo.state import ExperimentState, ProposalRejected
from src.agents.dye_demo.component_ablation.text_plan import read_text_plan

OPERATOR = "ablation_operator"
COMPLETION_LINE = "=== AI Agent Dilution -> Paper Print Demo Completed ==="
_KEY_LINE = re.compile(r"Pre-flight|Synthesis plan|Synthesis complete|Dilution stock|Series|Print map|Paper rows|Tips:|"
                       r"Paper print complete|Completed ===")
_ERROR_LINE = re.compile(r"Traceback|Error|Exception|FAILED", re.I)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest(value: Any) -> str:
    return sha256_text(json.dumps(value, sort_keys=True, default=str))[:16]


@dataclass
class PlanReading:
    """The agent's plan as the pipeline read it."""

    schema: bool
    parsed: bool                                   # the JSON contract parsed (schema) / text was read (no schema)
    kind: str                                      # router kind, or "text"
    operations: list[dict[str, Any]] = field(default_factory=list)
    response: str = ""
    clarification: str = ""
    extras: dict[str, Any] = field(default_factory=dict)        # harness fields: calculations, prior_work, ...
    found: dict[str, Any] = field(default_factory=dict)         # what the text reader found (no schema)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"schema": self.schema, "parsed": self.parsed, "kind": self.kind, "operations": self.operations,
                "response": self.response, "clarification": self.clarification, "extras": self.extras,
                "found": self.found, "notes": self.notes, "errors": self.errors}


HARNESS_FIELDS = ("calculations", "prior_work", "protocol_code", "status")


def read_agent_plan(text: str, *, schema: bool) -> PlanReading:
    """Schema: the router's JSON contract (conversation.parse_turn) plus the harness fields. No schema: the
    deterministic text reader."""
    if not schema:
        plan = read_text_plan(text or "")
        return PlanReading(False, bool((text or "").strip()), "text", plan.operations, response=text or "",
                           found=plan.found(), notes=list(plan.notes))
    try:
        turn = conversation.parse_turn(text or "")
        data = extract_json(text) if "{" in (text or "") else {}
    except LLMError as exc:
        return PlanReading(True, False, "invalid", response=text or "", errors=[f"schema violation: {exc}"])
    if "{" not in (text or ""):
        return PlanReading(True, False, "invalid", response=text or "",
                           errors=["schema violation: the reply is not a JSON object"])
    extras = {key: data.get(key) for key in HARNESS_FIELDS if data.get(key) not in (None, "", [], {})}
    return PlanReading(True, True, turn.kind, turn.operations, response=turn.response,
                       clarification=turn.clarification, extras=extras)


@dataclass
class Resolution:
    config: dict[str, Any] | None
    compiled: CompiledPlan | None
    changed_paths: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    rejected: str = ""

    @property
    def ok(self) -> bool:
        return self.compiled is not None and self.compiled.ok and not self.rejected

    @property
    def errors(self) -> list[str]:
        errors = ([f"rejected: {self.rejected}"] if self.rejected else []) + list(self.failed)
        return errors + (list(self.compiled.errors) if self.compiled is not None else [])


STAGE_PATHS = ("synthesis", "dilution.stock")


def apply_stage_settings(operations: list[dict[str, Any]], base: dict[str, Any]
                         ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Protocol v20's synthesis section and dilution stock, normalized against the instrument configuration (rack
    liquids by key or label, units), applied to a copy of `base`; returns it with the remaining dye-demo operations.
    These are not conversational fields (patches.py), so the proposal checks never see them. Raises SynthesisError."""
    from src.agents.dye_demo import synthesis as stage
    config = json.loads(json.dumps(base))
    remaining = []
    for operation in operations:
        path = operation.get("path")
        if path == "synthesis":
            config["synthesis"] = stage.normalize_synthesis(operation.get("value"), config)
        elif path == "dilution.stock":
            config.setdefault("dilution", {})["stock"] = stage.normalize_stock(operation.get("value"), config)
        else:
            remaining.append(operation)
    return config, remaining


def resolve(operations: list[dict[str, Any]], base: dict[str, Any], *, request: str = "") -> Resolution:
    """Apply patch operations to the starting plan with the repository's own proposal checks, then compile."""
    from src.agents.dye_demo.synthesis import SynthesisError
    try:
        base, operations = apply_stage_settings(operations, base)
    except SynthesisError as exc:
        return Resolution(None, None, rejected=f"SynthesisError: {exc}")
    state = ExperimentState(base)
    if operations:
        try:
            proposal = state.propose_patch([dict(op) for op in operations], request=request, source="llm-first")
        except ProposalRejected as exc:
            question = f" (question: {exc.question})" if exc.question else ""
            return Resolution(None, None, rejected=f"{exc}{question}")
        except (FieldError, ValueError, TypeError, KeyError) as exc:
            return Resolution(None, None, rejected=f"{type(exc).__name__}: {exc}")
        if not proposal.empty:
            try:
                state.apply(proposal, operator=OPERATOR)
            except (ProposalRejected, ValueError) as exc:
                return Resolution(None, None, rejected=str(exc), failed=list(proposal.failed))
        changed, failed = list(proposal.paths), list(proposal.failed)
    else:
        changed, failed = [], []
    return Resolution(state.config, state.compile(), changed, failed)


def facts(compiled: CompiledPlan | None) -> dict[str, Any]:
    """What a compiled plan physically does, in the evaluator's terms."""
    if compiled is None or compiled.plan is None:
        return {}
    plan, config = compiled.plan, compiled.config
    air_gap = float((config.get("liquid_handling") or {}).get("air_gap_ul", 0) or 0)
    transfers = [op for op in plan.operations if op.kind == "transfer"]
    prints = [op for op in plan.operations if op.kind == "print"]
    vials = {str(spec.get("vial")) for spec in (config.get("materials") or {}).values() if isinstance(spec, dict)}
    p20 = config.get("safety") or {}
    from src.agents.dye_demo import synthesis as stage
    stocks = stage.stock_vials(config)
    stock = stage.stock_key(config)
    if stock is None:
        stock = next((key for key, spec in (config.get("materials") or {}).items()
                      if isinstance(spec, dict) and spec.get("role") == "sample"), None)
    return {
        "do_synthesis": plan.synthesis is not None, "synthesis": plan.synthesis,
        # the liquid the series is made from (a rack key, or "synthesis" for the product); None when not diluting
        "dilution_stock": stock if plan.do_dilution else None,
        # every dilution drawn only from a stock (a rack vial or the synthesis tube), never from another plate well
        "transfers_only_from_stocks": (bool(transfers) and all(op.source in stocks for op in transfers))
                                      if plan.do_dilution else None,
        "do_dilution": plan.do_dilution, "do_print": plan.do_print,
        "dilutions": [{"well": well.well, "factor": well.factor, "stock_ul": round(well.sample_ul, 4),
                       "diluent_ul": round(well.solvent_ul, 4), "total_ul": round(well.sample_ul + well.solvent_ul, 4)}
                      for well in plan.wells] if plan.do_dilution else [],
        "prints": [{"source": op.source, "destination": op.destination, "drops": op.droplets,
                    "volume_ul": op.volume_ul} for op in prints],
        "replicates": int((config.get("print") or {}).get("replicates", 1) or 1),
        "transfer_count": len(transfers),
        "transfer_ul_max": max((op.volume_ul for op in transfers), default=0.0),
        "transfer_ul_min": min((op.volume_ul for op in transfers), default=0.0),
        "air_gap_ul": air_gap,
        "p20_min_ul": float(p20.get("p20_min_volume_ul", 1.0)), "p20_max_ul": float(p20.get("p20_max_volume_ul", 20.0)),
        "transfer_sources": sorted({op.source for op in transfers}),
        "transfers_only_from_vials": all(op.source in vials for op in transfers),
        "tips_needed": plan.tips_needed,
    }


# ── protocol generation and simulation ─────────────────────────────────────────

def runner_build(config: dict[str, Any]) -> str:
    """The v19 protocol exactly as scripts/manual/build_vial_dilution_print.py builds it from this YAML (the robot runner
    rebuilds through that script), so a rebuild from config.yaml on the robot laptop gives the same file."""
    from scripts.manual.build_vial_dilution_print import EMBED_RAW_VERSIONS, PROTOCOL_VERSIONS, build_source

    full = json.loads(json.dumps(config))
    run_modes = full.pop("run_modes", {})
    version = int(full.pop("protocol_version", 19))
    if version in (21, 22):
        from src.agents.dye_demo.model import REPO
        template = REPO / "src" / "protocols" / "printing" / ("16_ai_agent_v4_nanostar_workflow.py" if version == 22 else "15_ai_agent_v3_modular_workflow.py")
        full["protocol_version"] = version
        source = build_source(template.read_text(encoding="utf-8"), full, run_modes)
        ast.parse(source)
        return source
    if version not in (19, 20) or version not in EMBED_RAW_VERSIONS:
        raise ValueError(f"the ablation harness only builds protocol v19, v20, v21 or v22, not v{version}")
    full["protocol_version"] = version
    template, _ = PROTOCOL_VERSIONS[version]
    source = build_source(template.read_text(encoding="utf-8"), full, run_modes)
    ast.parse(source)
    return source


def export_protocol(compiled: CompiledPlan, directory: Path, *, stem: str = "") -> tuple[Path, Path]:
    """Write <stem>config.yaml (the compiled execution config) and <stem>protocol.py (built from that YAML)."""
    if compiled.plan is None or not compiled.ok:
        raise ValueError("cannot build a plan that does not compile: " + "; ".join(compiled.errors))
    directory.mkdir(parents=True, exist_ok=True)
    config_path, protocol_path = directory / f"{stem}config.yaml", directory / f"{stem}protocol.py"
    config_text = yaml.safe_dump(compiled.config, sort_keys=False, allow_unicode=True)
    config_path.write_text(config_text, encoding="utf-8")
    protocol_path.write_text(runner_build(yaml.safe_load(config_text)), encoding="utf-8")
    return config_path, protocol_path


def yaml_matches_protocol(config_path: Path, protocol_path: Path) -> bool:
    """config.yaml rebuilds byte-for-byte into protocol.py (the same experiment, nothing unrecorded)."""
    return runner_build(yaml.safe_load(config_path.read_text(encoding="utf-8"))) == \
        protocol_path.read_text(encoding="utf-8")


@dataclass
class Simulation:
    ok: bool
    output: str
    key_lines: list[str]
    error_lines: list[str]
    completed: bool
    aspirate_ul_max: float | None
    simulator: str

    def summary(self) -> dict[str, Any]:
        return {"ok": self.ok, "completed": self.completed, "key_lines": self.key_lines,
                "error_lines": self.error_lines[:20], "aspirate_ul_max": self.aspirate_ul_max,
                "simulator": self.simulator}


def simulate_protocol(path: Path, simulator: str) -> Simulation:
    """The builder's local simulator call. Passing requires a zero exit, no error line AND the protocol's own completion
    line (opentrons.simulate can exit 0 after a runtime error)."""
    from scripts.manual.build_vial_dilution_print import simulate

    ok, output = simulate(Path(path), simulator)
    lines = output.splitlines()
    completed = any(COMPLETION_LINE in line for line in lines)
    errors = [line.strip() for line in lines if _ERROR_LINE.search(line)]
    volumes = [float(m.group(1)) for m in re.finditer(r"Aspirating\s+([\d.]+)\s*uL", output)]
    return Simulation(bool(ok and completed and not errors), output,
                      [line.strip() for line in lines if _KEY_LINE.search(line)][:20], errors, completed,
                      max(volumes) if volumes else None, simulator)
