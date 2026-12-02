#!/usr/bin/env python3
"""Version 3 of run_standardized_ablation.py: high-throughput modular synthesis & printing study.

Preserves V1 (run_standardized_ablation.py --study modular) and V2 (run_synthesis_ablation.py) untouched.
Uses the same persistent Vertex AI client, automated startup readiness checks, zero artificial pacing,
independent agent worker processes, digital-twin virtual consumable tracking, and 5-condition / 2-part
ablation methodology, while introducing:

    A = 12-condition factorial nanoparticle synthesis batch on the hot plate (tubes A1-B6)
    B = high-throughput multi-stock dilution & two-stage layered/overprint paper assay
    C = integrated 3-stage workflow: 4-condition synthesis -> traceable dilutions -> layered overprinting

Fixtures: configs/experiments/nanodrop_synthesis_v3/.
Modular skills: skills/v3/ (11 general procedural modules with mandatory catalog discovery).
Protocol: v21 (src/protocols/printing/15_ai_agent_v3_modular_workflow.py).
Without --output, collections go to a `synthesis_v3` folder under the profile's ablation_output_root.
"""
from pathlib import Path
import argparse
import os
import sys
import time

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

REQUEST_SET = "synthesis_v3"
REQUEST_SET_ENV = "ABLATION_REQUEST_SET"
OUTPUT_SUBFOLDER = "synthesis_v3"
DEFAULT_MAX_TURNS = "24"
EXPERIMENTS = {
    "A": "12-condition factorial nanoparticle synthesis batch (hot plate)",
    "B": "high-throughput multi-stock dilution and 2-stage layered paper printing",
    "C": "integrated 4-condition synthesis, traceable dilutions, and layered printing",
}


def prepare_argv(argv: list[str]) -> list[str]:
    """Pin the modular V3 study, validate experiment IDs, set a generous turn budget, and isolate output."""
    argv = list(argv)
    if "--worker" in argv:
        return argv
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument("--study")
    pre.add_argument("--experiments", nargs="+")
    pre.add_argument("--profile", default="configs/home/agent.yaml")
    pre.add_argument("--output")
    pre.add_argument("--max-turns")
    known, _ = pre.parse_known_args(argv)

    if known.study not in (None, "modular"):
        raise SystemExit(
            f"run_synthesis_ablation_v3.py runs only the modular V3 study; drop --study {known.study}."
        )
    unknown = [e for e in (known.experiments or []) if e not in (*EXPERIMENTS, "all")]
    if unknown:
        raise SystemExit(
            f"Unknown experiment(s) {' '.join(unknown)} for the V3 synthesis study; use A, B, C or all."
        )
    if known.study is None:
        argv = ["--study", "modular", *argv]
    if known.max_turns is None:
        argv += ["--max-turns", DEFAULT_MAX_TURNS]
    if known.output is None:
        import yaml

        profile_path = Path(known.profile)
        profile_path = profile_path if profile_path.is_absolute() else REPO / profile_path
        profile = yaml.safe_load(profile_path.read_text(encoding="utf-8")) or {}
        root = Path(profile.get("ablation_output_root") or "ablation_results_generalized")
        root = root if root.is_absolute() else REPO / root
        argv += ["--output", str(root / OUTPUT_SUBFOLDER)]
    return argv


if __name__ == "__main__":
    os.environ[REQUEST_SET_ENV] = REQUEST_SET
    argv = prepare_argv(sys.argv[1:])
    print("[startup] Synthesis study V3: " + "; ".join(f"{k} = {v}" for k, v in EXPERIMENTS.items()), flush=True)
    started = time.perf_counter()
    print("[startup] Importing ablation orchestration packages...", flush=True)
    from src.agents.dye_demo.component_ablation.standardized import main

    raise SystemExit(main(argv, bootstrap_import_seconds=time.perf_counter() - started))
