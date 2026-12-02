"""Deterministic checks for the dye demo.

The LLM proposes; this module decides whether a plan is physically possible.
Errors block a proposal or a run. Warnings are shown but do not block.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from src.agents.dye_demo.limits import MAX_DROPS_PER_POSITION, MAX_REPLICATES, max_vial_air_gap

from src.agents.dye_demo.model import (
    DECK_SLOTS,
    LABWARE_NAMES,
    LABWARE_ROLES,
    ROWS,
    TIP_ORDER,
    TIP_POLICIES,
    VIAL_NAMES,
    FieldError,
    fmt_factor,
    fmt_num,
    fmt_ul,
    is_off_deck,
    liquid_handling,
    normalize_drops_at,
    normalize_paper_column_list,
    normalize_print_source,
    normalize_source_map,
    occupancy,
    positions_text,
    required_roles,
    slot_of,
    well_geometry,
)
from src.agents.dye_demo.plan import (
    build_plan,
    droplet_volumes,
    explicit_paper_rows,
    factors_of,
    mixes_dilutions,
    print_map,
    steps_enabled,
    well_area_mm2,
)
from src.agents.dye_demo import synthesis as synthesis_stage

REQUIRED_SECTIONS = ("deck", "pipette", "materials", "dilution", "mixing", "print", "tips", "safety")

# Progressive validation. The same checks run at every step; what differs is WHEN an error blocks.
#   HARD (blocks an edit): a value that is never valid whatever else changes - a malformed or impossible value, a
#     schema problem, two labware in one slot, dye and water in one vial, a pipette/well/drop limit exceeded, a
#     dictated print map printing one paper position twice. These keep the editable plan physically sane.
#   RUN REQUIREMENTS (block only a run): everything that depends on how settings combine or on what is still missing -
#     enough tips, liquid deep enough for the tip, labware the enabled steps need on the deck, a print source that
#     resolves, paper rows for every printed sample, room on the paper, dye/water transfers above the P20 minimum for
#     the chosen factor and volume. A scientist may build the plan in any order; the run waits until they all hold.
HARD_CODES = frozenset({
    "config.sections", "deck.missing", "deck.slot", "deck.collision",
    "materials.role", "materials.vial", "materials.same_vial",
    "dilution.factors", "dilution.count", "dilution.factor_below_1", "dilution.rows", "dilution.start_row",
    "dilution.column", "dilution.total_volume", "dilution.prepared_volume",
    "mixing.values", "mixing.volume", "mixing.reps",
    "liquid_handling.height", "liquid_handling.air_gap", "liquid_handling.shake",
    "print.volume", "print.volume_below_min", "print.volume_over_max", "print.droplets_per_spot", "print.replicates",
    "print.paper_column", "print.paper_rows", "print.source_map", "print.source", "print.columns", "print.drops_at",
    "tips.start_tip", "tips.policy",
})


def hard_errors(report: "Report") -> list["Issue"]:
    """The errors that block an edit (HARD_CODES)."""
    return [issue for issue in report.errors if issue.code in HARD_CODES]


def run_requirements(report: "Report") -> list["Issue"]:
    """The errors that block only a run: what the plan still needs before it can execute."""
    return [issue for issue in report.errors if issue.code not in HARD_CODES]
_WHY_REQUIRED = {
    "plate": "the dilutions are made in it and printing draws from it",
    "paper": "printing needs the paper",
    "tuberack": "making dilutions draws dye and water from its vials",
    "tiprack": "every step needs P20 tips",
}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


@dataclass
class Report:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, code: str, message: str) -> None:
        self.errors.append(Issue(code, message))

    def warn(self, code: str, message: str) -> None:
        self.warnings.append(Issue(code, message))

    def error_messages(self) -> list[str]:
        return [issue.message for issue in self.errors]


@dataclass(frozen=True)
class DeckConflict:
    """Two or more labware ending up in one slot.

    movers are labware whose slot this change sets to `slot`; occupants were
    already there and are not being moved.
    """

    slot: int
    movers: tuple[str, ...]
    occupants: tuple[str, ...]


def deck_conflicts(before: dict[str, Any], after: dict[str, Any]) -> list[DeckConflict]:
    conflicts = []
    for slot, roles in occupancy(after).items():
        if len(roles) < 2:
            continue
        movers = tuple(role for role in roles if slot_of(before, role) != slot)
        occupants = tuple(role for role in roles if slot_of(before, role) == slot)
        conflicts.append(DeckConflict(slot, movers, occupants))
    return conflicts


def free_slots(config: dict[str, Any]) -> list[int]:
    taken = occupancy(config)
    return [slot for slot in DECK_SLOTS if slot not in taken]


def off_deck_blocker(config: dict[str, Any], role: str) -> str | None:
    """Why `role` cannot go OFF DECK with this plan (a step that runs needs it), or None when it can."""
    try:
        do_dilution, do_print = steps_enabled(config)
    except (TypeError, ValueError):
        return None
    return _WHY_REQUIRED[role] if role in required_roles(do_dilution, do_print) else None


def validate(config: dict[str, Any], *, printed_positions: Iterable[str] = ()) -> Report:
    report = Report()
    printed_positions = {str(position) for position in printed_positions}
    missing = [name for name in REQUIRED_SECTIONS if not isinstance(config.get(name), dict)]
    if missing:
        report.error("config.sections", "missing section(s): " + ", ".join(missing))
        return report
    safety = config["safety"]
    p20_max = float(safety.get("p20_max_volume_ul", 20.0))
    p20_min = float(safety.get("p20_min_volume_ul", 1.0))
    max_fill = float(safety.get("max_well_fill_ul", 340.0))

    try:
        do_dilution, do_print = steps_enabled(config)
    except (TypeError, ValueError):
        do_dilution, do_print = True, True
    _check_deck(config, report)
    if do_dilution:
        _check_materials(config, report)
    _check_dilution(config, report, p20_min, max_fill)
    if do_dilution or synthesis_stage.synthesis_enabled(config):
        _check_mixing(config, report, p20_max)
    _check_liquid_handling(config, report, p20_min, p20_max)
    if do_print:
        _check_print(config, report, p20_min, p20_max)
    _check_tip_fields(config, report)
    # protocol v20: the hot-plate synthesis stage and dilution.stock (nothing to check when neither is set)
    for code, message in synthesis_stage.problems(config, p20_min=p20_min):
        report.error(code, message)
    if report.errors:
        return report       # the plan-level checks below need a well-formed config

    plan = build_plan(config, occupied=printed_positions)
    if not plan.do_dilution and not plan.do_print and plan.synthesis is None:
        report.error("steps.none", "nothing to run: both the dilution step and the print step are off")
    if plan.do_dilution:
        product = synthesis_stage.product_problem(config, sum(
            op.volume_ul for op in plan.operations if op.kind == "transfer" and op.role == "sample"))
        if product:
            report.error(*product)
    for issue in plan.print_issues:
        report.error("print.layout", issue)
    if plan.do_print and not plan.print_positions and not plan.print_issues:
        report.error("print.nothing", "printing is on, but nothing would print: name what to print and where")
    if plan.tips_short:
        # the last start tip with enough fresh tips after it ("start from tip H12" on a 10-tip plan: G11)
        latest = f" ({TIP_ORDER[-plan.tips_needed]} is the latest that fits)" if plan.tips_needed <= len(TIP_ORDER) \
            else ""
        report.error(
            "tips.insufficient",
            f"this plan needs {plan.tips_needed} tips but only {plan.tips_available} remain from "
            f"{plan.start_tip}; start from an earlier tip{latest} or load a fresh rack",
        )
    elif plan.next_tip is not None and 0 < len(TIP_ORDER) - TIP_ORDER.index(plan.next_tip) < 8:
        remaining = len(TIP_ORDER) - TIP_ORDER.index(plan.next_tip)
        report.warn("tips.low", f"only {remaining} unused tips will remain after this run")
    if config["tips"].get("return_tips"):
        report.warn("tips.returned", "used tips go back into the rack; they are contaminated, "
                                     "so a later run must start after them")
    if plan.policy == "single_tip":
        liquids = ({op.role for op in plan.operations if op.kind == "transfer"}
                   | {op.source for op in plan.operations if op.kind == "print"})
        if len(liquids) > 1:     # a demo convenience: water, dye and every dilution share the tip
            report.warn("tips.single_tip", "One tip will be reused for the entire run. This can cause "
                                           "cross-contamination.")
    _check_dilution_mix(config, plan, report)
    _check_print_liquid(config, plan, report)
    positions = [op.destination for op in plan.operations if op.kind == "print"]
    if len(positions) != len(set(positions)):
        report.error("print.duplicate_positions", "two print steps target the same paper position")
    if plan.do_dilution and not mixes_dilutions(config) and any(well.solvent_ul > 0.01 for well in plan.wells):
        report.warn("dilution.not_mixed", "mixing is off, so the dilution wells are not mixed after they are made "
                                          "(printing does not mix either)")
    if plan.do_print and plan.mapped:
        existing = [source.well for source in plan.print_sources if not source.made_here]
        if existing:
            report.warn(
                "print.assumes_sources",
                f"plate well{'s' if len(existing) > 1 else ''} {', '.join(existing)} must already hold the liquid "
                f"to print (this run does not make {'them' if len(existing) > 1 else 'it'})",
            )
    elif plan.do_print and not plan.do_dilution and plan.wells:
        report.warn(
            "print.assumes_prepared",
            f"this run does not make dilutions: it assumes plate wells "
            f"{positions_text([well.well for well in plan.wells], limit=len(plan.wells) + 1)} already hold them "
            f"({fmt_ul(plan.source_volume_ul)} each)",
        )
    if plan.do_dilution and (config["dilution"].get("prepared_volume_ul") not in (None, "")):
        report.warn("dilution.prepared_ignored",
                    "the 'volume now in each prepared well' is ignored because this run makes the dilutions")
    reused = sorted({op.destination for op in plan.operations if op.kind == "print"}
                    & {str(position) for position in printed_positions})
    if reused:
        report.warn("print.positions_reused",
                    "paper position(s) already printed earlier in this session: " + ", ".join(reused))
    return report


# ── individual checks ───────────────────────────────────────────────────────────

def _check_deck(config: dict[str, Any], report: Report) -> None:
    deck = config["deck"]
    for role in LABWARE_ROLES:
        spec = deck.get(role)
        if not isinstance(spec, dict) or "slot" not in spec:
            report.error("deck.missing", f"the deck must define the {LABWARE_NAMES[role]} with a slot")
            continue
        slot = spec["slot"]
        if is_off_deck(slot):
            continue
        if isinstance(slot, bool) or not isinstance(slot, int) or slot not in DECK_SLOTS:
            report.error("deck.slot", f"the {LABWARE_NAMES[role]} must be in slot 1-11 or OFF DECK "
                                      f"(12 is the trash), got {slot!r}")
    for slot, roles in occupancy(config).items():
        if len(roles) > 1:
            names = " and the ".join(LABWARE_NAMES[role] for role in roles)
            report.error("deck.collision", f"slot {slot} cannot hold both the {names}")
    try:
        do_dilution, do_print = steps_enabled(config)
    except (TypeError, ValueError):
        return
    for role in sorted(required_roles(do_dilution, do_print), key=LABWARE_ROLES.index):
        if is_off_deck(slot_of(config, role)):
            report.error("deck.required_off_deck",
                         f"the {LABWARE_NAMES[role]} is OFF DECK, but {_WHY_REQUIRED[role]}")


def _check_materials(config: dict[str, Any], report: Report) -> None:
    materials = config["materials"]
    for role in ("solvent", "sample"):
        matches = [name for name, spec in materials.items()
                   if isinstance(spec, dict) and spec.get("role") == role]
        if len(matches) != 1:
            report.error("materials.role", f"exactly one material must have role {role!r}, got {matches}")
    vials = []
    for name, spec in materials.items():
        vial = str((spec or {}).get("vial", "")).upper()
        vials.append(vial)
        if vial not in VIAL_NAMES:
            report.error("materials.vial", f"materials.{name}.vial must be A1-B4 on the 8-vial rack")
    if len(set(vials)) != len(vials):
        report.error("materials.same_vial", "the dye and the water must be in different vials")


def _check_dilution(config: dict[str, Any], report: Report, p20_min: float, max_fill: float) -> None:
    dilution = config["dilution"]
    try:
        do_dilution, do_print = steps_enabled(config)
    except (TypeError, ValueError):
        do_dilution, do_print = True, True
    # The dilution series (factors, rows, plate column) matters when this run makes it, or when printing follows
    # the series rows. A print map names its own source wells, so a print-only map run needs no series at all.
    if not (do_dilution or (do_print and print_map(config) is None)):
        _check_volumes(config, report, max_fill)
        return
    raw = dilution.get("factors")
    factors = factors_of(config)
    if not isinstance(raw, list) or len(factors) != len(raw):
        report.error("dilution.factors", "dilution factors must be a list of numbers")
        return
    if not 1 <= len(factors) <= len(ROWS):
        report.error("dilution.count", f"1 to 8 dilutions are possible, got {len(factors)}")
    if any(factor < 1 for factor in factors):
        report.error("dilution.factor_below_1", "every dilution factor must be 1× or greater (1× is neat stock)")
    explicit_rows = dilution.get("rows")
    if isinstance(explicit_rows, (list, tuple)) and explicit_rows:
        rows = [str(r).strip().upper() for r in explicit_rows]
        if any(r not in ROWS for r in rows):
            report.error("dilution.rows", f"all dilution rows must be A-H, got {explicit_rows!r}")
        elif do_dilution and len(set(rows)) != len(factors):
            # Making dilutions puts one factor in each selected row; printing from rows that already hold liquid
            # does not need a factor for every row.
            report.error("dilution.rows_count",
                         f"making dilutions puts one factor in each selected row, but {len(set(rows))} row"
                         f"{'s are' if len(set(rows)) != 1 else ' is'} selected for {len(factors)} factor"
                         f"{'s' if len(factors) != 1 else ''}")
    else:
        start_row = str(dilution.get("start_row", "A")).upper()
        if start_row not in ROWS:
            report.error("dilution.start_row", f"the dilution start row must be A-H, got {start_row!r}")
        elif ROWS.index(start_row) + len(factors) > len(ROWS):
            report.error("dilution.past_row_h",
                         f"{len(factors)} dilutions starting at row {start_row} run past row H")
    column = str(dilution.get("plate_column", ""))
    if not column.isdigit() or not 1 <= int(column) <= 12:
        report.error("dilution.column", f"the dilution plate column must be 1-12, got {column!r}")
    _check_volumes(config, report, max_fill, factors=factors, p20_min=p20_min)


def _check_volumes(config: dict[str, Any], report: Report, max_fill: float, *, factors: list[float] | None = None,
                   p20_min: float = 1.0) -> None:
    dilution = config["dilution"]
    try:
        total = float(dilution.get("total_volume_ul", 0) or 0)
    except (TypeError, ValueError):
        total = 0.0
    if not 0 < total <= max_fill:
        report.error("dilution.total_volume",
                     f"total_volume_ul must be in (0, {fmt_num(max_fill)}] µL, got {dilution.get('total_volume_ul')!r}")
        return
    prepared = dilution.get("prepared_volume_ul")
    try:
        making = steps_enabled(config)[0]
    except (TypeError, ValueError):
        making = True
    if prepared not in (None, "") and not making:
        try:
            prepared_ul = float(prepared)
        except (TypeError, ValueError):
            prepared_ul = -1.0
        if not 0 < prepared_ul <= max_fill:
            report.error("dilution.prepared_volume",
                         f"the volume now in each prepared well must be in (0, {fmt_num(max_fill)}] µL")
    if not dilution.get("enabled", True) or not factors:
        return
    for factor in factors:
        if factor < 1:
            continue
        dye, water = total / factor, total - total / factor
        if dye < p20_min:
            report.error("dilution.dye_below_min",
                         f"{fmt_factor(factor)} would need {dye:.2f} µL of dye, under the P20's "
                         f"{fmt_num(p20_min)} µL minimum; use a smaller fold factor or more total volume")
        if 0.01 < water < p20_min:
            report.error("dilution.water_below_min",
                         f"{fmt_factor(factor)} would need {water:.2f} µL of water, under the P20's "
                         f"{fmt_num(p20_min)} µL minimum")


def _check_mixing(config: dict[str, Any], report: Report, p20_max: float) -> None:
    mixing = config["mixing"]
    if not mixing.get("enabled", True):
        return
    try:
        volume = float(mixing.get("volume_ul", 0) or 0)
        reps = int(mixing.get("reps", 0) or 0)
    except (TypeError, ValueError):
        report.error("mixing.values", "mixing volume and repetitions must be numbers")
        return
    if not 0 < volume <= p20_max:
        report.error("mixing.volume", f"the mixing volume must be in (0, {fmt_num(p20_max)}] µL")
    if reps < 1:
        report.error("mixing.reps", "mixing must repeat at least once (or turn mixing off)")


def _check_liquid_handling(config: dict[str, Any], report: Report, p20_min: float, p20_max: float) -> None:
    """liquid_handling: the plate heights, the air gap and the well shake the protocol uses - the same values, the same
    limits as its pre-flight (a height the protocol would refuse is refused here first)."""
    lh = liquid_handling(config)
    try:
        dilution_active, print_active = steps_enabled(config)
    except (TypeError, ValueError):
        dilution_active, print_active = True, True
    geometry = well_geometry(str((config["deck"].get("plate") or {}).get("load_name", "")))
    depth = geometry[1] if geometry else None
    heights = []
    if print_active or (dilution_active and config["mixing"].get("enabled", True)):
        heights.append(("plate_aspirate_height_mm", "plate aspirate height"))
    if dilution_active:
        heights.append(("plate_dispense_height_mm", "plate dispense height"))
    if dilution_active and config["mixing"].get("enabled", True):
        heights.append(("plate_mix_height_mm", "plate mixing height"))
    for key, label in heights:
        try:
            height = float(lh[key])
        except (KeyError, TypeError, ValueError):
            report.error("liquid_handling.height", f"the {label} (liquid_handling.{key}) must be a number")
            continue
        if height <= 0 or (depth and height >= depth):
            report.error("liquid_handling.height", f"the {label} must be above 0 mm and below the "
                                                   f"{fmt_num(depth or 0)} mm well depth, got {fmt_num(height)} mm")
    try:
        air_gap = float(lh.get("air_gap_ul", 0) or 0)
    except (TypeError, ValueError):
        air_gap = -1.0
    if (dilution_active or synthesis_stage.synthesis_enabled(config)) and not 0 <= air_gap <= max_vial_air_gap(config):
        report.error("liquid_handling.air_gap", f"the air gap must be 0 (off) to {fmt_num(max_vial_air_gap(config))} µL")
    shake = lh.get("well_plate_shake") or {}
    if shake.get("enabled") and dilution_active:
        try:
            radius, offset = float(shake["radius"]), float(shake["v_offset_mm"])
            speed, cycles = float(shake["speed_mm_s"]), int(shake["cycles"])
        except (KeyError, TypeError, ValueError):
            report.error("liquid_handling.shake", "the well shake needs radius, v_offset_mm, speed_mm_s and cycles")
            return
        if not 0 < radius <= 1 or offset > 0 or (depth and -offset >= depth) or not 1 <= speed <= 80 \
                or not 1 <= cycles <= 5:
            report.error("liquid_handling.shake", "the well shake geometry is outside what the OT-2 allows (radius "
                                                  "0-1, at or below the well top, 1-80 mm/s, 1-5 cycles)")


def _check_dilution_mix(config: dict[str, Any], plan, report: Report) -> None:
    """A dilution well is mixed right after it is made: the tip must stay submerged at the mix heights."""
    mixes = [op for op in plan.operations if op.kind == "mix"]
    if not mixes:
        return
    area = well_area_mm2(config, "plate")
    if not area:
        report.error("mixing.geometry_unknown", "the plate's well geometry is unknown, so mixing depth cannot be checked")
        return
    lh = liquid_handling(config)
    lowest = max(float(lh["plate_aspirate_height_mm"]), float(lh["plate_mix_height_mm"]))
    need = mixes[0].volume_ul + lowest * area
    if plan.total_volume_ul + 1e-6 < need:
        report.error("mixing.draws_air",
                     f"mixing {fmt_ul(mixes[0].volume_ul)} needs at least {need:.0f} µL in each dilution well, but "
                     f"each holds {fmt_ul(plan.total_volume_ul)}; the tip would draw air. Use more volume per dilution "
                     "or a smaller mixing volume")


def _check_print(config: dict[str, Any], report: Report, p20_min: float, p20_max: float) -> None:
    printing = config["print"]
    air_gap = float(printing.get("air_gap_ul", 0.0) or 0.0)
    volumes = droplet_volumes(config)
    if not volumes:
        report.error("print.volume", "the drop volume must be a number or a list of numbers")
    for volume in volumes:
        if volume < p20_min:
            report.error("print.volume_below_min",
                         f"a {fmt_ul(volume)} drop is under the P20's {fmt_num(p20_min)} µL minimum")
        elif volume + air_gap > p20_max:
            report.error("print.volume_over_max",
                         f"a {fmt_ul(volume)} drop plus the {fmt_ul(air_gap)} air gap is "
                         f"{fmt_ul(volume + air_gap)}, over the P20's {fmt_num(p20_max)} µL")
    mapped = printing.get("source_map") not in (None, "", [])
    counts = [("droplets_per_spot", "drops per position", MAX_DROPS_PER_POSITION)]
    if not mapped:
        counts.append(("replicates", "replicates", MAX_REPLICATES))
    for key, label, most in counts:
        try:
            if not 1 <= int(printing.get(key, 1)) <= most:
                report.error(f"print.{key}", f"{label} must be 1-{most}")
        except (TypeError, ValueError):
            report.error(f"print.{key}", f"{label} must be a whole number")
    try:
        width = int(printing.get("paper_columns", 12))
        start = int(printing.get("paper_start_column", 1)) if not mapped else 1
    except (TypeError, ValueError):
        report.error("print.paper_column", "the first paper column must be a whole number")
        return
    paper_rows = explicit_paper_rows(config)
    try:
        prints = steps_enabled(config)[1]
    except (TypeError, ValueError):
        prints = True
    if mapped:
        _check_print_map(printing["source_map"], volumes, width, air_gap, p20_min, p20_max, report)
        return              # the map names every position; the column layout settings are not used
    if paper_rows is not None and prints:
        _check_paper_rows(paper_rows, report)
    for key, label in (("source", "print source"), ("columns", "paper columns"), ("drops_at", "drops per position")):
        normalize = {"source": normalize_print_source, "columns": normalize_paper_column_list,
                     "drops_at": normalize_drops_at}[key]
        try:
            normalize(printing.get(key))
        except FieldError as exc:
            report.error(f"print.{key}", f"the {label}: {exc}")
    if start < 1:
        report.error("print.paper_column", "the first paper column must be 1-12")
    # A side-by-side layout past the paper's edge is not an error: replicates are a count, and the plan places the
    # extra prints on free positions (plan.semantic_prints). Only a paper with no room left is, as a print issue.


def _check_paper_rows(paper_rows: list[str], report: Report) -> None:
    """print.paper_rows: where the samples print is independent of where they are made. Each listed row must exist and
    appear once; how many rows the printed samples need is a layout question (plan.semantic_prints: one row per
    sample, or every listed row for a single sample) and is reported as a print issue."""
    invalid = [row for row in paper_rows if row not in ROWS]
    if invalid:
        report.error("print.paper_rows", f"the paper has rows A-H, so it has no row {', '.join(invalid)}")
        return
    repeated = sorted({row for row in paper_rows if paper_rows.count(row) > 1}, key=ROWS.index)
    if repeated:
        report.error("print.paper_rows", f"paper row {', '.join(repeated)} is listed twice; each sample prints on a "
                                         "paper row of its own")


def _check_print_map(raw: Any, volumes: list[float], width: int, air_gap: float, p20_min: float, p20_max: float,
                     report: Report) -> None:
    """An explicit print map: every source a real plate well, every position a real paper position, printed once."""
    try:
        entries = normalize_source_map(raw)
    except FieldError as exc:
        report.error("print.source_map", str(exc))
        return
    for entry in entries:
        outside = [position for position in entry["positions"] if int(position[1:]) > width]
        if outside:
            report.error("print.past_paper", f"paper position{'s' if len(outside) > 1 else ''} "
                                             f"{', '.join(outside)} {'are' if len(outside) > 1 else 'is'} past the "
                                             f"paper's {width} columns")
        if "volume_ul" in entry:
            volume = float(entry["volume_ul"])
            if volume < p20_min:
                report.error("print.volume_below_min",
                             f"a {fmt_ul(volume)} drop from {entry['source']} is under the P20's {fmt_num(p20_min)} µL "
                             "minimum")
            elif volume + air_gap > p20_max:
                report.error("print.volume_over_max",
                             f"a {fmt_ul(volume)} drop from {entry['source']} plus the {fmt_ul(air_gap)} air gap is "
                             f"over the P20's {fmt_num(p20_max)} µL")
        elif len(volumes) > 1:
            report.error("print.map_volume",
                         f"the plan has several drop volumes ({', '.join(fmt_ul(volume) for volume in volumes)}), so "
                         f"say which one {entry['source']} prints")


def _check_tip_fields(config: dict[str, Any], report: Report) -> None:
    tips = config["tips"]
    start = str(tips.get("start_tip", "A1")).upper()
    if start not in TIP_ORDER:
        report.error("tips.start_tip", f"the starting tip {tips.get('start_tip')!r} is not a rack position (A1-H12)")
    if str(tips.get("policy", "per_liquid")) not in TIP_POLICIES:
        report.error("tips.policy", f"the tip policy must be one of {sorted(TIP_POLICIES)}")


def _check_print_liquid(config: dict[str, Any], plan, report: Report) -> None:
    """Keep the tip submerged while aspirating each drop inside each dilution well (printing does not mix)."""
    if not plan.do_print or not (plan.spots or plan.print_sources):
        return
    area = well_area_mm2(config, "plate")
    if not area:
        report.error("print.geometry_unknown", "the plate's well geometry is unknown, so liquid depth cannot be checked")
        return
    aspirate_mm = float(liquid_handling(config)["plate_aspirate_height_mm"])
    if plan.mapped:
        _check_source_liquid(plan, area, aspirate_mm, report)
        return
    volume = plan.source_volume_ul
    wells = positions_text([well.well for well in plan.wells], limit=len(plan.wells) + 1)
    for spot in plan.spots:
        for _ in range(int(spot["droplets"])):
            need = float(spot["volume_ul"]) + aspirate_mm * area
            if volume + 1e-6 < need:
                report.error(
                    "print.aspirate_draws_air",
                    f"printing a {fmt_ul(spot['volume_ul'])} drop needs at least {need:.0f} µL in each "
                    f"dilution well ({wells}) to keep the tip ({fmt_num(aspirate_mm)} mm) submerged, but a "
                    f"well would hold {volume:.0f} µL at paper column {spot['column']}; use more volume "
                    f"per dilution or print less",
                )
                return
            volume -= float(spot["volume_ul"])


def recorded_liquid_errors(config: dict[str, Any], recorded: dict[str, float]) -> list[str]:
    """The print step checked against the liquid the session RECORDED in the plate wells it prints from (what earlier
    live runs left there), instead of the volume the plan assumes. Wells this run makes and wells with no record are
    not checked here: validate() checks them against the plan's own volumes."""
    plan = build_plan(config)
    if not plan.do_print or not recorded or not plan.print_sources:
        return []
    area = well_area_mm2(config, "plate")
    if not area:
        return []
    report = Report()
    _check_source_liquid(plan, area, float(liquid_handling(config)["plate_aspirate_height_mm"]), report,
                         recorded=recorded)
    return report.error_messages()


def _check_source_liquid(plan, area: float, aspirate_mm: float, report: Report, *,
                         recorded: dict[str, float] | None = None) -> None:
    """Each mapped source well, in print order: enough liquid to keep the tip submerged for every drop.
    With `recorded`, only the wells this run does not make that have a recorded volume, starting from that volume."""
    for source in plan.print_sources:
        volume = source.start_ul
        assumed = "" if source.made_here else " (assumed; tell me the volume in the well if it differs)"
        if recorded is not None:
            if source.made_here or source.well not in recorded:
                continue
            volume = float(recorded[source.well])
            assumed = (" (recorded: what earlier runs of this session left in it; if you refilled it, tell me the "
                       "volume now in the well)")
        for operation in (op for op in plan.operations if op.kind == "print" and op.source == source.well):
            for _ in range(operation.droplets):
                need = operation.volume_ul + aspirate_mm * area
                if volume + 1e-6 < need:
                    report.error(
                        "print.aspirate_draws_air",
                        f"printing a {fmt_ul(operation.volume_ul)} drop needs at least {need:.0f} µL in "
                        f"{source.well} to keep the tip ({fmt_num(aspirate_mm)} mm) submerged, but it would hold "
                        f"{volume:.0f} µL{assumed} at {operation.destination}. Print fewer positions from "
                        f"{source.well} or use more liquid",
                    )
                    return
                volume -= operation.volume_ul
