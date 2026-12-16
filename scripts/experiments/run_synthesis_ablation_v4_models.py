#!/usr/bin/env python3
"""Run a simulation-only WORK sweep for A–C (V3) or D (V4, default).

Uses the active Python/Vertex ADC setup. Each model gets fresh controls and an
independent timestamped collection per study.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


REPO = Path(__file__).resolve().parents[2]
# Model IDs and routes come from the user's WORK access checks and earlier runs.
# The tuple is (full model ID, location, output subfolder).
DEFAULT_MODELS = {
    "carbon": ("gemini-4-carbon", "us", "synthesis_v4_carbon"),
    "neon": ("gemini-4-neon", "us", "synthesis_v4_neon"),
    "hydrogen": ("gemini-4-hydrogen", "us", "synthesis_v4_hydrogen"),
    "gemini-3.8-flash": ("gemini-3.8-flash", "us", "synthesis_v4_38_flash"),
    "gemini-2.5-pro": ("gemini-2.5-pro", "us-central1", "synthesis_v4_25_pro"),
    "gemini-2.5-flash": ("gemini-2.5-flash", "us-central1", "synthesis_v4_25_flash"),
}
MODELS = {
    **DEFAULT_MODELS,
    "gemini-3.5-flash": ("gemini-3.5-flash", "us", "synthesis_v4_35_flash"),
    "gemini-3.5-flash-lite": ("gemini-3.5-flash-lite", "us", "synthesis_v4_35_flash_lite"),
    "gemini-2.5-flash-lite": ("gemini-2.5-flash-lite", "us-central1", "synthesis_v4_25_flash_lite"),
}


def selected_models(parser, names):
    if "all" in names:
        if len(names) != 1:
            parser.error("Use 'all' alone or list individual models.")
        return list(MODELS)
    return list(dict.fromkeys(names))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", "--sweep-models", nargs="+", choices=[*MODELS, "all"], default=list(DEFAULT_MODELS),
                        help="Run named models or all nine. Omit to retain the six original models.")
    parser.add_argument("--experiments", nargs="+", choices=list("ABCD"), default=["D"],
                        help="A/B/C use V3 and D uses V4. Default D.")
    parser.add_argument("--output-root", type=Path, default=Path(r"C:\01_agents"),
                        help="Parent of separate per-model result folders (default: C:\\01_agents).")
    parser.add_argument("--trials", type=int, default=1,
                        help="Independent trials per model/condition (default: 1).")
    parser.add_argument("--gemini25-location", default="us-central1",
                        help="Vertex route for the 2.5 baselines (default: their previous us-central1 route).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print commands without calling an LLM or running simulations.")
    parser.add_argument('--debug-llm',action='store_true',help='Capture sanitized requests, transport responses and processing diagnostics.')
    args = parser.parse_args(argv)
    if args.trials < 1:
        parser.error("--trials must be at least 1")
    if not args.gemini25_location.strip():
        parser.error("--gemini25-location must not be empty")

    # Relative output roots are anchored to the repository, just like the runner.
    output_root = args.output_root
    if not output_root.is_absolute():
        output_root = REPO / output_root
    results = []
    models = selected_models(parser, args.models)
    studies = [(3, [e for e in "ABC" if e in args.experiments]), (4, ["D"] if "D" in args.experiments else [])]
    for version, experiments in studies:
        if not experiments:
            continue
        results.extend(run_study(version, experiments, models, args, output_root))

    if results:
        print("\n=== Collection exit statuses (see each collection's reports) ===", flush=True)
        for model, code in results:
            print(f"{model}: {code}", flush=True)
        print("Nonzero status can reflect benchmark failures, including missing-component ablations; "
              "inspect each collection's control gate and primary results.", flush=True)
    return int(any(code != 0 for _, code in results))


def run_study(version, experiments, models, args, output_root):
    runner = REPO / f"scripts/experiments/run_synthesis_ablation_v{version}.py"
    results = []
    for choice in models:
        model, location, subfolder = MODELS[choice]
        subfolder = subfolder.replace("synthesis_v4_", f"synthesis_v{version}_")
        if model.startswith("gemini-2.5-"):
            location = args.gemini25_location.strip()
        command = [
            sys.executable, str(runner), "--experiments", *experiments,
            "--profile", "configs/work/agent.yaml", "--model", model,
            "--location", location, "--output", str(output_root / subfolder),
            "--execution-mode", "persistent", "--allow-ablations", "--conditions", "all",
            "--trials", str(args.trials), "--temperature", "0", "--max-turns", "48" if version==4 else "24",
            "--max-retries", "3", "--request-interval", "0", "--llm-timeout", "180",
            "--initialization-timeout", "300",
        ]
        if args.debug_llm:command.append('--debug-llm')
        print(f"\n=== V{version} {' '.join(experiments)}: {model} / {location} ===", flush=True)
        print(subprocess.list2cmdline(command), flush=True)
        if args.dry_run:
            continue
        result = subprocess.run(command, cwd=REPO, check=False)
        results.append((f"V{version} {model}", result.returncode))
        # Benchmark failures can produce a nonzero exit status. Preserve the
        # model's evidence and continue with the next independent collection.
        print(f"Collection exit status for {model}: {result.returncode}", flush=True)

    return results


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nModel sweep interrupted; no further collections will start.", flush=True)
        raise SystemExit(130)
