#!/usr/bin/env python3
"""Run the four paired agent-component ablations (schema, skills, tools, memory) on the OT-2 digital twin.

    conda activate ai
    python scripts/experiments/run_component_ablations.py                     # all four, resuming finished ones
    python scripts/experiments/run_component_ablations.py --experiments 4 6   # only these
    python scripts/experiments/run_component_ablations.py --report-only       # rebuild the summary and CSV
    python scripts/experiments/run_component_ablations.py --controls-only     # deterministic checks, no LLM

Simulation only: the local Opentrons simulator, never the robot. There is no live mode. Results, one timestamped folder
per condition, go to ablation_results_claude/ with manifest.json, ablation_summary.md and ablation_results.csv.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.agents.dye_demo.component_ablation.agent import RateLimiter  # noqa: E402
from src.agents.dye_demo.component_ablation.experiments import (  # noqa: E402
    EXPERIMENTS, RESULTS_DIR, Settings, load_manifest, run_controls, run_experiment, simulator_version,
)
from src.agents.dye_demo.component_ablation.report import write_reports  # noqa: E402
from src.agents.dye_demo.session import simulator_python  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--experiments", nargs="*", default=list(EXPERIMENTS), metavar="N",
                        help="Which experiments (4 5 6 7). Default: all.")
    parser.add_argument("--output", type=Path, default=RESULTS_DIR)
    parser.add_argument("--force", action="store_true", help="Run again even when an identical result exists.")
    parser.add_argument("--rpm", type=float, default=8.0, help="Model calls per minute (free tier allows 15).")
    parser.add_argument("--simulator-python", default=None, help="Interpreter for the Opentrons simulator.")
    parser.add_argument("--controls-only", action="store_true", help="Only the deterministic controls (no LLM).")
    parser.add_argument("--report-only", action="store_true", help="Only rebuild ablation_summary.md and the CSV.")
    parser.add_argument("--interpretation", type=Path, default=None,
                        help="Markdown file with the reviewed interpretation to place at the top of the summary.")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    simulator = args.simulator_python or simulator_python() or sys.executable
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    controls_path = output / "controls_latest.json"
    interpretation = args.interpretation.read_text(encoding="utf-8") if args.interpretation else ""

    from src.core.config import Config

    environment = {"model": Config.get_gemini_model(), "provider": Config.get_llm_provider(), "temperature": 0,
                   "simulator": f"opentrons {simulator_version(simulator)} ({Path(simulator).parent.name})",
                   "protocol": "v19 (src/protocols/printing/13_ai_agent_dilution_print_demo.py, apiLevel 2.15)",
                   "robot contact": "none"}
    if args.report_only:
        controls = json.loads(controls_path.read_text(encoding="utf-8")) if controls_path.exists() else None
        summary, table = write_reports(output, controls=controls, environment=environment,
                                       interpretation=interpretation)
        print(f"Wrote {summary} and {table}")
        return 0

    settings = Settings(output=output, simulator=simulator,
                        llm_factory=lambda: Config.get_llm(temperature=0, max_retries=2),
                        model=Config.get_gemini_model(), provider=Config.get_llm_provider(),
                        limiter=RateLimiter(args.rpm), force=args.force,
                        emit=lambda line: print(line, flush=True))
    print(f"SIMULATION ONLY - no OT-2 is contacted. Results: {output}", flush=True)
    controls = run_controls(settings)
    controls_path.write_text(json.dumps(controls, indent=2, default=str), encoding="utf-8")
    exit_code = 0
    if not args.controls_only:
        manifest = load_manifest(output)
        for number in [str(n).zfill(2) for n in args.experiments]:
            try:
                run_experiment(settings, manifest, number)
            except RuntimeError as exc:
                print(f"[stopped] {exc}", flush=True)
                exit_code = 3
                break
    summary, table = write_reports(output, controls=controls, environment=environment, interpretation=interpretation)
    print(f"Wrote {summary} and {table}", flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
