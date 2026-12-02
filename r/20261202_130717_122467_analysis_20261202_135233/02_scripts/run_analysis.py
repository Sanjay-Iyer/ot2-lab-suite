#!/usr/bin/env python3
"""Regenerate the complete ablation analysis from the original (read-only) results directory.

    python run_analysis.py --input "C:\\code\\opentrons_home\\ot2-lab-suite\\r\\20261202_130717_122467" --output "<analysis dir>"

Stages (each can be selected with --stages): extract -> stats -> figures -> reports -> pdf -> validate.
The input directory is never written to; the validate stage proves it by re-hashing every original file.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common import LOG, find_collection  # noqa: E402

STAGES = ["extract", "stats", "figures", "reports", "pdf", "validate"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True, type=Path, help="Original results directory (read-only).")
    parser.add_argument("--output", required=True, type=Path, help="Analysis directory to (re)generate.")
    parser.add_argument("--stages", nargs="+", choices=STAGES, default=STAGES)
    parser.add_argument("--skip-tiff", action="store_true", help="Skip 600-dpi TIFF exports (slowest format).")
    args = parser.parse_args(argv)

    out = args.output.resolve()
    inp = args.input.resolve()
    if out == inp or inp in out.parents and find_collection(inp) in (out, *out.parents):
        parser.error("--output must not be inside the original collection.")
    for sub in ("00_inventory", "01_data", "02_scripts", "03_statistics", "04_figures", "05_failure_analysis",
                "06_performance", "07_manuscript", "08_validation", "09_reports"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    log_path = out / "08_validation" / "analysis_log.txt"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(log_path, mode="w", encoding="utf-8"),
                                  logging.StreamHandler(sys.stdout)])
    logging.captureWarnings(True)
    LOG.info("input=%s output=%s stages=%s", inp, out, args.stages)

    import validate
    before = validate.hash_tree(inp) if "validate" in args.stages else None
    started = time.perf_counter()
    context: dict = {"input": inp, "output": out, "skip_tiff": args.skip_tiff}

    if "extract" in args.stages:
        import extract
        ex = extract.Extractor(inp, out)
        context["frames"] = ex.run()
        context["manifest"] = ex.manifest
        context["tool_classes"] = ex.tool_classes
        import reports
        reports.write_inventory_summary(context)
        reports.write_data_dictionary(context)
    if "stats" in args.stages:
        import stats
        context["stats"] = stats.run(context)
    if "figures" in args.stages:
        import figures
        context["figures"] = figures.run(context)
    if "reports" in args.stages:
        import reports
        reports.run(context)
    if "pdf" in args.stages:
        import pdf_report
        pdf_report.run(context)
    status = 0
    if "validate" in args.stages:
        status = validate.run(context, before)
    LOG.info("finished in %.1f s (status %d)", time.perf_counter() - started, status)
    (out / "08_validation" / "last_run.json").write_text(json.dumps(
        {"input": str(inp), "output": str(out), "stages": args.stages, "status": status,
         "seconds": round(time.perf_counter() - started, 1)}, indent=2), encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
