#!/usr/bin/env python3
"""Run four controlled NanoDrop ablations; local simulation only, never robot HTTP."""
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.agents.dye_demo.ablations import main

if __name__ == "__main__":
    raise SystemExit(main())
