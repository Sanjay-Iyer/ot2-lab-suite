"""V4: explicit per-reaction ambient synthesis steps and traceable SERS deposition.

Simulation only. The independent target lives in parent-only fixtures, never here.
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from .v3_workflow import (
    V3DilutionSample, V3PrintJob, V3FinalAnswer, V3CompiledPlan as V4CompiledPlan,
    V3Plan as V4Plan, V3Operation as V4Operation, V3TipAssignment as V4TipAssignment,
    HEATER_WELLS, PLATE_WELLS, TIP_ORDER, HEATER_PREFIX, EPSILON_UL, _add_err,
)
from .standardized_support import normalize

V4_INSTRUMENT = "configs/workflows/defaults/ai_agent_v4_nanostar.yaml"


class Addition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal["add"]
    material: str
    volume_ul: float = Field(gt=0)
    single_dispense: bool = False


class Mix(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal["mix"]
    reps: int = Field(ge=1, le=30)
    volume_ul: float = Field(gt=0, le=20)
    reuse_previous_tip: bool = False


class Delay(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal["delay"]
    seconds: float = Field(ge=0, le=86400)


Step = Annotated[Union[Addition, Mix, Delay], Field(discriminator="kind")]


class Reaction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sample_id: str = Field(min_length=1)
    vessel: str = Field(pattern=r"^[A-D][1-6]$")
    steps: list[Step] = Field(min_length=1, max_length=30)


class AmbientBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["per_reaction_ambient"]
    ambient_min_c: float = Field(ge=4, le=95)
    ambient_max_c: float = Field(ge=4, le=95)
    reactions: list[Reaction] = Field(min_length=1, max_length=24)


class V4ScientificPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    tip_policy: Literal["per_liquid"]
    synthesis_batch: AmbientBatch
    dilutions: list[V3DilutionSample]
    print_jobs: list[V3PrintJob]
    final_drying_s: float = Field(ge=0, le=86400)


class V4FinalAnswer(V3FinalAnswer):
    proposed_plan: V4ScientificPlan | None = None


def is_v4_config(config):
    return isinstance(config, dict) and int(config.get("protocol_version") or 0) == 22


def parse_v4_final_answer(text):
    payload = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*\n([\s\S]*?)\n```", payload)
    return V4FinalAnswer.model_validate_json(fence.group(1) if fence else payload).model_dump(), bool(fence)


def apply_v4_plan_dict(plan, base):
    doc = V4ScientificPlan.model_validate(plan).model_dump()
    cfg = copy.deepcopy(base)
    cfg["protocol_version"] = 22
    cfg["tips"]["policy"] = doc.pop("tip_policy")
    ids = {r["sample_id"]: r["vessel"] for r in doc["synthesis_batch"]["reactions"]}
    for reaction in doc["synthesis_batch"]["reactions"]:
        reaction["additions"] = [dict(material=s["material"], volume_ul=s["volume_ul"])
                                 for s in reaction["steps"] if s["kind"] == "add"]
    for dilution in doc["dilutions"]:
        if dilution["stock"] in ids:
            dilution["stock"] = "heater:" + ids[dilution["stock"]]
    cfg["v4_workflow"] = doc
    cfg["run_modes"] = dict(dry_run=False, do_dilution=bool(doc["dilutions"]), do_print=bool(doc["print_jobs"]))
    cfg["print"]["enabled"] = bool(doc["print_jobs"])
    return cfg


def canonical_v4_science_projection(config):
    """Compare physical instructions while retaining the requested synthesis IDs.

    Dilution/job sample_id values are free-form display labels; their physical
    identity is carried by stock, well, source_well and positions. Exact Part 2
    configuration/protocol reproduction is assessed separately without this
    normalization.
    """
    workflow = copy.deepcopy(config.get("v4_workflow") or {})
    for dilution in workflow.get("dilutions", []):
        dilution.pop("sample_id", None)
    workflow["dilutions"] = sorted(workflow.get("dilutions", []), key=lambda d: d["well"])
    stages, jobs, pause = [], [], 0
    for job in workflow.pop("print_jobs", []):
        job.pop("sample_id", None)
        delay = job.pop("pre_stage_delay_s", 0)
        if delay and jobs:
            stages.append(dict(delay=pause, jobs=sorted(jobs, key=lambda j: j["source_well"])))
            jobs = []
        if delay:
            pause = delay
        job["positions"].sort()
        jobs.append(job)
    if jobs:
        stages.append(dict(delay=pause, jobs=sorted(jobs, key=lambda j: j["source_well"])))
    workflow["print_stages"] = stages
    return normalize(dict(tip_policy=config["tips"]["policy"], workflow=workflow))


def read_v4_text_plan(text, base):
    """Schema-free JSON or explicit Markdown tables; no fixture/default recipe completion.

    Tables use the interface's literal field names as headers. Reaction-step tables
    contain sample_id, vessel, kind and the fields appropriate to each step. Separate
    dilution and print tables contain their public fields. Scalars are explicit lines.
    """
    candidates = [text.strip()]
    for match in re.finditer(r"```(?:json)?\s*\n([\s\S]*?)```", text):
        candidates.append(match.group(1).strip())
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict) and "synthesis_batch" in value:
                return value  # no schema enforcement in this condition
        except (ValueError, TypeError):
            pass
    plan = {"tip_policy": "", "synthesis_batch": {"reactions": []}, "dilutions": [], "print_jobs": []}
    for key in ("tip_policy", "mode", "ambient_min_c", "ambient_max_c", "final_drying_s"):
        found = re.search(rf"(?im)^\s*{key}\s*:\s*([^\n]+)", text)
        if found:
            value = found.group(1).strip()
            target = plan if key in {"tip_policy", "final_drying_s"} else plan["synthesis_batch"]
            target[key] = float(value) if key.endswith(("_c", "_s")) else value
    reactions = {}
    headers = None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            headers = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r"[:\- ]+", c) for c in cells):
            continue
        if headers is None:
            headers = cells
            continue
        if len(cells) != len(headers):
            raise ValueError("Incomplete plain-text table row")
        row = {k: v for k, v in zip(headers, cells) if v not in ("", "—", "-")}
        for key in list(row):
            if key in {"single_dispense", "reuse_previous_tip"}:
                if row[key].lower() not in {"true", "false"}:
                    raise ValueError("Boolean table entries must explicitly be true or false")
                row[key] = row[key].lower() == "true"
            elif key in {"reps", "layers"}:
                row[key] = int(row[key])
            elif key.endswith(("_ul", "_s")) or key in {"factor", "seconds"}:
                row[key] = float(row[key])
        if "kind" in row:
            ident = (row.pop("sample_id"), row.pop("vessel"))
            reactions.setdefault(ident, []).append(row)
        elif "source_well" in row:
            row["positions"] = re.findall(r"[A-H](?:1[0-2]|[1-9])\b", row["positions"])
            plan["print_jobs"].append(row)
        elif "well" in row:
            plan["dilutions"].append(row)
    plan["synthesis_batch"]["reactions"] = [dict(sample_id=sid, vessel=v, steps=steps) for (sid, v), steps in reactions.items()]
    if not reactions:
        raise ValueError("No explicit ambient reaction-step plan was supplied")
    return plan


def compile_v4_plan(config: dict[str, Any]) -> V4CompiledPlan:
    """Validate and deterministically compile a protocol v22 configuration."""
    cfg = copy.deepcopy(config)
    raw = copy.deepcopy(cfg.get("v4_workflow") or {})
    raw["tip_policy"] = (cfg.get("tips") or {}).get("policy")
    for reaction in (raw.get("synthesis_batch") or {}).get("reactions", []):
        reaction.pop("additions", None)
    try:
        cfg = apply_v4_plan_dict(raw, cfg)
    except (ValueError, TypeError, KeyError) as exc:
        return V4CompiledPlan(False, cfg, None, [str(exc)])
    errors: list[str] = []
    cats: dict[str, list[str]] = {
        "planning_errors": [],
        "resource_allocation_errors": [],
        "sample_mapping_errors": [],
        "scheduling_sequencing_errors": [],
    }
    wf = cfg.get("v4_workflow") or {}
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
    tips_assigned: list[V4TipAssignment] = []

    max_liquid = max(p20_min, p20_max - air_gap)

    def _alloc_tip(group: str, *, volume_ul: float = 0.0) -> None:
        eff = "single_tip" if policy == "single_tip" else group
        if policy == "new_tip_every_transfer":
            chunks = int(math.ceil(volume_ul / max_liquid)) if volume_ul > EPSILON_UL else 1
            for _ in range(max(1, chunks)):
                if not tip_queue:
                    _add_err(errors, cats, "resource_allocation_errors", "Tip rack exhausted (>96 tips needed).")
                    return
                tips_assigned.append(V4TipAssignment(tip=tip_queue.pop(0), group=eff))
            return
        if eff not in used_groups:
            if not tip_queue:
                _add_err(errors, cats, "resource_allocation_errors", "Tip rack exhausted (>96 tips needed).")
                return
            t = tip_queue.pop(0)
            used_groups[eff] = t
            tips_assigned.append(V4TipAssignment(tip=t, group=eff))

    operations: list[V4Operation] = []
    batch = wf.get("synthesis_batch")
    dilutions = wf.get("dilutions") or []
    print_jobs = wf.get("print_jobs") or []

    if not batch and not dilutions and not print_jobs:
        _add_err(errors, cats, "planning_errors", "V4 workflow has no synthesis_batch, dilutions, or print_jobs.")

    # Per-reaction steps: no heater command and no shared-batch mixing pass.
    synth_vessels = {}
    if cfg.get("simulation_only") is not True:
        _add_err(errors, cats, "planning_errors", "V4 is simulation-only.")
    if not (4 <= batch["ambient_min_c"] <= batch["ambient_max_c"] <= 95):
        _add_err(errors, cats, "planning_errors", "Invalid ambient temperature interval.")
    synth_gap = float(lh.get("synthesis_air_gap_ul", 0))
    if not (0 <= synth_gap < p20_max):
        _add_err(errors, cats, "planning_errors", "Invalid synthesis air gap.")
    synth_ids = set()
    for rxn in batch["reactions"]:
        v, sid = rxn["vessel"], rxn["sample_id"]
        if v in synth_vessels or sid in synth_ids:
            _add_err(errors, cats, "sample_mapping_errors", "Duplicate reaction tube or sample ID.")
        synth_ids.add(sid)
        total_v = 0.0
        previous = None
        for index, step in enumerate(rxn["steps"]):
            kind = step["kind"]
            if kind == "add":
                mat, vol = step["material"], step["volume_ul"]
                if mat not in materials or vol < p20_min - EPSILON_UL:
                    _add_err(errors, cats, "planning_errors", f"Invalid addition in {sid}: {mat}, {vol} uL.")
                if step["single_dispense"] and vol > p20_max - synth_gap + EPSILON_UL:
                    _add_err(errors, cats, "planning_errors", "Single dispense exceeds liquid plus air-gap capacity.")
                group = f"synth_reaction:{v}:{mat}" if step["single_dispense"] else f"synth_reagent:{mat}"
                _alloc_tip(group, volume_ul=vol)
                total_v += vol
                operations.append(V4Operation("synthesis_transfer", str((materials.get(mat) or {}).get("vial", mat)), f"{HEATER_PREFIX}{v}", vol))
            elif kind == "mix":
                if step["volume_ul"] < p20_min - EPSILON_UL or step["volume_ul"] > total_v + EPSILON_UL:
                    _add_err(errors, cats, "planning_errors", f"Mix volume invalid in {sid}.")
                if step["reuse_previous_tip"]:
                    if not previous or previous["kind"] != "add" or not previous.get("single_dispense"):
                        _add_err(errors, cats, "planning_errors", "Immediate mixing must reuse a dedicated single-addition tip.")
                else:
                    _alloc_tip(f"synth_mix:{v}:{index}")
            previous = step
        if total_v < dead_ul or total_v > cap_ul:
            _add_err(errors, cats, "resource_allocation_errors", f"Reaction {sid} exceeds tube capacity/reserve.")
        synth_vessels[v] = total_v

    # ── Validate dilutions ──
    plate_wells: dict[str, float] = {}
    plate_sample_ids: dict[str, str] = {}
    heater_draws: dict[str, float] = {}
    plate_source_draws = {}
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

        if stock.startswith("plate:") and stock[6:] not in plate_wells:
            _add_err(errors, cats, "sample_mapping_errors", "Plate stock must be prepared before its dependent dilution.")
        plate_wells[well] = total
        plate_sample_ids[well] = sid

    # Match protocol v22 tip-allocation order: dispense water to all wells first, then stocks
    for item in dilutions:
        well = str(item.get("well") or "").upper()
        w_ul = float(item.get("water_ul") or 0.0)
        if w_ul > EPSILON_UL:
            if w_ul < p20_min - EPSILON_UL:
                _add_err(errors, cats, "planning_errors", f"Well {well} water_ul {w_ul} below P20 min {p20_min}.")
            _alloc_tip("dilution_water", volume_ul=w_ul)
            operations.append(V4Operation("transfer", str((materials.get("water") or {}).get("vial", "A1")), well, w_ul))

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
            elif stock.startswith("plate:"):
                src_tok = stock
                source = stock[6:]
                plate_source_draws[source] = plate_source_draws.get(source, 0) + s_ul
            elif stock in materials:
                src_tok = str(materials[stock].get("vial", stock))
            else:
                _add_err(errors, cats, "sample_mapping_errors", f"Well {well} references unknown stock {stock!r}.")
                src_tok = stock
            _alloc_tip(f"dilution_stock:{stock}:{well}", volume_ul=s_ul)
            operations.append(V4Operation("transfer", src_tok, well, s_ul))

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
            operations.append(V4Operation("print", src, pos, drop_ul, droplets=layers))

    for well, draw in plate_source_draws.items():
        well_print_draws[well] = well_print_draws.get(well, 0) + draw
    for well, draw in well_print_draws.items():
        if well in plate_wells and draw + float(safety.get("plate_dead_volume_ul", 0)) > plate_wells[well] + EPSILON_UL:
            _add_err(errors, cats, "resource_allocation_errors", f"Plate well {well} print draw {draw:.2f} uL exceeds prepared volume {plate_wells[well]:.2f} uL.")

    source_draws = {name: 0.0 for name in materials}
    for rxn in batch["reactions"]:
        for addition in rxn["additions"]:
            if addition["material"] in source_draws:
                source_draws[addition["material"]] += addition["volume_ul"]
    for dilution in dilutions:
        source_draws["water"] += dilution["water_ul"]
        if dilution["stock"] in source_draws:
            source_draws[dilution["stock"]] += dilution["stock_ul"]
    for name, draw in source_draws.items():
        mat = materials[name]
        if draw + mat["dead_volume_ul"] > mat["virtual_available_ul"] + EPSILON_UL:
            _add_err(errors, cats, "resource_allocation_errors", f"Insufficient virtual {name} stock including reserve.")

    synth_summary = None
    if batch and batch.get("reactions"):
        synth_summary = {
            "vessels": [r["vessel"] for r in batch["reactions"]],
            "vessel": batch["reactions"][0]["vessel"],
            "reaction_count": len(batch["reactions"]),
            "mode": batch["mode"],
            "ambient_min_c": batch["ambient_min_c"],
            "ambient_max_c": batch["ambient_max_c"],
        }

    plan = V4Plan(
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
    return V4CompiledPlan(
        ok=not errors,
        config=cfg,
        plan=plan,
        errors=errors,
        requirements=[f"Tips needed: {len(tips_assigned)}/{tips_available} ({policy})"],
        error_categories={k: v for k, v in cats.items() if v},
    )


def v4_plan_evidence(compiled: V4CompiledPlan) -> dict[str, Any]:
    wf = (compiled.config.get("v4_workflow") or {}) if compiled else {}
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


def v4_expected_configuration(base, target):
    compiled = compile_v4_plan(apply_v4_plan_dict(target, base))
    if not compiled.ok:
        raise ValueError("V4 target is infeasible: " + "; ".join(compiled.errors))
    return compiled


def v4_scientific_checks(compiled, base, target, request=None):
    """Parent-only semantic requirements; no reference knowledge is sent to agents."""
    expected = v4_expected_configuration(base, target)
    from .evaluation_semantics import assess_configuration
    if request is None:
        import yaml
        from src.agents.dye_demo.model import REPO
        requests = yaml.safe_load((REPO / 'configs/experiments/nanodrop_synthesis_v4/requests.yaml').read_text(encoding='utf-8'))['experiments']
        targets = yaml.safe_load((REPO / 'configs/experiments/nanodrop_synthesis_v4/expected.yaml').read_text(encoding='utf-8'))['experiments']
        request = next((requests[key] for key, value in targets.items() if value == target), '')
    assessment = assess_configuration(compiled.config, expected.config, request)
    def satisfied(*prefixes):
        return all(r['status'] not in ('FAIL','NOT_EVALUATED') for r in assessment['checks']
                   if r['mandatory'] and any(r['check_id'].startswith(p) for p in prefixes))
    checks = {
        "instrument_settings_unchanged": satisfied('instrument/','material/'),
        "print_calibration_unchanged": satisfied('print_calibration'),
        "tip_policy_exact": compiled.config["tips"] == expected.config["tips"],
        "synthesis_steps_and_sample_ids_exact": satisfied('reaction/'),
        "dilution_sources_volumes_and_concentrations_exact": satisfied('preparation/'),
        "deposition_mapping_layers_and_timing_exact": satisfied('deposition/'),
        "final_drying_exact": satisfied('deposition/final_drying'),
        "resource_plan_valid": compiled.ok,
    }
    checks["scientific_correctness"] = assessment['passed']
    return dict(checks=checks, scientific_assessment=assessment,
                expected_plan=v4_plan_evidence(expected), actual_plan=v4_plan_evidence(compiled))


def plain_v4_plan(plan):
    """Test-driver serializer for the public schema-free Markdown interface."""
    lines = [f"tip_policy: {plan['tip_policy']}", f"final_drying_s: {plan['final_drying_s']}"]
    batch = plan["synthesis_batch"]
    lines += [f"{key}: {batch[key]}" for key in ("mode", "ambient_min_c", "ambient_max_c")]

    def table(rows, columns):
        def cell(value):
            return json.dumps(value) if isinstance(value, (bool, list)) else str(value)
        return ["", "| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |", *[
            "| " + " | ".join(cell(row[key]) if key in row else "" for key in columns) + " |" for row in rows], ""]

    steps = [dict(sample_id=r["sample_id"], vessel=r["vessel"], **step)
             for r in batch["reactions"] for step in r["steps"]]
    lines += table(steps, ["sample_id", "vessel", "kind", "material", "volume_ul", "single_dispense", "reps", "reuse_previous_tip", "seconds"])
    lines += table(plan["dilutions"], ["sample_id", "stock", "well", "factor", "preparation_volume_ul", "stock_ul", "water_ul"])
    lines += table(plan["print_jobs"], ["sample_id", "source_well", "positions", "droplet_volume_ul", "layers", "drying_interval_s", "pre_stage_delay_s"])
    return "\n".join(lines)


