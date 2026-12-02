"""Shared constants, read helpers and provenance tracking for the ablation analysis pipeline.

Every original file the pipeline opens goes through `read_json`, `read_csv_rows`, `read_text` or `read_jsonl`, which
record the path in READ_FILES so the inventory can state which originals were parsed.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any, Iterable

LOG = logging.getLogger("ablation_analysis")

CONDITIONS = ["01_control", "02_without_schema", "03_without_skills", "04_without_tools", "05_without_memory"]
LABELS = {
    "01_control": "Control",
    "02_without_schema": "No schema",
    "03_without_skills": "No skills",
    "04_without_tools": "No tools",
    "05_without_memory": "No memory",
}
ABLATED = {"01_control": "none", "02_without_schema": "schema", "03_without_skills": "skills",
           "04_without_tools": "tools", "05_without_memory": "memory"}
# Okabe-Ito colour-blind-safe palette; one fixed colour per condition across all figures.
COLORS = {
    "01_control": "#4D4D4D",
    "02_without_schema": "#E69F00",
    "03_without_skills": "#56B4E9",
    "04_without_tools": "#009E73",
    "05_without_memory": "#CC79A7",
}
PASS_COLOR = "#0072B2"
FAIL_COLOR = "#D55E00"
NA_COLOR = "#BDBDBD"
PARTS = {1: "part1_initial_experiment", 2: "part2_recalled_experiment"}
PART_LABEL = {1: "Part 1 (run + save)", 2: "Part 2 (recall + reproduce)"}
EXPERIMENTS = ["A", "B", "C", "D", "E", "F"]
NA = "NA"  # explicit missing-value marker written to every CSV

READ_FILES: set[str] = set()


def track(path: Path) -> Path:
    READ_FILES.add(str(Path(path).resolve()))
    return path


def read_json(path: Path) -> Any:
    path = Path(path)
    if not path.is_file():
        return None
    track(path)
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str | None:
    path = Path(path)
    if not path.is_file():
        return None
    track(path)
    return path.read_text(encoding="utf-8", errors="replace")


def read_jsonl(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        return []
    track(path)
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def read_csv_rows(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        return []
    track(path)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_collection(input_path: Path) -> Path:
    """The folder holding experiment_manifest.json: the input itself or a descendant up to two levels down."""
    input_path = Path(input_path)
    if (input_path / "experiment_manifest.json").is_file():
        return input_path
    for depth in ("*", "*/*"):
        hits = sorted(p.parent for p in input_path.glob(f"{depth}/experiment_manifest.json"))
        if hits:
            if len(hits) > 1:
                raise ValueError(f"More than one collection under {input_path}: {hits}")
            return hits[0]
    raise FileNotFoundError(f"No experiment_manifest.json under {input_path}")


def to_float(value: Any) -> float | None:
    if value is None or value == "" or value == NA:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def to_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (None, "", NA):
        return None
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "pass"):
        return True
    if text in ("false", "0", "no", "fail"):
        return False
    return None


def flatten(prefix: str, value: Any, out: dict) -> dict:
    if isinstance(value, dict):
        for key, inner in value.items():
            flatten(f"{prefix}.{key}" if prefix else str(key), inner, out)
    else:
        out[prefix] = json.dumps(value) if isinstance(value, list) else value
    return out


def write_csv(frame, path: Path) -> Path:
    """Write with explicit NA markers (never silent blanks or zero substitution)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, na_rep=NA, encoding="utf-8", lineterminator="\n")
    LOG.info("wrote %s (%d rows)", path.name, len(frame))
    return path


def sessions(collection: Path) -> Iterable[tuple[str, str, str, int, Path]]:
    """Yield (experiment, condition, trial, part, session_dir) in a fixed, documented order."""
    for exp_dir in sorted(collection.glob("experiment_*")):
        experiment = exp_dir.name.split("_", 1)[1]
        for condition in CONDITIONS:
            for trial_dir in sorted((exp_dir / condition).glob("trial_*")):
                for part, name in PARTS.items():
                    folder = trial_dir / name
                    if folder.is_dir():
                        yield experiment, condition, trial_dir.name, part, folder


def trials(collection: Path) -> Iterable[tuple[str, str, str, Path]]:
    for exp_dir in sorted(collection.glob("experiment_*")):
        experiment = exp_dir.name.split("_", 1)[1]
        for condition in CONDITIONS:
            for trial_dir in sorted((exp_dir / condition).glob("trial_*")):
                yield experiment, condition, trial_dir.name, trial_dir
