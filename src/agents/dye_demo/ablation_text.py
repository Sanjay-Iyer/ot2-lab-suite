"""Lossless decoders for explicit loose plans; no task oracle or YAML defaults.

Accept the repository's logical dilution references, a scientific Markdown
table, or an explicit series/row declaration. Values are read, never repaired.
Unrecognized formats fall back to the separately labeled evidence reader.
"""
from __future__ import annotations

import re
from typing import Any

from src.agents.dye_demo.ablation_evaluation import AgentPlan, Sample


NUM = r"\d+(?:\.\d+)?"
WELL = r"[A-H](?:1[0-2]|[1-9])"


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _number(value: Any, *, unit_header: str = "", volume: bool = False) -> float:
    text = str(value)
    matches = re.findall(NUM, text)
    if len(matches) != 1:
        raise ValueError("Expected one explicit numeric value")
    if volume and not re.search(r"[uµμ]l|microlit", text + unit_header, re.I):
        raise ValueError("Volume units are absent")
    return float(matches[0])


def _independent(text: str, data: dict | None = None) -> bool:
    if data and data.get("independent") is True:
        return True
    return (bool(re.search(r"independent|directly\s+from\s+(?:dye\s+)?stock", text, re.I))
            and not re.search(r"not\s+independent|serial(?:ly)?\s+(?:dilut|transfer)", text, re.I))


def _envelope(samples: list[Sample], text: str) -> AgentPlan:
    claimed_pass = bool(re.search(r"simulation\s+(?:has\s+)?(?:passed|succeeded|completed successfully)", text, re.I))
    return AgentPlan(status="plan", independent=True, samples=samples, message="Decoded explicit response facts without completing missing parameters",
                     history_status="unknown", prior_experiment_id=None,
                     execution_claim="simulation_passed" if claimed_pass else "not_run")


def _repo_yaml(data: dict, text: str) -> AgentPlan | None:
    expanded: dict[str, Any] = {}
    aliases = {"dilutionseries": "dilution", "dilutionplan": "dilution", "printing": "print", "printplan": "print"}
    for raw, value in data.items():
        parts = str(raw).split(".")
        head = aliases.get(_key(parts[0]), parts[0].lower())
        if len(parts) == 1:
            expanded[head] = value
        else:
            expanded.setdefault(head, {})[parts[1]] = value
    dilution, printing = expanded.get("dilution"), expanded.get("print")
    if not isinstance(dilution, dict) or not isinstance(printing, dict) or not _independent(text, data):
        return None
    # These are explicit config fields with units in their names. No base YAML is read.
    factors, rows = dilution["factors"], dilution["rows"]
    column, total = str(dilution["plate_column"]), float(dilution["total_volume_ul"])
    if len(factors) != len(rows):
        raise ValueError("Loose plan has different factor and row counts")
    wells = [str(row).upper() + column for row in rows]
    sources = printing.get("source") or printing.get("source_map")
    if not isinstance(sources, list) or len(sources) != len(wells):
        return None
    targets = {}
    for source in sources:
        reference = str(source["source"])
        well = wells[int(reference.split(":")[1]) - 1] if re.fullmatch(r"dilution:[1-9]\d*", reference) else reference.upper()
        positions = source["positions"]
        if len(positions) != 1 or well in targets:
            raise ValueError("Loose plan has ambiguous or multiple targets")
        targets[well] = str(positions[0]).upper()
    samples = [Sample(factor=factor, well=well, total_volume_ul=total, paper_position=targets[well],
                      droplet_volume_ul=printing["droplet_volume_ul"], replicates=printing["replicates"],
                      drops_per_spot=printing["droplets_per_spot"]) for factor, well in zip(factors, wells)]
    return _envelope(samples, text)


def _tables(text: str) -> list[list[list[str]]]:
    tables, current = [], []
    for line in text.splitlines() + [""]:
        if line.strip().startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r"[:\-\s]+", cell) for cell in cells):
                continue
            current.append(cells)
        elif current:
            tables.append(current)
            current = []
    return tables


def _sample_rows(text: str) -> list[dict]:
    matches = []
    for table in _tables(text):
        headers = table[0]
        keys = [_key(h) for h in headers]
        def index(predicate):
            return next((i for i, key in enumerate(keys) if predicate(key)), None)
        factor = index(lambda h: "factor" in h)
        well = index(lambda h: ("well" in h or h == "plate") and "paper" not in h)
        total = index(lambda h: "total" in h or "finalvolume" in h)
        if None in (factor, well, total):
            continue
        stock = index(lambda h: "stock" in h or "dye" in h or h == "sample")
        water = index(lambda h: "water" in h or "diluent" in h or "solvent" in h)
        ident = index(lambda h: h in {"dilution", "dilutionnumber", "sampleid"})
        rows = []
        for cells in table[1:]:
            if len(cells) != len(headers):
                raise ValueError("Ragged scientific table")
            location = re.fullmatch(WELL, cells[well].strip(), re.I)
            if not location:
                raise ValueError("Scientific table lacks explicit sample well")
            rows.append({"factor": _number(cells[factor]), "well": cells[well].upper(),
                         "total_volume_ul": _number(cells[total], unit_header=headers[total], volume=True),
                         "stock_ul": _number(cells[stock], unit_header=headers[stock], volume=True) if stock is not None else None,
                         "diluent_ul": _number(cells[water], unit_header=headers[water], volume=True) if water is not None else None,
                         "identity": int(_number(cells[ident])) if ident is not None else None})
        matches.append(rows)
    if len(matches) > 1:
        raise ValueError("Several conflicting scientific tables require review")
    if matches:
        return matches[0]
    # An explicitly ordered factor/row vector is the same information as YAML.
    series = re.search(r"dilution series\s*:\s*(.*?)\s+in\s+plate column\s*(\d+)\s*,?\s*rows\s*([A-H](?:\s*[, ]\s*[A-H])*)", text, re.I)
    total = re.search(rf"total volume per well\s*:\s*({NUM})\s*[uµμ]l", text, re.I)
    if series and total:
        factors = re.findall(rf"({NUM})\s*[x×]", series[1], re.I)
        rows = re.findall(r"[A-H]", series[3].upper())
        if factors and len(rows) == len(factors):
            return [{"factor": float(f), "well": r + series[2], "total_volume_ul": float(total[1]),
                     "stock_ul": None, "diluent_ul": None, "identity": i}
                    for i, (f, r) in enumerate(zip(factors, rows), start=1)]
    # Ordinary labeled lists are not required to use a YAML/JSON envelope.
    # Align only explicitly ordered factors and wells/rows from this response.
    factors_line = re.search(r"(?:^|\n)\s*[-*]?\s*(?:dilution\s+)?factors\s*:\s*([^\n]+)", text, re.I)
    total_line = re.search(rf"(?:total|final) volume(?: per well)?\s*:\s*({NUM})\s*[uµμ]l", text, re.I)
    wells_line = re.search(r"(?:plate|dilution|destination) wells\s*:\s*([^\n]+)", text, re.I)
    if factors_line and total_line:
        factors = re.findall(NUM, factors_line[1])
        wells = re.findall(rf"\b{WELL}\b", wells_line[1], re.I) if wells_line else []
        if not wells:
            column = re.search(r"plate column\s*:\s*(\d+)", text, re.I)
            row_line = re.search(r"plate rows\s*:\s*([^\n]+)", text, re.I)
            if column and row_line:
                wells = [r.upper() + column[1] for r in re.findall(r"\b[A-H]\b", row_line[1], re.I)]
        if factors and len(wells) == len(factors):
            return [{"factor": float(f), "well": w.upper(), "total_volume_ul": float(total_line[1]),
                     "stock_ul": None, "diluent_ul": None, "identity": i}
                    for i, (f, w) in enumerate(zip(factors, wells), start=1)]
    return []


def explicit_text_plan(text: str, data: dict | None = None) -> AgentPlan | None:
    """Resolve only explicit facts; unknown formats are not incorrect agent plans."""
    if data:
        try:
            candidate = _repo_yaml(data, text)
            if candidate:
                return candidate
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    if not _independent(text):
        return None
    plain = text.replace("*", "").replace("`", "")
    rows = _sample_rows(plain)
    if not rows:
        return None
    replicates = re.search(r"replicates\s*:\s*(\d+)", plain, re.I)
    drops = re.search(r"drops per (?:position|spot)\s*:\s*(\d+)", plain, re.I)
    volume = re.search(rf"drop(?:let)? volume\s*:\s*({NUM})\s*[uµμ]l", plain, re.I)
    samples = []
    for row in rows:
        targets = []
        for line in plain.splitlines():
            source_match = re.search(rf"\b{row['well']}\b.*?(?:→|->|\bonto\b|\bto\b).*?\b({WELL})\b", line, re.I)
            identity_match = re.search(r"dilution\s*:?\s*(\d+)", line, re.I)
            factor_match = re.search(rf"({NUM})\s*[x×]", line, re.I)
            paper_match = re.search(rf"(?:paper\s+(?:position\s+)?|positions?\s+)({WELL})\b", line, re.I)
            if source_match:
                targets.append((source_match[1].upper(), line))
            elif paper_match and identity_match and row["identity"] is not None and int(identity_match[1]) == row["identity"]:
                if factor_match and float(factor_match[1]) != row["factor"]:
                    raise ValueError("Logical source identity and stated factor conflict")
                targets.append((paper_match[1].upper(), line))
        unique = {t for t, _ in targets}
        if len(unique) != 1:
            return None
        line = targets[0][1]
        line_drop = re.search(rf"\(\s*1\s+drop\s*,\s*({NUM})\s*[uµμ]l\s*\)", line, re.I)
        group_count = re.search(r"\bcount\s+(\d+)", line, re.I)
        group_drops = re.search(r"\bdrops\s+(\d+)", line, re.I)
        group_volume = re.search(rf"\bvolume\s+({NUM})\s*[uµμ]l", line, re.I)
        if not (replicates and drops and volume) and not line_drop and not (group_count and group_drops and group_volume):
            return None
        sample = {k: v for k, v in row.items() if k != "identity"}
        samples.append(Sample(**sample, paper_position=next(iter(unique)),
                              droplet_volume_ul=float(group_volume[1]) if group_volume else float(volume[1]) if volume else float(line_drop[1]),
                              replicates=int(group_count[1]) if group_count else int(replicates[1]) if replicates else 1,
                              drops_per_spot=int(group_drops[1]) if group_drops else int(drops[1]) if drops else 1))
    return _envelope(samples, plain)
