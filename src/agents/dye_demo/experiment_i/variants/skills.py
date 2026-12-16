"""Skill folders: SKILL.md (guidance), params.schema.json (parameters, defaults with provenance), validate.py."""
from __future__ import annotations
from functools import lru_cache
import importlib.util
import json

from .config import SKILL_ROOT, DOWNSTREAM_SKILLS

NAMES = ('reagent_addition', 'temperature_hold', 'shake_incubate', 'purification', 'human_handoff')


def folder(name):
    if name not in NAMES:
        raise ValueError(f'Unknown skill {name!r}; available: {list(NAMES)}')
    return SKILL_ROOT/name


@lru_cache(maxsize=None)
def schema(name):
    return json.loads((folder(name)/'params.schema.json').read_text(encoding='utf-8'))


@lru_cache(maxsize=None)
def module(name):
    path = folder(name)/'validate.py'
    spec = importlib.util.spec_from_file_location(f'i6_skill_{name}_validate', path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def document(name):
    if name in DOWNSTREAM_SKILLS:
        return dict(name=name, content=DOWNSTREAM_SKILLS[name].read_text(encoding='utf-8'), kind='downstream (unchanged)')
    return dict(name=name, content=(folder(name)/'SKILL.md').read_text(encoding='utf-8'),
                parameters=schema(name), kind='parameterized')


def listing():
    return [dict(name=n, kind='parameterized', files=['SKILL.md', 'params.schema.json', 'validate.py']) for n in NAMES] + \
           [dict(name=n, kind='downstream (unchanged)', files=[p.name]) for n, p in DOWNSTREAM_SKILLS.items()]


def defaults(name):
    """Skill defaults with their provenance (the third step of user > method card > skill default > ask)."""
    props = schema(name).get('properties', {})
    return {k: dict(value=v['default'], source=v.get('x-provenance', 'assumption'), reason=v.get('x-reason'))
            for k, v in props.items() if 'default' in v}


def check_schema(name, params):
    """JSON-Schema check of resolved values (types, enums, ranges). Returns error strings."""
    try:
        import jsonschema
    except ImportError:          # pragma: no cover - the simulation envs ship jsonschema
        return []
    doc = schema(name)
    if 'properties' not in doc:
        return []
    validator = jsonschema.Draft202012Validator(doc)
    return [f"{name}: {'/'.join(map(str, e.path)) or 'params'} {e.message}" for e in validator.iter_errors(params)]


def validate(name, params, context):
    result = module(name).validate(params, context)
    errors = check_schema(name, params) + list(result.get('errors', []))
    return dict(errors=errors, warnings=list(result.get('warnings', [])))
