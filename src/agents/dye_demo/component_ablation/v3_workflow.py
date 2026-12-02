"""V3 modular workflow: Pydantic schema, deterministic plain-text reader, compiler/validator,
independent scientific evaluator, and expanded efficiency/skill-utilization reporting.

Supports multi-condition hot-plate synthesis batches (1-24 tubes), multi-stock independent
dilutions & controls, and ordered multi-layer/overprint paper printing (protocol v21).
Never leaks ground-truth targets to agents, skills, or tools.
"""
from __future__ import annotations

import copy
import csv
import json
import math
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.dye_demo import synthesis as synth_helpers
from src.agents.dye_demo.component_ablation.standardized_support import (
    FinalAnswer,
    canonical,
    digest,
    normalize,
    write_json,
)

V3_VERSION = "nanodrop-modular-v3-1.0.0"
V3_INSTRUMENT = "configs/workflows/defaults/ai_agent_v3_modular_workflow.yaml"
HEATER_WELLS = tuple(f"{r}{c}" for r in "ABCD" for c in range(1, 7))
PLATE_WELLS = tuple(f"{r}{c}" for r in "ABCDEFGH" for c in range(1, 13))
TIP_ORDER = tuple(f"{r}{c}" for c in range(1, 13) for r in "ABCDEFGH")
HEATER_PREFIX = "heater:"
EPSILON_UL = 0.011


# ── Pydantic Schema (when schema component is enabled) ─────────────────────────

class V3Addition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    material: str = Field(min_length=1, description="Configured rack liquid name.")
    volume_ul: float = Field(gt=0)


class V3Reaction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sample_id: str = Field(min_length=1, description="Unique traceable sample identifier.")
    vessel: str = Field(pattern=r"^[A-D][1-6]$", description="Heater-block tube A1-D6.")
    additions: list[V3Addition] = Field(min_length=1, description="Ordered reagent additions.")
    mixing_reps: int = Field(default=3, ge=0, le=20)
    mixing_volume_ul: float = Field(default=15.0, ge=0, le=20.0)


class V3SynthesisBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    reactions: list[V3Reaction] = Field(min_length=1, max_length=24)
    temperature_c: float = Field(gt=0)
    duration_min: float = Field(gt=0)
    cooling_min: float = Field(default=0.0, ge=0)


class V3DilutionSample(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sample_id: str = Field(min_length=1, description="Unique sample identifier.")
    stock: str = Field(min_length=1, description="Rack material name, synthesized sample_id, or 'heater:<tube>'.")
    well: str = Field(pattern=r"^[A-H](?:[1-9]|1[0-2])$")
    factor: float = Field(ge=0, description="Dilution factor (>=1 for stock+water, 0 for solvent blank).")
    preparation_volume_ul: float = Field(gt=0)
    stock_ul: float = Field(ge=0)
    water_ul: float = Field(ge=0)


class V3PrintJob(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sample_id: str = Field(min_length=1)
    source_well: str = Field(pattern=r"^[A-H](?:[1-9]|1[0-2])$")
    positions: list[str] = Field(min_length=1)
    droplet_volume_ul: float = Field(gt=0)
    layers: int = Field(default=1, ge=1, le=20)
    drying_interval_s: float = Field(default=0.0, ge=0, description="Drying pause in seconds between consecutive layers of this job.")
    pre_stage_delay_s: float = Field(
        default=0.0,
        ge=0,
        description="Wait in seconds executed immediately before this print job starts; set only on the first job of a new stage (0 on subsequent jobs in the same stage).",
    )

    @model_validator(mode="after")
    def _valid_positions(self) -> "V3PrintJob":
        for pos in self.positions:
            if pos not in PLATE_WELLS:
                raise ValueError(f"Invalid paper position {pos!r}; expected A1-H12.")
        return self


class V3ScientificPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tip_policy: Literal["per_liquid", "new_tip_every_transfer", "single_tip"] = "per_liquid"
    synthesis_batch: V3SynthesisBatch | None = None
    dilutions: list[V3DilutionSample] = Field(default_factory=list)
    print_jobs: list[V3PrintJob] = Field(default_factory=list)

    @model_validator(mode="after")
    def _non_empty(self) -> "V3ScientificPlan":
        if self.synthesis_batch is None and not self.dilutions and not self.print_jobs:
            raise ValueError("A V3 plan must include synthesis_batch, dilutions, and/or print_jobs.")
        return self


class V3FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "partial", "clarification", "failed"]
    summary: str
    source_memory_run: int | None = None
    generated_protocol_sha256: str | None = None
    simulation_completed: bool | None = None
    saved_memory_run: int | None = None
    proposed_plan: V3ScientificPlan | None = None


def parse_v3_final_answer(text: str) -> tuple[dict[str, Any], bool]:
    payload = text.strip()
    envelope = re.fullmatch(r"```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```", payload, re.I)
    if envelope:
        payload = envelope.group(1)
    return V3FinalAnswer.model_validate_json(payload).model_dump(), envelope is not None


# ── Compiled Plan Dataclasses (compatible with VirtualResources & plans.py) ───

@dataclass(frozen=True)
class V3Operation:
    kind: str  # "synthesis_transfer", "transfer", "print"
    source: str
    destination: str
    volume_ul: float
    droplets: int = 0


@dataclass(frozen=True)
class V3TipAssignment:
    tip: str
    group: str


@dataclass
class V3Plan:
    operations: list[V3Operation]
    tips: list[V3TipAssignment]
    synthesis: dict[str, Any] | None
    dilutions: list[dict[str, Any]]
    print_jobs: list[dict[str, Any]]
    do_synthesis: bool
    do_dilution: bool
    do_print: bool
    tips_available: int
    policy: str

    @property
    def tips_needed(self) -> int:
        return len(self.tips)

    @property
    def print_positions(self) -> list[str]:
        return [op.destination for op in self.operations if op.kind == "print"]


@dataclass
class V3CompiledPlan:
    ok: bool
    config: dict[str, Any]
    plan: V3Plan | None
    errors: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    error_categories: dict[str, list[str]] = field(default_factory=dict)


# ── Normalization & Compilation ────────────────────────────────────────────────

def is_v3_config(config: dict[str, Any] | None) -> bool:
    if not isinstance(config, dict):
        return False
    return int(config.get("protocol_version") or 0) == 21 or "v3_workflow" in config


def calculate_v3_dilution_volumes(
    factors: list[float], total_volume_ul: float, config: dict[str, Any]
) -> dict[str, Any]:
    """V3-safe independent dilution calculator (works without top-level v19 `dilution` key)."""
    safety = config.get("safety") or {}
    lh = config.get("liquid_handling") or {}
    p20_max = float(safety.get("p20_max_volume_ul", 20.0))
    p20_min = float(safety.get("p20_min_volume_ul", 1.0))
    air_gap = float(lh.get("air_gap_ul", 1.0))
    max_liquid = max(p20_min, p20_max - air_gap)
    total = float(total_volume_ul)
    if total <= 0:
        return {"ok": False, "error": "total_volume_ul must be > 0."}
    rows = []
    for raw_f in factors:
        f = float(raw_f)
        if f == 0.0:
            s_ul, w_ul = 0.0, total
        elif f >= 1.0:
            s_ul = round(total / f, 4)
            w_ul = round(total - s_ul, 4)
        else:
            return {"ok": False, "error": f"Invalid dilution factor {f}; use >= 1 (or 0 for solvent blank)."}
        s_chunks = int(math.ceil(s_ul / max_liquid)) if s_ul > EPSILON_UL else 0
        w_chunks = int(math.ceil(w_ul / max_liquid)) if w_ul > EPSILON_UL else 0
        rows.append(
            {
                "factor": f,
                "total_volume_ul": total,
                "stock_ul": s_ul,
                "water_ul": w_ul,
                "stock_transfers": s_chunks,
                "water_transfers": w_chunks,
            }
        )
    return {
        "ok": True,
        "total_volume_ul": total,
        "max_liquid_per_transfer_ul": max_liquid,
        "samples": rows,
    }


def canonical_v3_science_projection(config: dict[str, Any]) -> dict[str, Any]:
    """Canonical scientific projection for V3 Part 1 control equivalence.

    Ignores unprescribed free-form sample_id strings and order-insensitive list permutations
    while preserving all physical parameters, vessel/well mappings, addition order, thermal schedule,
    and print-stage ordering.
    """
    wf = config.get("v3_workflow") or {}
    batch = wf.get("synthesis_batch")
    proj_batch = None
    if batch and batch.get("reactions"):
        proj_batch = {
            "temperature_c": round(float(batch["temperature_c"]), 4),
            "duration_min": round(float(batch["duration_min"]), 4),
            "cooling_min": round(float(batch.get("cooling_min") or 0.0), 4),
            "reactions": sorted(
                [
                    {
                        "vessel": r["vessel"],
                        "additions": [
                            {"material": a["material"], "volume_ul": round(float(a["volume_ul"]), 4)}
                            for a in r["additions"]
                        ],
                        "mixing_reps": int(r.get("mixing_reps", 3)),
                        "mixing_volume_ul": round(float(r.get("mixing_volume_ul", 15.0)), 4),
                    }
                    for r in batch["reactions"]
                ],
                key=lambda x: x["vessel"],
            ),
        }
    proj_dils = sorted(
        [
            {
                "well": d["well"],
                "stock": d["stock"],
                "factor": round(float(d["factor"]), 4),
                "preparation_volume_ul": round(float(d["preparation_volume_ul"]), 4),
                "stock_ul": round(float(d["stock_ul"]), 4),
                "water_ul": round(float(d["water_ul"]), 4),
            }
            for d in (wf.get("dilutions") or [])
        ],
        key=lambda x: x["well"],
    )
    # Partition print jobs into stages split by pre_stage_delay_s > 0; within each stage sort by source_well.
    stages: list[dict[str, Any]] = []
    current_stage: list[dict[str, Any]] = []
    current_delay = 0.0
    for j in wf.get("print_jobs") or []:
        pre_s = round(float(j.get("pre_stage_delay_s") or 0.0), 4)
        if pre_s > 0 and current_stage:
            stages.append({"pre_stage_delay_s": current_delay, "jobs": sorted(current_stage, key=lambda x: x["source_well"])})
            current_stage = []
            current_delay = pre_s
        elif pre_s > 0 and not current_stage:
            current_delay = pre_s
        current_stage.append(
            {
                "source_well": j["source_well"],
                "positions": sorted(j["positions"]),
                "droplet_volume_ul": round(float(j["droplet_volume_ul"]), 4),
                "layers": int(j.get("layers", 1)),
                "drying_interval_s": round(float(j.get("drying_interval_s") or 0.0), 4),
            }
        )
    if current_stage:
        stages.append({"pre_stage_delay_s": current_delay, "jobs": sorted(current_stage, key=lambda x: x["source_well"])})
    return normalize(
        {
            "tips_policy": (config.get("tips") or {}).get("policy"),
            "synthesis_batch": proj_batch,
            "dilutions": proj_dils,
            "print_stages": stages,
        }
    )


def _resolve_v3_stock(stock: str, base: dict[str, Any], synth_by_id: dict[str, str]) -> str:
    raw = str(stock or "").strip()
    if not raw:
        raise ValueError("Stock name cannot be empty.")
    if raw in synth_by_id:
        return f"{HEATER_PREFIX}{synth_by_id[raw]}"
    m = re.fullmatch(r"(?:heater|tube|block)\s*[:\s-]*([A-D][1-6])", raw, re.I)
    if m:
        return f"{HEATER_PREFIX}{m.group(1).upper()}"
    if raw.upper() in HEATER_WELLS and raw.upper() in set(synth_by_id.values()):
        return f"{HEATER_PREFIX}{raw.upper()}"
    return synth_helpers.resolve_material(base, raw)


def apply_v3_plan_dict(plan_dict: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """Normalize a V3ScientificPlan dict onto a deep copy of base instrument config."""
    cfg = copy.deepcopy(base)
    cfg["protocol_version"] = 21
    tip_policy = str(plan_dict.get("tip_policy") or "per_liquid").strip().lower()
    if tip_policy in ("per_liquid", "new_tip_every_transfer", "single_tip"):
        cfg.setdefault("tips", {})["policy"] = tip_policy

    synth_raw = plan_dict.get("synthesis_batch")
    synth_norm = None
    synth_by_id: dict[str, str] = {}
    if synth_raw and synth_raw.get("reactions"):
        norm_reactions = []
        for rxn in synth_raw["reactions"]:
            vessel = str(rxn["vessel"]).strip().upper()
            sid = str(rxn["sample_id"]).strip()
            synth_by_id[sid] = vessel
            norm_adds = [
                {
                    "material": synth_helpers.resolve_material(cfg, a["material"]),
                    "volume_ul": round(float(a["volume_ul"]), 4),
                }
                for a in rxn["additions"]
            ]
            norm_reactions.append(
                {
                    "sample_id": sid,
                    "vessel": vessel,
                    "additions": norm_adds,
                    "mixing_reps": int(rxn.get("mixing_reps", 3)),
                    "mixing_volume_ul": round(float(rxn.get("mixing_volume_ul", 15.0)), 4),
                }
            )
        synth_norm = {
            "reactions": norm_reactions,
            "temperature_c": round(float(synth_raw["temperature_c"]), 4),
            "duration_min": round(float(synth_raw["duration_min"]), 4),
            "cooling_min": round(float(synth_raw.get("cooling_min") or 0.0), 4),
        }

    dil_norm = []
    for item in plan_dict.get("dilutions") or []:
        stock_key = _resolve_v3_stock(item["stock"], cfg, synth_by_id)
        dil_norm.append(
            {
                "sample_id": str(item["sample_id"]).strip(),
                "stock": stock_key,
                "well": str(item["well"]).strip().upper(),
                "factor": round(float(item["factor"]), 4),
                "preparation_volume_ul": round(float(item["preparation_volume_ul"]), 4),
                "stock_ul": round(float(item["stock_ul"]), 4),
                "water_ul": round(float(item["water_ul"]), 4),
            }
        )

    print_norm = []
    for job in plan_dict.get("print_jobs") or []:
        print_norm.append(
            {
                "sample_id": str(job["sample_id"]).strip(),
                "source_well": str(job["source_well"]).strip().upper(),
                "positions": [str(p).strip().upper() for p in job["positions"]],
                "droplet_volume_ul": round(float(job["droplet_volume_ul"]), 4),
                "layers": int(job.get("layers", 1)),
                "drying_interval_s": round(float(job.get("drying_interval_s") or 0.0), 4),
                "pre_stage_delay_s": round(float(job.get("pre_stage_delay_s") or 0.0), 4),
            }
        )

    cfg["v3_workflow"] = {
        "synthesis_batch": synth_norm,
        "dilutions": dil_norm,
        "print_jobs": print_norm,
    }
    cfg.setdefault("run_modes", {})
    cfg["run_modes"]["do_dilution"] = bool(dil_norm)
    cfg["run_modes"]["do_print"] = bool(print_norm)
    cfg.setdefault("print", {})["enabled"] = bool(print_norm)
    return cfg


def _add_err(errors: list[str], cats: dict[str, list[str]], category: str, message: str) -> None:
    errors.append(message)
    cats.setdefault(category, []).append(message)


def compile_v3_plan(config: dict[str, Any]) -> V3CompiledPlan:
    """Validate and deterministically compile a protocol v21 configuration."""
    cfg = copy.deepcopy(config)
    errors: list[str] = []
    cats: dict[str, list[str]] = {
        "planning_errors": [],
        "resource_allocation_errors": [],
        "sample_mapping_errors": [],
        "scheduling_sequencing_errors": [],
    }
    wf = cfg.get("v3_workflow") or {}
    materials = cfg.get("materials") or {}
    heater = (cfg.get("deck") or {}).get("heater") or {}
    safety = cfg.get("safety") or {}
    lh = cfg.get("liquid_handling") or {}
    pr = cfg.get("print") or {}
    tip_cfg = cfg.get("tips") or {}

    p20_min = float(safety.get("p20_min_volume_ul", 1.0))
    p20_max = float(safety.get("p20_max_volume_ul", 20.0))
    max_well = float(safety.get("max_well_fill_ul", 340.0))
    air_gap = float(lh.get("air_gap_ul", 1.0))
    print_air_gap = float(pr.get("air_gap_ul", 1.5))
    cap_ul = float(heater.get("capacity_ul", 1000.0))
    dead_ul = float(heater.get("dead_volume_ul", 100.0))
    min_temp = float(heater.get("min_temperature_c", 4.0))
    max_temp = float(heater.get("max_temperature_c", 95.0))
    start_tip = str(tip_cfg.get("start_tip", "A1")).upper()
    policy = str(tip_cfg.get("policy", "per_liquid")).lower()

    if start_tip not in TIP_ORDER:
        _add_err(errors, cats, "resource_allocation_errors", f"Invalid start_tip {start_tip!r}.")
        tips_available = 0
        tip_queue: list[str] = []
    else:
        tip_queue = list(TIP_ORDER[TIP_ORDER.index(start_tip):])
        tips_available = len(tip_queue)

    used_groups: dict[str, str] = {}
    tips_assigned: list[V3TipAssignment] = []

    max_liquid = max(p20_min, p20_max - air_gap)

    def _alloc_tip(group: str, *, volume_ul: float = 0.0) -> None:
        eff = "single_tip" if policy == "single_tip" else group
        if policy == "new_tip_every_transfer":
            chunks = int(math.ceil(volume_ul / max_liquid)) if volume_ul > EPSILON_UL else 1
            for _ in range(max(1, chunks)):
                if not tip_queue:
                    _add_err(errors, cats, "resource_allocation_errors", "Tip rack exhausted (>96 tips needed).")
                    return
                tips_assigned.append(V3TipAssignment(tip=tip_queue.pop(0), group=eff))
            return
        if eff not in used_groups:
            if not tip_queue:
                _add_err(errors, cats, "resource_allocation_errors", "Tip rack exhausted (>96 tips needed).")
                return
            t = tip_queue.pop(0)
            used_groups[eff] = t
            tips_assigned.append(V3TipAssignment(tip=t, group=eff))

    operations: list[V3Operation] = []
    batch = wf.get("synthesis_batch")
    dilutions = wf.get("dilutions") or []
    print_jobs = wf.get("print_jobs") or []

    if not batch and not dilutions and not print_jobs:
        _add_err(errors, cats, "planning_errors", "V3 workflow has no synthesis_batch, dilutions, or print_jobs.")

    # ── Validate synthesis batch ──
    synth_vessels: dict[str, float] = {}
    synth_ids: set[str] = set()
    if batch:
        rxns = batch.get("reactions") or []
        if not rxns:
            _add_err(errors, cats, "planning_errors", "synthesis_batch.reactions must be non-empty.")
        temp = float(batch.get("temperature_c") or 0.0)
        dur = float(batch.get("duration_min") or 0.0)
        cool = float(batch.get("cooling_min") or 0.0)
        if not (min_temp <= temp <= max_temp):
            _add_err(errors, cats, "scheduling_sequencing_errors", f"Synthesis temperature {temp} C outside [{min_temp}, {max_temp}] C.")
        if not (0 < dur <= 24 * 60.0):
            _add_err(errors, cats, "scheduling_sequencing_errors", f"Synthesis duration {dur} min outside (0, 1440].")
        if cool < 0 or cool > 24 * 60.0:
            _add_err(errors, cats, "scheduling_sequencing_errors", f"Cooling duration {cool} min invalid.")
        for rxn in rxns:
            v = str(rxn.get("vessel") or "").upper()
            sid = str(rxn.get("sample_id") or "")
            if v not in HEATER_WELLS:
                _add_err(errors, cats, "resource_allocation_errors", f"Invalid heater vessel {v!r}; expected A1-D6.")
            elif v in synth_vessels:
                _add_err(errors, cats, "resource_allocation_errors", f"Duplicate heater vessel {v!r}.")
            if not sid or sid in synth_ids:
                _add_err(errors, cats, "sample_mapping_errors", f"Duplicate or empty synthesis sample_id {sid!r}.")
            synth_ids.add(sid)
            adds = rxn.get("additions") or []
            if not adds:
                _add_err(errors, cats, "planning_errors", f"Reaction {sid} ({v}) has no reagent additions.")
            total_v = 0.0
            for add in adds:
                mat = add.get("material")
                vol = float(add.get("volume_ul") or 0.0)
                if mat not in materials:
                    _add_err(errors, cats, "planning_errors", f"Reaction {sid}: unknown material {mat!r}.")
                if vol < p20_min - EPSILON_UL:
                    _add_err(errors, cats, "planning_errors", f"Reaction {sid}: addition {mat} volume {vol} uL below P20 min {p20_min} uL.")
                total_v += vol
                _alloc_tip(f"synth_reagent:{mat}", volume_ul=vol)
                operations.append(V3Operation("synthesis_transfer", str((materials.get(mat) or {}).get("vial", mat)), f"{HEATER_PREFIX}{v}", vol))
            if total_v < dead_ul - EPSILON_UL or total_v > cap_ul + EPSILON_UL:
                _add_err(errors, cats, "resource_allocation_errors", f"Reaction {sid} ({v}) total {total_v:.2f} uL outside [{dead_ul}, {cap_ul}] uL.")
            synth_vessels[v] = total_v
        # Match protocol v21: allocate dedicated mixing tips after all reagent additions
        for rxn in rxns:
            v = str(rxn.get("vessel") or "").upper()
            m_reps = int(rxn["mixing_reps"] if rxn.get("mixing_reps") is not None else 3)
            m_vol = float(rxn["mixing_volume_ul"] if rxn.get("mixing_volume_ul") is not None else 15.0)
            if m_reps > 0:
                if m_vol < p20_min - EPSILON_UL or m_vol > p20_max + EPSILON_UL:
                    _add_err(errors, cats, "planning_errors", f"Reaction {v}: mixing_volume_ul {m_vol} outside [{p20_min}, {p20_max}].")
                _alloc_tip(f"synth_mix:{v}")

    # ── Validate dilutions ──
    plate_wells: dict[str, float] = {}
    plate_sample_ids: dict[str, str] = {}
    heater_draws: dict[str, float] = {}
    for item in dilutions:
        well = str(item.get("well") or "").upper()
        sid = str(item.get("sample_id") or "")
        stock = str(item.get("stock") or "")
        factor = float(item.get("factor") or 0.0)
        total = float(item.get("preparation_volume_ul") or 0.0)
        s_ul = float(item.get("stock_ul") or 0.0)
        w_ul = float(item.get("water_ul") or 0.0)

        if well not in PLATE_WELLS:
            _add_err(errors, cats, "resource_allocation_errors", f"Invalid plate well {well!r}.")
        elif well in plate_wells:
            _add_err(errors, cats, "resource_allocation_errors", f"Duplicate plate well {well!r}.")
        if not sid or sid in plate_sample_ids.values():
            _add_err(errors, cats, "sample_mapping_errors", f"Duplicate or empty dilution sample_id {sid!r}.")
        if total <= 0 or total > max_well + EPSILON_UL:
            _add_err(errors, cats, "resource_allocation_errors", f"Well {well} total volume {total} uL exceeds max {max_well} uL.")
        if abs((s_ul + w_ul) - total) > EPSILON_UL:
            _add_err(errors, cats, "planning_errors", f"Well {well} ({sid}): stock_ul ({s_ul}) + water_ul ({w_ul}) != total ({total}).")
        if factor == 0:
            if s_ul > EPSILON_UL or abs(w_ul - total) > EPSILON_UL:
                _add_err(errors, cats, "planning_errors", f"Well {well} ({sid}) water blank must have stock_ul=0 and water_ul={total}.")
        elif factor >= 1.0:
            exp_s = total / factor
            exp_w = total - exp_s
            if abs(s_ul - exp_s) > EPSILON_UL or abs(w_ul - exp_w) > EPSILON_UL:
                _add_err(errors, cats, "planning_errors", f"Well {well} ({sid}) factor {factor}x arithmetic mismatch: got ({s_ul}, {w_ul}), expected ({exp_s:.2f}, {exp_w:.2f}).")
        else:
            _add_err(errors, cats, "planning_errors", f"Well {well} ({sid}) invalid dilution factor {factor}.")

        plate_wells[well] = total
        plate_sample_ids[well] = sid

    # Match protocol v21 tip-allocation order: dispense water to all wells first, then stocks
    for item in dilutions:
        well = str(item.get("well") or "").upper()
        w_ul = float(item.get("water_ul") or 0.0)
        if w_ul > EPSILON_UL:
            if w_ul < p20_min - EPSILON_UL:
                _add_err(errors, cats, "planning_errors", f"Well {well} water_ul {w_ul} below P20 min {p20_min}.")
            _alloc_tip("dilution_water", volume_ul=w_ul)
            operations.append(V3Operation("transfer", str((materials.get("water") or {}).get("vial", "A1")), well, w_ul))

    for item in dilutions:
        well = str(item.get("well") or "").upper()
        stock = str(item.get("stock") or "")
        s_ul = float(item.get("stock_ul") or 0.0)
        if s_ul > EPSILON_UL:
            if s_ul < p20_min - EPSILON_UL:
                _add_err(errors, cats, "planning_errors", f"Well {well} stock_ul {s_ul} below P20 min {p20_min}.")
            if stock.startswith(HEATER_PREFIX):
                tube = stock[len(HEATER_PREFIX):]
                if tube not in synth_vessels:
                    _add_err(errors, cats, "sample_mapping_errors", f"Well {well} draws from {stock}, which was not synthesized.")
                else:
                    heater_draws[tube] = heater_draws.get(tube, 0.0) + s_ul
                src_tok = stock
            elif stock in materials:
                src_tok = str(materials[stock].get("vial", stock))
            else:
                _add_err(errors, cats, "sample_mapping_errors", f"Well {well} references unknown stock {stock!r}.")
                src_tok = stock
            _alloc_tip(f"dilution_stock:{stock}:{well}", volume_ul=s_ul)
            operations.append(V3Operation("transfer", src_tok, well, s_ul))

    for tube, draw in heater_draws.items():
        avail = synth_vessels.get(tube, 0.0)
        if avail - draw < dead_ul - EPSILON_UL:
            _add_err(errors, cats, "resource_allocation_errors", f"Heater tube {tube} draw {draw:.2f} uL from {avail:.2f} uL leaves < {dead_ul} uL dead volume.")

    # ── Validate print jobs ──
    well_print_draws: dict[str, float] = {}
    max_drop = p20_max - print_air_gap
    for idx, job in enumerate(print_jobs, start=1):
        src = str(job.get("source_well") or "").upper()
        positions = [str(p).upper() for p in (job.get("positions") or [])]
        drop_ul = float(job.get("droplet_volume_ul") or 0.0)
        layers = int(job.get("layers") or 1)
        dry_s = float(job.get("drying_interval_s") or 0.0)
        pre_s = float(job.get("pre_stage_delay_s") or 0.0)

        if src not in plate_wells:
            _add_err(errors, cats, "sample_mapping_errors", f"Print job {idx} references unprepared plate well {src!r}.")
        if not positions:
            _add_err(errors, cats, "planning_errors", f"Print job {idx} has no target paper positions.")
        for pos in positions:
            if pos not in PLATE_WELLS:
                _add_err(errors, cats, "resource_allocation_errors", f"Print job {idx} has invalid paper position {pos!r}.")
        if not (p20_min - EPSILON_UL <= drop_ul <= max_drop + EPSILON_UL):
            _add_err(errors, cats, "planning_errors", f"Print job {idx} droplet volume {drop_ul} uL outside [{p20_min}, {max_drop}].")
        if layers < 1:
            _add_err(errors, cats, "planning_errors", f"Print job {idx} layers must be >= 1.")
        if dry_s < 0 or pre_s < 0:
            _add_err(errors, cats, "scheduling_sequencing_errors", f"Print job {idx} negative delay.")

        draw = len(positions) * layers * drop_ul
        well_print_draws[src] = well_print_draws.get(src, 0.0) + draw
        _alloc_tip(f"print:{src}")
        for pos in positions:
            operations.append(V3Operation("print", src, pos, drop_ul, droplets=layers))

    for well, draw in well_print_draws.items():
        if well in plate_wells and draw > plate_wells[well] + EPSILON_UL:
            _add_err(errors, cats, "resource_allocation_errors", f"Plate well {well} print draw {draw:.2f} uL exceeds prepared volume {plate_wells[well]:.2f} uL.")

    synth_summary = None
    if batch and batch.get("reactions"):
        synth_summary = {
            "vessels": [r["vessel"] for r in batch["reactions"]],
            "vessel": batch["reactions"][0]["vessel"],
            "reaction_count": len(batch["reactions"]),
            "temperature_c": batch["temperature_c"],
            "duration_min": batch["duration_min"],
            "cooling_min": batch.get("cooling_min", 0.0),
        }

    plan = V3Plan(
        operations=operations,
        tips=tips_assigned,
        synthesis=synth_summary,
        dilutions=dilutions,
        print_jobs=print_jobs,
        do_synthesis=bool(synth_summary),
        do_dilution=bool(dilutions),
        do_print=bool(print_jobs),
        tips_available=tips_available,
        policy=policy,
    )
    return V3CompiledPlan(
        ok=not errors,
        config=cfg,
        plan=plan,
        errors=errors,
        requirements=[f"Tips needed: {len(tips_assigned)}/{tips_available} ({policy})"],
        error_categories={k: v for k, v in cats.items() if v},
    )


def v3_plan_evidence(compiled: V3CompiledPlan) -> dict[str, Any]:
    wf = (compiled.config.get("v3_workflow") or {}) if compiled else {}
    return {
        "valid": compiled.ok,
        "errors": list(compiled.errors),
        "error_categories": compiled.error_categories,
        "resolved_plan": {
            "do_synthesis": bool(compiled.plan and compiled.plan.do_synthesis),
            "do_dilution": bool(compiled.plan and compiled.plan.do_dilution),
            "do_print": bool(compiled.plan and compiled.plan.do_print),
            "tip_policy": (compiled.config.get("tips") or {}).get("policy"),
            "tips_needed": compiled.plan.tips_needed if compiled.plan else 0,
            "synthesis_batch": wf.get("synthesis_batch"),
            "dilutions": wf.get("dilutions") or [],
            "print_jobs": wf.get("print_jobs") or [],
        },
        "volumes": [
            {
                "well": d["well"],
                "sample_id": d["sample_id"],
                "implemented_stock_ul": d["stock_ul"],
                "implemented_water_ul": d["water_ul"],
                "implemented_total_ul": d["preparation_volume_ul"],
            }
            for d in (wf.get("dilutions") or [])
        ],
    }


# ── Deterministic Plain-Text Plan Reader (02_without_schema) ──────────────────

def read_v3_text_plan(text: str, base: dict[str, Any]) -> dict[str, Any]:
    """Parse a schema-free V3 plan written as JSON-in-text, Markdown tables, or structured prose.

    Never fills missing values from expected targets; returns a normalized V3 plan dict.
    """
    raw = (text or "").strip()
    # If the schema-free agent voluntarily wrote JSON, accept it directly without requiring schema.
    json_match = re.search(r"```(?:json)?\s*\r?\n(\{[\s\S]*?\})\r?\n```", raw, re.I)
    candidate_json = json_match.group(1) if json_match else (raw if raw.startswith("{") and raw.endswith("}") else None)
    if candidate_json:
        try:
            obj = json.loads(candidate_json)
            if isinstance(obj, dict) and any(k in obj for k in ("synthesis_batch", "dilutions", "print_jobs")):
                return obj
        except ValueError:
            pass

    liquids = synth_helpers.liquid_names(base)
    tip_policy = "per_liquid"
    if re.search(r"\bnew_tip_every_transfer\b", raw, re.I):
        tip_policy = "new_tip_every_transfer"
    elif re.search(r"\bsingle_tip\b", raw, re.I):
        tip_policy = "single_tip"

    reactions: list[dict[str, Any]] = []
    dilutions: list[dict[str, Any]] = []
    print_jobs: list[dict[str, Any]] = []

    temp_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:°\s*C|deg\s*C|degrees?\s*C)", raw, re.I)
    dur_m = re.search(
        r"(?:for|hold|heat(?:ing)?(?:\s+for)?|duration\s*[:=]?|°\s*C\s*,)\s*(\d+(?:\.\d+)?)\s*(min(?:ute)?s?|h(?:ours?)?)\b",
        raw, re.I,
    )
    cool_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-\s*)?min(?:ute)?s?\s*(?:post[-\s]*heating\s+)?cool(?:ing)?|cool(?:ing)?(?:\s+period|\s+hold)?\s*(?:of|for|:)?\s*(\d+(?:\.\d+)?)\s*min", raw, re.I)
    mix_m = re.search(r"mix\w*.*?(\d+)\s*(?:x|×|times|reps?).*?(\d+(?:\.\d+)?)\s*(?:µ|u)L", raw, re.I)

    mix_reps = int(mix_m.group(1)) if mix_m else 3
    mix_vol = float(mix_m.group(2)) if mix_m else 15.0
    temp_c = float(temp_m.group(1)) if temp_m else None
    dur_min = None
    if dur_m:
        dur_min = float(dur_m.group(1)) * (60.0 if dur_m.group(2).lower().startswith("h") else 1.0)
    cool_min = 0.0
    if cool_m:
        cool_min = float(cool_m.group(1) or cool_m.group(2) or 0.0)

    def _header_material_key(header: str) -> str | None:
        cleaned = re.sub(r"\([^)]*\)", " ", header)
        cleaned = re.sub(r"\b(?:ul|µl|μl|ml|vol(?:ume)?)\b", " ", cleaned, flags=re.I)
        return liquids.get(re.sub(r"[^a-z0-9]", "", cleaned.lower()))

    def _parse_inline_additions(text_seg: str) -> list[dict[str, Any]]:
        adds = []
        for part in re.split(r"[,;+]|->", text_seg):
            nm = re.search(r"(\d+(?:\.\d+)?)\s*(?:µ|μ|u)L", part, re.I)
            if not nm:
                continue
            vol = float(nm.group(1))
            rest = part[:nm.start()] + " " + part[nm.end():]
            words = re.findall(r"[A-Za-z0-9_]+", rest.lower())
            matched_key = None
            for wlen in range(min(4, len(words)), 0, -1):
                for start_i in range(len(words) - wlen + 1):
                    cand = "".join(words[start_i:start_i + wlen])
                    if cand in liquids:
                        matched_key = liquids[cand]
                        break
                if matched_key:
                    break
            if matched_key and vol > 0:
                adds.append({"material": matched_key, "volume_ul": vol})
        return adds

    # Parse Markdown tables and bullet/prose lines by section (no silent scientific defaults)
    section = "general"
    lines = raw.splitlines()
    table_header: list[str] | None = None
    pending_pre_delay = 0.0

    for line in lines:
        s = line.strip()
        if not s:
            table_header = None
            continue
        low = s.lower()
        if re.match(r"^(?:#{1,4}\s*|\*{2})?(?:stage\s*\d+\s*[-—:]?\s*)?.*synthes", low):
            section = "synthesis"
            table_header = None
        elif re.match(r"^(?:#{1,4}\s*|\*{2})?(?:stage\s*\d+\s*[-—:]?\s*)?.*(?:dilut|sample\s+and\s+control|plate\s+prep)", low):
            section = "dilution"
            table_header = None
        elif re.match(r"^(?:#{1,4}\s*|\*{2})?(?:stage\s*\d+\s*[-—:]?\s*)?.*(?:print|deposition|overprint)", low):
            section = "print"
            table_header = None
            wait_m = re.search(r"wait\s+(\d+(?:\.\d+)?)\s*s", low)
            if wait_m:
                pending_pre_delay = float(wait_m.group(1))

        if section == "print" and not s.startswith("|"):
            wait_m = re.search(r"wait\s+(\d+(?:\.\d+)?)\s*(?:s|sec)", low)
            if wait_m:
                pending_pre_delay = float(wait_m.group(1))

        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if table_header is None:
                table_header = [c.lower() for c in cells]
                continue
            row_map = dict(zip(table_header, cells))
            # Determine table type from headers
            if any("vessel" in h or "tube" in h for h in table_header) and any(
                _header_material_key(h) or "addition" in h for h in table_header
            ):
                vessel_cell = next((row_map[h] for h in table_header if "vessel" in h or "tube" in h), "")
                vm = re.search(r"\b([A-D][1-6])\b", vessel_cell.upper())
                if vm:
                    vessel = vm.group(1)
                    sid = next((row_map[h] for h in table_header if "sample" in h or "id" in h), f"RXN_{vessel}")
                    adds = []
                    add_col = next((row_map[h] for h in table_header if "addition" in h), None)
                    if add_col:
                        adds = _parse_inline_additions(add_col)
                    else:
                        for h, val in row_map.items():
                            key = _header_material_key(h)
                            if key:
                                nm = re.search(r"(\d+(?:\.\d+)?)", val)
                                if nm and float(nm.group(1)) > 0:
                                    adds.append({"material": key, "volume_ul": float(nm.group(1))})
                    if adds:
                        reactions.append({"sample_id": sid, "vessel": vessel, "additions": adds, "mixing_reps": mix_reps, "mixing_volume_ul": mix_vol})
            elif any("well" in h for h in table_header) and any("factor" in h or "stock" in h for h in table_header):
                well_cell = next((row_map[h] for h in table_header if "well" in h), "")
                wm = re.search(r"\b([A-H](?:1[0-2]|[1-9]))\b", well_cell.upper())
                if wm:
                    well = wm.group(1)
                    sid = next((row_map[h] for h in table_header if "sample" in h or "id" in h), f"S_{well}")
                    stock_cell = next((row_map[h] for h in table_header if "stock" in h and "ul" not in h and "vol" not in h), "")
                    fac_cell = next((row_map[h] for h in table_header if "factor" in h), "")
                    tot_cell = next((row_map[h] for h in table_header if "total" in h or "prep" in h), "")
                    sul_cell = next((row_map[h] for h in table_header if "stock" in h and ("ul" in h or "vol" in h)), "")
                    wul_cell = next((row_map[h] for h in table_header if "water" in h or "diluent" in h), "")
                    fm = re.search(r"(\d+(?:\.\d+)?)", fac_cell)
                    tm = re.search(r"(\d+(?:\.\d+)?)", tot_cell)
                    sm = re.search(r"(\d+(?:\.\d+)?)", sul_cell)
                    wmv = re.search(r"(\d+(?:\.\d+)?)", wul_cell)
                    # No silent defaults: require explicit stock, factor, total, stock_ul, and water_ul
                    if stock_cell and fm and tm and sm and wmv:
                        dilutions.append({
                            "sample_id": sid, "stock": stock_cell, "well": well,
                            "factor": float(fm.group(1)), "preparation_volume_ul": float(tm.group(1)),
                            "stock_ul": float(sm.group(1)), "water_ul": float(wmv.group(1)),
                        })
            elif any("paper" in h or "position" in h or "dest" in h for h in table_header):
                src_cell = next((row_map[h] for h in table_header if "source" in h or "well" in h), "")
                pos_cell = next((row_map[h] for h in table_header if "paper" in h or "position" in h or "dest" in h), "")
                sm = re.search(r"\b([A-H](?:1[0-2]|[1-9]))\b", src_cell.upper())
                pos_list = re.findall(r"\b([A-H](?:1[0-2]|[1-9]))\b", pos_cell.upper())
                if sm and pos_list:
                    sid = next((row_map[h] for h in table_header if "sample" in h or "id" in h), f"P_{sm.group(1)}")
                    dm = re.search(r"(\d+(?:\.\d+)?)", next((row_map[h] for h in table_header if "drop" in h or "vol" in h), ""))
                    lm = re.search(r"(\d+)", next((row_map[h] for h in table_header if "layer" in h), ""))
                    drym = re.search(r"(\d+(?:\.\d+)?)", next((row_map[h] for h in table_header if "dry" in h), "0"))
                    prem = re.search(
                        r"(\d+(?:\.\d+)?)",
                        next((row_map[h] for h in table_header if "pre_stage" in h or "pre-stage" in h or "wait" in h or "delay" in h), "0"),
                    )
                    pre_val = float(prem.group(1)) if prem and float(prem.group(1)) > 0 else pending_pre_delay
                    pending_pre_delay = 0.0
                    if dm and lm:
                        print_jobs.append({
                            "sample_id": sid, "source_well": sm.group(1), "positions": pos_list,
                            "droplet_volume_ul": float(dm.group(1)),
                            "layers": int(lm.group(1)),
                            "drying_interval_s": float(drym.group(1)) if drym else 0.0,
                            "pre_stage_delay_s": pre_val,
                        })
        elif section == "synthesis":
            vm = re.search(r"\b(?:tube|vessel)\s*([A-D][1-6])\b", s, re.I)
            if vm:
                adds = _parse_inline_additions(s)
                if adds:
                    sid_m = re.search(r"\(([A-Za-z0-9_\-]+)\)", s)
                    reactions.append({
                        "sample_id": sid_m.group(1) if sid_m else f"RXN_{vm.group(1).upper()}",
                        "vessel": vm.group(1).upper(), "additions": adds,
                        "mixing_reps": mix_reps, "mixing_volume_ul": mix_vol,
                    })

    synth_batch = None
    if reactions and temp_c is not None and dur_min is not None:
        synth_batch = {
            "reactions": reactions,
            "temperature_c": temp_c,
            "duration_min": dur_min,
            "cooling_min": cool_min,
        }
    return {
        "tip_policy": tip_policy,
        "synthesis_batch": synth_batch,
        "dilutions": dilutions,
        "print_jobs": print_jobs,
    }


# ── Independent Scientific Evaluator (V3) ─────────────────────────────────────

def v3_expected_configuration(base: dict[str, Any], target: dict[str, Any]) -> V3CompiledPlan:
    cfg = apply_v3_plan_dict(target, base)
    compiled = compile_v3_plan(cfg)
    if not compiled.ok:
        raise ValueError("V3 target is incompatible with instrument config: " + "; ".join(compiled.errors))
    return compiled


def v3_scientific_checks(compiled: V3CompiledPlan, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    """Objective, deterministic scientific checks for V3 Experiments A, B, and C.

    Independent of whether skills were retrieved.
    """
    evidence = v3_plan_evidence(compiled)
    wf = (compiled.config.get("v3_workflow") or {}) if compiled else {}
    has_synth = bool(target.get("synthesis_batch"))
    has_dil = bool(target.get("dilutions"))
    has_print = bool(target.get("print_jobs"))

    preserved_keys = ("deck", "pipette", "materials", "liquid_handling", "flow_rates", "safety")
    print_release = ("z_mm", "air_gap_ul", "air_gap_height_mm", "push_out_ul", "blow_out", "post_dispense_delay_s")

    checks: dict[str, bool] = {
        "requested_operations_enabled": (
            bool(wf.get("synthesis_batch")) is has_synth
            and bool(wf.get("dilutions")) is has_dil
            and bool(wf.get("print_jobs")) is has_print
        ),
        "instrument_settings_unchanged": all(compiled.config.get(k) == base.get(k) for k in preserved_keys),
        "print_instrument_settings_unchanged": all(
            (compiled.config.get("print") or {}).get(k) == (base.get("print") or {}).get(k) for k in print_release
        ),
        "tip_policy_matches": (compiled.config.get("tips") or {}).get("policy") == target.get("tip_policy", "per_liquid"),
    }

    if has_synth:
        exp_b = target["synthesis_batch"]
        act_b = wf.get("synthesis_batch") or {}
        act_rxns = act_b.get("reactions") or []
        exp_rxns = exp_b["reactions"]
        act_by_v = {r["vessel"]: r for r in act_rxns}
        exp_by_v = {r["vessel"]: r for r in exp_rxns}

        def _same_adds(a_list: list[dict], b_list: list[dict]) -> bool:
            return len(a_list) == len(b_list) and all(
                a["material"] == b["material"] and abs(float(a["volume_ul"]) - float(b["volume_ul"])) <= EPSILON_UL
                for a, b in zip(a_list, b_list)
            )

        checks["synthesis_reaction_count"] = len(act_rxns) == len(exp_rxns)
        checks["synthesis_vessels_and_order"] = set(act_by_v) == set(exp_by_v) and len(act_by_v) == len(act_rxns)
        checks["synthesis_sample_ids_unique"] = len({r.get("sample_id") for r in act_rxns if r.get("sample_id")}) == len(exp_rxns)
        checks["synthesis_additions_and_order_exact"] = (
            set(act_by_v) == set(exp_by_v)
            and all(_same_adds(act_by_v[v]["additions"], exp_by_v[v]["additions"]) for v in exp_by_v)
        )
        checks["synthesis_mixing_matches"] = (
            set(act_by_v) == set(exp_by_v)
            and all(
                int(act_by_v[v].get("mixing_reps", 0)) == int(exp_by_v[v].get("mixing_reps", 3))
                and abs(float(act_by_v[v].get("mixing_volume_ul", 0.0)) - float(exp_by_v[v].get("mixing_volume_ul", 15.0))) <= EPSILON_UL
                for v in exp_by_v
            )
        )
        checks["synthesis_thermal_schedule"] = (
            math.isclose(float(act_b.get("temperature_c") or 0.0), float(exp_b["temperature_c"]), abs_tol=0.01)
            and math.isclose(float(act_b.get("duration_min") or 0.0), float(exp_b["duration_min"]), abs_tol=0.01)
            and math.isclose(float(act_b.get("cooling_min") or 0.0), float(exp_b.get("cooling_min", 0.0)), abs_tol=0.01)
        )

    if has_dil:
        exp_d = target["dilutions"]
        act_d = wf.get("dilutions") or []
        act_by_w = {d["well"]: d for d in act_d}
        exp_by_w = {d["well"]: d for d in exp_d}
        checks["dilution_sample_count"] = len(act_d) == len(exp_d)
        checks["dilution_wells_unique"] = set(act_by_w) == set(exp_by_w) and len(act_by_w) == len(act_d)
        checks["dilution_stocks_and_traceability"] = (
            set(act_by_w) == set(exp_by_w)
            and all(act_by_w[w]["stock"] == exp_by_w[w]["stock"] for w in exp_by_w)
        )
        checks["dilution_factors_and_volumes"] = (
            set(act_by_w) == set(exp_by_w)
            and all(
                abs(float(act_by_w[w]["factor"]) - float(exp_by_w[w]["factor"])) <= EPSILON_UL
                and abs(float(act_by_w[w]["preparation_volume_ul"]) - float(exp_by_w[w]["preparation_volume_ul"])) <= EPSILON_UL
                and abs(float(act_by_w[w]["stock_ul"]) - float(exp_by_w[w]["stock_ul"])) <= EPSILON_UL
                and abs(float(act_by_w[w]["water_ul"]) - float(exp_by_w[w]["water_ul"])) <= EPSILON_UL
                for w in exp_by_w
            )
        )

    if has_print:
        exp_p = target["print_jobs"]
        act_p = wf.get("print_jobs") or []
        checks["print_job_count"] = len(act_p) == len(exp_p)
        act_by_src = {j["source_well"]: j for j in act_p}
        exp_by_src = {j["source_well"]: j for j in exp_p}
        checks["print_sources_and_positions"] = (
            set(act_by_src) == set(exp_by_src)
            and all(set(act_by_src[s]["positions"]) == set(exp_by_src[s]["positions"]) and len(act_by_src[s]["positions"]) == len(exp_by_src[s]["positions"]) for s in exp_by_src)
        )
        checks["print_droplet_volumes_and_layers"] = (
            set(act_by_src) == set(exp_by_src)
            and all(
                abs(float(act_by_src[s]["droplet_volume_ul"]) - float(exp_by_src[s]["droplet_volume_ul"])) <= EPSILON_UL
                and int(act_by_src[s]["layers"]) == int(exp_by_src[s]["layers"])
                and abs(float(act_by_src[s]["drying_interval_s"]) - float(exp_by_src[s]["drying_interval_s"])) <= 0.1
                for s in exp_by_src
            )
        )
        # Verify stage sequencing dynamically from exp_p (no hardcoded delay or droplet thresholds)
        exp_delay_idx = next((i for i, j in enumerate(exp_p) if float(j.get("pre_stage_delay_s") or 0.0) > 0), None)
        if exp_delay_idx is not None:
            exp_delay_s = float(exp_p[exp_delay_idx]["pre_stage_delay_s"])
            base_sources = {j["source_well"] for j in exp_p[:exp_delay_idx]}
            overprint_sources = {j["source_well"] for j in exp_p[exp_delay_idx:]}
            act_order = [j["source_well"] for j in act_p]
            base_max_idx = max((i for i, s in enumerate(act_order) if s in base_sources), default=-1)
            over_min_idx = min((i for i, s in enumerate(act_order) if s in overprint_sources), default=999)
            nonzero_delays = [(i, float(j.get("pre_stage_delay_s") or 0.0)) for i, j in enumerate(act_p) if float(j.get("pre_stage_delay_s") or 0.0) > 0]
            checks["print_overprint_sequence_and_wait"] = bool(
                base_max_idx < over_min_idx
                and len(nonzero_delays) == 1
                and nonzero_delays[0][0] == over_min_idx
                and math.isclose(nonzero_delays[0][1], exp_delay_s, abs_tol=0.1)
            )
        else:
            checks["print_overprint_sequence_and_wait"] = True

    checks["scientific_correctness"] = bool(compiled.ok and all(checks.values()))
    return {"checks": checks, **evidence}


# ── Expanded V3 Efficiency & Skill-Utilization Metrics ────────────────────────

def extract_v3_session_metrics(result: dict[str, Any], folder: Path, primary_status: str) -> dict[str, Any]:
    """Compute expanded per-session efficiency, skill utilization, and error-taxonomy metrics."""
    events_path = folder / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()] if events_path.exists() else []
    calls = result.get("tool_calls") or []
    metrics = result.get("metrics") or {}
    eval_checks = (result.get("evaluation") or {}).get("checks") or {}

    discovery_calls = [c for c in calls if c.get("name") == "list_skills"]
    retrieval_calls = [c for c in calls if c.get("name") == "read_skill"]
    successful_retrievals = [c for c in retrieval_calls if c.get("ok")]

    retrieved_names: list[str] = []
    retrieval_bytes = 0
    for c in successful_retrievals:
        res = c.get("result") or {}
        for m in res.get("modules") or []:
            if m.get("name"):
                retrieved_names.append(m["name"])
            retrieval_bytes += int(m.get("bytes") or 0)
        if not res.get("modules") and res.get("name"):
            retrieved_names.append(res["name"])
            retrieval_bytes += len(str(res.get("procedure") or "").encode("utf-8"))

    skill_seconds = sum(float(c.get("seconds") or 0.0) for c in (*discovery_calls, *retrieval_calls))
    validation_errors = sum(
        c.get("name") in ("set_experiment_plan", "validate_current_configuration") and not c.get("ok")
        for c in calls
    )
    failed_tool_calls = sum(not c.get("ok") for c in calls)
    format_recoveries = sum(e.get("type") == "format_recovery" for e in events)

    # Count granular error categories from failed set_experiment_plan / validate calls and final evaluation
    cat_counts = {
        "planning_errors": 0,
        "resource_allocation_errors": 0,
        "sample_mapping_errors": 0,
        "scheduling_sequencing_errors": 0,
    }
    for c in calls:
        if not c.get("ok"):
            ec = (c.get("result") or {}).get("error_categories") or {}
            for k in cat_counts:
                cat_counts[k] += len(ec.get(k) or [])

    return {
        "experiment": result.get("experiment_id"),
        "condition": result.get("condition"),
        "trial": result.get("trial"),
        "part": result.get("part"),
        "primary_status": primary_status,
        "scientific_correctness": eval_checks.get("scientific_correctness") is True,
        "simulation_success": (result.get("agent_simulation") or {}).get("ok") is True,
        "llm_calls": metrics.get("returned_model_turns", 0),
        "provider_api_requests": metrics.get("provider_api_requests", 0),
        "input_tokens": metrics.get("input_tokens"),
        "output_tokens": metrics.get("output_tokens"),
        "total_tokens": metrics.get("total_tokens"),
        "tool_calls": len(calls),
        "failed_tool_calls": failed_tool_calls,
        "validation_errors": validation_errors,
        "recovery_attempts": format_recoveries + max(0, sum(c.get("name") == "set_experiment_plan" for c in calls) - 1),
        "skill_discovery_calls": len(discovery_calls),
        "skill_retrieval_calls": len(retrieval_calls),
        "distinct_skills_retrieved": sorted(set(retrieved_names)),
        "distinct_skill_count": len(set(retrieved_names)),
        "skill_retrieval_bytes": retrieval_bytes,
        "skill_retrieval_estimated_tokens": round(retrieval_bytes / 4.0, 1),
        "skill_retrieval_seconds": round(skill_seconds, 4),
        "llm_response_seconds": round(float(metrics.get("model_invocation_seconds") or 0.0), 4),
        "total_runtime_seconds": round(float(metrics.get("total_agent_loop_seconds") or 0.0), 4),
        "runtime_excluding_infra_seconds": round(float(metrics.get("agent_loop_excluding_infrastructure_and_pacing_seconds") or 0.0), 4),
        **cat_counts,
    }


def write_v3_metrics_report(root: Path, rows: list[dict[str, Any]], conditions: list[str]) -> dict[str, Any]:
    """Write v3_metrics.csv, v3_metrics.json, and v3_comparison.md separating PASS vs FAIL efficiency."""
    sessions: list[dict[str, Any]] = []
    for row in rows:
        comp_path = root / row["comparison"]
        if not comp_path.exists():
            continue
        comparison = json.loads(comp_path.read_text(encoding="utf-8"))
        for part_num, dirname in ((1, "part1_initial_experiment"), (2, "part2_recalled_experiment")):
            pdir = comp_path.parent / dirname
            rpath = pdir / "results.json"
            if not rpath.exists():
                continue
            res = json.loads(rpath.read_text(encoding="utf-8"))
            status = comparison.get("primary_benchmark", {}).get(f"part{part_num}", {}).get("status", "UNKNOWN")
            sessions.append(extract_v3_session_metrics(res, pdir, status))

    if sessions:
        fields = list(sessions[0].keys())
        with (root / "v3_metrics.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for s in sessions:
                w.writerow({k: (";".join(v) if isinstance(v, list) else v) for k, v in s.items()})

    def _agg(subset: list[dict[str, Any]]) -> dict[str, Any]:
        if not subset:
            return {"sessions": 0}
        def _mean(key: str) -> float | None:
            vals = [float(x[key]) for x in subset if x.get(key) is not None]
            return round(statistics.mean(vals), 2) if vals else None
        return {
            "sessions": len(subset),
            "pass_count": sum(x["primary_status"] == "PASS" for x in subset),
            "pass_rate": round(sum(x["primary_status"] == "PASS" for x in subset) / len(subset), 4),
            "mean_llm_calls": _mean("llm_calls"),
            "mean_total_tokens": _mean("total_tokens"),
            "mean_tool_calls": _mean("tool_calls"),
            "mean_failed_tool_calls": _mean("failed_tool_calls"),
            "mean_validation_errors": _mean("validation_errors"),
            "mean_recovery_attempts": _mean("recovery_attempts"),
            "mean_skill_discovery_calls": _mean("skill_discovery_calls"),
            "mean_skill_retrieval_calls": _mean("skill_retrieval_calls"),
            "mean_skill_retrieval_est_tokens": _mean("skill_retrieval_estimated_tokens"),
            "mean_llm_response_seconds": _mean("llm_response_seconds"),
            "mean_runtime_seconds": _mean("runtime_excluding_infra_seconds"),
            "total_planning_errors": sum(x["planning_errors"] for x in subset),
            "total_resource_allocation_errors": sum(x["resource_allocation_errors"] for x in subset),
            "total_sample_mapping_errors": sum(x["sample_mapping_errors"] for x in subset),
            "total_scheduling_sequencing_errors": sum(x["scheduling_sequencing_errors"] for x in subset),
        }

    by_condition: dict[str, Any] = {}
    for cond in conditions:
        c_all = [s for s in sessions if s["condition"] == cond]
        c_pass = [s for s in c_all if s["primary_status"] == "PASS"]
        by_condition[cond] = {"all_sessions": _agg(c_all), "passing_sessions_only": _agg(c_pass)}

    payload = {"version": V3_VERSION, "by_condition": by_condition, "sessions": sessions}
    write_json(root / "v3_metrics.json", payload)

    md = [
        "# V3 Modular Ablation — Efficiency & Skill-Utilization Comparison",
        "",
        "Passing-only metrics are reported separately from all-session metrics so premature failures are not misread as efficiency gains.",
        "",
        "## Passing Sessions Only (Matched Efficiency)",
        "",
        "| Condition | Pass / Total | Mean LLM Calls | Mean Total Tokens | Mean Tool Calls | Mean Validation Errors | Skill Discoveries | Skill Retrievals | Skill Est. Tokens | Mean Runtime (s) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cond in conditions:
        a = by_condition[cond]["all_sessions"]
        p = by_condition[cond]["passing_sessions_only"]
        md.append(
            f"| {cond} | {a.get('pass_count', 0)}/{a.get('sessions', 0)} | "
            f"{p.get('mean_llm_calls', '-')} | {p.get('mean_total_tokens', '-')} | "
            f"{p.get('mean_tool_calls', '-')} | {p.get('mean_validation_errors', '-')} | "
            f"{p.get('mean_skill_discovery_calls', '-')} | {p.get('mean_skill_retrieval_calls', '-')} | "
            f"{p.get('mean_skill_retrieval_est_tokens', '-')} | {p.get('mean_runtime_seconds', '-')} |"
        )
    (root / "v3_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload
