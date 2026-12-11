"""Scientific skills library: metadata, opt-in loading, no-skills isolation and leakage guards.

The eight discovery smoke questions appear only here and in docs/scientific_skills, never in
skills/scientific_library. Ablation-mode checks run in subprocesses because the request set and
library selection are read from the environment at import time.
"""
import json
import os
import re
import subprocess
import sys

import pytest

from src.agents.dye_demo.component_ablation import scientific_library as lib
from src.agents.dye_demo.model import REPO

ROOT = REPO / lib.ROOT_RELATIVE
LIBRARY_FILES = sorted(ROOT.rglob("*.md"))

SMOKE = {
    "What chemicals are required for nanostar synthesis?": "nanostar-synthesis-sop",
    "Why does the reagent addition order matter?": "reagent-order-and-timing",
    "How do I scale the reaction to a different volume?": "reaction-scaling",
    "What should I do if the calculated reagent volume is below the pipette minimum?": "pipette-volume-management",
    "Can multiple reactions be initiated before mixing?": "reagent-order-and-timing",
    "Which parameters should I vary to investigate nanostar morphology?": "nanostar-parameter-optimization",
    "How should I prepare a paper-based SERS substrate?": "paper-substrate-preparation",
    "What could cause a weak Raman signal?": "sers-troubleshooting",
}


def _run(script: str, **env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if k not in ("ABLATION_SKILL_LIBRARY", "ABLATION_REQUEST_SET")}
    result = subprocess.run([sys.executable, "-c", script], cwd=REPO, env={**clean, **env},
                            text=True, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


# -- metadata and discovery -----------------------------------------------------------------

def test_library_validates_with_unique_metadata():
    assert lib.validate() == []
    skills = lib.load()
    assert len(skills) == 25
    assert len({s.name for s in skills}) == len({s.title for s in skills}) == 25
    assert {s.category for s in skills} == set(lib.CATEGORIES)
    assert lib.REFERENCES_SKILL in lib.by_name()
    for skill in skills:
        assert (REPO / skill.path).is_file() and skill.path.startswith(lib.ROOT_RELATIVE + "/")
        assert skill.validation_status in lib.STATUSES


def test_catalog_is_concise_and_carries_no_bodies():
    catalog = lib.catalog()
    assert catalog["count"] == 25 and catalog["library_version"] == lib.LIBRARY_VERSION
    assert all(set(entry) == {"name", "category", "description", "keywords", "use_when"} for entry in catalog["skills"])
    text = json.dumps(catalog)
    assert len(text) < 20_000
    assert "## " not in text and "Deriu" not in text  # summaries only; bodies and citations need read_skill


def test_other_skill_loaders_ignore_the_library():
    from src.agents.dye_demo.skills import discover_nanodrop_skills
    from src.labware.skills import discover_labware_skills
    from src.printing.skills import discover_printing_skills
    assert not list(ROOT.rglob("SKILL.md"))
    ours = set(lib.by_name())
    for discover in (discover_nanodrop_skills, discover_labware_skills, discover_printing_skills):
        assert not ours & {skill.name for skill in discover()}


@pytest.mark.parametrize("question,expected", SMOKE.items())
def test_smoke_questions_rank_the_expected_skill_first(question, expected):
    hits = lib.search(question, limit=5)
    top = [hit["name"] for hit in hits if hit["score"] == hits[0]["score"]]
    assert expected in top and len(top) <= 2  # ties are possible (e.g. pipette minimum vs scaling)


# -- benchmark-integrity guards ---------------------------------------------------------------

def _normal(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split())


@pytest.mark.parametrize("path", LIBRARY_FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_library_has_no_benchmark_identifiers_or_questions(path):
    text = path.read_text(encoding="utf-8")
    assert not re.findall(r"\b[A-H](?:1[0-2]|[1-9])\b", text), "well/position identifiers"
    assert not re.findall(r"\b[A-H]0[1-9]\b", text), "sample identifiers"
    assert not re.findall(r"\bExperiment\s+[A-Z]\b", text, flags=re.IGNORECASE), "experiment labels"
    body = _normal(text)
    assert not [q for q in SMOKE if _normal(q) in body], "smoke questions must not be embedded"


# -- calculations ---------------------------------------------------------------------------

def test_sop_formulations_keep_literature_concentrations():
    def finals(volumes_ul, stocks_mm):
        total = sum(volumes_ul.values())
        return total, {k: stocks_mm[k] * volumes_ul[k] / total for k in stocks_mm}

    lit_total, lit = finals({"water": 1000, "au": 36, "ag": 2, "aa": 6}, {"au": 10, "ag": 10, "aa": 100})
    ot2_total, ot2 = finals({"water": 232, "au": 9, "ag": 5, "aa": 15}, {"au": 10, "ag": 1.0, "aa": 10})
    assert (lit_total, ot2_total) == (1044, 261)
    for key in lit:
        assert ot2[key] == pytest.approx(lit[key], rel=1e-9)
    assert (round(lit["au"], 4), round(lit["ag"] * 1000, 2), round(lit["aa"], 4)) == (0.3448, 19.16, 0.5747)
    sop = (ROOT / "nanoparticle_synthesis" / "nanostar_synthesis_sop.md").read_text(encoding="utf-8")
    for printed in ("0.3448 mM", "19.16 µM", "0.5747 mM", "232 + 9 + 5 + 15 = 261"):
        assert printed in sop


def test_scaling_worked_example_is_consistent():
    total = 500
    au, ag, aa = 0.3448 * total / 10, 0.01916 * total / 1.0, 0.5747 * total / 20
    water = total - au - ag - aa
    assert (round(au, 2), round(ag, 2), round(aa, 2), round(water, 2)) == (17.24, 9.58, 14.37, 458.81)
    assert all(1.0 <= v <= 20.0 for v in (au, ag, aa))
    text = (ROOT / "nanoparticle_synthesis" / "reaction_scaling.md").read_text(encoding="utf-8")
    assert all(f"{v}" in text for v in ("17.24", "9.58", "14.37", "458.81"))


# -- ablation harness: opt-in loading and no-skills isolation ---------------------------------

def test_default_libraries_are_unchanged_without_opt_in():
    script = """
from src.agents.dye_demo.component_ablation import scientific_library as lib, skill_library as s
assert s.STUDY_VERSION != lib.LIBRARY_VERSION
assert not set(s.SKILLS) & set(lib.by_name())
assert not any(p.startswith(lib.ROOT_RELATIVE) for p in s.SKILLS.values())
assert 'scientific_library.py' not in str(s.component_hashes())
print(sorted(s.SKILLS))
"""
    for request_set in ("", "synthesis_v3", "synthesis_v4"):
        _run(script, **({"ABLATION_REQUEST_SET": request_set} if request_set else {}))


def test_opt_in_serves_only_the_scientific_library():
    script = """
from src.agents.dye_demo.component_ablation import scientific_library as lib, skill_library as s
assert s.SKILLS == lib.skill_paths() and s.INDEX == lib.INDEX_RELATIVE and s.DEPENDENCIES == {}
catalog = s.list_catalog()
assert catalog['count'] == 25 and catalog['library_version'] == lib.LIBRARY_VERSION
hit = s.retrieve('nanostar-synthesis-sop')
assert hit['found'] and 'Deriu' in hit['procedure'] and len(hit['modules']) == 1
for name in ('nanoparticle-synthesis', '../../AGENTS.md', 'skills/scientific_library/INDEX.md', 'INDEX'):
    assert s.retrieve(name)['found'] is False, name
hashes = s.component_hashes()
assert lib.INDEX_RELATIVE in hashes['skills']
assert 'src/agents/dye_demo/component_ablation/scientific_library.py' in hashes['implementation']
"""
    for request_set in ("", "synthesis_v4"):
        _run(script, ABLATION_SKILL_LIBRARY="scientific", **({"ABLATION_REQUEST_SET": request_set} if request_set else {}))


ISOLATION = """
import json, yaml
from pathlib import Path
from types import SimpleNamespace
from src.agents.dye_demo.component_ablation import modular_evaluation as m, skill_library as s
from src.agents.dye_demo.component_ablation.standardized_agent import StandardTools
base = yaml.safe_load(Path(m.INSTRUMENT).read_text(encoding='utf-8'))
out = {}
for skills in (False, True):
    components = {'skills': skills, 'schema': False, 'tools': True, 'memory': True}
    tools = StandardTools.__new__(StandardTools)
    tools.components, tools.initial, tools.resources = components, base, None
    tools.spec = {'study': 'modular', 'part': 1}
    out[str(skills)] = {'prompt': s.system_prompt(SimpleNamespace(initial=base, resources=None, components=components)),
                        'tools': sorted(t.name for t in tools.bound())}
print(json.dumps(out))
"""


@pytest.mark.parametrize("request_set", ["", "synthesis_v4"], ids=["modular", "synthesis_v4"])
def test_without_skills_condition_cannot_reach_the_library(request_set):
    env = {"ABLATION_REQUEST_SET": request_set} if request_set else {}
    default = json.loads(_run(ISOLATION, **env))
    science = json.loads(_run(ISOLATION, ABLATION_SKILL_LIBRARY="scientific", **env))
    off = science["False"]
    assert "read_skill" not in off["tools"] and "list_skills" not in off["tools"]
    assert off == default["False"]  # byte-identical prompt and tool set with or without the opt-in
    # (Chemical names can legitimately appear in the v4 instrument inventory, so the markers are library-only.)
    markers = [skill.name for skill in lib.load()] + ["Deriu", "scientific_library", lib.LIBRARY_VERSION]
    assert not [marker for marker in markers if marker in off["prompt"]]
    on = science["True"]
    assert "read_skill" in on["tools"]
    if request_set:  # v3/v4 mode: generic discovery wording only; the catalog comes from list_skills
        assert "list_skills" in on["tools"] and on["prompt"] == default["True"]["prompt"]
