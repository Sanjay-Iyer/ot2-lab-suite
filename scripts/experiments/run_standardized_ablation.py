#!/usr/bin/env python3
"""Standardized two-session NanoDrop study. Defaults to ONE control, local simulation only."""
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.agents.dye_demo.component_ablation.standardized import main

if __name__ == "__main__":
    raise SystemExit(main())
