"""Comprehensive offline tests for Version 3 (V3) of the modular AI-agent ablation study."""
from __future__ import annotations

import ast
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.experiments import run_synthesis_ablation_v3 as v3_runner
from src.agents.dye_demo.component_ablation import plans, v3_workflow as v3
from src.agents.dye_demo.component_ablation.standardized_support import Events
from src.agents.dye_demo.component_ablation.virtual_resources import VirtualResources, planned_usage, reproduction_checks

REPO = Path(__file__).resolve().parents[1]
V3_DIR = REPO / "configs/experiments/nanodrop_synthesis_v3"
V3_SKILLS_DIR = REPO / "skills/v3"


def _load_v3_base() -> dict:
    return yaml.safe_load((REPO / v3.V3_INSTRUMENT).read_text(encoding="utf-8"))


def _load_v3_targets() -> dict:
    return yaml.safe_load((V3_DIR / "expected.yaml").read_text(encoding="utf-8"))["experiments"]


def _load_v3_requests() -> dict:
    return yaml.safe_load((V3_DIR / "requests.yaml").read_text(encoding="utf-8"))["experiments"]


def test_v3_runner_prepare_argv_defaults_and_validation():
    argv = v3_runner.prepare_argv(["--experiments", "all", "--profile", "configs/work/agent.yaml", "--trials", "1"])
    assert argv[:2] == ["--study", "modular"]
    assert "--max-turns" in argv and argv[argv.index("--max-turns") + 1] == "24"
    assert argv[-2] == "--output" and Path(argv[-1]) == Path(r"C:\01_agents") / "synthesis_v3"

    worker = ["--worker", "x/session_spec.json"]
    assert v3_runner.prepare_argv(worker) == worker

    with pytest.raises(SystemExit, match="Unknown experiment"):
        v3_runner.prepare_argv(["--experiments", "D"])
    with pytest.raises(SystemExit, match="only the modular V3 study"):
        v3_runner.prepare_argv(["--study", "legacy"])


def test_v1_v2_v3_request_set_isolation_in_fresh_processes():
    def _probe(req_set: str | None) -> list[str]:
        env = {k: v for k, v in os.environ.items() if k != "ABLATION_REQUEST_SET"}
        if req_set is not None:
            env["ABLATION_REQUEST_SET"] = req_set
        code = (
            "from src.agents.dye_demo.component_ablation import modular_evaluation as m, skill_library as s;"
            "r,t=m.load_fixtures();print(m.REQUEST_SET);print(m.INSTRUMENT);print(','.join(sorted(r)));print(len(s.SKILLS))"
        )
        proc = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, proc.stderr
        return proc.stdout.strip().splitlines()

    v1 = _probe(None)
    assert v1 == ["modular", "configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml", "A,B,C,D,E,F", "10"]
    v2 = _probe("synthesis")
    assert v2 == ["synthesis", "configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml", "A,B,C", "10"]
    v3_out = _probe("synthesis_v3")
    assert v3_out == ["synthesis_v3", "configs/workflows/defaults/ai_agent_v3_modular_workflow.yaml", "A,B,C", "11"]


@pytest.mark.parametrize("exp_id", ["A", "B", "C"])
def test_v3_targets_compile_validate_export_and_pass_scientific_checks(exp_id, tmp_path):
    base = _load_v3_base()
    targets = _load_v3_targets()
    requests = _load_v3_requests()
    assert exp_id in requests and exp_id in targets

    # Validate against Pydantic schema
    doc = v3.V3ScientificPlan.model_validate(targets[exp_id])
    compiled = v3.v3_expected_configuration(base, doc.model_dump())
    assert compiled.ok, compiled.errors
    assert compiled.plan is not None
    assert 1 <= compiled.plan.tips_needed <= 96

    # Independent scientific evaluator passes
    checked = v3.v3_scientific_checks(compiled, base, targets[exp_id])
    assert checked["checks"]["scientific_correctness"] is True, checked["checks"]

    # Export protocol v21 and verify deterministic rebuild + valid Python AST
    cfg_path, proto_path = plans.export_protocol(compiled, tmp_path / exp_id)
    assert cfg_path.is_file() and proto_path.is_file()
    ast.parse(proto_path.read_text(encoding="utf-8"))
    assert plans.yaml_matches_protocol(cfg_path, proto_path) is True


def test_v3_evaluator_catches_scientific_and_resource_defects():
    base = _load_v3_base()
    targets = _load_v3_targets()

    # 1. Wrong reagent addition order in Experiment A
    bad_a = copy.deepcopy(targets["A"])
    bad_a["synthesis_batch"]["reactions"][0]["additions"].reverse()
    comp_a = v3.compile_v3_plan(v3.apply_v3_plan_dict(bad_a, base))
    chk_a = v3.v3_scientific_checks(comp_a, base, targets["A"])
    assert chk_a["checks"]["synthesis_additions_and_order_exact"] is False
    assert chk_a["checks"]["scientific_correctness"] is False

    # 2. Overprint scheduled before base layer in Experiment B
    bad_b = copy.deepcopy(targets["B"])
    bad_b["print_jobs"] = list(reversed(bad_b["print_jobs"]))
    comp_b = v3.compile_v3_plan(v3.apply_v3_plan_dict(bad_b, base))
    chk_b = v3.v3_scientific_checks(comp_b, base, targets["B"])
    assert chk_b["checks"]["print_overprint_sequence_and_wait"] is False
    assert chk_b["checks"]["scientific_correctness"] is False

    # 3. Dead-volume violation in Experiment C (drawing 160 uL from 240 uL tube leaves 80 < 100 uL)
    bad_c = copy.deepcopy(targets["C"])
    bad_c["dilutions"][0]["preparation_volume_ul"] = 320.0
    bad_c["dilutions"][0]["stock_ul"] = 160.0
    bad_c["dilutions"][0]["water_ul"] = 160.0
    comp_c = v3.compile_v3_plan(v3.apply_v3_plan_dict(bad_c, base))
    assert comp_c.ok is False
    assert "resource_allocation_errors" in comp_c.error_categories


def test_v3_skills_are_general_and_have_zero_experiment_leakage():
    index_text = (V3_SKILLS_DIR / "SKILLS_INDEX.md").read_text(encoding="utf-8")
    skill_files = sorted(p for p in V3_SKILLS_DIR.glob("*.md") if p.name != "SKILLS_INDEX.md")
    assert len(skill_files) == 11

    forbidden_patterns = [
        r"\bExperiment\s+[ABC]\b",
        r"\bAuNP_A1\b",
        r"\bSYN_1\b",
        r"\bDYE_10x\b",
        r"\bWATER_CTRL\b",
        r"12-condition",
        r"60\s*°\s*C",
        r"55\s*°\s*C",
        r"45\s*min",
    ]
    for path in [V3_SKILLS_DIR / "SKILLS_INDEX.md", *skill_files]:
        text = path.read_text(encoding="utf-8")
        for pat in forbidden_patterns:
            assert not re.search(pat, text, re.I), f"Potential target leakage ({pat}) in {path.name}"
    assert "nanodrop-modular-v3-1.0.0" in index_text


def test_v3_system_prompt_has_consistent_skill_discovery_across_conditions():
    env = {**os.environ, "ABLATION_REQUEST_SET": "synthesis_v3"}
    code = (
        "from types import SimpleNamespace; import yaml; from pathlib import Path;"
        "from src.agents.dye_demo.component_ablation import skill_library as s;"
        "base = yaml.safe_load(Path('configs/workflows/defaults/ai_agent_v3_modular_workflow.yaml').read_text(encoding='utf-8'));"
        "p_ctrl = s.system_prompt(SimpleNamespace(initial=base, resources=True, components=dict(schema=True, skills=True, tools=True, memory=True)));"
        "p_nosk = s.system_prompt(SimpleNamespace(initial=base, resources=True, components=dict(schema=True, skills=False, tools=True, memory=True)));"
        "assert 'SKILL DISCOVERY AND RETRIEVAL' in p_ctrl;"
        "assert 'SKILL DISCOVERY AND RETRIEVAL' in p_nosk;"
        "assert 'PROCEDURAL SKILL INDEX' in p_ctrl;"
        "assert 'PROCEDURAL SKILL INDEX' not in p_nosk;"
        "assert 'synthesis_batch' in p_ctrl;"
        "print('PROMPT_OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and "PROMPT_OK" in proc.stdout, proc.stderr


def test_v3_digital_twin_tracks_all_synthesis_tubes_and_enforces_fresh_consumables(tmp_path):
    base = _load_v3_base()
    targets = _load_v3_targets()
    comp_a = v3.v3_expected_configuration(base, targets["A"])
    usage_a = planned_usage(comp_a.plan)
    assert len(usage_a["synthesis_tubes"]) == 12
    assert usage_a["printed_positions"] == []

    events = Events(tmp_path / "p1", "sess-1")
    vr = VirtualResources(tmp_path, events)
    first_c = vr.consume(comp_a.plan, "sim-1")
    assert vr.check(comp_a.plan)["safe"] is False

    prep = vr.prepare([], usage_a["used_tips"])
    assert prep["prepared"] is True
    assert vr.check(comp_a.plan)["safe"] is True
    second_c = vr.consume(comp_a.plan, "sim-2")
    chk = reproduction_checks(
        {"virtual_consumption": first_c},
        {"virtual_consumption": second_c, "resource_preparation": prep, "recalled": {"virtual_resource_usage": usage_a}},
    )
    assert chk["complete"] is True, chk["checks"]


def test_v3_metrics_report_separates_pass_and_fail_sessions(tmp_path):
    trial_dir = tmp_path / "01_control" / "A" / "trial_001"
    p1 = trial_dir / "part1_initial_experiment"
    p2 = trial_dir / "part2_recalled_experiment"
    p1.mkdir(parents=True)
    p2.mkdir(parents=True)

    sample_res = {
        "experiment_id": "A", "condition": "01_control", "trial": 1, "part": 1,
        "evaluation": {"checks": {"scientific_correctness": True}},
        "agent_simulation": {"ok": True},
        "metrics": {"returned_model_turns": 6, "provider_api_requests": 6, "input_tokens": 5000, "output_tokens": 800,
                    "total_tokens": 5800, "model_invocation_seconds": 7.5, "total_agent_loop_seconds": 12.0,
                    "agent_loop_excluding_infrastructure_and_pacing_seconds": 12.0},
        "tool_calls": [
            {"name": "list_skills", "ok": True, "seconds": 0.01, "result": {"count": 11}},
            {"name": "read_skill", "ok": True, "seconds": 0.02, "result": {"modules": [{"name": "nanoparticle-synthesis", "bytes": 1200}]}},
            {"name": "set_experiment_plan", "ok": True, "seconds": 0.05, "result": {"valid": True}},
        ],
    }
    (p1 / "results.json").write_text(json.dumps(sample_res), encoding="utf-8")
    p2_res = copy.deepcopy(sample_res)
    p2_res["part"] = 2
    (p2 / "results.json").write_text(json.dumps(p2_res), encoding="utf-8")
    comp = {"primary_benchmark": {"part1": {"status": "PASS"}, "part2": {"status": "PASS"}}}
    comp_path = trial_dir / "comparison.json"
    comp_path.write_text(json.dumps(comp), encoding="utf-8")

    payload = v3.write_v3_metrics_report(tmp_path, [{"comparison": str(comp_path.relative_to(tmp_path))}], ["01_control"])
    assert (tmp_path / "v3_metrics.csv").is_file()
    assert (tmp_path / "v3_metrics.json").is_file()
    assert (tmp_path / "v3_comparison.md").is_file()
    stats = payload["by_condition"]["01_control"]["passing_sessions_only"]
    assert stats["pass_count"] == 2
    assert stats["mean_skill_discovery_calls"] == 1.0
    assert stats["mean_skill_retrieval_calls"] == 1.0
    assert stats["mean_skill_retrieval_est_tokens"] == 300.0


def test_v3_review_fixes_calculator_projection_and_strict_overprint_delay():
    base = _load_v3_base()
    targets = _load_v3_targets()

    # 1. V3 dilution calculator works without top-level `dilution` key and supports blank (0x)
    calc = v3.calculate_v3_dilution_volumes([0, 1, 2, 5, 10], 120.0, base)
    assert calc["ok"] is True
    assert calc["samples"][0]["stock_ul"] == 0.0 and calc["samples"][0]["water_ul"] == 120.0
    assert calc["samples"][3]["stock_ul"] == 24.0 and calc["samples"][3]["water_ul"] == 96.0

    # 2. Canonical projection treats different valid sample_ids in Experiment A as equivalent
    alt_a = copy.deepcopy(targets["A"])
    for idx, rxn in enumerate(alt_a["synthesis_batch"]["reactions"], start=1):
        rxn["sample_id"] = f"CustomNP_{idx}"
    cfg_ref = v3.v3_expected_configuration(base, targets["A"]).config
    cfg_alt = v3.v3_expected_configuration(base, alt_a).config
    assert v3.canonical_v3_science_projection(cfg_alt) == v3.canonical_v3_science_projection(cfg_ref)

    # 3. Overprint check rejects wrong or duplicated pre_stage_delay_s
    dup_delay_b = copy.deepcopy(targets["B"])
    dup_delay_b["print_jobs"][5]["pre_stage_delay_s"] = 60.0
    chk_dup = v3.v3_scientific_checks(v3.compile_v3_plan(v3.apply_v3_plan_dict(dup_delay_b, base)), base, targets["B"])
    assert chk_dup["checks"]["print_overprint_sequence_and_wait"] is False

    wrong_delay_b = copy.deepcopy(targets["B"])
    wrong_delay_b["print_jobs"][4]["pre_stage_delay_s"] = 120.0
    chk_wrong = v3.v3_scientific_checks(v3.compile_v3_plan(v3.apply_v3_plan_dict(wrong_delay_b, base)), base, targets["B"])
    assert chk_wrong["checks"]["print_overprint_sequence_and_wait"] is False
