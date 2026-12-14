#!/usr/bin/env python3
"""Run V4 Experiment D sequentially with six models in the existing WORK environment.

Uses the active Python/Vertex ADC setup. Each model gets fresh controls and an
independent timestamped collection. The V4 protocol is simulation-only.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "scripts/experiments/run_synthesis_ablation_v4.py"
# Model IDs and routes come from the user's WORK access checks and earlier runs.
# The tuple is (full model ID, location, output subfolder).
MODELS = {
    "carbon": ("gemini-4-carbon", "us", "synthesis_v4_carbon"),
    "neon": ("gemini-4-neon", "us", "synthesis_v4_neon"),
    "hydrogen": ("gemini-4-hydrogen", "us", "synthesis_v4_hydrogen"),
    "gemini-3.8-flash": ("gemini-3.8-flash", "us", "synthesis_v4_38_flash"),
    "gemini-2.5-pro": ("gemini-2.5-pro", "us-central1", "synthesis_v4_25_pro"),
    "gemini-2.5-flash": ("gemini-2.5-flash", "us-central1", "synthesis_v4_25_flash"),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=list(MODELS), default=list(MODELS),
                        help="Models to collect sequentially (default: all six).")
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
    for choice in dict.fromkeys(args.models):
        model, location, subfolder = MODELS[choice]
        if model.startswith("gemini-2.5-"):
            location = args.gemini25_location.strip()
        command = [
            sys.executable, str(RUNNER), "--experiments", "D",
            "--profile", "configs/work/agent.yaml", "--model", model,
            "--location", location, "--output", str(output_root / subfolder),
            "--execution-mode", "persistent", "--allow-ablations", "--conditions", "all",
            "--trials", str(args.trials), "--temperature", "0", "--max-turns", "48",
            "--max-retries", "3", "--request-interval", "0", "--llm-timeout", "180",
            "--initialization-timeout", "300",
        ]
        if args.debug_llm:command.append('--debug-llm')
        print(f"\n=== V4 D: {model} / {location} ===", flush=True)
        print(subprocess.list2cmdline(command), flush=True)
        if args.dry_run:
            continue
        result = subprocess.run(command, cwd=REPO, check=False)
        results.append((model, result.returncode))
        # Benchmark failures can produce a nonzero exit status. Preserve the
        # model's evidence and continue with the next independent collection.
        print(f"Collection exit status for {model}: {result.returncode}", flush=True)

    if results:
        print("\n=== Collection exit statuses (see each collection's reports) ===", flush=True)
        for model, code in results:
            print(f"{model}: {code}", flush=True)
        print("Nonzero status can reflect benchmark failures, including missing-component ablations; "
              "inspect each collection's control gate and primary results.", flush=True)
    return int(any(code != 0 for _, code in results))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nModel sweep interrupted; no further collections will start.", flush=True)
        raise SystemExit(130)
