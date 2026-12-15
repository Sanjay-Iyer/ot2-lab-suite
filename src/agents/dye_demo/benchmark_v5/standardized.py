"""Small data helpers without agent/evaluator coupling."""
import json
from pathlib import Path
import hashlib


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def fingerprint(value):
    return hashlib.sha256(json_text(value).encode()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    from ..component_ablation.llm_debug import sanitize, data
    path.write_text(json.dumps(sanitize(data(value)), ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
