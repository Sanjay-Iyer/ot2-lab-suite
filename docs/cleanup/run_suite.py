"""Guarded offline test run on a clean `git archive` export; no worktree, nothing runs in this checkout.

Run with conda `ai` (HOME). Network, shell and robot-runner processes are blocked by
offline_guard (Python-level, not OS enforcement). Evidence stays in the run folder.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
GUARD = Path(__file__).with_name("offline_guard")
BASELINE = ROOT / "archive/documentation/reviews/task-0.4/evidence/full_r2/junit.xml"
SIMULATOR = ".venv/ot2-api-2.15-py310"
SCRUBBED = ("PROXY", "GOOGLE", "GEMINI", "VERTEX", "GCP_", "ROBOT_", "OT2_ROBOT", "LLM_", "CLOUDSDK", "APPROVAL_KEY")
PROTECTED_ROOTS = ("configs/workflows/user", "robot_data", "experiment_history", "raman", "runs",
                   "vision_runs", "vision/raw", "vision_tests/raw")


def git(*args, cwd=ROOT):
    return subprocess.run(["git", "--no-optional-locks", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stdout


def protected_state():
    """Hashes of tracked files and ignored science/config roots, so a write outside the export shows."""
    paths = [ROOT / name for name in git("ls-files").splitlines()]
    for folder in PROTECTED_ROOTS:
        for current, dirs, files in os.walk(ROOT / folder, followlinks=False):
            dirs[:] = [name for name in dirs if name != "__pycache__" and not name.startswith(".pytest_tmp")]
            paths.extend(Path(current) / name for name in files)
    return {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in paths if path.is_file()}


def outcomes(junit):
    """Test name to passed, failed or skipped."""
    found = {}
    for case in ElementTree.parse(junit).getroot().iter("testcase"):
        tags = {child.tag for child in case}
        found[f"{case.get('classname')}::{case.get('name')}"] = (
            "failed" if tags & {"failure", "error"} else "skipped" if "skipped" in tags else "passed")
    return found


def compare_with_baseline(junit):
    """A full run by test name against the recorded 2227 passed, 25 failed, 5 skipped."""
    base, now = outcomes(BASELINE), outcomes(junit)
    return {"counts": {state: sum(value == state for value in now.values()) for state in ("passed", "failed", "skipped")},
            "baseline_tests_missing": sorted(set(base) - set(now)),
            "baseline_failures_still_failing": sum(base[name] == "failed" == now.get(name) for name in base),
            "passed_at_baseline_failed_now": sorted(name for name in base if base[name] == "passed" and now.get(name) == "failed"),
            "failed_at_baseline_passed_now": sorted(name for name in base if base[name] == "failed" and now.get(name) == "passed"),
            "passed_at_baseline_skipped_now": sorted(name for name in base if base[name] == "passed" and now.get(name) == "skipped"),
            "new_tests": sum(name not in base for name in now),
            "new_tests_failing": sorted(name for name in now if name not in base and now[name] == "failed")}


def export(rev, repo):
    tar = repo.parent / "export.tar"
    git("archive", "--format=tar", "-o", str(tar), rev)
    repo.mkdir(parents=True)
    with tarfile.open(tar) as archive:
        archive.extractall(repo, filter="data")
    tar.unlink()
    # A separate throwaway index so `git ls-files` works; never linked to this repository.
    git("init", "-q", cwd=repo)
    git("add", "-f", ".", cwd=repo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", default="HEAD", help="Commit or tree to export.")
    parser.add_argument("--no-simulator", action="store_true", help="Skip the pinned simulator copy for targeted runs.")
    parser.add_argument("targets", nargs="*", default=["tests"])
    args = parser.parse_args()
    run = ROOT / ".test_tmp" / ("suite-" + uuid4().hex[:8])
    repo = run / "repo"
    run.mkdir(parents=True)
    export(args.rev, repo)
    if not args.no_simulator:
        shutil.copytree(ROOT / SIMULATOR, repo / SIMULATOR, symlinks=True)
    (repo / ".ot2-disposable-baseline").write_text("Offline baseline only\n")
    (run / "temp").mkdir()
    environment = {key: value for key, value in os.environ.items() if not any(word in key.upper() for word in SCRUBBED)}
    environment.update({
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHON_DOTENV_DISABLED": "1",
        "OT2_BASELINE_ROOT": str(repo), "OT2_RUN_ISOLATED_PIPELINE": "1", "LLM_PROVIDER": "api-key",
        "OT_API_CONFIG_DIR": str(run / "opentrons"), "CLOUDSDK_CONFIG": str(run / "gcloud"),
        "GOOGLE_APPLICATION_CREDENTIALS": str(run / "no-adc.json"),
        "PYTHONPATH": os.pathsep.join((str(GUARD), str(repo))),
        "TEMP": str(run / "temp"), "TMP": str(run / "temp"),
    })
    before = protected_state()
    status_before = git("status", "--porcelain", "--ignored")
    command = [sys.executable, "-B", "-c",
               "import sitecustomize; assert sitecustomize.GUARD_ACTIVE; import pytest,sys; sys.exit(pytest.main(sys.argv[1:]))",
               *args.targets, "-q", "-p", "baseline_plugin", "-p", "no:cacheprovider",
               "--basetemp", str(run / "pytest"), "--junitxml", str(run / "junit.xml")]
    with (run / "pytest.txt").open("w", encoding="utf-8") as output:
        result = subprocess.run(command, cwd=repo, env=environment, stdout=output, stderr=subprocess.STDOUT, text=True)
    after = protected_state()
    changed = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
    status_changed = sorted(set(status_before.splitlines()) ^ set(git("status", "--porcelain", "--ignored").splitlines()))
    summary = {"rev": git("rev-parse", args.rev).strip(), "targets": args.targets, "exit_code": result.returncode,
               "simulator": not args.no_simulator, "protected_files": len(before), "protected_changed": changed,
               "git_status_changed": status_changed,
               "guards": [json.loads(path.read_text()) for path in run.glob("guard-*.json")]}
    if args.targets == ["tests"]:
        summary["baseline_comparison"] = compare_with_baseline(run / "junit.xml")
        print(json.dumps(summary["baseline_comparison"], indent=1))
    (run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run": str(run), "exit_code": result.returncode, "protected_files": len(before),
                      "protected_changed": changed, "git_status_changed": status_changed}))
    return 2 if changed or status_changed else result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
