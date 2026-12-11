#!/usr/bin/env python3
"""V4 Experiment D only: simulation-only ambient nanostar synthesis and SERS paper screening.

V3 A/B/C remain in run_synthesis_ablation_v3.py. Existing Vertex/ADC and orchestration are retained.
"""
from pathlib import Path
import argparse
import os
import sys
import time

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

REQUEST_SET = "synthesis_v4"
REQUEST_SET_ENV = "ABLATION_REQUEST_SET"
OUTPUT_SUBFOLDER = "synthesis_v4"
DEFAULT_MAX_TURNS = "48"
EXPERIMENTS = {"D": "ambient nanostar synthesis, dilution and SERS paper screening"}


def prepare_argv(argv: list[str]) -> list[str]:
    """Pin the modular V4 study, validate experiment IDs, set a generous turn budget, and isolate output."""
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
            f"run_synthesis_ablation_v4.py runs only the modular V4 study; drop --study {known.study}."
        )
    unknown = [e for e in (known.experiments or []) if e not in (*EXPERIMENTS, "all")]
    if unknown:
        raise SystemExit(
            f"Unknown experiment(s) {' '.join(unknown)} for the V4 synthesis study; use D or all."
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
    print("[startup] Synthesis study V4: " + "; ".join(f"{k} = {v}" for k, v in EXPERIMENTS.items()), flush=True)
    started = time.perf_counter()
    print("[startup] Importing ablation orchestration packages...", flush=True)
    from src.agents.dye_demo.component_ablation.standardized import main

    raise SystemExit(main(argv, bootstrap_import_seconds=time.perf_counter() - started))
