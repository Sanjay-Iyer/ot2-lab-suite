#!/usr/bin/env python3
"""Generate V5 descriptive tables and PNG/SVG figures from collected results."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.agents.dye_demo.benchmark_v5.analysis import main

if __name__ == '__main__':
    raise SystemExit(main())
