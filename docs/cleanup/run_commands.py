"""Run documented offline commands and representative protocol builds inside a clean export made by run_suite.py.

Usage: python -B docs/cleanup/run_commands.py <export folder>
Nothing here passes --live or contacts a robot, a model or the network.
"""
import os
from pathlib import Path
import re
import subprocess
import sys

repo = Path(sys.argv[1]).resolve()
if not (repo / ".ot2-disposable-baseline").exists():
    raise SystemExit("Give the export folder made by run_suite.py: these builds rewrite tracked snapshots.")
SCRUBBED = ("PROXY", "GOOGLE", "GEMINI", "VERTEX", "GCP_", "ROBOT_", "OT2_ROBOT", "LLM_", "CLOUDSDK", "APPROVAL_KEY")
ENV = {key: value for key, value in os.environ.items() if not any(word in key.upper() for word in SCRUBBED)}
ENV.update(PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONPATH="")
ENV.pop("OT2_BASELINE_ROOT", None)
PINNED = str(repo / ".venv/ot2-api-2.15-py310/python.exe")
SPECIALIZED = "configs/experiments/specialized"
LABWARE = ("import json, pathlib; bad=[p.name for p in pathlib.Path('labware').glob('*.json') "
           "if json.loads(p.read_text())['parameters']['loadName'] != p.stem]; print('labware JSON checked, mismatches:', bad); raise SystemExit(bool(bad))")
HISTORY = ("from src.agents.dye_demo.memory import HISTORY_DIR; from pathlib import Path; "
           "print('history', HISTORY_DIR); raise SystemExit(Path(HISTORY_DIR).parent != Path.cwd())")
IMPORTS = "import src.agents.dye_demo.session, src.agents.dye_demo.gui.app, src.agents.dye_demo.skills, src.agents.dye_demo.memory; print('NanoDrop imports PASS')"
COMMANDS = [
    ("NanoDrop imports", ["-c", IMPORTS], None, None),
    ("experiment history path", ["-c", HISTORY], None, None),
    ("labware JSON names", ["-c", LABWARE], None, None),
    ("HOME launcher terminal", ["scripts/launch_agent.py", "--config", "configs/home/agent.yaml", "--terminal"], "quit\n", None),
    ("WORK launcher preview", ["scripts/launch_agent.py", "--config", "configs/work/agent.yaml", "--preview"], None, None),
    ("terminal direct", ["scripts/ai_dye_demo.py", "--simulate", "--offline", "--operator", "Tester", "--config", "configs/experiments/dilution/example.yaml"], "quit\n", None),
    ("dilution preview", ["scripts/run_dilution.py", "--config", "configs/experiments/dilution/example.yaml"], None, None),
    ("printing preview", ["scripts/run_paper_printing.py", "--config", "configs/experiments/paper_printing/example.yaml"], None, None),
    ("dilution build", ["scripts/run_dilution.py", "--config", "configs/experiments/dilution/example.yaml", "--build"], None, None),
    ("printing build", ["scripts/run_paper_printing.py", "--config", "configs/experiments/paper_printing/example.yaml", "--build"], None, None),
    ("dilution pinned sim", ["scripts/run_dilution.py", "--config", "configs/experiments/dilution/example.yaml", "--simulate", "--simulator-python", PINNED], None, None),
    ("printing pinned sim", ["scripts/run_paper_printing.py", "--config", "configs/experiments/paper_printing/example.yaml", "--simulate", "--simulator-python", PINNED], None, None),
    ("combined preview", ["scripts/run_dilution.py", "--config", "configs/workflows/defaults/ai_agent_dilution_print_demo.yaml"], None, None),
    ("standard summary", ["scripts/manual/run_printing_workflow.py", "standard", "--config", "configs/experiments/paper_printing/01_printing_standard.yaml", "--summary"], None, None),
    ("clover summary", ["scripts/manual/run_printing_workflow.py", "four-clover", "--config", "configs/experiments/paper_printing/02_printing_four_clover.yaml", "--summary"], None, None),
    ("check_ot2 offline", ["scripts/check_ot2.py", "--config", "configs/checks/ot2.yaml"], None, None),
    ("one-well preview", ["scripts/manual/test_single_dilution_c12.py", "--config", "configs/checks/single_dilution.yaml", "--preview"], None, None),
    ("height sweep build+sim", ["scripts/manual/build_print_from_vial.py", "--config", f"{SPECIALIZED}/30_a11_paper5_column12_height_sweep.yaml"], None, None),
    ("layering build+sim", ["scripts/manual/build_print_from_vial.py", "--config", f"{SPECIALIZED}/13_nanoparticle_column1_a10.yaml"], None, None),
    ("print-from-plate build+sim", ["scripts/manual/build_print_from_plate.py"], None, None),
    ("SERS intent plan", ["scripts/experiments/run_sers_experiment.py", "--config", "configs/experiments/sers/sers_exp1_np_cv.yaml", "--plan"], None, None),
    ("SERS demo plan", ["scripts/experiments/run_sers_experiment.py", "--config", "configs/experiments/sers/sers_cv_titration_demo.yaml", "--plan"], None, None),
    ("clover layout plot", ["scripts/developer/plot_four_clover_layout.py", "--config", "configs/printing/four_clover_v12.yaml"], None, None),
    ("preflight", ["-m", "src.utils.preflight", "src/protocols/dilution.py"], None, None),
    ("recovery tool tests", ["-m", "pytest", "docs/recovery/test_settings_evidence.py", "-q", "-p", "no:cacheprovider", "--noconftest"], None, None),
    ("Raman tests", ["-m", "pytest", "raman/tests", "-q", "-p", "no:cacheprovider"], None, None),
    ("Raman offline analysis", ["src/process_raman.py", "--config", "peaks_1080", "--input", "raw/Randomized_Scan_00649.csv", "--output", "results/cleanup_check"], None, "raman"),
]
for label, config, pinned in (
        ("ID 1", "configs/printing/01_vial_dilution_paper_print.mixed.yaml", False), ("ID 2", "configs/printing/bp_20260723_v2.yaml", False),
        ("ID 3", "configs/printing/bp_20260723_v3.yaml", True), ("ID 4", "configs/printing/bp_20260723_v4.yaml", True),
        ("ID 6", "configs/printing/bp_20260723_v6.yaml", True), ("ID 7", "configs/printing/bp_20260723_v7.yaml", True),
        ("ID 8", "configs/printing/bp_20260723_v8.yaml", True), ("ID 9", "configs/printing/plate_well_direct_print_v9.yaml", True),
        ("ID 10", "configs/printing/complementary_bp_print_v10a.yaml", True), ("ID 12", "configs/printing/combined_bp_dmmp_print_v11.yaml", True),
        ("ID 15", "configs/printing/four_clover_v12.yaml", True), ("ID 18", "configs/printing/four_clover_spacing_v13.yaml", True),
        ("ID 19", "configs/workflows/defaults/ai_agent_dilution_print_demo.yaml", True)):
    args = ["scripts/manual/build_vial_dilution_print.py", "--config", config] + (["--simulator-python", PINNED] if pinned else [])
    COMMANDS.append((f"build {label}", args, None, None))

failures = 0
for label, args, stdin, folder in COMMANDS:
    try:
        result = subprocess.run([sys.executable, "-B", *args], cwd=repo / folder if folder else repo, env=ENV, input=stdin, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=280)
        lines = (result.stdout + "\n" + result.stderr).strip().splitlines()
        verdict = next((line for line in reversed(lines) if re.search(r"SIMULATION|Simulation|PASS|Preview|passed|failed|history|checked|wrote|Error|FAIL", line)), lines[-1] if lines else "")
        code = result.returncode
    except subprocess.TimeoutExpired:
        code, verdict = "timeout", ""
    failures += code != 0
    print(f"{code!s:>7}  {label:<28} {verdict.strip()[:88]}", flush=True)
print(f"commands: {len(COMMANDS)}; nonzero exits: {failures}")
raise SystemExit(bool(failures))
