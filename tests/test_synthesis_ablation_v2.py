"""v2 synthesis-only study: old D/E/F relabelled A/B/C, selected by ABLATION_REQUEST_SET."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.experiments import run_synthesis_ablation as v2

REPO = Path(__file__).resolve().parents[1]
MODULAR = REPO / "configs/experiments/nanodrop_modular"
SYNTHESIS = REPO / "configs/experiments/nanodrop_synthesis"


def _experiments(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["experiments"]


@pytest.mark.parametrize("name", ["requests.yaml", "expected.yaml"])
def test_synthesis_fixtures_are_modular_def_relabelled(name):
    old, new = _experiments(MODULAR / name), _experiments(SYNTHESIS / name)
    assert new == {"A": old["D"], "B": old["E"], "C": old["F"]}


def _load_in_fresh_process(request_set: str | None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "ABLATION_REQUEST_SET"}
    if request_set is not None:
        env["ABLATION_REQUEST_SET"] = request_set
    code = ("from src.agents.dye_demo.component_ablation import modular_evaluation as s;"
            "r,t=s.load_fixtures();print(s.REQUESTS);print(s.TARGETS);print(','.join(r))")
    return subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=180)


def test_request_set_env_selects_fixture_pair():
    default = _load_in_fresh_process(None)
    assert default.returncode == 0, default.stderr
    assert default.stdout.split() == ["configs/experiments/nanodrop_modular/requests.yaml",
                                      "configs/experiments/nanodrop_modular/expected.yaml", "A,B,C,D,E,F"]
    synthesis = _load_in_fresh_process("synthesis")
    assert synthesis.returncode == 0, synthesis.stderr
    assert synthesis.stdout.split() == ["configs/experiments/nanodrop_synthesis/requests.yaml",
                                        "configs/experiments/nanodrop_synthesis/expected.yaml", "A,B,C"]
    bad = _load_in_fresh_process("dilution")
    assert bad.returncode != 0 and "ABLATION_REQUEST_SET" in bad.stderr


def test_prepare_argv_pins_modular_and_defaults_output_to_v2_folder():
    argv = v2.prepare_argv(["--experiments", "all", "--profile", "configs/work/agent.yaml", "--trials", "1"])
    assert argv[:2] == ["--study", "modular"]
    assert argv[-2] == "--output" and Path(argv[-1]) == Path(r"C:\01_agents") / "synthesis_v2"

    explicit = v2.prepare_argv(["--study", "modular", "--output", r"C:\somewhere", "--experiments", "A", "C"])
    assert explicit == ["--study", "modular", "--output", r"C:\somewhere", "--experiments", "A", "C"]

    worker = ["--worker", "x/session_spec.json"]
    assert v2.prepare_argv(worker) == worker


@pytest.mark.parametrize("argv,message", [
    (["--experiments", "D"], "D is now A"),
    (["--experiments", "A", "F"], "F is now C"),
    (["--study", "legacy"], "legacy"),
])
def test_prepare_argv_rejects_old_ids_and_legacy(argv, message):
    with pytest.raises(SystemExit, match=message):
        v2.prepare_argv(argv)


def test_full_offline_matrix_runs_with_the_synthesis_set():
    """The orchestrator, gate, evaluator and reports run end to end on A/B/C (fake agent sessions, no LLM)."""
    env = {**os.environ, "ABLATION_REQUEST_SET": "synthesis"}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "tests/test_modular_ablation.py::test_matrix_uses_all_controls_before_ablations_and_distinct_memory"],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=900,
    )
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-2000:]
    assert "3 passed" in proc.stdout
