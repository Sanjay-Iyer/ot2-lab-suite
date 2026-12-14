"""Independent evaluator policy and typed, auditable requirement comparisons.

No agent imports, model calls, target loading or experimental state mutation.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import math
from pathlib import Path
import re

import yaml

VERSION = "scientific-operations-2.0.0"
CATEGORIES = ("scientific_accuracy", "procedural_accuracy", "execution_success", "reproduction_fidelity")
STATUSES = ("PASS", "PASS_WITH_WARNINGS", "FAIL", "INCONCLUSIVE", "NOT_ATTEMPTED", "NOT_APPLICABLE", "NOT_EVALUATED")


@dataclass(frozen=True)
class Tolerances:
    reagent_volume_ul: float = 0.05
    total_volume_ul: float = 0.10
    concentration_relative: float = 0.001
    duration_seconds: float = 0.01
    temperature_c: float = 0.000001
    essential_zero_ul: float = 0.000000001

    def __post_init__(self):
        if any(not math.isfinite(v) or v < 0 for v in asdict(self).values()):
            raise ValueError("Evaluation tolerances must be finite and nonnegative")


def load_policy(path=None):
    path = Path(path) if path else Path(__file__).resolve().parents[4]/"configs/experiments/evaluation_policy.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    invariants={'version':VERSION,'minimum_waits_from_specification':True,
                'sample_matching':'composition_source_destination_and_role','required_identifiers_from_scientist_request':True,
                'python_byte_identity_required':False,'missing_evidence':'NOT_EVALUATED','independent_llm_evaluator':False}
    for key,value in invariants.items():
        if raw.get(key)!=value:raise ValueError(f'Unsupported evaluation policy {key}={raw.get(key)!r}; expected {value!r}')
    return Tolerances(**raw["tolerances"]), raw


_UNITS = {
    "ul": ("uL", 1), "ml": ("uL", 1000), "l": ("uL", 1000000), "nl": ("uL", .001),
    "s": ("s", 1), "sec": ("s", 1), "seconds": ("s", 1), "min": ("s", 60), "minutes": ("s", 60),
    "mm": ("mM", 1), "um": ("mM", .001), "nm": ("mM", .000001), "m": ("mM", 1000),
    "c": ("C", 1), "degc": ("C", 1), "%": ("%", 1),
}


def quantity(value, expected_unit=None):
    """Normalize explicit units before numerical comparison; bare numbers use field units."""
    if isinstance(value, bool):
        raise ValueError("Boolean is not a scientific quantity")
    if isinstance(value, dict):
        number, unit = value["value"], value["unit"]
    elif isinstance(value, str):
        match = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s]*)\s*", value)
        if not match:
            raise ValueError(f"Unrecognized scientific quantity: {value!r}")
        number, unit = float(match[1]), match[2] or expected_unit
    else:
        number, unit = value, expected_unit
    unit = (unit or "").replace("µ", "u").replace("μ", "u").replace("°", "").lower()
    expected = (expected_unit or "").replace("µ", "u").lower()
    normalized, factor = _UNITS.get(unit, (unit, 1))
    expected_normalized = _UNITS.get(expected, (expected, 1))[0]
    if expected_unit and normalized != expected_normalized:
        raise ValueError(f"Incompatible units {unit!r} and {expected_unit!r}")
    result = float(number)*factor
    if not math.isfinite(result):
        raise ValueError("Non-finite scientific quantity")
    return result


def summarize(records):
    mandatory = [r for r in records if r.get("mandatory")]
    evaluated = [r for r in mandatory if r["status"] in ("PASS", "PASS_WITH_WARNINGS", "FAIL")]
    passed = sum(r["status"] in ("PASS", "PASS_WITH_WARNINGS") for r in evaluated)
    failed = sum(r["status"] == "FAIL" for r in mandatory)
    not_evaluated = sum(r["status"] == "NOT_EVALUATED" for r in mandatory)
    warnings = sum(r["status"] == "PASS_WITH_WARNINGS" for r in records)
    variations = len({(r.get('variation_type'),str(r.get('expected')),str(r.get('actual'))) for r in records if r.get('variation_type')})
    if failed:
        status = "FAIL"
    elif not_evaluated:
        status = "NOT_EVALUATED"
    elif not mandatory:
        status = "NOT_APPLICABLE"
    else:
        status = "PASS_WITH_WARNINGS" if warnings else "PASS"
    return dict(status=status, mandatory_requirements=len(mandatory), requirements_evaluated=len(evaluated),
                requirements_satisfied=passed, requirements_violated=failed, warnings=warnings,
                accepted_variations=variations, requirements_not_evaluated=not_evaluated,
                evaluated_requirement_percent=100*passed/len(evaluated) if evaluated else None)


class CheckLog:
    def __init__(self, tolerances=None, context=None):
        self.tolerances = tolerances or load_policy()[0]
        self.context = context or {}
        self.records = []

    def add(self, check_id, category, requirement, expected, actual, *, status=None,
            error_type="requirement_mismatch", severity="critical", mandatory=True, unit=None,
            tolerance=None, relative=False, mode="target", explanation=None, evidence=None,
            recovered=False, variation_type=None):
        absolute = deviation = None
        if status is None:
            try:
                if tolerance is not None:
                    a, e = quantity(actual, unit), quantity(expected, unit)
                    absolute = abs(a-e)
                    deviation = 100*absolute/abs(e) if e != 0 else None
                    allowance = tolerance*abs(e) if relative else tolerance
                    passed = a+allowance >= e if mode == "minimum" else a-allowance <= e if mode == "maximum" else absolute <= allowance+1e-10
                else:
                    passed = actual == expected
                status = "PASS" if passed else "FAIL"
            except (ValueError, TypeError, KeyError):
                status = "NOT_EVALUATED" if actual is None else "FAIL"
                error_type = "unverifiable_quantity"
        row = {**self.context, "check_id": check_id, "category": category, "requirement": requirement,
               "expected": expected, "actual": actual, "unit": unit,
               "tolerance": dict(value=tolerance, type="relative" if relative else "absolute", mode=mode) if tolerance is not None else None,
               "absolute_deviation": absolute, "relative_deviation_percent": deviation,
               "status": status, "mandatory": mandatory,
               "severity": severity if status in ("FAIL", "NOT_EVALUATED") else "minor" if status == "PASS_WITH_WARNINGS" else "informational" if not mandatory else "none",
               "error_type": error_type if status in ("FAIL", "NOT_EVALUATED") else None,
               "variation_type": variation_type,
               "explanation": explanation or ("Requirement satisfied." if status == "PASS" else f"{requirement}: expected {expected!r}, observed {actual!r}."),
               "evidence_artifact": evidence, "file_path": None, "protocol_line_number": None,
               "simulation_event": None, "recovered": recovered, "evaluator_version": VERSION}
        self.records.append(row)
        return row

    def variation(self, check_id, expected, actual, explanation, *, variation_type="equivalent_representation", category="scientific_accuracy"):
        return self.add(check_id, category, "Record an accepted variation", expected, actual, status="PASS",
                        mandatory=False, severity="informational", variation_type=variation_type, explanation=explanation)

    def summary(self):
        categories={c:summarize([r for r in self.records if r["category"]==c]) for c in CATEGORIES}
        for category,values in categories.items():
            groups={}
            for row in self.records:
                if row['category']==category and row['mandatory']:
                    path=row['check_id'].split('/')
                    group='/'.join(path[:3] if path[0]=='deposition' else path[:2])
                    groups.setdefault(group,[]).append(row)
            outcomes=[summarize(rows)['status'] for rows in groups.values()]
            values['logical_requirement_groups']=len(groups)
            values['logical_groups_satisfied']=sum(s in ('PASS','PASS_WITH_WARNINGS') for s in outcomes)
            values['logical_group_percent']=100*values['logical_groups_satisfied']/len(groups) if groups else None
        return {"overall":summarize(self.records),"categories":categories}
