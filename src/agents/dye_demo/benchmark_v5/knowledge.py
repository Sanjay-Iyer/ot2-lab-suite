"""Allowlisted reusable procedures; no scenario IDs, matrices or evaluator imports."""
from pathlib import Path
import hashlib

REPO = Path(__file__).resolve().parents[4]
RELEVANT = {
    'nanostar-synthesis': 'skills/v5/nanostar_synthesis.md',
    'liquid-handling': 'skills/v5/liquid_handling.md',
    'ambient-scheduling': 'skills/v5/ambient_scheduling.md',
    'dilution-planning': 'skills/v4/dilution_planning.md',
    'printing-methodology': 'skills/v3/printing_methodology.md',
    'resource-management': 'skills/v5/resource_management.md',
    'sample-traceability': 'skills/v5/sample_traceability.md',
    'protocol-verification': 'skills/v3/protocol_verification.md',
    'working-stock-preparation': 'skills/v5/working_stock_preparation.md',
    'reagent-functions': 'skills/scientific_library/nanoparticle_synthesis/reagent_functions.md',
}
DISTRACTORS = {'optical-calibration': 'skills/v5/unrelated_calibration.md',
               'microscopy-provenance': 'skills/v5/unrelated_microscopy.md',
               'chromatography-records': 'skills/v5/unrelated_chromatography.md'}


def paths(expanded=False):
    return {**RELEVANT, **(DISTRACTORS if expanded else {})}


def retrieve(name, expanded=False):
    relative = paths(expanded).get(name)
    if relative is None:
        return dict(found=False, error='Skill is not in this session catalog.')
    text = (REPO/relative).read_text(encoding='utf-8')
    return dict(found=True, name=name, procedure=text, sha256=hashlib.sha256(text.encode()).hexdigest())


def static_sop():
    return '\n\n'.join(retrieve(name)['procedure'] for name in RELEVANT)
