#!/usr/bin/env python3
"""No-LLM V4 D-only integration validation, with external network blocked in workers."""
import os
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ["ABLATION_REQUEST_SET"] = "synthesis_v4"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--experiments", nargs="+", choices=["D", "all"])
    parser.parse_known_args()
    from scripts.experiments.validate_ablation_digital_twin import main
    raise SystemExit(main())
