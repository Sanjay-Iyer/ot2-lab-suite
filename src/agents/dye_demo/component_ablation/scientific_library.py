"""Scientific skills library (skills/scientific_library): metadata, validation and retrieval.

Each skill is a Markdown file whose YAML frontmatter declares ``domain: scientific_library``.
``catalog()`` gives the concise discovery metadata that ``list_skills`` returns; full bodies
are read only on request (``read_skill``). The library is opt-in for the ablation harness
(``ABLATION_SKILL_LIBRARY=scientific``, see ``skill_library.py``) and is never placed in a
system prompt, schema, tool description or validation message.

``search()`` is a deterministic keyword ranking used only by the maintenance CLI and the
discovery smoke tests; the agent chooses skills itself from ``catalog()``.

No experiment identifiers, recipes, evaluator or harness imports belong in this module.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

LIBRARY_VERSION = "scientific-library-1.0.0"
ROOT_RELATIVE = "skills/scientific_library"
INDEX_RELATIVE = f"{ROOT_RELATIVE}/INDEX.md"
REFERENCES_SKILL = "scientific-references"
DOMAIN = "scientific_library"
CATEGORIES = ("nanoparticle_synthesis", "laboratory_automation", "experimental_design", "sers")
STATUSES = ("literature_verified", "established_principles", "proposed_robotic_adaptation", "lab_specific_guidance")
REQUIRED = ("name", "title", "domain", "category", "description", "keywords", "use_when",
            "related_skills", "validation_status")
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DEFAULT_REPO = Path(__file__).resolve().parents[4]

CATALOG_GUIDANCE = (
    "Each entry is a summary only. Choose the skills whose description, keywords or use_when match the "
    "intent of the request, retrieve them with read_skill(name), and combine several when a task spans "
    "synthesis, automation, experimental design and SERS. Retrieve further skills named in a skill's "
    "related_skills when you need them. If no skill covers the question, say so.")


@dataclass(frozen=True)
class ScientificSkill:
    name: str
    title: str
    category: str
    description: str
    keywords: tuple[str, ...]
    use_when: tuple[str, ...]
    related_skills: tuple[str, ...]
    references: tuple[str, ...]
    validation_status: str
    path: str  # repository-relative, forward slashes
    body: str


def _split(text: str, path: Path) -> tuple[dict[str, Any], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration as exc:
        raise ValueError(f"scientific skill {path} has unterminated YAML frontmatter") from exc
    meta = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"scientific skill {path} frontmatter must be a mapping")
    return meta, "\n".join(lines[end + 1:]).strip()


def _strings(meta: dict[str, Any], key: str) -> tuple[str, ...]:
    value = meta.get(key, [])
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(f"field {key!r} must be a list of non-empty strings")
    return tuple(" ".join(v.split()) for v in value)


@lru_cache(maxsize=4)
def load(repo: Path = DEFAULT_REPO) -> tuple[ScientificSkill, ...]:
    """All skills of the library, sorted by category order then file path. Raises on malformed metadata."""
    root = Path(repo) / ROOT_RELATIVE
    skills = []
    for path in sorted(root.glob("*/*.md")):
        meta, body = _split(path.read_text(encoding="utf-8"), path)
        if meta.get("domain") != DOMAIN:
            continue  # category READMEs are for people, not skills
        missing = [k for k in REQUIRED if meta.get(k) in (None, "", [])]
        if missing:
            raise ValueError(f"scientific skill {path} lacks {missing}")
        try:
            skill = ScientificSkill(
                name=str(meta["name"]).strip(), title=" ".join(str(meta["title"]).split()),
                category=str(meta["category"]).strip(), description=" ".join(str(meta["description"]).split()),
                keywords=_strings(meta, "keywords"), use_when=_strings(meta, "use_when"),
                related_skills=_strings(meta, "related_skills"), references=_strings(meta, "references"),
                validation_status=str(meta["validation_status"]).strip(),
                path=path.relative_to(repo).as_posix(), body=body)
        except ValueError as exc:
            raise ValueError(f"scientific skill {path}: {exc}") from exc
        skills.append(skill)
    order = {c: i for i, c in enumerate(CATEGORIES)}
    return tuple(sorted(skills, key=lambda s: (order.get(s.category, len(order)), s.path)))


def by_name(repo: Path = DEFAULT_REPO) -> dict[str, ScientificSkill]:
    return {s.name: s for s in load(repo)}


def skill_paths(repo: Path = DEFAULT_REPO) -> dict[str, str]:
    """name -> repository-relative file, the allowlist read_skill serves."""
    return {s.name: s.path for s in load(repo)}


def catalog(repo: Path = DEFAULT_REPO) -> dict[str, Any]:
    """Concise discovery metadata for list_skills (no skill bodies)."""
    skills = load(repo)
    return {"library_version": LIBRARY_VERSION, "count": len(skills), "guidance": CATALOG_GUIDANCE,
            "skills": [{"name": s.name, "category": s.category, "description": s.description,
                        "keywords": ", ".join(s.keywords), "use_when": "; ".join(s.use_when)}
                       for s in skills]}


def reference_keys(repo: Path = DEFAULT_REPO) -> set[str]:
    refs = by_name(repo).get(REFERENCES_SKILL)
    if refs is None:
        return set()
    return set(re.findall(r"^\|\s*([A-Za-z][A-Za-z0-9]+)\s*\|", refs.body, flags=re.M)) - {"Key"}


def validate(repo: Path = DEFAULT_REPO) -> list[str]:
    """Problems with the library's metadata and cross-references; empty when consistent."""
    problems: list[str] = []
    try:
        skills = load(repo)
    except ValueError as exc:
        return [str(exc)]
    names = [s.name for s in skills]
    for name in {n for n in names if names.count(n) > 1}:
        problems.append(f"duplicate skill name {name!r}")
    titles = [s.title for s in skills]
    for title in {t for t in titles if titles.count(t) > 1}:
        problems.append(f"duplicate title {title!r}")
    known, refs = set(names), reference_keys(repo)
    if REFERENCES_SKILL not in known:
        problems.append(f"missing {REFERENCES_SKILL} skill")
    for s in skills:
        where = s.path
        if not NAME_PATTERN.match(s.name):
            problems.append(f"{where}: name {s.name!r} is not kebab-case")
        if s.category not in CATEGORIES or Path(s.path).parent.name != s.category:
            problems.append(f"{where}: category {s.category!r} does not match its directory")
        if s.validation_status not in STATUSES:
            problems.append(f"{where}: unknown validation_status {s.validation_status!r}")
        if not s.body:
            problems.append(f"{where}: empty body")
        if len(s.description) > 600:
            problems.append(f"{where}: description longer than 600 characters")
        for other in s.related_skills:
            if other not in known:
                problems.append(f"{where}: related skill {other!r} does not exist")
            if other == s.name:
                problems.append(f"{where}: lists itself as related")
        for key in s.references:
            if key not in refs:
                problems.append(f"{where}: reference key {key!r} not in {REFERENCES_SKILL}")
        for mentioned in set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`", s.body)):
            if mentioned not in known and not mentioned.startswith(("ot2-", "nanodrop-")):
                problems.append(f"{where}: body mentions unknown skill `{mentioned}`")
    index = Path(repo) / INDEX_RELATIVE
    if not index.is_file():
        problems.append(f"missing {INDEX_RELATIVE}")
    else:
        text = index.read_text(encoding="utf-8")
        if LIBRARY_VERSION not in text:
            problems.append(f"{INDEX_RELATIVE} does not state {LIBRARY_VERSION}")
        listed = set(re.findall(r"^\|\s*([a-z0-9]+(?:-[a-z0-9]+)+)\s*\|", text, flags=re.M))
        for name in known - listed:
            problems.append(f"{INDEX_RELATIVE} does not list {name}")
        for name in listed - known:
            problems.append(f"{INDEX_RELATIVE} lists unknown skill {name}")
    return problems


_STOP = set("a an and are as at be by can do does for from how i if in into is it its me my of on or should "
            "the their them then there these this to was what when where which why will with would you your "
            "instead use using get make made need".split())


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:[.:][a-z0-9]+)*", text.lower())
    out = []
    for w in words:
        if w in _STOP:
            continue
        if len(w) > 4 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def search(query: str, limit: int = 5, repo: Path = DEFAULT_REPO) -> list[dict[str, Any]]:
    """Rank skills for a natural-language query (maintenance and smoke tests).

    Uses only the fields catalog() shows the agent: name, description, keywords, use_when.
    """
    q_text = " " + " ".join(_tokens(query)) + " "
    q_tokens = set(q_text.split())
    ranked = []
    for s in load(repo):
        score, matched = 0.0, []
        for phrase in s.keywords:
            p = " ".join(_tokens(phrase))
            if not p:
                continue
            if " " in p and f" {p} " in q_text:
                score += 3.0
                matched.append(phrase)
            elif " " not in p and p in q_tokens:
                score += 2.0
                matched.append(phrase)
        meta_tokens = set(_tokens(" ".join((s.name.replace("-", " "), s.description, *s.use_when))))
        overlap = sorted((q_tokens & meta_tokens) - {t for m in matched for t in _tokens(m)})
        score += 0.5 * len(overlap)
        if score:
            ranked.append({"name": s.name, "score": round(score, 2), "matched_keywords": matched,
                           "matched_terms": overlap})
    ranked.sort(key=lambda r: (-r["score"], r["name"]))
    return ranked[:limit]
