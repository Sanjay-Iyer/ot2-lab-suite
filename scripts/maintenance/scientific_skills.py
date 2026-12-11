#!/usr/bin/env python3
"""Inspect and check the scientific skills library (skills/scientific_library). Read-only.

    python scripts/maintenance/scientific_skills.py check
    python scripts/maintenance/scientific_skills.py list
    python scripts/maintenance/scientific_skills.py search "pipette minimum volume"
    python scripts/maintenance/scientific_skills.py show reaction-scaling

`search` is the same deterministic keyword ranking the smoke tests use; an agent picks skills
itself from the list_skills catalog. Nothing here contacts a robot or an LLM.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.agents.dye_demo.component_ablation import scientific_library as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="validate metadata, cross-references, reference keys and the index")
    listing = sub.add_parser("list", help="list skills, or print the list_skills catalog with --json")
    listing.add_argument("--json", action="store_true")
    find = sub.add_parser("search", help="rank skills for a question by catalog metadata")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=5)
    show = sub.add_parser("show", help="print one skill (frontmatter and body)")
    show.add_argument("name")
    args = parser.parse_args()

    if args.command == "check":
        problems = lib.validate()
        for problem in problems:
            print("PROBLEM", problem)
        print(f"{len(lib.load())} skills, {len(problems)} problem(s), {lib.LIBRARY_VERSION}")
        return 1 if problems else 0
    if args.command == "list":
        if args.json:
            print(json.dumps(lib.catalog(), indent=2, ensure_ascii=False))
        else:
            for skill in lib.load():
                print(f"{skill.name:34} {skill.category:24} {skill.validation_status}")
        return 0
    if args.command == "search":
        for hit in lib.search(args.query, limit=args.limit):
            print(f"{hit['score']:6.1f}  {hit['name']}")
        return 0
    skill = lib.by_name().get(args.name)
    if skill is None:
        print(f"Unknown skill {args.name!r}. Known: {', '.join(lib.by_name())}", file=sys.stderr)
        return 2
    print((lib.DEFAULT_REPO / skill.path).read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
