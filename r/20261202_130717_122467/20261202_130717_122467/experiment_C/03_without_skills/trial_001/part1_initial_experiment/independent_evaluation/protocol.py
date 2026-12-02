"""
AI agent demo: hot-plate synthesis -> dilution series -> paper print, protocol v20 (OT-2 API 2.15).

PROTOCOL v20 is v19 (13_ai_agent_dilution_print_demo.py) with two optional additions; a configuration that sets
neither runs exactly the v19 steps:
  SYNTHESIS (CONFIG["synthesis"], enabled: true) on the hot plate CONFIG["deck"]["heater"], an Opentrons
     Temperature Module GEN2 holding a 24-tube aluminum block of 1.5 mL tubes: each listed liquid is added from
     its rack vial into ONE heater tube, in the listed order, with a fresh tip per addition (any tip policy;
     new_tip_every_transfer takes one per transfer) and the same air gap/blow-out as a dilution transfer; the tube
     is mixed with the last addition's tip (mixing reps/volume); the tip is released; the module heats to
     temperature_c, holds duration_min and is switched off. All of this happens before any dilution.
  DILUTION STOCK (CONFIG["dilution"]["stock"]): unset = the material with role "sample" (v19); a material
     name = that rack vial (e.g. a nanoparticle stock with role "reagent"); "synthesis" = the product in the
     synthesis tube, drawn at the heater's aspirate height.
src/agents/dye_demo/plan.py mirrors these operations (synthesis.py holds the shared rules).

What v19 does (unchanged in v20):

The whole workflow on the single-channel P20 — the same instrument and tip logic
as 06_vial_dilution_paper_print_v6_p20only.py, with the physically validated
print-release cycle from 11_standard_print.py / the ot2_standard_printing_p20_v1
machine profile.

What it does, in order:
  1. dilute one SAMPLE (dye stock) in one SOLVENT (water) across a fold series,
     one dilution per plate row (dilution.rows, or consecutive rows from
     dilution.start_row), all in a single plate column;
  2. print: with print.source_map, each named plate well prints exactly the paper
     positions listed for it (one well may feed any number of positions, and the
     wells need not come from this run's series); without it, every dilution
     prints onto its paper row, one paper column per print volume x replicate.
     Its paper row is print.paper_rows[i] for the i-th dilution of the series when
     that list is given (where the dilutions are made and where they print are
     independent), else the paper row with the dilution's own plate-row letter.

Everything a demo audience changes by talking — deck slots (or OFF_DECK), how
many dilutions, which plate column, which paper column, drop volume, replicates,
drops per spot, starting tip, tip policy — is configuration, not code.

LIQUID HANDLING (CONFIG["liquid_handling"]; docs/ai_dye_demo/liquid_handling_parameters.md).
The dilution sequence is the one physically tested by scripts/test_single_dilution_c12.py:
  dilution transfer  aspirate at vial bottom + aspirate_height_mm; air gap
                     (air_gap_ul, 0 = off); dispense liquid + gap at plate well
                     bottom + plate_dispense_height_mm; blow out there (blow_out);
                     then the well shake. The P20 GEN2's default push-out is 0 uL,
                     so the blow-out is what empties the tip.
  volume splitting   at most max_transfer_ul - air_gap_ul of liquid per transfer; a
                     remainder below the P20 minimum is rebalanced with the previous
                     transfer (19 + 0.63 uL -> 9.81 + 9.82 uL).
  dilution mix       once the dye is in (a 1x well holds one liquid and is not mixed):
                     reps x (aspirate at bottom + plate_aspirate_height_mm, dispense
                     at bottom + plate_mix_height_mm), blow out, well shake - with
                     the tip that dispensed the dye.
  well shake         droplet release after every plate dispense and every mix: the
                     C12 script's touch_tip on the plate well (radius, v_offset_mm,
                     speed_mm_s, repeated `cycles` times). Plate wells only.
  print step         NO mixing. For each drop: aspirate at well bottom +
                     plate_aspirate_height_mm, trailing air gap, dispense liquid +
                     gap with push-out at paper bottom + z_mm, blow out, dwell.
                     The validated release cycle; 11_standard_print.py explains
                     blow-out inside a loop at API 2.15. A print-map position may
                     take its own number of drops (all on that one position).

TIPS are taken in rack order from tips.start_tip, one pick-up per tip group:
  single_tip               ONE tip for the entire run: picked up once, kept on
                           for every water, dye, mixing and print step, and
                           released once at the end (liquids can carry over).
  per_liquid               all water transfers share a tip, all dye transfers
                           share a tip, and each dilution gets its own print tip.
  new_tip_every_transfer   a fresh tip for every transfer and paper position.
A step that does not run takes no tips. Each tip is released (returned to its
rack position when tips.return_tips is true, else dropped in the trash) when the
next group starts and after the last operation.

Labware whose slot is OFF_DECK is not loaded; the pre-flight refuses a run that
needs it. Release geometry and air handling are laboratory-owned and come from
configs/machines/ot2_standard_printing_p20_v1.yaml.

The CONFIG block is replaced by scripts/build_vial_dilution_print.py. Edit the
workflow YAML, not a generated protocol.
"""
from __future__ import annotations

import math

from opentrons import protocol_api


metadata = {
    "protocolName": "AI Agent Synthesis + Dilution + Paper Print (P20-only, OT-2 API 2.15)",
    "author": "OT-2 Lab Suite",
    "description": (
        "P20-only: optional hot-plate synthesis in one heater tube, then dilute one stock in one solvent "
        "across a fold series and print each dilution onto paper at the configured droplet volume."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.15"}


DEFAULT_DRY_RUN     = False
DEFAULT_DO_DILUTION = True
DEFAULT_DO_PRINT    = True


# >>> CONFIG START >>> (auto-generated from YAML; edit the YAML, not this file)
CONFIG = { 'deck': { 'tuberack': { 'slot': 7,
                          'load_name': 'tuberack_3dprint_20ml_8vials_v2',
                          'namespace': 'custom_beta',
                          'version': 1},
            'plate': { 'slot': 4,
                       'load_name': 'corning_96_wellplate_360ul_custom',
                       'namespace': 'custom_beta',
                       'version': 1},
            'paper': { 'slot': 5,
                       'load_name': 'paper_print_96_flat',
                       'namespace': 'custom_beta',
                       'version': 1},
            'tiprack': {'slot': 9, 'load_name': 'opentrons_96_tiprack_20ul'},
            'heater': { 'slot': 3,
                        'module': 'temperature module gen2',
                        'load_name': 'opentrons_24_aluminumblock_nest_1.5ml_snapcap',
                        'dispense_height_mm': 35.0,
                        'aspirate_height_mm': 1.0,
                        'mix_height_mm': 3.0,
                        'capacity_ul': 1000.0,
                        'dead_volume_ul': 100.0,
                        'min_temperature_c': 4.0,
                        'max_temperature_c': 95.0}},
  'pipette': {'name': 'p20_single_gen2', 'mount': 'left'},
  'materials': { 'water': {'role': 'solvent', 'vial': 'A1', 'aspirate_height_mm': 4.0},
                 'dye': {'role': 'sample', 'vial': 'A2', 'aspirate_height_mm': 4.0},
                 'nanoparticles': { 'role': 'reagent',
                                    'vial': 'A3',
                                    'aspirate_height_mm': 4.0,
                                    'label': 'gold nanoparticle stock'},
                 'gold_precursor': { 'role': 'reagent',
                                     'vial': 'A4',
                                     'aspirate_height_mm': 4.0,
                                     'label': 'gold precursor (HAuCl4)'},
                 'reducing_agent': { 'role': 'reagent',
                                     'vial': 'B1',
                                     'aspirate_height_mm': 4.0,
                                     'label': 'reducing agent (sodium citrate)'}},
  'synthesis': { 'enabled': False,
                 'vessel': None,
                 'additions': [],
                 'temperature_c': None,
                 'duration_min': None},
  'dilution': { 'enabled': True,
                'stock': None,
                'plate_column': '8',
                'start_row': 'A',
                'factors': [3, 6, 9, 12, 15],
                'total_volume_ul': 200.0,
                'max_transfer_ul': 20.0,
                'rows': ['A', 'B', 'C', 'D', 'E']},
  'mixing': {'enabled': True, 'reps': 2, 'volume_ul': 15.0},
  'liquid_handling': { 'plate_aspirate_height_mm': 0.3,
                       'plate_dispense_height_mm': 0.3,
                       'plate_mix_height_mm': 0.3,
                       'air_gap_ul': 1.0,
                       'blow_out': True,
                       'well_plate_shake': { 'enabled': True,
                                             'radius': 1.0,
                                             'v_offset_mm': -1.0,
                                             'speed_mm_s': 60.0,
                                             'cycles': 1}},
  'print': { 'enabled': True,
             'droplet_volume_ul': 4.0,
             'droplets_per_spot': 1,
             'replicates': 1,
             'paper_start_column': 1,
             'paper_columns': 12,
             'z_mm': 1.1,
             'air_gap_ul': 1.5,
             'air_gap_height_mm': 5.0,
             'push_out_ul': 3.0,
             'blow_out': True,
             'post_dispense_delay_s': 2.0,
             'source_map': [ {'source': 'A8', 'positions': ['A10']},
                             {'source': 'B8', 'positions': ['B10']},
                             {'source': 'C8', 'positions': ['C10']},
                             {'source': 'D8', 'positions': ['D10']},
                             {'source': 'E8', 'positions': ['E10']}],
             'source': None,
             'columns': None,
             'drops_at': None,
             'paper_rows': None},
  'tips': {'start_tip': 'A1', 'return_tips': True, 'policy': 'single_tip'},
  'flow_rates': {'aspirate': 3.0, 'dispense': 3.0},
  'safety': { 'expected_tuberack_load_name': 'tuberack_3dprint_20ml_8vials_v2',
              'expected_well_count': 8,
              'p20_max_volume_ul': 20.0,
              'p20_min_volume_ul': 1.0,
              'max_well_fill_ul': 340.0},
  'protocol_version': 20}
# <<< CONFIG END <<<


ROWS = tuple("ABCDEFGH")
EPSILON_UL = 0.01
OFF_DECK = "OFF_DECK"
LABWARE_ROLES = ("tuberack", "plate", "paper", "tiprack")
TIP_POLICIES = ("single_tip", "per_liquid", "new_tip_every_transfer")
TIP_ORDER = tuple(f"{row}{column}" for column in range(1, 13) for row in ROWS)
SYNTHESIS_STOCK = "synthesis"
HEATER_PREFIX = "heater:"
BLOCK_WELLS = tuple(f"{row}{column}" for row in "ABCD" for column in range(1, 7))
MAX_SYNTHESIS_MINUTES = 24 * 60.0
HEATER_KEYS = ("slot", "module", "load_name", "dispense_height_mm", "aspirate_height_mm", "mix_height_mm",
               "capacity_ul", "dead_volume_ul", "min_temperature_c", "max_temperature_c")


def _on_deck(spec):
    slot = spec.get("slot")
    return not (isinstance(slot, str) and slot.strip().upper() == OFF_DECK)


def _load_labware(protocol, spec):
    kwargs = {}
    if spec.get("namespace"):
        kwargs["namespace"] = spec["namespace"]
    if spec.get("version") is not None:
        kwargs["version"] = int(spec["version"])
    return protocol.load_labware(spec["load_name"], str(spec["slot"]), **kwargs)


def _factors():
    return [float(value) for value in CONFIG["dilution"]["factors"]]


def _droplet_volumes():
    """print.droplet_volume_ul as a list, whether it was written as one or not."""
    raw = CONFIG["print"]["droplet_volume_ul"]
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    return [float(value) for value in values]


def _steps():
    do_dilution = bool(DEFAULT_DO_DILUTION and CONFIG["dilution"].get("enabled", True))
    do_print = bool(DEFAULT_DO_PRINT and CONFIG["print"].get("enabled", True))
    return do_dilution, do_print


def _synthesis():
    spec = CONFIG.get("synthesis")
    return spec if isinstance(spec, dict) else {}


def _do_synthesis():
    """Mirrors src/agents/dye_demo/synthesis.py::synthesis_enabled."""
    return bool(_synthesis().get("enabled"))


def _heater():
    spec = CONFIG["deck"].get("heater")
    return spec if isinstance(spec, dict) else {}


def _stock_key():
    value = CONFIG["dilution"].get("stock")
    return None if value in (None, "") else str(value)


def _stock():
    """(label, source) the dilutions are made from: a rack vial, or heater:<tube> for the synthesis product.
    Mirrors src/agents/dye_demo/synthesis.py::stock_source."""
    key = _stock_key()
    if key == SYNTHESIS_STOCK:
        vessel = str(_synthesis().get("vessel") or "")
        return f"synthesized product (heater tube {vessel})", HEATER_PREFIX + vessel
    if key is None:
        for name, spec in CONFIG["materials"].items():
            if spec.get("role") == "sample":
                return str(spec.get("label") or name), str(spec.get("vial", ""))
        return "sample", ""
    spec = CONFIG["materials"].get(key) or {}
    return str(spec.get("label") or key), str(spec.get("vial", ""))


def _synthesis_total_ul():
    return sum(float(item.get("volume_ul") or 0.0) for item in _synthesis().get("additions") or [])


def _series_rows(factors):
    """Plate rows of the dilution series: dilution.rows when given, else consecutive rows from start_row.

    Mirrors src/agents/dye_demo/plan.py::dilution_rows.
    """
    dilution = CONFIG["dilution"]
    explicit = dilution.get("rows")
    if isinstance(explicit, (list, tuple)) and explicit:
        valid = [str(row).strip().upper() for row in explicit if str(row).strip().upper() in ROWS]
        if valid:
            return sorted(set(valid), key=ROWS.index)
    start_row = str(dilution.get("start_row", "A")).upper()
    if start_row not in ROWS:
        return []
    first = ROWS.index(start_row)
    return list(ROWS[first:first + len(factors)])


def _explicit_paper_rows():
    """print.paper_rows as given, upper-cased, or None (the default: same letters as the plate rows).

    Mirrors src/agents/dye_demo/plan.py::explicit_paper_rows; the pre-flight checks every row.
    """
    raw = CONFIG["print"].get("paper_rows")
    if raw in (None, "", []):
        return None
    items = raw if isinstance(raw, (list, tuple)) else [raw]
    return [str(item).strip().upper() for item in items]


def _paper_rows(rows):
    """The paper row each series row prints on, in series order: print.paper_rows[i] for the i-th dilution when
    given, else the paper row with the dilution's own plate-row letter.

    Mirrors src/agents/dye_demo/plan.py::paper_rows_of.
    """
    explicit = _explicit_paper_rows()
    return list(rows) if explicit is None else explicit


def _source_map():
    """print.source_map as [{"source": "A11", "positions": [...], "volume_ul"?: x, "drops"?: {"A2": 3}}], or None when
    printing follows the series rows. Entries are the canonical form the agent writes; the pre-flight checks every
    name and count."""
    raw = CONFIG["print"].get("source_map")
    if raw in (None, "", []):
        return None
    entries = []
    for item in raw:
        # positions as a list, as {"A1": 1, "A2": 3} (position: drops) or as [{"position": "A2", "drops": 3}];
        # an entry-level "drops" (one number, or {position: drops}) wins. Mirrors model.normalize_source_map.
        listed = item.get("positions", item.get("destination"))
        if isinstance(listed, str):
            listed = [listed]
        listed = ([{"position": position, "drops": count} for position, count in listed.items()]
                  if isinstance(listed, dict) else list(listed))
        positions, drops = [], {}
        for position in listed:
            name = str(position.get("position") if isinstance(position, dict) else position).strip().upper()
            positions.append(name)
            if isinstance(position, dict) and position.get("drops") not in (None, ""):
                drops[name] = int(position["drops"])
        explicit = item.get("drops")
        if isinstance(explicit, dict):
            drops.update({str(position).strip().upper(): int(count) for position, count in explicit.items()})
        elif explicit not in (None, ""):
            drops.update({name: int(explicit) for name in positions})
        entry = {"source": str(item["source"]).strip().upper(), "positions": positions}
        if item.get("volume_ul") not in (None, ""):
            entry["volume_ul"] = float(item["volume_ul"])
        if drops:
            entry["drops"] = drops
        entries.append(entry)
    return entries


def _required_roles(do_dilution, do_print, do_synthesis=False):
    roles = set()
    if do_synthesis:
        roles.update(("tuberack", "tiprack"))
    if do_dilution or do_print:
        roles.update(("plate", "tiprack"))
    if do_dilution:
        roles.add("tuberack")
    if do_print:
        roles.add("paper")
    return roles


def _deck_errors(do_dilution, do_print, do_synthesis=False):
    """Deck problems that must stop the run before any labware is loaded."""
    errors = []
    if not do_dilution and not do_print and not do_synthesis:
        errors.append("the synthesis, dilution and print steps are all off; nothing to run")
    required = _required_roles(do_dilution, do_print, do_synthesis)
    slots = {}
    for role in LABWARE_ROLES:
        spec = CONFIG["deck"][role]
        if not _on_deck(spec):
            if role in required:
                errors.append(f"deck.{role} is OFF_DECK, but this run needs it")
            continue
        try:
            slot = int(spec["slot"])
        except (TypeError, ValueError):
            errors.append(f"deck.{role}.slot must be 1-11 or OFF_DECK, got {spec.get('slot')!r}")
            continue
        if not 1 <= slot <= 11:
            errors.append(f"deck.{role}.slot must be 1-11 (12 is the trash), got {slot}")
        if slot in slots:
            errors.append(f"deck slot {slot} holds both {slots[slot]} and {role}")
        slots[slot] = role
    if do_synthesis:
        heater = _heater()
        missing = [key for key in HEATER_KEYS if heater.get(key) in (None, "")]
        if missing:
            errors.append("deck.heater (the hot plate) must set " + ", ".join(missing))
        else:
            try:
                slot = int(heater["slot"])
            except (TypeError, ValueError):
                errors.append(f"deck.heater.slot must be 1-11, got {heater['slot']!r}")
            else:
                if not 1 <= slot <= 11:
                    errors.append(f"deck.heater.slot must be 1-11, got {slot}")
                if slot in slots:
                    errors.append(f"deck slot {slot} holds both {slots[slot]} and the hot plate")
    return errors


def _split_volume(total_ul, max_transfer_ul, minimum_ul):
    """P20-sized transfers; a sub-minimum remainder is rebalanced with the previous one."""
    remaining = float(total_ul)
    chunks = []
    while remaining > EPSILON_UL:
        chunk = min(float(max_transfer_ul), remaining)
        chunks.append(round(chunk, 2))
        remaining = round(remaining - chunk, 6)
    if len(chunks) >= 2 and chunks[-1] < float(minimum_ul):
        pair = chunks[-2] + chunks[-1]
        first = round(pair / 2.0, 2)
        chunks[-2:] = [first, round(pair - first, 2)]
    return chunks


def _material_by_role(role):
    for name, spec in CONFIG["materials"].items():
        if spec.get("role") == role:
            return str(spec.get("label") or name), spec
    raise RuntimeError(f"no material with role {role!r} in CONFIG['materials']")


def _plan_paper_layout(paper_columns_available):
    """One paper column per (droplet volume x replicate), left to right.

    Columns start at print.paper_start_column and run consecutively. Every requested
    print must fit; pre-flight refuses overflow rather than silently skipping it.
    """
    pr = CONFIG["print"]
    budget = min(int(pr.get("paper_columns", paper_columns_available)),
                 int(paper_columns_available))
    start = int(pr.get("paper_start_column", 1))
    replicates = int(pr.get("replicates", 1))
    droplets = int(pr.get("droplets_per_spot", 1))

    spots = []
    column = start
    for volume in _droplet_volumes():
        for replicate in range(1, replicates + 1):
            spots.append({"column": column, "volume_ul": float(volume),
                          "droplets": droplets, "replicate": replicate})
            column += 1
    placed = [spot for spot in spots if 1 <= spot["column"] <= budget]
    skipped = [spot for spot in spots if not 1 <= spot["column"] <= budget]
    return placed, skipped


def _tip_group(policy, liquid_group, own_group):
    """One tip for the whole run (single_tip), one per liquid or printed sample (per_liquid), or one per operation.
    Mirrors src/agents/dye_demo/plan.py::tip_group."""
    if policy == "single_tip":
        return "run"
    return liquid_group if policy == "per_liquid" else own_group


def _liquid_handling():
    """CONFIG["liquid_handling"]: plate heights (mm above the well bottom), the air gap after each vial aspiration,
    blow-out and the well shake. The pre-flight refuses a run without every value."""
    return CONFIG["liquid_handling"]


def _transfer_limit():
    """Liquid per vial transfer: the transfer ceiling less the air gap riding in the same tip.
    Mirrors src/agents/dye_demo/plan.py::transfer_limit."""
    p20_max = float(CONFIG["safety"]["p20_max_volume_ul"])
    air_gap = float(_liquid_handling().get("air_gap_ul", 0.0) or 0.0)
    return min(float(CONFIG["dilution"]["max_transfer_ul"]), p20_max - air_gap)


def _mixes_dilutions():
    """Mirrors src/agents/dye_demo/plan.py::mixes_dilutions."""
    mixing = CONFIG.get("mixing") or {}
    return bool(mixing.get("enabled", True)) and int(mixing.get("reps", 0) or 0) > 0


def _synthesis_operations(policy, limit, minimum):
    """The hot-plate synthesis additions and the tube mix, in execution order (heating follows them and takes no
    tip). A fresh tip per addition whatever the policy; new_tip_every_transfer takes one per transfer.
    Mirrors src/agents/dye_demo/plan.py::synthesis_operations."""
    if not _do_synthesis():
        return []
    vessel = str(_synthesis().get("vessel") or "")
    operations = []
    for index, item in enumerate(_synthesis().get("additions") or [], start=1):
        name = str(item.get("material"))
        volume = float(item.get("volume_ul") or 0.0)
        if volume <= EPSILON_UL:
            continue
        chunks = _split_volume(volume, limit, minimum)
        for chunk_index, chunk in enumerate(chunks, start=1):
            group = f"synthesis:{index}:{name}"
            if policy == "new_tip_every_transfer":
                group += f":{chunk_index}"
            operations.append({
                "kind": "synthesis_transfer", "group": group, "material": name, "vessel": vessel,
                "total_ul": volume, "volume_ul": chunk, "chunk": chunk_index, "chunks": len(chunks),
            })
    if operations and _mixes_dilutions():
        mixing = CONFIG.get("mixing") or {}
        operations.append({
            "kind": "synthesis_mix", "group": operations[-1]["group"], "vessel": vessel,
            "volume_ul": float(mixing.get("volume_ul", 0) or 0), "reps": int(mixing["reps"]),
        })
    return operations


def _build_operations(rows, factors, placed, do_dilution, do_print, source_map=None):
    """Every tip-bearing operation in execution order, each with its tip group.

    Mirrors src/agents/dye_demo/plan.py::build_operations, which the operator's
    summary is rendered from.
    """
    dilution = CONFIG["dilution"]
    mixing = CONFIG.get("mixing") or {}
    policy = str(CONFIG["tips"].get("policy", "per_liquid"))
    minimum = float(CONFIG["safety"].get("p20_min_volume_ul", 1.0))
    limit = _transfer_limit()
    column = str(dilution["plate_column"])
    total = float(dilution["total_volume_ul"])
    operations = _synthesis_operations(policy, limit, minimum)
    if do_dilution:
        for role in ("solvent", "sample"):
            for row, factor in zip(rows, factors):
                sample_ul = total / factor
                volume = total - sample_ul if role == "solvent" else sample_ul
                if volume <= EPSILON_UL:
                    continue
                well = f"{row}{column}"
                chunks = _split_volume(volume, limit, minimum)
                for index, chunk in enumerate(chunks, start=1):
                    operations.append({
                        "kind": "transfer",
                        "group": _tip_group(policy, role, f"{role}:{well}:{index}"),
                        "role": role, "well": well, "factor": factor, "total_ul": volume,
                        "volume_ul": chunk, "chunk": index, "chunks": len(chunks),
                    })
                if role == "sample" and _mixes_dilutions() and total - volume > EPSILON_UL:
                    # the dye is in and the well holds both liquids: mix it now, with the tip that just dispensed
                    operations.append({
                        "kind": "mix", "group": operations[-1]["group"], "well": well, "factor": factor,
                        "volume_ul": float(mixing.get("volume_ul", 0) or 0), "reps": int(mixing["reps"]),
                    })
    if do_print and source_map is not None:
        # Explicit map: each source well prints exactly its positions, in order; a position may take its own number
        # of drops (all on that one position).
        volumes = _droplet_volumes()
        default_volume = volumes[0] if volumes else 0.0
        droplets = int(CONFIG["print"].get("droplets_per_spot", 1))
        made = {f"{row}{column}": factor for row, factor in zip(rows, factors)} if do_dilution else {}
        for entry in source_map:
            source = entry["source"]
            volume = float(entry.get("volume_ul", default_volume))
            drops = entry.get("drops") or {}
            for paper_well in entry["positions"]:
                operations.append({
                    "kind": "print",
                    "group": _tip_group(policy, f"print:{source}", f"print:{paper_well}"),
                    "row": source[0], "source": source, "paper_well": paper_well,
                    "factor": float(made.get(source, 0.0)), "column": int(paper_well[1:]),
                    "volume_ul": volume, "droplets": int(drops.get(paper_well, droplets)),
                })
    elif do_print:
        # Each series row prints on its paper row (print.paper_rows, or the row with the same letter); a row the
        # factor list does not cover (printing rows that already hold liquid) prints too.
        for index, (row, paper_row) in enumerate(zip(rows, _paper_rows(rows))):
            factor = factors[index] if index < len(factors) else 0.0
            for spot in placed:
                paper_well = f"{paper_row}{spot['column']}"
                operations.append({
                    "kind": "print",
                    "group": _tip_group(policy, f"print:{row}", f"print:{paper_well}"),
                    "row": row, "source": f"{row}{column}", "paper_well": paper_well,
                    "factor": factor, "column": spot["column"],
                    "volume_ul": spot["volume_ul"], "droplets": spot["droplets"],
                })
    return operations


def _tip_groups(operations):
    groups = []
    for operation in operations:
        if not groups or groups[-1] != operation["group"]:
            groups.append(operation["group"])
    return groups


def _release_tip(pipette, return_tips):
    if not pipette.has_tip:
        return
    if return_tips:
        pipette.return_tip()
    else:
        pipette.drop_tip()


PLATE_HEIGHTS = ("plate_aspirate_height_mm", "plate_dispense_height_mm", "plate_mix_height_mm")


def _liquid_handling_errors(labware, p20_min, p20_max, do_dilution, do_print):
    """Every liquid_handling value present and physically possible in this plate (the validator applies the same
    limits to the same values)."""
    lh = CONFIG.get("liquid_handling")
    required = []
    if do_print or (do_dilution and _mixes_dilutions()):
        required.append("plate_aspirate_height_mm")
    if do_dilution:
        required.extend(("plate_dispense_height_mm", "air_gap_ul", "blow_out", "well_plate_shake"))
    elif _do_synthesis():
        required.append("air_gap_ul")
    if do_dilution and _mixes_dilutions():
        required.append("plate_mix_height_mm")
    if not isinstance(lh, dict) or any(key not in lh for key in required):
        return ["liquid_handling must set " + ", ".join(required)]
    errors = []
    depth = getattr(labware["plate"].wells()[0], "depth", None) if "plate" in labware else None
    for key in (key for key in PLATE_HEIGHTS if key in required):
        height = float(lh[key])
        if height <= 0 or (depth and height >= float(depth)):
            errors.append(f"liquid_handling.{key} must be above 0 and below the plate well depth, got {height:g}")
    if do_dilution or _do_synthesis():
        try:
            air_gap = float(lh["air_gap_ul"] or 0.0)
        except (TypeError, ValueError):
            air_gap = -1.0
        if not 0 <= air_gap <= p20_max - p20_min:
            errors.append(f"liquid_handling.air_gap_ul must be 0-{p20_max - p20_min:g} uL, got {air_gap:g}")
    shake = lh.get("well_plate_shake") if do_dilution else {"enabled": False}
    if not isinstance(shake, dict) or "enabled" not in shake:
        errors.append("liquid_handling.well_plate_shake must set enabled")
    elif shake["enabled"]:
        try:
            radius, offset = float(shake["radius"]), float(shake["v_offset_mm"])
            speed, cycles = float(shake["speed_mm_s"]), int(shake["cycles"])
        except (KeyError, TypeError, ValueError):
            errors.append("liquid_handling.well_plate_shake needs radius, v_offset_mm, speed_mm_s and cycles")
        else:
            if not 0 < radius <= 1:
                errors.append(f"well_plate_shake.radius must be in (0, 1], got {radius:g}")
            if offset > 0 or (depth and -offset >= float(depth)):
                errors.append(f"well_plate_shake.v_offset_mm must be at or below the well top, got {offset:g}")
            if not 1 <= speed <= 80:
                errors.append(f"well_plate_shake.speed_mm_s must be 1-80, got {speed:g}")
            if not 1 <= cycles <= 5:
                errors.append(f"well_plate_shake.cycles must be 1-5, got {cycles}")
    return errors


def _synthesis_errors(labware, p20_min, do_dilution):
    """The synthesis stage and the dilution stock, checked against the loaded labware.
    Mirrors src/agents/dye_demo/synthesis.py::problems/product_problem."""
    errors = []
    key = _stock_key()
    if do_dilution and key is not None:
        if key == SYNTHESIS_STOCK:
            if not _do_synthesis():
                errors.append("dilution.stock is the synthesis product, but synthesis is off")
        elif key not in CONFIG["materials"]:
            errors.append(f"dilution.stock {key!r} is not a material in the vial rack")
        elif CONFIG["materials"][key].get("role") == "solvent":
            errors.append(f"dilution.stock {key!r} is the solvent")
    if not _do_synthesis():
        return errors
    body, heater = _synthesis(), _heater()
    vessel = str(body.get("vessel") or "")
    block = labware.get("heater_block")
    if block is None or vessel not in block.wells_by_name():
        errors.append(f"synthesis.vessel {vessel!r} is not a tube of the heater block")
    additions = body.get("additions") or []
    if not additions:
        errors.append("synthesis.additions is empty")
    rack = labware["tuberack"].wells_by_name() if "tuberack" in labware else {}
    for index, item in enumerate(additions, start=1):
        name = str(item.get("material"))
        spec = CONFIG["materials"].get(name)
        if not isinstance(spec, dict):
            errors.append(f"synthesis addition {index}: {name!r} is not a material in the vial rack")
            continue
        if spec.get("vial") not in rack:
            errors.append(f"{name} vial {spec.get('vial')} is absent from the rack")
        volume = float(item.get("volume_ul") or 0.0)
        if not math.isfinite(volume):
            errors.append(f"synthesis addition {index} must have a finite volume")
        elif volume < p20_min:
            errors.append(f"synthesis addition {index} ({name}) is below the P20's {p20_min:g} uL minimum")
    total = _synthesis_total_ul()
    capacity, dead = float(heater["capacity_ul"]), float(heater["dead_volume_ul"])
    if total > capacity:
        errors.append(f"synthesis adds {total:g} uL, more than the {capacity:g} uL tube")
    elif total < dead:
        errors.append(f"synthesis makes {total:g} uL, below the tube's {dead:g} uL working minimum")
    temperature = float(body.get("temperature_c") or 0.0)
    if not float(heater["min_temperature_c"]) <= temperature <= float(heater["max_temperature_c"]):
        errors.append(f"synthesis.temperature_c {temperature:g} is outside the hot plate's "
                      f"{float(heater['min_temperature_c']):g}-{float(heater['max_temperature_c']):g} C")
    minutes = float(body.get("duration_min") or 0.0)
    if not 0 < minutes <= MAX_SYNTHESIS_MINUTES:
        errors.append(f"synthesis.duration_min must be in (0, {MAX_SYNTHESIS_MINUTES:g}], got {minutes:g}")
    return errors


def _product_errors(operations):
    """Dilutions from the synthesis product must leave the tube's dead volume (mirrors product_problem)."""
    if _stock_key() != SYNTHESIS_STOCK or not _do_synthesis():
        return []
    draw = sum(op["volume_ul"] for op in operations if op["kind"] == "transfer" and op["role"] == "sample")
    total, dead = _synthesis_total_ul(), float(_heater()["dead_volume_ul"])
    if total and total - draw < dead:
        return [f"the dilutions draw {draw:g} uL of the {total:g} uL product, leaving less than the tube's "
                f"{dead:g} uL dead volume"]
    return []


def _preflight(protocol, labware, p20, do_dilution, do_print, do_synthesis=False):
    errors = []
    dilution = CONFIG["dilution"]
    safety = CONFIG["safety"]
    pr = CONFIG["print"]
    mixing = CONFIG["mixing"]
    p20_max = float(safety["p20_max_volume_ul"])
    p20_min = float(safety.get("p20_min_volume_ul", 1.0))

    if requirements != {"robotType": "OT-2", "apiLevel": "2.15"}:
        errors.append("protocol requirements must be OT-2 / API 2.15")
    if p20.name != CONFIG["pipette"]["name"]:
        errors.append(f"pipette must be {CONFIG['pipette']['name']}, got {p20.name}")

    if do_dilution:
        for role in ("solvent", "sample"):
            matches = [n for n, s in CONFIG["materials"].items() if s.get("role") == role]
            if len(matches) != 1:
                errors.append(f"exactly one material must have role {role!r}, got {matches}")

    if "tuberack" in labware:
        tuberack = labware["tuberack"]
        if tuberack.load_name != safety["expected_tuberack_load_name"]:
            errors.append(
                f"tuberack is {tuberack.load_name!r}; expected "
                f"{safety['expected_tuberack_load_name']!r}"
            )
        if len(tuberack.wells()) != int(safety["expected_well_count"]):
            errors.append(
                f"tuberack has {len(tuberack.wells())} wells; expected "
                f"{safety['expected_well_count']}"
            )
        if do_dilution or do_synthesis:
            for name, spec in CONFIG["materials"].items():
                if spec["vial"] not in tuberack.wells_by_name():
                    errors.append(f"{name} vial {spec['vial']} is absent from the rack")

    try:
        source_map = _source_map() if do_print else None
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"print.source_map is malformed: {exc!r}")
        source_map = None
    series_used = do_dilution or (do_print and source_map is None)
    factors = _factors() if series_used else []
    rows = []
    if series_used:
        if not 1 <= len(factors) <= len(ROWS):
            errors.append(f"1 to {len(ROWS)} dilutions are possible, got {len(factors)}")
        if any(factor < 1 for factor in factors):
            errors.append("dilution factors must be 1x or greater")
        explicit = dilution.get("rows")
        start_row = str(dilution.get("start_row", "A")).upper()
        if isinstance(explicit, (list, tuple)) and explicit:
            invalid = [row for row in explicit if str(row).strip().upper() not in ROWS]
            if invalid:
                errors.append(f"dilution.rows must be A-H, got {invalid!r}")
            rows = _series_rows(factors)
            if do_dilution and len(rows) != len(factors):
                errors.append(f"making dilutions needs one factor per selected row: {len(rows)} row(s) for "
                              f"{len(factors)} factor(s)")
        elif start_row not in ROWS:
            errors.append(f"dilution.start_row must be one of {''.join(ROWS)}, got {start_row!r}")
        elif ROWS.index(start_row) + len(factors) > len(ROWS):
            errors.append(f"{len(factors)} dilutions starting at row {start_row} run past row H")
        else:
            rows = _series_rows(factors)

    total = float(dilution["total_volume_ul"])
    if not 0 < total <= float(safety["max_well_fill_ul"]):
        errors.append(f"total volume {total:.2f} uL must be in (0, {safety['max_well_fill_ul']:.2f}] uL")
    prepared = dilution.get("prepared_volume_ul")
    if do_print and not do_dilution and prepared not in (None, ""):
        prepared = float(prepared)
        if not 0 < prepared <= float(safety["max_well_fill_ul"]):
            errors.append(f"prepared volume {prepared:.2f} uL must be in "
                          f"(0, {safety['max_well_fill_ul']:.2f}] uL")
    if do_dilution:
        max_transfer = float(dilution["max_transfer_ul"])
        if not 0 < max_transfer <= p20_max:
            errors.append(f"dilution.max_transfer_ul must be in (0, {p20_max:g}]")
        for factor in factors:
            if factor < 1:
                continue
            sample, solvent = total / factor, total - total / factor
            if sample < p20_min:
                errors.append(f"{factor:g}x needs {sample:.2f} uL of sample, below the P20's {p20_min:g} uL minimum")
            if EPSILON_UL < solvent < p20_min:
                errors.append(f"{factor:g}x needs {solvent:.2f} uL of solvent, below the P20's {p20_min:g} uL minimum")

    if str(CONFIG["tips"].get("policy", "per_liquid")) not in TIP_POLICIES:
        errors.append(f"tips.policy must be one of {TIP_POLICIES}")

    errors += _liquid_handling_errors(labware, p20_min, p20_max, do_dilution, do_print)
    if do_synthesis and mixing.get("enabled", True):
        # Synthesis-only plans also mix with the P20. Reject malformed settings
        # before building operations, whose integer/float conversions need them.
        try:
            mix_volume = float(mixing.get("volume_ul", 0) or 0)
            mix_reps = int(mixing.get("reps", 0) or 0)
            if not 0 < mix_volume <= p20_max:
                errors.append(f"mixing.volume_ul must be in (0, {p20_max:g}]")
            if mix_reps < 1:
                errors.append("mixing must repeat at least once (or turn mixing off)")
        except (TypeError, ValueError, OverflowError):
            errors.append("mixing volume and repetitions must be numbers")
        if errors:
            protocol.comment("PRE-FLIGHT VALIDATION FAILED")
            raise RuntimeError("PRE-FLIGHT VALIDATION FAILED:\n- " + "\n- ".join(errors))
    if do_dilution and _mixes_dilutions() and not 0 < float(mixing.get("volume_ul", 0) or 0) <= p20_max:
        errors.append(f"mixing.volume_ul must be in (0, {p20_max:g}]")

    if do_synthesis:
        try:
            ceiling = float(dilution.get("max_transfer_ul", 20))
            if not p20_min <= ceiling <= p20_max:
                errors.append(f"synthesis transfer limit must be {p20_min:g}-{p20_max:g} uL")
        except (TypeError, ValueError):
            errors.append("synthesis transfer limit must be a number")

    placed, skipped = [], []
    if do_print:
        air_gap = float(pr.get("air_gap_ul", 0.0) or 0.0)
        if air_gap < 0:
            errors.append("print.air_gap_ul must be >= 0")
        for volume in _droplet_volumes():
            if volume < p20_min:
                errors.append(f"droplet volume {volume:g} uL is below the P20's {p20_min:g} uL minimum")
            if volume + air_gap > p20_max:
                errors.append(f"droplet {volume:g} uL + air gap {air_gap:g} uL exceeds the P20's {p20_max:g} uL")
        if not 1 <= int(pr.get("replicates", 1)) <= 96:
            errors.append("print.replicates must be 1-96")
        if not 1 <= int(pr.get("droplets_per_spot", 1)) <= 20:
            errors.append("print.droplets_per_spot must be 1-20")
        if int(pr.get("paper_start_column", 1)) < 1:
            errors.append("print.paper_start_column must be >= 1")
        explicit_paper_rows = _explicit_paper_rows()
        if source_map is None:
            placed, skipped = _plan_paper_layout(len(labware["paper"].columns()))
            if explicit_paper_rows is not None:
                invalid = [row for row in explicit_paper_rows if row not in ROWS]
                if invalid:
                    errors.append(f"print.paper_rows must be paper rows A-H, got {invalid!r}")
                if len(set(explicit_paper_rows)) != len(explicit_paper_rows):
                    errors.append(f"print.paper_rows names a paper row twice: {explicit_paper_rows!r}")
                if len(explicit_paper_rows) != len(rows):
                    errors.append(f"print.paper_rows gives {len(explicit_paper_rows)} paper row(s) for "
                                  f"{len(rows)} dilution row(s): one paper row per dilution")
        else:
            seen = {}
            for entry in source_map:
                if "volume_ul" in entry:
                    volume = entry["volume_ul"]
                    if volume < p20_min or volume + air_gap > p20_max:
                        errors.append(f"droplet {volume:g} uL from {entry['source']} is outside the P20's range")
                elif len(_droplet_volumes()) > 1:
                    errors.append(f"print.source_map entry {entry['source']} needs its own volume_ul: "
                                  "several drop volumes are configured")
                if not entry["positions"]:
                    errors.append(f"print.source_map entry {entry['source']} names no paper positions")
                for position, count in (entry.get("drops") or {}).items():
                    if position not in entry["positions"]:
                        errors.append(f"{position} has a drop count but {entry['source']} does not print on it")
                    if not 1 <= int(count) <= 20:
                        errors.append(f"{position}: drops per position must be 1-20, got {count}")
                for position in entry["positions"]:
                    if position in seen:
                        errors.append(f"paper position {position} is printed from both {seen[position]} and "
                                      f"{entry['source']}")
                    seen[position] = entry["source"]

    if do_synthesis:
        # Refuse invalid synthesis volumes/limits before the transfer splitter.
        errors.extend(_synthesis_errors(labware, p20_min, do_dilution))
        if errors:
            protocol.comment("PRE-FLIGHT VALIDATION FAILED")
            raise RuntimeError("PRE-FLIGHT VALIDATION FAILED:\n- " + "\n- ".join(errors))
    operations = _build_operations(rows, factors, placed, do_dilution, do_print, source_map)
    groups = _tip_groups(operations)
    start_tip = str(CONFIG["tips"].get("start_tip", "A1")).upper()
    tip_names = []
    if start_tip not in TIP_ORDER:
        errors.append(f"tips.start_tip {start_tip!r} is not a 96-rack position")
    else:
        first = TIP_ORDER.index(start_tip)
        tip_names = list(TIP_ORDER[first:first + len(groups)])
        if len(tip_names) < len(groups):
            errors.append(
                f"this plan needs {len(groups)} tips but only {len(tip_names)} remain from "
                f"{start_tip}; use an earlier start_tip"
            )
    if not do_synthesis:
        errors.extend(_synthesis_errors(labware, p20_min, do_dilution))
    errors.extend(_product_errors(operations))
    rack_names = labware["tiprack"].wells_by_name()
    for tip_name in tip_names:
        if tip_name not in rack_names:
            errors.append(f"P20 tip {tip_name} is outside the tip rack")

    column = str(dilution["plate_column"])
    plate_names = labware["plate"].wells_by_name() if "plate" in labware else {}
    paper_names = labware["paper"].wells_by_name() if "paper" in labware else {}
    destinations = _paper_rows(rows)
    for index, row in enumerate(rows):
        if f"{row}{column}" not in plate_names:
            errors.append(f"plate well {row}{column} does not exist")
        if source_map is None and index < len(destinations):
            for spot in placed:
                if f"{destinations[index]}{spot['column']}" not in paper_names:
                    errors.append(f"paper well {destinations[index]}{spot['column']} does not exist")
    for entry in source_map or []:
        if entry["source"] not in plate_names:
            errors.append(f"plate well {entry['source']} does not exist")
        for position in entry["positions"]:
            if position not in paper_names:
                errors.append(f"paper position {position} does not exist")

    if skipped:
        errors.append(f"the print plan has {len(skipped)} position(s) past the paper width; "
                      "choose valid explicit destinations")
    errors.extend(_liquid_errors(labware, do_dilution, do_print, operations, rows))
    if errors:
        protocol.comment("PRE-FLIGHT VALIDATION FAILED")
        raise RuntimeError("PRE-FLIGHT VALIDATION FAILED:\n- " + "\n- ".join(errors))
    protocol.comment("Pre-flight validation passed: config + labware geometry OK.")
    return rows, factors, placed, skipped, operations, tip_names, source_map


def _liquid_errors(labware, do_dilution, do_print, operations=(), rows=()):
    """Refuse plans that would aspirate above liquid at the configured tip height."""
    errors = []
    if "plate" not in labware:
        return errors
    diameter = getattr(labware["plate"].wells()[0], "diameter", None)
    if not diameter:
        return ["plate well diameter is unavailable; liquid depth cannot be checked"] if do_print or any(
            op["kind"] == "mix" for op in operations) else errors
    area = math.pi * (float(diameter) / 2.0) ** 2
    mixes = [op for op in operations if op["kind"] == "mix"]
    prints = [op for op in operations if op["kind"] == "print"]
    if not mixes and not prints:
        return errors
    lh = _liquid_handling()
    aspirate_mm = float(lh["plate_aspirate_height_mm"])
    total = float(CONFIG["dilution"]["total_volume_ul"])
    if mixes:
        need = mixes[0]["volume_ul"] + max(aspirate_mm, float(lh["plate_mix_height_mm"])) * area
        if total < need:
            errors.append(f"mixing {mixes[0]['volume_ul']:g} uL would draw air: each {total:g} uL "
                          f"dilution needs at least {need:.0f} uL")
    if not do_print or not prints:
        return errors
    prepared = CONFIG["dilution"].get("prepared_volume_ul")
    made = {f"{row}{CONFIG['dilution']['plate_column']}" for row in rows} if do_dilution else set()
    left = {}
    for op in prints:
        source = op["source"]
        if source not in left:
            left[source] = total if source in made or prepared in (None, "") else float(prepared)
        for _ in range(int(op["droplets"])):
            if left[source] < float(op["volume_ul"]) + aspirate_mm * area:
                errors.append(f"aspirating at {aspirate_mm:g} mm would draw air in {source} at paper "
                              f"{op['paper_well']} (~{left[source]:.0f} uL left)")
                return errors
            left[source] -= float(op["volume_ul"])
    return errors


def _set_flow_rates(p20):
    rates = CONFIG.get("flow_rates", {})
    if rates.get("aspirate"):
        p20.flow_rate.aspirate = float(rates["aspirate"])
    if rates.get("dispense"):
        p20.flow_rate.dispense = float(rates["dispense"])


def _group_description(operation):
    if operation["kind"] == "synthesis_transfer":
        return f"{operation['material']} -> heater tube {operation['vessel']}"
    if operation["kind"] == "synthesis_mix":
        return f"mixing heater tube {operation['vessel']}"
    if operation["kind"] == "transfer":
        name = _stock()[0] if operation["role"] == "sample" else _material_by_role(operation["role"])[0]
        return f"{name} -> {operation['well']}"
    if operation["kind"] == "mix":
        return f"mixing {operation['well']}"
    return f"printing {operation['source']} -> paper {operation['paper_well']}"


def _shake(p20, well, shake):
    """Droplet release after a dispense into a 96-well plate well: the touch-tip motion of
    scripts/test_single_dilution_c12.py (p20.touch_tip on that well; the script used Opentrons' default radius 1.0,
    v_offset -1.0 mm and speed 60 mm/s), repeated `cycles` times. Only ever called for plate wells."""
    if not shake.get("enabled"):
        return
    for _ in range(int(shake.get("cycles", 1))):
        p20.touch_tip(well, radius=float(shake["radius"]), v_offset=float(shake["v_offset_mm"]),
                      speed=float(shake["speed_mm_s"]))


def _heat(protocol, module):
    """Heat the synthesis tube on the hot plate for the configured time, then switch the hot plate off."""
    body = _synthesis()
    temperature, minutes = float(body["temperature_c"]), float(body["duration_min"])
    protocol.comment(f"Synthesis: heating heater tube {body['vessel']} at {temperature:g} C for {minutes:g} min.")
    module.set_temperature(temperature)
    protocol.delay(minutes=minutes)
    module.deactivate()
    protocol.comment("Synthesis complete: hot plate off.")


def _execute(protocol, labware, p20, operations, tip_names, module=None):
    dilution, pr, lh = CONFIG["dilution"], CONFIG["print"], _liquid_handling()
    return_tips = bool(CONFIG["tips"].get("return_tips", False))
    materials = {role: _material_by_role(role) for role in ("solvent", "sample")}
    plate_aspirate = float(lh["plate_aspirate_height_mm"])
    plate_dispense = float(lh["plate_dispense_height_mm"])
    plate_mix = float(lh["plate_mix_height_mm"])
    transfer_gap = float(lh.get("air_gap_ul", 0.0) or 0.0)
    plate_blow_out = bool(lh.get("blow_out", True))
    shake = lh["well_plate_shake"]
    z = float(pr["z_mm"])
    air_gap = float(pr.get("air_gap_ul", 0.0) or 0.0)
    air_gap_height = float(pr.get("air_gap_height_mm", 5.0))
    push_out = float(pr.get("push_out_ul", 0.0) or 0.0)
    blow_out = bool(pr.get("blow_out", True))
    dwell = float(pr.get("post_dispense_delay_s", 0.0) or 0.0)

    heater = _heater()
    heat_pending = _do_synthesis()
    stock_label, stock_source = _stock()
    group = None
    tip_index = -1
    printed_drops = 0
    for index, op in enumerate(operations):
        if heat_pending and not op["kind"].startswith("synthesis"):
            # every addition is in and mixed: release the tip, then heat before the first dilution step
            _release_tip(p20, return_tips)
            _heat(protocol, module)
            heat_pending, group = False, None
        if op["group"] != group:
            _release_tip(p20, return_tips)
            tip_index += 1
            p20.pick_up_tip(labware["tiprack"][tip_names[tip_index]])
            protocol.comment(f"P20 tip {tip_names[tip_index]} picked for {_group_description(op)}.")
            group = op["group"]

        if op["kind"] == "synthesis_transfer":
            # the dilution-transfer sequence, into the heater tube: aspirate, air gap, dispense, blow-out
            spec = CONFIG["materials"][op["material"]]
            vial = labware["tuberack"][spec["vial"]].bottom(float(spec["aspirate_height_mm"]))
            tube = labware["heater_block"][op["vessel"]].bottom(float(heater["dispense_height_mm"]))
            if op["chunk"] == 1:
                protocol.comment(f"Synthesis: adding {op['total_ul']:.2f} uL {op['material']} to heater tube "
                                 f"{op['vessel']}.")
            p20.aspirate(op["volume_ul"], vial)
            if transfer_gap > 0:
                p20.air_gap(transfer_gap)
            p20.dispense(op["volume_ul"] + transfer_gap, tube)
            if plate_blow_out:
                p20.blow_out(tube)
            continue

        if op["kind"] == "synthesis_mix":
            tube = labware["heater_block"][op["vessel"]]
            protocol.comment(f"Synthesis: mixing heater tube {op['vessel']}: {op['reps']} x {op['volume_ul']:g} uL.")
            for _ in range(op["reps"]):
                p20.aspirate(op["volume_ul"], tube.bottom(float(heater["aspirate_height_mm"])))
                p20.dispense(op["volume_ul"], tube.bottom(float(heater["mix_height_mm"])))
            if plate_blow_out:
                p20.blow_out(tube.bottom(float(heater["mix_height_mm"])))
            continue

        if op["kind"] == "transfer":
            # scripts/test_single_dilution_c12.py: aspirate, air gap, dispense liquid + gap low in the well, blow
            # out there (the P20 GEN2's default push-out is 0 uL), then the droplet-release shake
            name, material = materials[op["role"]]
            if op["role"] == "sample":
                name = stock_label
            if op["role"] == "sample" and op["chunk"] == 1:
                protocol.comment(f"Diluting {op['well']} to {op['factor']:g}x ({name} {op['total_ul']:.2f} uL).")
            if op["role"] == "sample" and stock_source.startswith(HEATER_PREFIX):
                vial = labware["heater_block"][stock_source[len(HEATER_PREFIX):]].bottom(
                    float(heater["aspirate_height_mm"]))
            elif op["role"] == "sample" and _stock_key() is not None:
                stock = CONFIG["materials"][_stock_key()]
                vial = labware["tuberack"][stock["vial"]].bottom(float(stock["aspirate_height_mm"]))
            else:
                vial = labware["tuberack"][material["vial"]].bottom(float(material["aspirate_height_mm"]))
            well = labware["plate"][op["well"]]
            destination = well.bottom(plate_dispense)
            protocol.comment(f"P20 {name} -> {op['well']}: transfer {op['chunk']} of {op['chunks']}, "
                             f"{op['volume_ul']:.2f} uL.")
            p20.aspirate(op["volume_ul"], vial)
            if transfer_gap > 0:
                p20.air_gap(transfer_gap)
            p20.dispense(op["volume_ul"] + transfer_gap, destination)
            if plate_blow_out:
                p20.blow_out(destination)
            _shake(p20, well, shake)
            following = operations[index + 1] if index + 1 < len(operations) else None
            if following is None or following["kind"] == "print":
                protocol.comment(f"Dilution series ready in column {dilution['plate_column']}.")
            continue

        if op["kind"] == "mix":
            well = labware["plate"][op["well"]]
            protocol.comment(f"Mixing {op['well']}: {op['reps']} x {op['volume_ul']:g} uL.")
            for _ in range(op["reps"]):
                p20.aspirate(op["volume_ul"], well.bottom(plate_aspirate))
                p20.dispense(op["volume_ul"], well.bottom(plate_mix))
            if plate_blow_out:
                p20.blow_out(well.bottom(plate_mix))
            _shake(p20, well, shake)
            following = operations[index + 1] if index + 1 < len(operations) else None
            if following is None or following["kind"] == "print":
                protocol.comment(f"Dilution series ready in column {dilution['plate_column']}.")
            continue

        source = labware["plate"][op["source"]]
        paper_well = labware["paper"][op["paper_well"]]
        protocol.comment(f"{op['source']} -> paper {op['paper_well']}: {op['droplets']} x {op['volume_ul']:g} uL "
                         "drop(s) on this one position.")
        for layer in range(1, op["droplets"] + 1):
            # The physically validated print cycle (11_standard_print.py):
            # aspirate, trailing air gap, dispense everything with push-out,
            # blow out, then dwell so the drop separates from the tip.
            destination = paper_well.bottom(z)
            p20.aspirate(op["volume_ul"], source.bottom(plate_aspirate))
            if air_gap > 0:
                p20.air_gap(air_gap, height=air_gap_height)
            piston = op["volume_ul"] + air_gap
            if push_out > 0:
                p20.dispense(piston, destination, push_out=push_out)
            else:
                p20.dispense(piston, destination)
            if blow_out:
                p20.blow_out(destination)
            if dwell > 0:
                protocol.delay(seconds=dwell)
            printed_drops += 1
            protocol.comment(f"  drop {layer}/{op['droplets']} on {op['paper_well']}")
    _release_tip(p20, return_tips)
    if heat_pending:
        _heat(protocol, module)
    return printed_drops


def run(protocol: protocol_api.ProtocolContext):
    do_dilution, do_print = _steps()
    do_synthesis = _do_synthesis()
    deck_errors = _deck_errors(do_dilution, do_print, do_synthesis)
    if deck_errors:
        protocol.comment("PRE-FLIGHT VALIDATION FAILED")
        raise RuntimeError("PRE-FLIGHT VALIDATION FAILED:\n- " + "\n- ".join(deck_errors))
    labware = {
        role: _load_labware(protocol, CONFIG["deck"][role])
        for role in LABWARE_ROLES
        if _on_deck(CONFIG["deck"][role])
    }
    module = None
    if do_synthesis:
        heater = _heater()
        module = protocol.load_module(str(heater["module"]), str(heater["slot"]))
        labware["heater_block"] = module.load_labware(str(heater["load_name"]))
    pip_cfg = CONFIG["pipette"]
    p20 = protocol.load_instrument(
        pip_cfg["name"], pip_cfg["mount"], tip_racks=[labware["tiprack"]]
    )

    rows, factors, placed, skipped, operations, tip_names, source_map = _preflight(
        protocol, labware, p20, do_dilution, do_print, do_synthesis
    )
    solvent_name, solvent = _material_by_role("solvent")
    sample_name, sample = _material_by_role("sample")
    session = CONFIG.get("session") or {}

    protocol.comment("=== AI Agent Dilution -> Paper Print Demo Started ===")
    if session.get("operator"):
        protocol.comment(
            f"Operator: {session['operator']} | Session: {session.get('session_label', '')} | "
            f"Revision: {session.get('revision', '')}"
        )
    protocol.comment(
        f"Flags: dry_run={DEFAULT_DRY_RUN}, do_synthesis={do_synthesis}, do_dilution={do_dilution}, "
        f"do_print={do_print}"
    )
    if do_synthesis:
        body = _synthesis()
        protocol.comment(
            f"Synthesis plan: heater tube {body['vessel']} on the hot plate (slot {_heater()['slot']}): "
            + ", then ".join(f"{float(item['volume_ul']):g} uL {item['material']}" for item in body["additions"])
            + f"; heat {float(body['temperature_c']):g} C for {float(body['duration_min']):g} min."
        )
    if do_dilution:
        protocol.comment(f"Dilution stock: {_stock()[0]} ({_stock()[1]}).")
    off_deck = [role for role in LABWARE_ROLES if not _on_deck(CONFIG["deck"][role])]
    if off_deck:
        protocol.comment("Off deck (not loaded): " + ", ".join(off_deck))
    protocol.comment(
        f"Materials: solvent={solvent_name} (vial {solvent['vial']}), "
        f"sample={sample_name} (vial {sample['vial']})."
    )
    if rows:
        protocol.comment(
            "Series: "
            + ", ".join(f"{row}={factor:g}x" for row, factor in zip(rows, factors))
            + f" in plate column {CONFIG['dilution']['plate_column']}"
            + ("." if do_dilution else " (already prepared; not diluted in this run).")
        )
    if do_print and source_map is not None:
        droplets = int(CONFIG["print"].get("droplets_per_spot", 1))
        volumes = _droplet_volumes()
        protocol.comment(
            "Print map: "
            + "; ".join(
                f"{entry['source']} -> {', '.join(entry['positions'])} "
                f"({len(entry['positions'])} position(s), {entry.get('volume_ul', volumes[0] if volumes else 0):g} uL"
                + (f" x{droplets} drops" if droplets > 1 else "") + ")"
                for entry in source_map
            )
            + "."
        )
    elif do_print:
        protocol.comment(
            "Print plan: "
            + ", ".join(
                f"col {spot['column']}={spot['volume_ul']:g} uL"
                + (f" x{spot['droplets']} drops" if spot["droplets"] > 1 else "")
                for spot in placed
            )
            + "."
        )
        if _explicit_paper_rows() is not None:
            column = CONFIG["dilution"]["plate_column"]
            protocol.comment(
                "Paper rows: "
                + ", ".join(f"{row}{column} -> row {paper_row}" for row, paper_row in zip(rows, _paper_rows(rows)))
                + "."
            )
    policy = CONFIG["tips"].get("policy", "per_liquid")
    protocol.comment(
        f"Tips: {len(tip_names)} ({policy})"
        + (f", {tip_names[0]}-{tip_names[-1]}" if tip_names else "")
    )

    if DEFAULT_DRY_RUN:
        protocol.comment("DRY RUN: pre-flight only; no robot motion or liquid handling.")
        protocol.comment(
            "=== AI Agent Dilution -> Paper Print Demo Completed (dry run) ==="
        )
        return

    _set_flow_rates(p20)
    printed = _execute(protocol, labware, p20, operations, tip_names, module)
    if do_print and source_map is not None:
        positions = sum(len(entry["positions"]) for entry in source_map)
        protocol.comment(
            f"Paper print complete: {printed} drop(s) on {positions} paper position(s) from "
            f"{len(source_map)} plate well(s)."
        )
    elif do_print:
        tail = f" ({len(skipped)} column(s) skipped - paper full)" if skipped else ""
        protocol.comment(
            f"Paper print complete: {printed} drop(s) across {len(placed)} column(s) and "
            f"{len(rows)} dilution row(s){tail}."
        )
    protocol.comment("=== AI Agent Dilution -> Paper Print Demo Completed ===")
