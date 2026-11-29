"""Deterministic reader for a plan written in plain text: the schema-ablated condition (Experiment 4, without schema).

Without a schema the model's plan is prose, a list or a table. This reader turns it into the same patch operations the
schema condition writes (patches.py), so both conditions then pass through the SAME validation, compiler, generator and
simulator. It never calls a model and never fills a value from the expected answer; whatever it cannot read stays as it
is in the current plan, and every guess it had to make is listed in `notes`.

Rules (documented so a reader of the results can judge them):
  * factors: "2x", "2×", "2-fold", "2 fold"; "1:N" is read as N-fold (1 part in N total) and noted as ambiguous.
    A number of "x" right after "mix"/"mixed" (repetitions) is not a factor.
  * wells: A1-H12 tokens. In each sentence or list line, a token is a PAPER position after a paper word (paper, onto,
    spot, position, destination) or an arrow (->, =>, →), otherwise a PLATE well; "vial A2" is a vial, never a well.
    In a Markdown table the header names the columns (paper/position/spot/destination vs well/plate/source).
  * one sentence pairs its factors with its plate wells, and its plate wells with its paper positions, in order when
    the counts match ("2x, 4x and 8x in A11, B11 and C11, respectively"); paper positions without plate wells pair
    with the dilutions read so far, in order, when the counts match.
  * volumes need a unit (µL/uL/mL): the final volume comes from "N µL each/per well/final/total" or "make/prepare N
    µL"; the drop volume from a sentence about drops or printing; numbers without a unit are never used.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_WELL = re.compile(r"(?<![A-Za-z0-9])([A-H])(1[0-2]|[1-9])(?![0-9A-Za-z])")
_FACTOR = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:x(?!\s*\d)|-?\s?fold)(?![A-Za-z0-9])", re.I)   # not "2 x 15"
_RATIO = re.compile(r"(?<![\w.])1\s*:\s*(\d+(?:\.\d+)?)(?![\d.])")
_VOLUME = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(uL|mL)\b")
_PAPER_WORD = re.compile(r"\b(?:paper|onto|spots?|positions?|destinations?)\b|->|=>|→", re.I)
_PLATE_WORD = re.compile(r"\b(?:wells?|plate|from|source)\b", re.I)
_MIX_BEFORE = re.compile(r"\bmix(?:ed|ing)?\s*$", re.I)
_VIAL_BEFORE = re.compile(r"\b(?:vial|tube|rack)\s*$", re.I)
_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_DROPS = re.compile(r"\b(\d+|a|an|one|single|two|three|four|five)\s+(?:\d+(?:\.\d+)?\s*uL\s+)?(?:drops?|droplets?)\b",
                    re.I)
_REPLICATES = re.compile(r"\b(\d+|one|two|three|four|five)\s+(?:total\s+)?replicates?\b", re.I)
_TOTAL = (re.compile(r"(\d+(?:\.\d+)?)\s*(uL|mL)\s+(?:of\s+)?(?:each|per\s+(?:well|dilution|sample)|final|total)\b",
                     re.I),
          re.compile(r"\b(?:total|final)\s+(?:volume\s+)?(?:of\s+|is\s+|=\s*|:\s*)?(\d+(?:\.\d+)?)\s*(uL|mL)", re.I),
          re.compile(r"\b(?:make|prepare|makes|prepares)\s+(\d+(?:\.\d+)?)\s*(uL|mL)", re.I))


@dataclass
class TextPlan:
    """What the reader found, the patch operations it wrote, and every guess it made."""

    operations: list[dict[str, Any]] = field(default_factory=list)
    dilutions: dict[str, float] = field(default_factory=dict)          # plate well -> factor
    prints: list[tuple[str, str]] = field(default_factory=list)        # (plate well, paper position)
    total_volume_ul: float | None = None
    droplet_volume_ul: float | None = None
    drops_per_position: int | None = None
    replicates: int | None = None
    unitless_volume_mentions: int = 0
    notes: list[str] = field(default_factory=list)

    def found(self) -> dict[str, Any]:
        return {"dilutions": {well: self.dilutions[well] for well in sorted(self.dilutions, key=_well_key)},
                "prints": [list(pair) for pair in self.prints], "total_volume_ul": self.total_volume_ul,
                "droplet_volume_ul": self.droplet_volume_ul, "drops_per_position": self.drops_per_position,
                "replicates": self.replicates, "unitless_volume_mentions": self.unitless_volume_mentions}


def _well_key(well: str) -> tuple[int, str]:
    return int(well[1:]), well[0]


def normalize(text: str) -> str:
    text = text.replace("×", "x").replace(" ", " ").replace(" ", " ")
    text = re.sub(r"(?:µ|μ|u)\s?[lL]\b|microlit(?:er|re)s?\b", "uL", text)
    text = re.sub(r"\bmillilit(?:er|re)s?\b|\bml\b", "mL", text)
    return re.sub(r"[*`_#]", " ", text)


def _segments(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith("|"):
            parts.append(line)
            continue
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\-])|;", line):
            if len(re.findall(r"->|=>|→", sentence)) >= 2:
                # "A11 -> paper A1, B11 -> paper B1": every pair has its own arrow, so each pair is its own sentence
                parts += [piece.strip() for piece in sentence.split(",") if piece.strip()]
            elif sentence.strip():
                parts.append(sentence.strip())
    return parts


def _factors(segment: str, plan: TextPlan) -> list[float]:
    found: list[tuple[int, float]] = []
    for match in _FACTOR.finditer(segment):
        if _MIX_BEFORE.search(segment[:match.start()][-12:]):
            continue
        found.append((match.start(), float(match.group(1))))
    for match in _RATIO.finditer(segment):
        found.append((match.start(), float(match.group(1))))
        note = f'"1:{match.group(1)}" read as {match.group(1)}-fold (1 part in {match.group(1)} total); it is ambiguous'
        if note not in plan.notes:
            plan.notes.append(note)
    return [value for _, value in sorted(found)]


def _wells(segment: str) -> tuple[list[str], list[str]]:
    """(plate wells, paper positions) of one sentence, in order."""
    events = [(m.start(), "paper") for m in _PAPER_WORD.finditer(segment)]
    events += [(m.start(), "plate") for m in _PLATE_WORD.finditer(segment)]
    events.sort()
    plate: list[str] = []
    paper: list[str] = []
    for match in _WELL.finditer(segment):
        if _VIAL_BEFORE.search(segment[:match.start()][-10:]):
            continue
        before = [kind for position, kind in events if position < match.start()]
        mode = before[-1] if before else "plate"
        well = match.group(1) + match.group(2)
        (paper if mode == "paper" else plate).append(well)
    return plate, paper


def _table(lines: list[str], plan: TextPlan) -> list[tuple[list[float], list[str], list[str], str]]:
    """Rows of a Markdown table as (factors, plate wells, paper positions, row text), using the header for roles."""
    header = [cell.strip().lower() for cell in lines[0].strip().strip("|").split("|")]
    roles = []
    for cell in header:
        if re.search(r"paper|position|spot|destination|print", cell):
            roles.append("paper")
        elif re.search(r"well|plate|source", cell):
            roles.append("plate")
        else:
            roles.append("other")
    rows = []
    for line in lines[1:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells if cell):
            continue
        factors, plate, paper = [], [], []
        for role, cell in zip(roles, cells):
            factors += _factors(cell, plan) if role == "other" else []
            wells = [m.group(1) + m.group(2) for m in _WELL.finditer(cell)]
            if role == "paper":
                paper += wells
            elif role == "plate":
                plate += wells
        rows.append((factors, plate, paper, " | ".join(cells)))
    return rows


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _NUMBER_WORDS[word.lower()]


def read_text_plan(text: str) -> TextPlan:
    """Read a free-text plan into patch operations on the current plan (see the module rules)."""
    plan = TextPlan()
    text = normalize(text)
    units: list[tuple[str, float]] = []
    segments = _segments(text)
    grouped: list[tuple[list[float], list[str], list[str], str]] = []
    index = 0
    while index < len(segments):
        segment = segments[index]
        if segment.strip().startswith("|"):
            block = []
            while index < len(segments) and segments[index].strip().startswith("|"):
                block.append(segments[index])
                index += 1
            if len(block) >= 2:
                grouped += _table(block, plan)
            continue
        plate, paper = _wells(segment)
        grouped.append((_factors(segment, plan), plate, paper, segment))
        index += 1

    order: list[str] = []
    pending: list[float] = []           # factors of the last sentence that named no plate well
    for factors, plate, paper, segment in grouped:
        if factors and not plate:
            pending = factors
        elif plate and not factors and pending and len(pending) == len(plate):
            # "Prepare 2x, 4x and 8x. Make 150 uL of each in wells A11, B11 and C11, respectively."
            factors = pending
            plan.notes.append(f"factors {', '.join(f'{f:g}x' for f in pending)} paired in order with plate wells "
                              f"{', '.join(plate)} named in the next sentence")
            pending = []
        if factors and plate:
            pending = []
            pairs = list(zip(factors, plate)) if len(factors) == len(plate) else (
                [(factors[0], plate[0])] if len(factors) == 1 else [])
            if not pairs:
                plan.notes.append(f"could not pair {len(factors)} factor(s) with {len(plate)} plate well(s) in: "
                                  f"{segment[:120]!r}")
            for factor, well in pairs:
                if well in plan.dilutions and plan.dilutions[well] != factor:
                    plan.notes.append(f"{well} was given two factors ({plan.dilutions[well]:g}x and {factor:g}x); "
                                      "the first is kept")
                    continue
                plan.dilutions.setdefault(well, factor)
                if well not in order:
                    order.append(well)
        if paper:
            if plate and len(plate) == len(paper):
                pairs = list(zip(plate, paper))
            elif len(plate) == 1:
                pairs = [(plate[0], position) for position in paper]
            elif not plate and len(order) == len(paper):
                pairs = list(zip(order, paper))
                plan.notes.append(f"paper positions {', '.join(paper)} paired in order with the dilutions "
                                  f"{', '.join(order)}")
            else:
                pairs = []
                plan.notes.append(f"could not tell which plate well prints on {', '.join(paper)} in: {segment[:120]!r}")
            for pair in pairs:
                if pair not in plan.prints:
                    plan.prints.append(pair)
        for match in _VOLUME.finditer(segment):
            value = float(match.group(1)) * (1000.0 if match.group(2) == "mL" else 1.0)
            units.append((segment, value))
        plan.unitless_volume_mentions += len(re.findall(
            r"\b(?:volume|drop(?:let)?s?\s+of|aspirate|dispense)\s+(?:of\s+)?\d+(?:\.\d+)?(?!\s*(?:uL|mL|\d))",
            segment, re.I))

    for pattern in _TOTAL:
        match = next((m for segment, _ in units for m in [pattern.search(segment)] if m), None)
        if match:
            plan.total_volume_ul = float(match.group(1)) * (1000.0 if match.group(2) == "mL" else 1.0)
            break
    drop_volumes = [value for segment, value in units if re.search(r"drop|droplet", segment, re.I) and value <= 20] \
        or [value for segment, value in units if re.search(r"print", segment, re.I) and value <= 20]
    if drop_volumes:
        plan.droplet_volume_ul = drop_volumes[0]
        if len(set(drop_volumes)) > 1:
            plan.notes.append(f"several drop volumes mentioned ({', '.join(f'{v:g}' for v in sorted(set(drop_volumes)))}"
                              f" uL); {drop_volumes[0]:g} uL is used")
    drops = [_number(m.group(1)) for m in _DROPS.finditer(text)]
    if drops:
        plan.drops_per_position = drops[0]
        if len(set(drops)) > 1:
            plan.notes.append(f"several drop counts mentioned ({sorted(set(drops))}); {drops[0]} is used")
    replicates = [_number(m.group(1)) for m in _REPLICATES.finditer(text)]
    if re.search(r"\bin\s+duplicate\b", text, re.I):
        replicates.append(2)
    if re.search(r"\bin\s+triplicate\b", text, re.I):
        replicates.append(3)
    if replicates:
        plan.replicates = replicates[0]

    plan.operations = operations_for(plan)
    if not plan.dilutions:
        plan.notes.append("no dilution (a factor with its plate well) could be read; the dilution series stays as it is")
    if not plan.prints:
        plan.notes.append("no print (a plate well with its paper position) could be read; printing stays as it is")
    if plan.total_volume_ul is None:
        plan.notes.append("no final volume with a unit could be read; the current volume stays")
    if plan.droplet_volume_ul is None:
        plan.notes.append("no drop volume with a unit could be read; the current drop volume stays")
    return plan


def operations_for(plan: TextPlan) -> list[dict[str, Any]]:
    """The patch operations (patches.py) of what was read. Values are only ever what the text said."""
    operations: list[dict[str, Any]] = []
    if plan.dilutions:
        wells = sorted(plan.dilutions, key=_well_key)
        columns = {well[1:] for well in wells}
        if len(columns) == 1:
            operations += [
                {"op": "set", "path": "dilution.enabled", "value": True, "edit_mode": "replace"},
                {"op": "set", "path": "dilution.plate_column", "value": wells[0][1:], "edit_mode": "replace"},
                {"op": "set", "path": "dilution.rows", "value": [well[0] for well in wells], "edit_mode": "replace"},
                {"op": "set", "path": "dilution.factors", "value": [plan.dilutions[well] for well in wells],
                 "edit_mode": "replace"},
            ]
        else:
            plan.notes.append(f"dilutions in several plate columns ({', '.join(wells)}): one run makes its series in "
                              "one column, so the series was not changed")
    if plan.total_volume_ul is not None:
        operations.append({"op": "set", "path": "dilution.total_volume_ul", "value": plan.total_volume_ul})
    if plan.prints:
        source_map: list[dict[str, Any]] = []
        for source, position in plan.prints:
            if source_map and source_map[-1]["source"] == source:
                source_map[-1]["positions"].append(position)
            else:
                source_map.append({"source": source, "positions": [position]})
        operations.append({"op": "set", "path": "print.source_map", "value": source_map, "edit_mode": "replace"})
    if plan.droplet_volume_ul is not None:
        operations.append({"op": "set", "path": "print.droplet_volume_ul", "value": plan.droplet_volume_ul})
    if plan.drops_per_position is not None:
        operations.append({"op": "set", "path": "print.droplets_per_spot", "value": plan.drops_per_position})
    if plan.replicates is not None:
        operations.append({"op": "set", "path": "print.replicates", "value": plan.replicates})
    return operations
