#!/usr/bin/env python3
"""V5 E/F/G/H benchmark: simulation only; use --dry-run before a WORK sweep."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

if __name__ == '__main__':
    from src.agents.dye_demo.benchmark_v5.standardized import quiet_known_schema_warning
    quiet_known_schema_warning()
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        from src.agents.dye_demo.benchmark_v5.standardized import load
        from src.agents.dye_demo.benchmark_v5.runtime import run_session
        run_session(load(sys.argv[2]))
    else:
        from src.agents.dye_demo.benchmark_v5.runner import main
        raise SystemExit(main())
