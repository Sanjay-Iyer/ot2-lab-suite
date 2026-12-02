"""Optional hot-plate synthesis stage and dilution-stock selection (protocol v20).

A configuration without a `synthesis` section and without `dilution.stock` plans, validates and runs exactly as it
did before this module existed (protocol v19 and the GUI default never set either). The extension adds:

    deck.heater        laboratory-owned hot plate: an Opentrons Temperature Module GEN2 holding a 24-tube aluminum
                       block of 1.5 mL tubes, with its tube heights, capacity, dead volume and temperature range
    materials.<name>   further vial-rack liquids with role "reagent" (a stock to dilute or a synthesis reagent)
    synthesis          {enabled, vessel, additions: [{material, volume_ul}], temperature_c, duration_min}: add each
                       liquid to one heater tube in the listed order (one fresh tip per addition), mix with the last
                       addition's tip, heat at temperature_c for duration_min, then switch the heater off
    dilution.stock     the liquid the dilution series is made from: unset = the material with role "sample" (the
                       historical behaviour), a material name, or "synthesis" = the product in the synthesis tube

protocol v20 (src/protocols/printing/14_ai_agent_synthesis_dilution_print.py) runs the same steps from the same
configuration; plan.py mirrors them so the validator, the compiler and the evaluators see what the robot does.
"""
from __future__ import annotations

import math
import re
from typing import Any

SYNTHESIS_STOCK = "synthesis"
HEATER_PREFIX = "heater:"
BLOCK_ROWS = "ABCD"
BLOCK_COLUMNS = 6
MAX_DURATION_MIN = 24 * 60.0
_STOCK_ALIASES = {"synthesis", "synthesis_product", "synthesized_product", "synthesised_product", "product",
                  "reaction_product", "synthesized_nanoparticles", "synthesised_nanoparticles"}
_HEATER_KEYS = ("slot", "module", "load_name", "dispense_height_mm", "aspirate_height_mm", "mix_height_mm",
                "capacity_ul", "dead_volume_ul", "min_temperature_c", "max_temperature_c")


class SynthesisError(ValueError):
    """An agent- or scientist-supplied synthesis/stock value that cannot be used as written."""


# ── configuration accessors ─────────────────────────────────────────────────────

def heater(config: dict[str, Any]) -> dict[str, Any]:
    spec = (config.get("deck") or {}).get("heater")
    return spec if isinstance(spec, dict) else {}


def synthesis(config: dict[str, Any]) -> dict[str, Any]:
    spec = config.get("synthesis")
    return spec if isinstance(spec, dict) else {}


def synthesis_enabled(config: dict[str, Any]) -> bool:
    return bool(synthesis(config).get("enabled"))


def vessel_token(well: str) -> str:
    """How an operation names the heater tube (never confused with a vial or a plate well)."""
    return f"{HEATER_PREFIX}{well}"


def vessel_wells() -> tuple[str, ...]:
    return tuple(f"{row}{column}" for row in BLOCK_ROWS for column in range(1, BLOCK_COLUMNS + 1))


def additions(config: dict[str, Any]) -> list[dict[str, Any]]:
    raw = synthesis(config).get("additions") or []
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def total_volume_ul(config: dict[str, Any]) -> float:
    total = 0.0
    for item in additions(config):
        try:
            total += float(item.get("volume_ul") or 0.0)
        except (TypeError, ValueError):
            pass
    return total


def stock_key(config: dict[str, Any]) -> str | None:
    value = (config.get("dilution") or {}).get("stock")
    return None if value in (None, "") else str(value)


def _sample_material(config: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    for name, spec in (config.get("materials") or {}).items():
        if isinstance(spec, dict) and spec.get("role") == "sample":
            return name, spec
    return None, {}


def stock_source(config: dict[str, Any]) -> tuple[str, str]:
    """(label, source) of the liquid the dilutions are made from: a vial name, or heater:<tube> for the product."""
    key = stock_key(config)
    if key == SYNTHESIS_STOCK:
        vessel = str(synthesis(config).get("vessel") or "")
        return f"synthesized product (heater tube {vessel})", vessel_token(vessel)
    if key is None:
        name, spec = _sample_material(config)
    else:
        name, spec = key, (config.get("materials") or {}).get(key) or {}
    label = str((spec or {}).get("label") or name or "sample")
    return label, str((spec or {}).get("vial", ""))


def stock_vials(config: dict[str, Any]) -> set[str]:
    """Every source a dilution may legitimately draw stock from: the rack vials and, when used, the product tube."""
    vials = {str(spec.get("vial")) for spec in (config.get("materials") or {}).values() if isinstance(spec, dict)}
    if stock_key(config) == SYNTHESIS_STOCK:
        vials.add(vessel_token(str(synthesis(config).get("vessel") or "")))
    return vials


# ── normalizing what an agent or a scientist wrote ──────────────────────────────

def _simplify(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name).lower())


def _aliases(name: Any) -> list[str]:
    """A key or label, its words before and inside parentheses, without a trailing "stock"/"solution", singular and
    plural: "reducing agent (sodium citrate)" -> reducingagent, sodiumcitrate, ...; "nanoparticles" -> nanoparticle."""
    text = str(name)
    variants = [text, re.sub(r"\(.*?\)", " ", text), *re.findall(r"\((.*?)\)", text)]
    found: list[str] = []
    for variant in variants:
        simple = _simplify(variant)
        if not simple:
            continue
        stems = [simple] + [simple[:-len(suffix)] for suffix in ("stock", "solution")
                            if simple.endswith(suffix) and len(simple) > len(suffix) + 2]
        for stem in stems:
            found += [stem, stem[:-1] if stem.endswith("s") and len(stem) > 3 else stem + "s"]
    return list(dict.fromkeys(found))


def liquid_names(config: dict[str, Any]) -> dict[str, str]:
    """Every accepted way to name a rack liquid (its key or label variants, case/space/punctuation-insensitive) -> key.
    Keys are indexed before labels; a name two liquids share keeps the first."""
    names: dict[str, str] = {}
    materials = [(key, spec) for key, spec in (config.get("materials") or {}).items() if isinstance(spec, dict)]
    for key, _ in materials:
        for alias in _aliases(key):
            names.setdefault(alias, key)
    for key, spec in materials:
        if spec.get("label"):
            for alias in _aliases(spec["label"]):
                names.setdefault(alias, key)
    return names


def resolve_material(config: dict[str, Any], name: Any) -> str:
    names, simple = liquid_names(config), _simplify(name)
    key = names.get(simple) or next((names[simple[:-len(suffix)]] for suffix in ("stock", "solution")
                                     if simple.endswith(suffix) and simple[:-len(suffix)] in names), None)
    if key is None:
        available = ", ".join(sorted((config.get("materials") or {}).keys()))
        raise SynthesisError(f"{name!r} is not a liquid in the vial rack (available: {available})")
    return key


def normalize_stock(value: Any, config: dict[str, Any]) -> str | None:
    if value in (None, ""):
        return None
    if _simplify(value) in {_simplify(alias) for alias in _STOCK_ALIASES}:
        return SYNTHESIS_STOCK
    key = resolve_material(config, value)
    role = ((config.get("materials") or {}).get(key) or {}).get("role")
    if role == "solvent":
        raise SynthesisError(f"{key} is the diluent; it cannot also be the stock that is diluted")
    # naming the default stock is the same plan as not naming it: one canonical configuration either way
    return None if role == "sample" else key


_UNIT_NUMBER = re.compile(r"\s*([-+]?\d+(?:\.\d+)?)\s*(°\s*C|degC|C|min(?:ute)?s?|h|hrs?|hours?|µL|uL|ul)?\s*", re.I)


def _number(value: Any, what: str, *, minutes: bool = False) -> float:
    """A number, optionally written with its unit; a duration written in hours becomes minutes."""
    if isinstance(value, bool):
        raise SynthesisError(f"{what} must be a number")
    if isinstance(value, str):
        match = _UNIT_NUMBER.fullmatch(value)
        if not match:
            raise SynthesisError(f"{what} must be a number, got {value!r}")
        number, unit = float(match.group(1)), (match.group(2) or "").lower()
        number = number * 60.0 if minutes and unit.startswith("h") else number
        if not math.isfinite(number):
            raise SynthesisError(f"{what} must be a finite number")
        return number
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SynthesisError(f"{what} must be a number, got {value!r}") from None
    if not math.isfinite(number):
        raise SynthesisError(f"{what} must be a finite number")
    return number


def normalize_synthesis(value: Any, config: dict[str, Any]) -> dict[str, Any]:
    """{vessel, additions, temperature_c, duration_min} -> the configuration's synthesis section (enabled)."""
    if value in (None, False):
        return {"enabled": False}
    if not isinstance(value, dict):
        raise SynthesisError("synthesis must be an object with vessel, additions, temperature_c and duration_min")
    raw_additions = value.get("additions", value.get("reagents"))
    if not isinstance(raw_additions, list) or not raw_additions:
        raise SynthesisError("synthesis.additions must list at least one liquid with its volume, in addition order")
    normalized = []
    for index, item in enumerate(raw_additions, start=1):
        if not isinstance(item, dict):
            raise SynthesisError(f"synthesis addition {index} must name a material and a volume_ul")
        volume = _number(item.get("volume_ul"), f"synthesis addition {index} volume_ul")
        normalized.append({"material": resolve_material(config, item.get("material")), "volume_ul": volume})
    vessel = str(value.get("vessel") or "").strip().upper()
    vessel = re.sub(r"^(?:HEATER|TUBE|BLOCK)\s*[:\s-]*", "", vessel)
    return {"enabled": True, "vessel": vessel, "additions": normalized,
            "temperature_c": _number(value.get("temperature_c"), "synthesis temperature_c"),
            "duration_min": _number(value.get("duration_min"), "synthesis duration_min", minutes=True)}


# ── checks (validation.py calls these; protocol v20 repeats them in its pre-flight) ─

def product_problem(config: dict[str, Any], stock_draw_ul: float) -> tuple[str, str] | None:
    """Dilutions made from the synthesis product must leave the tube's dead volume in it."""
    if stock_key(config) != SYNTHESIS_STOCK or not synthesis_enabled(config):
        return None
    total = total_volume_ul(config)
    try:
        dead = float(heater(config)["dead_volume_ul"])
    except (KeyError, TypeError, ValueError):
        return None
    if total and total - stock_draw_ul < dead:
        return ("dilution.stock_volume", f"the dilutions draw {stock_draw_ul:g} µL of the {total:g} µL product, "
                                         f"leaving less than the tube's {dead:g} µL dead volume")
    return None


def problems(config: dict[str, Any], *, p20_min: float) -> list[tuple[str, str]]:
    """(code, message) for every reason the synthesis stage or the dilution stock cannot run as configured."""
    issues: list[tuple[str, str]] = []
    key = stock_key(config)
    materials = config.get("materials") or {}
    if key is not None and key != SYNTHESIS_STOCK:
        spec = materials.get(key)
        if not isinstance(spec, dict):
            issues.append(("dilution.stock", f"dilution.stock {key!r} is not a liquid in the vial rack"))
        elif spec.get("role") == "solvent":
            issues.append(("dilution.stock", f"{key} is the diluent; it cannot also be the diluted stock"))
    if key == SYNTHESIS_STOCK and not synthesis_enabled(config):
        issues.append(("dilution.stock", "the dilutions are to be made from the synthesis product, but this run does "
                                         "not synthesize anything"))
    if not synthesis_enabled(config):
        return issues
    try:
        maximum = float((config.get("safety") or {}).get("p20_max_volume_ul", 20))
        ceiling = float((config.get("dilution") or {}).get("max_transfer_ul", 20))
        if not p20_min <= ceiling <= maximum:
            issues.append(("dilution.max_transfer", f"synthesis transfer limit must be {p20_min:g}-{maximum:g} µL"))
    except (TypeError, ValueError):
        issues.append(("dilution.max_transfer", "synthesis transfer limit must be a number"))
    spec = heater(config)
    missing = [name for name in _HEATER_KEYS if spec.get(name) in (None, "")]
    if missing:
        issues.append(("synthesis.heater", "the deck has no complete hot plate (deck.heater needs "
                                            + ", ".join(missing) + ")"))
        return issues
    try:
        slot = int(spec["slot"])
    except (TypeError, ValueError):
        issues.append(("synthesis.heater", f"the hot plate must be in deck slot 1-11, got {spec['slot']!r}"))
        return issues
    if not 1 <= slot <= 11:
        issues.append(("synthesis.heater", f"the hot plate must be in deck slot 1-11, got {slot}"))
    for role, other in (config.get("deck") or {}).items():
        if role != "heater" and isinstance(other, dict) and str(other.get("slot")) == str(slot):
            # not deck.collision: a hard code would block every edit; this blocks only a synthesis run
            issues.append(("synthesis.heater_collision", f"slot {slot} cannot hold both the hot plate and the {role}"))
    for role in ("tuberack", "tiprack"):
        other = (config.get("deck") or {}).get(role) or {}
        if str(other.get("slot", "")).strip().upper() in ("", "OFF_DECK"):
            issues.append(("synthesis.labware", f"the synthesis needs the {role} on the deck"))
    body = synthesis(config)
    vessel = str(body.get("vessel") or "")
    if vessel not in vessel_wells():
        issues.append(("synthesis.vessel", f"the synthesis tube must be a heater-block tube A1-D6, got {vessel!r}"))
    items = additions(config)
    if not items:
        issues.append(("synthesis.additions", "the synthesis adds nothing: list each liquid and its volume"))
    vials: list[str] = []
    for index, item in enumerate(items, start=1):
        name = item.get("material")
        material = materials.get(name)
        if not isinstance(material, dict):
            issues.append(("synthesis.material", f"synthesis addition {index}: {name!r} is not a liquid in the rack"))
            continue
        vials.append(str(material.get("vial", "")))
        try:
            volume = float(item.get("volume_ul"))
        except (TypeError, ValueError):
            issues.append(("synthesis.volume", f"synthesis addition {index} ({name}) needs a volume in µL"))
            continue
        if not math.isfinite(volume):
            issues.append(("synthesis.volume", f"synthesis addition {index} ({name}) must have a finite volume"))
        elif volume < p20_min:
            issues.append(("synthesis.volume", f"adding {volume:g} µL of {name} is below the P20's {p20_min:g} µL "
                                               "minimum"))
    rack = [str(m.get("vial", "")).upper() for m in materials.values() if isinstance(m, dict)]
    if len(set(rack)) != len(rack):
        issues.append(("synthesis.same_vial", "two liquids in the vial rack share a vial"))
    total = total_volume_ul(config)
    capacity, dead = float(spec["capacity_ul"]), float(spec["dead_volume_ul"])
    if total > capacity:
        issues.append(("synthesis.capacity", f"the synthesis adds {total:g} µL, more than the {capacity:g} µL tube"))
    elif items and total < dead:
        issues.append(("synthesis.capacity", f"the synthesis makes only {total:g} µL; the tube needs at least "
                                             f"{dead:g} µL to mix and draw from"))
    try:
        temperature = float(body.get("temperature_c"))
        low, high = float(spec["min_temperature_c"]), float(spec["max_temperature_c"])
        if not low <= temperature <= high:
            issues.append(("synthesis.temperature", f"the hot plate holds {low:g}-{high:g} °C, got {temperature:g} °C"))
    except (TypeError, ValueError):
        issues.append(("synthesis.temperature", "the synthesis needs a temperature in °C"))
    try:
        duration = float(body.get("duration_min"))
        if not 0 < duration <= MAX_DURATION_MIN:
            issues.append(("synthesis.duration", f"the heating time must be more than 0 and at most "
                                                 f"{MAX_DURATION_MIN:g} minutes, got {duration:g}"))
    except (TypeError, ValueError):
        issues.append(("synthesis.duration", "the synthesis needs a heating time in minutes"))
    return issues


def summary(config: dict[str, Any]) -> dict[str, Any] | None:
    """What the synthesis stage does, in the evaluator's terms; None when the run does not synthesize."""
    if not synthesis_enabled(config):
        return None
    body = synthesis(config)
    return {"vessel": str(body.get("vessel") or ""),
            "additions": [{"material": str(item.get("material")), "volume_ul": float(item.get("volume_ul") or 0.0)}
                          for item in additions(config)],
            "total_ul": round(total_volume_ul(config), 4),
            "temperature_c": float(body.get("temperature_c") or 0.0),
            "duration_min": float(body.get("duration_min") or 0.0)}
