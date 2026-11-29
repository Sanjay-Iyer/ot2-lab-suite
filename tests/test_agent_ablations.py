"""Isolation, scoring, artifact and resume invariants; model doubles are tests only."""
from copy import deepcopy
from dataclasses import asdict
import json

import pytest
import yaml

from src.agents.dye_demo.ablation_evaluation import (
    Extraction, decode_response, digest, evaluate, expected_samples, materialize, semantic_checks, write_json,
)
from src.agents.dye_demo.ablations import (
    AgentTrial, Components, control_plan, run_phase, save_history, seal_result,
    system_prompt, verified_history, verify_result, RequestPacer, PacedModel, referenced_tool_plan,
)
from src.agents.dye_demo.model import DEFAULT_CONFIG, load_config


@pytest.fixture
def base():
    return load_config(DEFAULT_CONFIG)


@pytest.fixture
def local_evaluation(monkeypatch, base, tmp_path):
    # This is deliberately NOT a digital-twin result: actual simulator checks
    # are collected separately by the command-line harness, not by this mock.
    import scripts.manual.build_vial_dilution_print as builder
    monkeypatch.setattr(builder, "simulate", lambda *a: (True, "=== AI Agent Dilution -> Paper Print Demo Completed ===\n"))
    folder = tmp_path / "condition"
    ev = evaluate(control_plan("main"), base, folder, expected_samples(), "unused-test-double")
    assert ev["ready_for_physical_verification"]
    return folder, ev


@pytest.mark.parametrize("experiment,target", [(4, "schema"), (5, "skills"), (6, "tools"), (7, "memory")])
def test_exactly_one_component_changes(experiment, target):
    a, b = asdict(Components.for_condition(experiment, True)), asdict(Components.for_condition(experiment, False))
    assert [k for k in a if a[k] != b[k]] == [target]


def test_withheld_procedure_and_default_experiment_do_not_leak(base):
    prompt = system_prompt(base, Components(skills=False), "test-id")
    assert "NanoDrop mini-print procedure" not in prompt
    assert "[1, 2, 3, 4, 6, 8, 12, 16]" not in prompt
    assert "150 µL | A11 | A1" not in prompt
    assert "nanodrop-edit-semantics" in prompt
    without_schema = system_prompt(base, Components(schema=False), "test-id")
    assert '"$defs"' not in without_schema
    assert "No final-plan output schema" in without_schema


def test_missing_response_fields_cannot_be_supplied_by_defaults():
    response = control_plan("main").model_dump()
    del response["samples"][0]["paper_position"]
    with pytest.raises(ValueError):
        decode_response(json.dumps(response))


def test_blinded_reader_must_quote_numbers_in_response():
    plan = control_plan("part2")
    text = "Independent 8x sample in C11, 100 uL; paper C1, one 5 uL drop, one replicate."
    evidence = [{"path": "independent", "quote": text}]
    evidence += [{"path": f"samples.0.{k}", "quote": text} for k, value in plan.samples[0].model_dump().items() if value is not None]
    with pytest.raises(ValueError, match="inferred a number"):
        decode_response(text, lambda _: Extraction(plan=plan, evidence=evidence))


def test_blinded_reader_cannot_repair_crossed_paper_mapping():
    plan = control_plan("part1")
    text = "Prepare independent 2x in A11 and print onto B1; prepare independent 4x in B11 and print onto A1. Each is 150 uL with one 5 uL drop and one replicate."
    evidence = [{"path": "independent", "quote": text}]
    evidence += [{"path": f"samples.{i}.{k}", "quote": text} for i, sample in enumerate(plan.samples)
                 for k, value in sample.model_dump().items() if value is not None]
    with pytest.raises(ValueError, match="source-to-paper association"):
        decode_response(text, lambda _: Extraction(plan=plan, evidence=evidence))


def test_scoring_preserves_agent_arithmetic_error_even_if_compiler_can_calculate(base):
    plan = control_plan("main")
    plan.samples[0].stock_ul = 70
    result = semantic_checks(plan, expected_samples(), require_calculations=True)
    assert result["request_matched"]
    assert result["calculations_correct"] is False
    assert result["scientific_correctness"] is False
    cfg = materialize(plan, base)
    assert cfg["dilution"]["factors"] == [s.factor for s in plan.samples]
    assert plan.samples[0].stock_ul == 70


def test_materialization_preserves_all_hardware_and_handling(base):
    original = deepcopy(base)
    cfg = materialize(control_plan("part2"), base)
    for key in ("deck", "pipette", "materials", "mixing", "liquid_handling", "tips", "flow_rates", "safety"):
        assert cfg[key] == original[key]
    assert base == original
    assert cfg["dilution"]["rows"] == ["C"]
    assert cfg["print"]["source_map"] == [{"source": "C11", "positions": ["C1"]}]
    assert cfg["run_modes"]["dry_run"] is False  # simulate full motion, not just preflight


def test_exact_artifacts_and_motion_parity(local_evaluation):
    folder, ev = local_evaluation
    assert ev["config_protocol_match"] and ev["motion_matches_plan"] and ev["p20_commands_valid"]
    assert ev["physical_completed"] is False
    assert (folder / "protocol.py").is_file()
    assert (folder / "config.yaml").is_file()


def test_simulatable_wrong_mapping_is_not_a_success(monkeypatch, base, tmp_path):
    import scripts.manual.build_vial_dilution_print as builder
    monkeypatch.setattr(builder, "simulate", lambda *a: (True, "=== AI Agent Dilution -> Paper Print Demo Completed ==="))
    plan = control_plan("main")
    plan.samples[0].paper_position = "A2"
    ev = evaluate(plan, base, tmp_path, expected_samples(), "test-double")
    assert ev["simulation_passed"]
    assert ev["request_matched"] is False
    assert ev["ready_for_physical_verification"] is False
    assert (tmp_path / "NOT_VALIDATED_DO_NOT_RUN_ON_ROBOT.txt").exists()


def test_simulator_exit_without_completion_does_not_pass(monkeypatch, base, tmp_path):
    import scripts.manual.build_vial_dilution_print as builder
    monkeypatch.setattr(builder, "simulate", lambda *a: (True, "preflight only"))
    ev = evaluate(control_plan("main"), base, tmp_path, expected_samples(), "test-double")
    assert ev["simulation_passed"] is False


def test_hashes_and_memory_reject_altered_simulation(local_evaluation, tmp_path):
    folder, ev = local_evaluation
    seal_result(folder, {"status": "success", "fingerprint": "identity", "evaluation": ev})
    assert verify_result(folder, "identity")
    history = tmp_path / "memory"
    save_history(folder, history, "experiment-7", "part1")
    records = verified_history(history, "experiment-7")
    assert len(records) == 1
    assert records[0]["mode"] == "SIMULATION" and records[0]["physical_completed"] is False
    assert verified_history(history, "different-experiment") == []
    (folder / "simulation.log").write_text("tampered", encoding="utf-8")
    assert not verify_result(folder)
    assert verified_history(history, "experiment-7") == []


def test_no_tools_really_excludes_execution(base, tmp_path):
    trial = AgentTrial(None, Components(tools=False), base, tmp_path, "unused", tmp_path, "test")
    with pytest.raises(RuntimeError, match="disabled"):
        trial.call_tool("calculate_dilutions", {"factors": [2], "total_volume_ul": 150})
    assert trial.metrics["tool_calls"] == 0


def test_continuation_resume_verifies_part1_dependency(local_evaluation, tmp_path):
    first, ev = local_evaluation
    seal_result(first, {"status": "success", "fingerprint": "id", "evaluation": ev})
    continuation = tmp_path / "continuation"
    continuation.mkdir()
    for name in ("protocol.py", "config.yaml", "simulation.log", "validation.json", "evaluation.json"):
        (continuation / name).write_bytes((first / name).read_bytes())
    from src.agents.dye_demo.ablation_evaluation import file_hash
    write_json(continuation / "part1_reference.json", {"folder": str(first), "verified": True,
               "result_sha256": file_hash(first / "results.json")})
    seal_result(continuation, {"status": "success", "fingerprint": "id", "evaluation": ev})
    assert verify_result(continuation, "id")
    (first / "simulation.log").write_text("altered", encoding="utf-8")
    assert not verify_result(continuation, "id")


def test_unavailable_model_is_not_a_fabricated_agent_result(base, tmp_path):
    result = run_phase(None, Components(), base, tmp_path, "unused", tmp_path / "memory", "test",
                       "test request", expected_samples(), "identity", experiment=4, part="main", unavailable="No LLM")
    assert result["ai_comparison_complete"] is False
    assert result["status"] == "incomplete_llm_unavailable"
    assert not (tmp_path / "protocol.py").exists()
    assert not verify_result(tmp_path)
    assert "NOT RUN" in (tmp_path / "simulation.log").read_text()


def test_verified_negative_is_resumed_as_negative_only(base, tmp_path):
    for name in ("agent_response.txt", "conversation.txt", "simulation.log", "validation.json"):
        (tmp_path / name).write_text("actual failure evidence", encoding="utf-8")
    seal_result(tmp_path, {"status": "missing_context", "ai_comparison_complete": True, "fingerprint": "id"})
    assert not verify_result(tmp_path)
    assert verify_result(tmp_path, "id", successful_only=False)
    assert not verify_result(tmp_path, "changed-task", successful_only=False)


def test_all_model_paths_share_pacing_without_hidden_retries(tmp_path):
    clock = [0.0]
    delays = []
    def sleep(delay):
        delays.append(delay)
        clock[0] += delay
    class ModelDouble:
        def invoke(self, *args, **kwargs):
            return "response"
        def bind_tools(self, *args, **kwargs):
            return self
        def with_structured_output(self, *args, **kwargs):
            return self
    model = PacedModel(ModelDouble(), RequestPacer(5, tmp_path / "trace.jsonl", clock=lambda: clock[0], sleep=sleep))
    assert model.invoke([]) == "response"
    assert model.bind_tools([]).invoke([]) == "response"
    assert model.with_structured_output(dict).invoke([]) == "response"
    assert delays == [5, 5]
    assert len((tmp_path / "trace.jsonl").read_text().splitlines()) == 3


def test_quota_retries_are_bounded_and_counted(tmp_path):
    clock = [0.0]
    def sleep(delay):
        clock[0] += delay
    class QuotaDouble:
        calls = 0
        def invoke(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("429 per minute request quota exceeded. Please retry in 2s.")
            return "response"
    pacer = RequestPacer(5, tmp_path / "trace.jsonl", clock=lambda: clock[0], sleep=sleep)
    assert pacer.invoke(QuotaDouble()) == "response"
    assert pacer.requests == 2 and pacer.rate_retries == 1
    trace = [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text().splitlines()]
    assert [r["status"] for r in trace] == ["error", "returned"]


LOOSE_TABLE = """Prepare independent dilutions directly from stock.
| Dilution | Factor | Sample (Dye) | Solvent (Water) | Total Volume | Well |
| --- | --- | --- | --- | --- | --- |
| 1 | 2× | 75 µL | 75 µL | 150 µL | A11 |
| 2 | 4× | 37.5 µL | 112.5 µL | 150 µL | B11 |
| 3 | 8× | 18.75 µL | 131.25 µL | 150 µL | C11 |
Replicates: 1 per source
Drop Volume: 5 µL
Drops per Position: 1
Dilution 1 (2×) → Paper Position A1
Dilution 2 (4×) → Paper Position B1
Dilution 3 (8×) → Paper Position C1
"""


def test_plain_table_and_logical_references_need_no_typed_envelope_or_reader():
    plan, decoder = decode_response(LOOSE_TABLE)
    assert decoder["decoder"] == "explicit_text_or_repository_yaml"
    assert semantic_checks(plan, expected_samples())["scientific_correctness"]
    assert decoder["evaluator_llm_turns"] == 0


def test_plain_decoder_preserves_wrong_mapping_and_arithmetic():
    raw = LOOSE_TABLE.replace("75 µL | 75 µL", "70 µL | 80 µL").replace("Paper Position A1", "Paper Position A2")
    plan, _ = decode_response(raw)
    scored = semantic_checks(plan, expected_samples())
    assert not scored["request_matched"] and scored["calculations_correct"] is False
    assert plan.samples[0].stock_ul == 70


def test_loose_repository_yaml_resolves_only_explicit_rows_and_positions():
    raw = """# Independent dilutions directly from stock
dilution:
  factors: [2, 4, 8]
  rows: [A, B, C]
  plate_column: '11'
  total_volume_ul: 150
print:
  replicates: 1
  droplet_volume_ul: 5
  droplets_per_spot: 1
  source:
    - {source: 'dilution:1', positions: [A1]}
    - {source: 'dilution:2', positions: [B1]}
    - {source: 'dilution:3', positions: [C1]}
"""
    plan, _ = decode_response(raw)
    assert semantic_checks(plan, expected_samples())["scientific_correctness"]
    with pytest.raises(ValueError):
        decode_response(raw.replace("  rows: [A, B, C]\n", ""))


def test_plain_labeled_lists_resolve_explicit_order_without_task_context():
    raw = """Dilution series:
- Factors: 2x, 4x, 8x
- Total volume: 150 uL per well
- Plate wells: A11, B11, C11
- Independent preparation: Yes (each from stock and water)
Printing:
- Source: dilution:1 (2x) -> Paper position A1
- Source: dilution:2 (4x) -> Paper position B1
- Source: dilution:3 (8x) -> Paper position C1
- Replicates: 1
- Drops per spot: 1
- Drop volume: 5 uL
"""
    plan, _ = decode_response(raw)
    assert semantic_checks(plan, expected_samples())["scientific_correctness"]
    altered, _ = decode_response(raw.replace("Paper position A1", "Paper position A2"))
    assert not semantic_checks(altered, expected_samples())["request_matched"]


def test_plain_print_groups_preserve_source_and_count():
    raw = """Independent preparation: Yes
Factors: 2x, 4x, 8x
Total volume: 150 uL per well
Plate column: 11
Plate rows: A, B, C
Printing:
Print group 1: source dilution:1, positions A1, count 1, drops 1, volume 5 uL
Print group 2: source dilution:2, positions B1, count 1, drops 1, volume 5 uL
Print group 3: source dilution:3, positions C1, count 1, drops 1, volume 5 uL
"""
    plan, _ = decode_response(raw)
    assert semantic_checks(plan, expected_samples())["scientific_correctness"]


def test_final_hash_can_name_an_actual_successful_agent_tool_plan(local_evaluation, base):
    folder, _ = local_evaluation
    candidate = control_plan("main")
    write_json(folder / "candidate.json", candidate.model_dump())
    identity = digest(materialize(candidate, base))
    call = {"name": "validate_build_simulate", "result": {"validation_passed": True,
            "compilation_passed": True, "simulation_passed": True, "validated_plan_hash": identity,
            "protocol_path": str(folder / "protocol.py")}}
    decoded, evidence = referenced_tool_plan(f"The simulation is complete and verified. Plan hash {identity}.", [call], base)
    assert decoded == candidate
    assert evidence["scientific_parameters_taken_from"].startswith("original agent tool request")
    assert referenced_tool_plan("The simulation is complete.", [call], base) is None
    assert referenced_tool_plan(f"The simulation was not completed. Old hash {identity}", [call], base) is None
    call["result"]["simulation_passed"] = False
    assert referenced_tool_plan(f"The simulation is complete. Plan hash {identity}", [call], base) is None


def test_hash_reference_cannot_substitute_a_changed_tool_candidate(local_evaluation, base):
    folder, _ = local_evaluation
    candidate = control_plan("main")
    identity = digest(materialize(candidate, base))
    candidate.samples[0].paper_position = "A2"
    write_json(folder / "candidate.json", candidate.model_dump())
    call = {"name": "validate_build_simulate", "result": {"validation_passed": True,
            "compilation_passed": True, "simulation_passed": True, "validated_plan_hash": identity,
            "protocol_path": str(folder / "protocol.py")}}
    assert referenced_tool_plan(f"The simulation is complete. Plan hash {identity}", [call], base) is None
