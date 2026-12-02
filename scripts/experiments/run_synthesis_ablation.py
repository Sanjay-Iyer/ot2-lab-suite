#!/usr/bin/env python3
"""Version 2 of run_standardized_ablation.py: the synthesis-only modular study.

Same runner, startup/import logging, workers, evaluation and reports as run_standardized_ablation.py --study modular,
but only the three synthesis experiments, relabelled so they read A, B, C:

    A = synthesis only on the hot plate            (was D)
    B = dilute and print a nanoparticle stock      (was E)
    C = synthesis, then dilute and print it        (was F)

The dye dilution-print experiments (old A-C) are not run. Fixtures: configs/experiments/nanodrop_synthesis/.
Every other option is passed through unchanged. Without --output, collections go to a `synthesis_v2` folder under
the profile's ablation_output_root, so they never mix with the A-F collections.
"""
from pathlib import Path
import argparse
import os
import sys
import time

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

REQUEST_SET = "synthesis"
REQUEST_SET_ENV = "ABLATION_REQUEST_SET"  # read by component_ablation.modular_evaluation; inherited by workers
OUTPUT_SUBFOLDER = "synthesis_v2"
EXPERIMENTS = {
    "A": "synthesis only (was D)",
    "B": "nanoparticle stock dilute + print (was E)",
    "C": "synthesis, then dilute + print (was F)",
}
OLD_TO_NEW = {"D": "A", "E": "B", "F": "C"}


def prepare_argv(argv: list[str]) -> list[str]:
    """Pin the modular study, reject IDs this study lacks, and give v2 its own default output folder."""
    argv = list(argv)
    if "--worker" in argv:
        return argv
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument("--study")
    pre.add_argument("--experiments", nargs="+")
    pre.add_argument("--profile", default="configs/home/agent.yaml")
    pre.add_argument("--output")
    known, _ = pre.parse_known_args(argv)

    if known.study not in (None, "modular"):
        raise SystemExit("run_synthesis_ablation.py runs only the modular synthesis study; drop --study "
                         f"{known.study} (use run_standardized_ablation.py for the legacy study).")
    unknown = [e for e in (known.experiments or []) if e not in (*EXPERIMENTS, "all")]
    if unknown:
        hints = ", ".join(f"{e} is now {OLD_TO_NEW[e]}" for e in unknown if e in OLD_TO_NEW)
        raise SystemExit(f"Unknown experiment(s) {' '.join(unknown)} for the synthesis study; use A, B, C or all."
                         + (f" ({hints})" if hints else ""))
    if known.study is None:
        argv = ["--study", "modular", *argv]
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
    print("[startup] Synthesis study v2: " + "; ".join(f"{k} = {v}" for k, v in EXPERIMENTS.items()), flush=True)
    started=time.perf_counter()
    print('[startup] Importing ablation orchestration packages...',flush=True)
    from src.agents.dye_demo.component_ablation.standardized import main
    raise SystemExit(main(argv, bootstrap_import_seconds=time.perf_counter()-started))
