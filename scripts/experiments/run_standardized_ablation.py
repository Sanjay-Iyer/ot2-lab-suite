#!/usr/bin/env python3
"""Standardized two-session NanoDrop study. Defaults to ONE control, local simulation only."""
from pathlib import Path
import sys
import time

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

if __name__ == "__main__":
    started=time.perf_counter()
    print('[startup] Importing ablation orchestration packages...',flush=True)
    from src.agents.dye_demo.component_ablation.standardized import main
    raise SystemExit(main(bootstrap_import_seconds=time.perf_counter()-started))
