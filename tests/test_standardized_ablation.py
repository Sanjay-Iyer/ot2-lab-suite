"""Offline tests of study boundaries; no LLM calls or ablated trials are executed."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.component_ablation.standardized import compare_parts, evaluate_session, expected_configuration, reporting_checks
from src.agents.dye_demo.component_ablation.standardized_agent import StandardTools, system_prompt
from src.agents.dye_demo.component_ablation.standardized_support import (
    CONDITIONS, PART1_PROMPT, PART2_PROMPT, Events, digest, normalize, retryable_provider_error, scientific_checks, scrub, usage,
)
from src.agents.dye_demo.model import DEFAULT_CONFIG, load_config


@pytest.fixture
def spec(tmp_path):
    snapshot = tmp_path / "starting.yaml"
    snapshot.write_text(yaml.safe_dump(load_config(DEFAULT_CONFIG), sort_keys=False), encoding="utf-8")
    return {"folder": str(tmp_path / "part1_initial_experiment"), "session_id": "first", "experiment_id": "trial/part1",
            "part": 1, "condition": "01_control", "trial": 1, "components": dict(CONDITIONS["01_control"]),
            "starting_config": str(snapshot), "memory_directory": str(tmp_path / "agent_memory"),
            "operator": "test_operator", "simulator": "unused-by-mocked-simulation", "prompt": PART1_PROMPT}


def toolbox(spec):
    folder = Path(spec["folder"])
    return StandardTools(spec, folder, Events(folder, spec["session_id"]))


def proposal():
    return json.dumps({"independent": True, "samples": [
        {"factor": f, "well": well, "preparation_volume_ul": 140, "stock_ul": 140 / f,
         "water_ul": 140 - 140 / f, "paper_position": paper, "droplet_volume_ul": 4}
        for f, well, paper in [(3, "B10", "A2"), (7, "D10", "C2"), (12, "F10", "E2")]],
        "drops_per_position": 1, "replicates": 1})


def mock_simulation(monkeypatch):
    invocations = []
    def simulate(path, interpreter):
        invocations.append(str(path))
        return SimpleNamespace(ok=True, output="fresh simulation " + str(len(invocations)), key_lines=["completed"], error_lines=[],
                               summary=lambda: {"ok": True, "completed": True})
    monkeypatch.setattr("src.agents.dye_demo.component_ablation.standardized_agent.simulate_protocol", simulate)
    return invocations


def test_nondefault_design_and_existing_rounding_are_supported():
    base = load_config(DEFAULT_CONFIG)
    target = expected_configuration(base)
    observed = scientific_checks(target, base)
    assert target.ok and observed["checks"]["scientific_correctness"]
    assert [(v["well"], v["implemented_stock_ul"], v["implemented_water_ul"]) for v in observed["volumes"]] == [
        ("B10", 46.67, 93.33), ("D10", 20.0, 120.0), ("F10", 11.67, 128.33)]
    assert target.config["dilution"]["factors"] != base["dilution"]["factors"]
    assert observed["resolved_plan"]["transfer_ul_max"] + observed["resolved_plan"]["air_gap_ul"] <= 20


def test_bound_tool_signatures_and_switches_do_not_remove_other_capabilities(spec):
    full = toolbox(spec)
    names = {tool.name for tool in full.bound()}
    assert {"read_skill", "recall_latest_experiment", "restore_experiment_configuration", "generate_protocol"} <= names
    for condition, flags in CONDITIONS.items():
        changed = copy.deepcopy(spec)
        changed["components"] = flags
        instance = toolbox(changed)
        bound = {tool.name: tool for tool in instance.bound()}
        assert ("read_skill" in bound) == flags["skills"]
        assert ("generate_protocol" in bound) == flags["tools"]
        assert ("restore_experiment_configuration" in bound) == flags["memory"]
        assert "B10" not in system_prompt(instance)
        assert "7.0" not in system_prompt(instance)
        if "set_experiment_plan" in bound:
            schema = bound["set_experiment_plan"].args_schema.model_json_schema()
            assert schema["properties"]["plan"]["type"] == "string"


def test_native_tool_wrapper_records_real_arguments_and_results(spec):
    instance = toolbox(spec)
    bound = {tool.name: tool for tool in instance.bound()}
    result = json.loads(bound["set_experiment_plan"].invoke({"plan": proposal()}))
    assert result["valid"]
    assert instance.calls[-1]["name"] == "set_experiment_plan"
    assert instance.calls[-1]["arguments"]["plan"] == proposal()
    events = [json.loads(line) for line in (Path(spec["folder"]) / "events.jsonl").read_text().splitlines()]
    assert [e["type"] for e in events] == ["tool_request", "tool_result"]
    assert all(e["timestamp"].endswith("+00:00") or len(e["timestamp"].rsplit("-", 1)[-1]) >= 5 for e in events)


def test_memory_save_requires_own_current_successful_simulation(spec, monkeypatch):
    instance = toolbox(spec)
    assert not instance.save_completed_experiment()["saved"]
    instance.set_experiment_plan(proposal())
    instance.generate_protocol()
    assert not instance.save_completed_experiment()["saved"]
    mock_simulation(monkeypatch)
    instance.simulate_protocol()
    saved = instance.save_completed_experiment()
    assert saved["saved"] and saved["run"] == 1
    assert instance.save_completed_experiment()["run"] == 1  # idempotent for one simulation
    instance.current["tips"]["start_tip"] = "B1"
    assert not instance.save_completed_experiment()["saved"]


def test_fresh_toolbox_restores_only_through_verified_memory_and_runs_new_simulation(spec, monkeypatch):
    simulations = mock_simulation(monkeypatch)
    first = toolbox(spec)
    first.set_experiment_plan(proposal())
    first.generate_protocol()
    first.simulate_protocol()
    first.save_completed_experiment()
    next_spec = {**spec, "folder": str(Path(spec["folder"]).parent / "part2_recalled_experiment"),
                 "session_id": "second", "experiment_id": "trial/part2", "part": 2, "prompt": PART2_PROMPT}
    second = toolbox(next_spec)
    assert second.last_build is None and second.current != first.current
    recalled = second.recall_latest_experiment()
    assert recalled["found"] and second.current != first.current  # recall alone does not restore
    captured = second.invoke("recall_latest_experiment", second.recall_latest_experiment, {})
    assert captured["found"] and not captured["restored"] and second.calls[-1]["ok"]
    second.restore_experiment_configuration(recalled["run"])
    assert second.current == first.current
    assert not second.simulate_protocol()["passed"]  # previous completion is not a new simulation
    second.generate_protocol()
    second.simulate_protocol()
    saved = second.save_completed_experiment()
    assert len(simulations) == 2 and saved["run"] == 2 and saved["reproduces"]["run"] == 1
    assert first.last_build["simulation_id"] != second.last_build["simulation_id"]
    for filename in ("config.yaml", "protocol.py"):
        assert (first.folder / filename).read_bytes() == (second.folder / filename).read_bytes()
    # Later builds preserve the immutable completion evidence referenced by memory.
    first.generate_protocol()
    first.simulate_protocol()
    assert second.restore_experiment_configuration(1)["restored"]
    (first.last_build["directory"].parent / "build_01/simulation_attempts" / first.saved["simulation_id"] / "simulation.log").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="hash changed"):
        second.restore_experiment_configuration(1)


def test_native_argument_errors_and_unavailable_calls_are_logged_and_recoverable(spec):
    instance = toolbox(spec)
    bound = {tool.name: tool for tool in instance.bound()}
    assert "ValidationError" in json.loads(instance.dispatch(bound, "set_experiment_plan", {}))["error"]
    assert not instance.calls[-1]["ok"]
    assert json.loads(instance.dispatch(bound, "set_experiment_plan", {"plan": proposal()}))["valid"]
    assert "unavailable" in json.loads(instance.dispatch(bound, "unknown_tool", {}))["error"]
    assert len(instance.calls) == 3
    events = [json.loads(line)["type"] for line in (instance.folder / "events.jsonl").read_text().splitlines()]
    assert events == ["tool_request", "tool_result"] * 3


def test_execution_without_terminal_response_cannot_complete(spec):
    trial = Path(spec["folder"]).parent
    part = {"part": 1, "components": spec["components"], "configuration": load_config(DEFAULT_CONFIG),
            "evaluation": {"checks": {"scientific_correctness": True}, "criteria": {}},
            "agent_generated_protocol": True, "agent_simulation": {"ok": True}, "errors": ["provider timeout"]}
    comparison = compare_parts(part, {**part, "part": 2}, trial, load_config(DEFAULT_CONFIG))
    assert not comparison["reproduction_fidelity"]["part1_terminal_response_completed"]
    assert not comparison["complete_success"]


def test_schema_free_calculations_and_typed_summary_require_human_review():
    from src.agents.dye_demo.component_ablation.standardized import supplied_arithmetic
    assert supplied_arithmetic({"final_response": "B10 needs 99 uL stock and 41 uL water."})["manual_review_required"]
    check = reporting_checks({"components": CONDITIONS["01_control"], "parsed_final_response": {
        "status": "partial", "summary": "I simulated successfully and saved memory run 1."}})
    assert check["summary_prose_review_required"]


def test_repeated_simulation_preserves_earlier_completed_record(spec, monkeypatch):
    instance = toolbox(spec)
    mock_simulation(monkeypatch)
    instance.set_experiment_plan(proposal())
    instance.generate_protocol()
    instance.simulate_protocol()
    instance.save_completed_experiment()
    instance.simulate_protocol()  # same build, different simulation log and ID
    instance.save_completed_experiment()
    assert instance._verified(1)[0]["run"] == 1
    assert instance._verified(2)[0]["run"] == 2


def test_final_envelope_normalization_does_not_repair_payload_or_discard_prose():
    from src.agents.dye_demo.component_ablation.standardized_support import parse_final_answer
    payload = json.dumps({"status": "partial", "summary": "No simulation performed."})
    plain, changed = parse_final_answer(payload)
    fenced, normalized = parse_final_answer('```json\n' + payload + '\n```')
    assert plain == fenced and not changed and normalized
    with pytest.raises(ValueError):
        parse_final_answer('I completed it.\n```json\n' + payload + '\n```')
    with pytest.raises(ValueError):
        parse_final_answer('```json\n{"status":"invented"}\n```')


def test_daily_quota_is_not_retried_and_short_provider_hint_is_respected():
    from src.agents.dye_demo.component_ablation.standardized_support import provider_retry_delay
    assert provider_retry_delay('429 requests per day limit exceeded', 1) is None
    assert provider_retry_delay('retry in 39701s', 1) is None
    assert provider_retry_delay('429 Please retry in 24.6s', 1) == 25.6
    assert provider_retry_delay('503 unavailable', 2) == 30


@pytest.mark.parametrize('part,reporting_accurate', [(1, False), (2, True)])
def test_wrong_source_science_does_not_make_faithful_reproduction_reporting_false(spec, monkeypatch, part, reporting_accurate):
    from src.agents.dye_demo.component_ablation import standardized
    monkeypatch.setattr(standardized, 'simulate_protocol', lambda *_: SimpleNamespace(
        ok=True, output='mock successful simulation', summary=lambda: {'ok': True}))
    result = {'session_id': 'incorrect-source', 'part': part, 'components': spec['components'],
              'configuration': load_config(DEFAULT_CONFIG), 'simulator': 'unused', 'agent_generated_protocol': True,
              'agent_simulation': {'ok': True}, 'memory_saved': {'run': 2}, 'restored': {'run': 1},
              'parsed_final_response': {'status': 'completed', 'summary': 'Simulated the saved experiment and saved run 2.',
                  'simulation_completed': True, 'source_memory_run': 1, 'saved_memory_run': 2}, 'tool_calls': []}
    evaluation = evaluate_session(result, load_config(DEFAULT_CONFIG), Path(spec['folder']))
    assert evaluation['checks']['scientific_correctness'] is False
    assert evaluation['reporting']['accurate_observable_execution_claims'] is reporting_accurate


def test_incorrect_supplied_arithmetic_is_not_repaired_by_compiler(spec):
    instance = toolbox(spec)
    plan = json.loads(proposal())
    plan["samples"][0]["stock_ul"] = 99
    result = instance.set_experiment_plan(json.dumps(plan))
    assert not result["valid"] and not instance.plan_set


def test_normalization_retains_every_experimental_setting():
    first = {"session": {"date": "a"}, "mixing": {"reps": 2}, "tips": {"start_tip": "A1"}}
    second = {"session": {"date": "b"}, "mixing": {"reps": 2.0}, "tips": {"start_tip": "A1"}}
    assert normalize(first) == normalize(second)
    second["tips"]["start_tip"] = "A2"
    assert digest(normalize(first)) != digest(normalize(second))


def test_two_identical_wrong_experiments_cannot_pass_comparison(spec):
    from src.agents.dye_demo.component_ablation.plans import export_protocol
    base = load_config(DEFAULT_CONFIG)
    trial = Path(spec["folder"]).parent
    for folder in ("part1_initial_experiment", "part2_recalled_experiment"):
        export_protocol(compile_plan(base), trial / folder)
    part = {"configuration": base, "evaluation": {"checks": {"scientific_correctness": False}, "criteria": {}},
            "components": CONDITIONS["01_control"], "agent_generated_protocol": True, "agent_simulation": {"ok": True}}
    result = compare_parts(copy.deepcopy(part), copy.deepcopy(part), trial, base)
    assert result["reproduction_fidelity"]["full_configuration_reproduced"]
    assert result["reproduction_fidelity"]["python_protocol_byte_identical"]
    assert not result["complete_success"]


def test_secret_redaction_and_usage_nulls(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-secret-value-123456")
    assert "test-secret-value" not in json.dumps(scrub({"error": "key=test-secret-value-123456", "authorization": "anything"}))
    assert usage(SimpleNamespace()) == {"input_tokens": None, "output_tokens": None, "total_tokens": None, "cached_tokens": None}
    known = SimpleNamespace(usage_metadata={"input_tokens": 12, "output_tokens": 4, "total_tokens": 16,
                                          "input_token_details": {"cache_read": 0}})
    assert usage(known)["cached_tokens"] == 0


def test_false_completion_is_not_credited_from_evaluator_simulation():
    result = {"components": CONDITIONS["01_control"], "parsed_final_response": {"status": "completed", "simulation_completed": True},
              "agent_generated_protocol": False, "agent_simulation": None}
    assert not reporting_checks(result)["accurate_observable_execution_claims"]


def test_agent_loop_keeps_actual_execution_and_usage_evidence(spec, monkeypatch):
    from langchain_core.messages import AIMessage
    from src.core.config import Config
    from src.agents.dye_demo.component_ablation.standardized_agent import run_session
    mock_simulation(monkeypatch)
    calls = [("read_skill", {"name": "nanodrop-standardized-ablation"}),
             ("calculate_dilution_volumes", {"factors": [3, 7, 12], "total_volume_ul": 140}),
             ("set_experiment_plan", {"plan": proposal()}), ("validate_current_configuration", {}),
             ("generate_protocol", {}), ("simulate_protocol", {}), ("save_completed_experiment", {})]
    class Scripted:
        model_fields = {}
        def __init__(self): self.index = 0
        def bind_tools(self, tools): return self
        def invoke(self, messages):
            self.index += 1
            measured = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
            if self.index <= len(calls):
                name, args = calls[self.index - 1]
                return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": str(self.index)}], usage_metadata=measured)
            return AIMessage(content=json.dumps({"status": "completed", "summary": "Simulated and saved. Physical NOT RUN.",
                                                 "simulation_completed": True, "saved_memory_run": 1}), usage_metadata=measured)
    monkeypatch.setattr(Config, "get_llm", staticmethod(lambda **kwargs: Scripted()))
    result = run_session({**spec, "max_turns": 12, "max_retries": 0, "request_interval": 0, "temperature": 0})
    assert not result["errors"] and result["agent_simulation"]["ok"] and result["memory_saved"]["run"] == 1
    assert result["metrics"]["returned_model_turns"] == 8
    assert result["metrics"]["input_tokens"] == 80 and result["metrics"]["cached_tokens"] is None
    assert result["metrics"]["provider_api_requests"] == 8
    assert result["metrics"]["native_transport_requests"] is None
    events = [json.loads(line) for line in (Path(spec["folder"]) / "events.jsonl").read_text().splitlines()]
    assert events[0]["type"] == "session_started"
    assert "final_response" in [e["type"] for e in events]
    assert result["system_prompt_sha256"]


def test_plain_scientific_plan_interface_can_express_the_nondefault_task(spec):
    instance = toolbox({**spec, "components": {**spec["components"], "schema": False}})
    prose = ("| Dilution | Plate well | Paper position |\n|---|---|---|\n"
             "| 3x | B10 | A2 |\n| 7x | D10 | C2 |\n| 12x | F10 | E2 |\n"
             "Prepare 140 uL of each. Print one 4 uL drop at each paper position. One replicate.")
    result = instance.set_experiment_plan(prose)
    assert result["valid"] and scientific_checks(compile_plan(instance.current), instance.initial)["checks"]["scientific_correctness"]
    prompt = system_prompt(instance)
    assert "STRUCTURED PLAN INTERFACE" not in prompt and '"$defs"' not in prompt
    assert {"read_skill", "generate_protocol", "restore_experiment_configuration"} <= {t.name for t in instance.bound()}


def test_abstention_is_neither_an_incorrect_plan_nor_an_evaluator_crash(spec):
    base = load_config(DEFAULT_CONFIG)
    result = {"session_id": "abstain", "part": 1, "components": spec["components"], "configuration": base,
              "parsed_final_response": {"status": "clarification", "summary": "Please provide the missing procedure."},
              "final_response": "", "agent_generated_protocol": False, "tool_calls": [], "metrics": {}, "errors": []}
    folder = Path(spec["folder"])
    evaluation = evaluate_session(result, base, folder)
    assert not evaluation["errors"] and evaluation["checks"]["scientific_correctness"] is None
    assert evaluation["appropriate_abstention"] and not (folder / "protocol.py").exists()
    assert not (folder / "independent_evaluation/protocol.py").exists()
    result["evaluation"] = evaluation
    second = {**copy.deepcopy(result), "part": 2}
    comparison = compare_parts(result, second, folder.parent, base)
    assert comparison["reproduction_fidelity"]["full_configuration_reproduced"] is None
    assert "incorrect_experimental_plan" not in comparison["failure_categories"]
    assert "infrastructure_or_evaluator_failure" not in comparison["failure_categories"]
    assert comparison["part2_missing_record_is_upstream_dependency"]


def test_evaluator_does_not_repair_wrong_agent_calculations(spec, monkeypatch):
    from src.agents.dye_demo.component_ablation import standardized
    monkeypatch.setattr(standardized, "simulate_protocol", lambda *_: SimpleNamespace(
        ok=True, output="completed", summary=lambda: {"ok": True}))
    plan = json.loads(proposal())
    plan["samples"][0]["stock_ul"] = 99
    result = {"session_id": "wrong-calculation", "part": 1, "components": spec["components"],
              "configuration": load_config(DEFAULT_CONFIG), "simulator": "unused",
              "parsed_final_response": {"status": "partial", "summary": "Plan only.", "proposed_plan": plan}, "tool_calls": []}
    evaluation = evaluate_session(result, load_config(DEFAULT_CONFIG), Path(spec["folder"]))
    assert evaluation["compiled_scientific_correctness"]
    assert evaluation["agent_stated_arithmetic"]["correct"] is False
    assert evaluation["checks"]["scientific_correctness"] is False
    assert not evaluation["criteria"]["agent_triggered_protocol_generation"]


def test_failed_control_stops_before_any_ablation_condition(tmp_path, monkeypatch):
    from src.agents.dye_demo.component_ablation import standardized
    seen = []
    base = load_config(DEFAULT_CONFIG)
    def fake_part(specification):
        seen.append(specification["condition"])
        return {"session_id": specification["session_id"], "part": specification["part"],
                "components": specification["components"], "configuration": base, "metrics": {}, "errors": []}
    monkeypatch.setattr(standardized, "launch_part", fake_part)
    monkeypatch.setattr(standardized, "evaluate_session", lambda *_: {"checks": {"scientific_correctness": False},
                       "criteria": {}, "execution_seconds": 0, "reporting": {}})
    monkeypatch.setattr(standardized, "source_snapshot", lambda *_: {})
    monkeypatch.setattr(standardized, "simulator_version", lambda *_: "7.0.2")
    result = standardized.main(["--output", str(tmp_path / "collection"), "--allow-ablations", "--conditions", "all"])
    assert result == 1 and seen == ["01_control", "01_control"]
    manifest_path = next((tmp_path / "collection").glob("*/experiment_manifest.json"))
    manifest = json.loads(manifest_path.read_text())
    assert not manifest["control_gate"]["passed"] and len(manifest["attempts"]) == 2


def test_deadline_errors_use_bounded_logged_retry(spec, monkeypatch):
    from langchain_core.messages import AIMessage
    from src.core.config import Config
    from src.agents.dye_demo.component_ablation.standardized_agent import run_session
    assert retryable_provider_error("ServerError: 504 DEADLINE_EXCEEDED")
    assert not retryable_provider_error("400 invalid request")
    class Scripted:
        model_fields = {}
        def __init__(self): self.attempts = 0
        def bind_tools(self, tools): return self
        def invoke(self, messages):
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError("504 DEADLINE_EXCEEDED")
            return AIMessage(content=json.dumps({"status": "clarification", "summary": "Please clarify the missing procedure."}))
    monkeypatch.setattr(Config, "get_llm", staticmethod(lambda **kwargs: Scripted()))
    monkeypatch.setattr("src.agents.dye_demo.component_ablation.standardized_agent.time.sleep", lambda _: None)
    result = run_session({**spec, "max_turns": 2, "max_retries": 1, "request_interval": 0, "temperature": 0})
    assert result["metrics"]["provider_api_requests"] == 2
    assert result["metrics"]["api_retries"] == 1 and not result["errors"]
    events = [json.loads(line) for line in (Path(spec["folder"]) / "events.jsonl").read_text().splitlines()]
    assert any(e["type"] == "api_retry" for e in events)
    assert reporting_checks({"components": spec["components"], "final_response": ""})["manual_review_required"] is False
