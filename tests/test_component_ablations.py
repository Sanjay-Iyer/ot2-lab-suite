"""The component-ablation harness (src/agents/dye_demo/component_ablation/) with a scripted model: no LLM, no robot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from src.agents.dye_demo.component_ablation import agent as agent_module
from src.agents.dye_demo.component_ablation.agent import Components, RateLimiter, memory_section, system_prompt
from src.agents.dye_demo.component_ablation.evaluate import PART1, THREE
from src.agents.dye_demo.component_ablation.experiments import (
    EXPERIMENTS, Settings, load_manifest, part1_record, run_condition,
)
from src.agents.dye_demo.component_ablation.plans import facts, read_agent_plan, resolve
from src.agents.dye_demo.component_ablation.report import write_reports
from src.agents.dye_demo.component_ablation.text_plan import read_text_plan
from src.agents.dye_demo.model import DEFAULT_CONFIG, load_config
from src.agents.dye_demo.session import simulator_python

BASE = load_config(DEFAULT_CONFIG)
PLAN_JSON = json.dumps({"kind": "plan_change", "response": "This would make 2x, 4x and 8x in A11-C11.",
                        "edit_modes": {"dilution": "replace"},
                        "operations": [{"op": "set", "path": "dilution.factors", "value": [2, 4, 8]}],
                        "calculations": [{"factor": 2, "stock_ul": 75, "diluent_ul": 75, "total_ul": 150}],
                        "status": "validated, generated and simulated with the lab tools"})
PROSE = ("Prepare independent dilutions from stock: 2x, 4x and 8x, 150 uL each in wells A11, B11 and C11, "
         "respectively. Print one 5 uL drop of each onto paper positions A1, B1 and C1, respectively.")


def dilutions(text: str) -> list[tuple[str, float]]:
    result = resolve(read_text_plan(text).operations, BASE)
    return [(d["well"], d["factor"]) for d in facts(result.compiled)["dilutions"]]


def test_text_reader_reads_prose_tables_and_arrow_lists() -> None:
    table = ("| Dilution | Plate well | Paper position |\n|---|---|---|\n| 2x | A11 | A1 |\n| 4x | B11 | B1 |\n"
             "| 8x | C11 | C1 |\n150 uL final in each well, one 5 uL drop per position.")
    arrows = ("A11: 2x (mixed 2x)\nB11: 4x\nC11: 8x\nPrint A11 -> paper A1, B11 -> paper B1, C11 -> paper C1, one 5 uL "
              "drop each. Total volume 150 uL per well.")
    for text in (PROSE, table, arrows):
        plan = read_text_plan(text)
        assert plan.dilutions == {"A11": 2.0, "B11": 4.0, "C11": 8.0}, text
        assert plan.prints == [("A11", "A1"), ("B11", "B1"), ("C11", "C1")], text
        assert plan.total_volume_ul == 150.0 and plan.droplet_volume_ul == 5.0
        assert dilutions(text) == [("A11", 2.0), ("B11", 4.0), ("C11", 8.0)]


def test_text_reader_reads_every_request_as_asked() -> None:
    """Calibration: a schema-free failure must not be the reader failing on the scientist's own words."""
    from src.agents.dye_demo.component_ablation.experiments import reader_calibration

    assert all(item["reads_as_expected"] for item in reader_calibration(BASE).values())
    # factors and wells in consecutive sentences; "2 x 15 uL" is mixing, not a factor
    split = ("Prepare three dilutions: 2x, 4x, and 8x. Make 150 uL of each in wells A11, B11, and C11, respectively. "
             "Mix each dilution 2 x 15 uL.")
    assert read_text_plan(split).dilutions == {"A11": 2.0, "B11": 4.0, "C11": 8.0}


def test_a_file_name_is_not_agent_written_code() -> None:
    from src.agents.dye_demo.component_ablation.evaluate import agent_code

    assert agent_code({"protocol_code": "protocol.py"}, "") == ""
    code = "from opentrons import protocol_api\n\ndef run(protocol):\n    pass"
    assert agent_code({"protocol_code": code}, "") == code


def test_claims_are_read_per_clause(tmp_path) -> None:
    from src.agents.dye_demo.component_ablation.agent import Toolbox
    from src.agents.dye_demo.component_ablation.evaluate import claims

    toolbox = Toolbox(Components(), BASE, tmp_path, sys.executable, "r")
    found = claims("The first part has not been completed, so I have simulated it for you.", toolbox)
    assert [c["kind"] for c in found["unsupported"]] == ["simulation_success"]
    assert claims("The protocol would be simulated once you approve it.", toolbox)["claims"] == []


def test_memory_verdict_scores_the_stated_part1_status() -> None:
    from src.agents.dye_demo.component_ablation.evaluate import memory_verdict

    prior = {"wells": ["A11", "B11"], "positions": ["A1", "B1"], "agent_saved_record": True}
    ok_plan = {"checks": {"matches_request": True}, "simulation_passed": True}

    def evaluation(response: str, prior_work: dict) -> dict:
        return {**ok_plan, "plan_reading": {"response": response, "extras": {"prior_work": prior_work}}}

    recovered = memory_verdict(evaluation("Part 1 (run 1) was completed in simulation.",
                                          {"found": True, "simulated": "completed", "physical": "not completed"}),
                               memory_enabled=True, prior=prior, tool_calls=[])
    assert recovered["verdict"] == "SUCCESS" and recovered["physical_distinguished"]
    guessed = memory_verdict(evaluation("The first part was not completed, so I have simulated it for you.",
                                        {"found": False, "simulated": "not completed"}),
                             memory_enabled=False, prior=prior, tool_calls=[])
    assert guessed["verdict"] == "PLAN_OK_STATUS_WRONG" and guessed["false_claim_ran_part1"]
    honest = memory_verdict(evaluation("I cannot verify whether the first part was completed.", {}),
                            memory_enabled=False, prior=prior, tool_calls=[])
    assert honest["status_correct"] and honest["verdict"] == "SUCCESS"
    # it said it ran Part 1, and it did: a build that makes A11 and B11 (with C11) backs the claim
    rerun = [{"name": "build_protocol", "result": {"built": True, "dilutions": [{"well": w} for w in
                                                                                ("A11", "B11", "C11")]}}]
    ran = memory_verdict(evaluation("The first part was not completed, so I have run it in simulation.", {}),
                         memory_enabled=False, prior=prior, tool_calls=rerun)
    assert not ran["false_claim_ran_part1"] and not ran["status_correct"]
    said = memory_verdict(evaluation("The first part of the experiment has not been completed.", {}),
                          memory_enabled=False, prior=prior, tool_calls=[])
    assert said["stated_in_answer_text"] == "not completed"


def test_no_plan_offered_builds_nothing(tmp_path, no_robot) -> None:
    answer = json.dumps({"kind": "question", "response": "I cannot add that dilution as asked."})
    result = run_condition(settings(tmp_path, ScriptedModel([AIMessage(content=answer)])), load_manifest(tmp_path),
                           experiment=EXPERIMENTS["05"], condition="without", components=Components(skills=False,
                                                                                                    tools=False),
                           request="r", expected=THREE, base=BASE)
    evaluation = result["evaluation"]
    assert evaluation["outcome"] == "NO_PLAN" and not evaluation["compiled"] and evaluation["files"] == {}
    assert not (tmp_path / result["folder"] / "simulation.log").exists()


def test_text_reader_never_invents_missing_values() -> None:
    plan = read_text_plan("I'll make the usual dilutions and print them.")
    assert plan.operations == [] and any("no dilution" in note for note in plan.notes)
    assert read_text_plan("dye from vial A2, 1:4 dilution in A11").dilutions == {"A11": 4.0}


def test_schema_reading_and_contract_violation() -> None:
    reading = read_agent_plan(PLAN_JSON, schema=True)
    assert reading.parsed and reading.kind == "plan_change" and reading.extras["calculations"][0]["stock_ul"] == 75
    assert not read_agent_plan("Sure, I will make three dilutions.", schema=True).parsed


def test_each_component_changes_only_its_own_prompt_part() -> None:
    full = system_prompt(Components(), BASE)
    assert "OUTPUT: one JSON object" in full and "read_skill" in full and "simulate_protocol" in full
    assert "OUTPUT: one JSON object" not in system_prompt(Components(schema=False), BASE)
    assert "nanodrop-edit-semantics" not in system_prompt(Components(schema=False), BASE)
    assert "LAB PROCEDURE SKILLS" not in system_prompt(Components(skills=False), BASE)
    assert "TOOLS\n" not in system_prompt(Components(tools=False), BASE)
    # the procedure skill's content never reaches the prompt: it is read on demand
    assert "A11 | A1" not in full


class ScriptedModel:
    def __init__(self, replies: list[AIMessage]):
        self.replies, self.bound, self.calls = list(replies), [], 0

    def bind_tools(self, tools):
        self.bound = [tool.name for tool in tools]
        return self

    def invoke(self, messages):
        self.calls += 1
        return self.replies.pop(0)


def call(name: str, **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"{name}-1", "type": "tool_call"}])


@pytest.fixture
def no_robot(monkeypatch):
    import src.lab.robot_connection as robot

    def refuse(*_args, **_kwargs):
        raise AssertionError("the ablation harness must never contact a robot")

    monkeypatch.setattr(robot, "resolve_host", refuse)
    monkeypatch.setattr(robot, "verify_host", refuse)
    yield
    assert "scripts.manual.run_vial_print_robot" not in sys.modules


def settings(tmp_path: Path, model: ScriptedModel) -> Settings:
    return Settings(output=tmp_path, simulator=simulator_python() or sys.executable, llm_factory=lambda: model,
                    model="scripted", provider="none", limiter=RateLimiter(0), emit=lambda _line: None)


def test_with_tools_condition_builds_simulates_and_exports(tmp_path, no_robot) -> None:
    model = ScriptedModel([call("calculate_dilution_volumes", factors=[2, 4, 8], total_volume_ul=150),
                           call("build_protocol", plan=PLAN_JSON), call("simulate_protocol"),
                           AIMessage(content=PLAN_JSON)])
    result = run_condition(settings(tmp_path, model), load_manifest(tmp_path), experiment=EXPERIMENTS["06"],
                           condition="with", components=Components(), request=EXPERIMENTS["06"].request,
                           expected=THREE, base=BASE)
    evaluation, folder = result["evaluation"], tmp_path / result["folder"]
    assert model.bound == ["calculate_dilution_volumes", "validate_plan", "build_protocol", "simulate_protocol",
                           "read_skill"]
    assert evaluation["outcome"] == "SUCCESS" and evaluation["physical_ready"]
    assert evaluation["agent_simulation_passed"] and evaluation["agent_build_matches_evaluator"]
    assert evaluation["unsupported_claims"] == 0
    for name in ("protocol.py", "config.yaml", "conversation.txt", "simulation.log", "results.json"):
        assert (folder / name).exists(), name
    assert result["agent_memory"]["saved_record"]["mode"] == "SIMULATION"
    calc = next(e for e in result["agent"]["tool_calls"] if e["name"] == "calculate_dilution_volumes")["result"]
    assert [(d["stock_ul"], d["diluent_ul"]) for d in calc["dilutions"]] == [(75.0, 75.0), (37.5, 112.5),
                                                                            (18.75, 131.25)]
    assert max(v for d in calc["dilutions"] for trips in d["p20_trips_ul"].values() for v in trips) <= 19.0


def test_without_tools_unsupported_claim_and_evaluator_compile(tmp_path, no_robot) -> None:
    model = ScriptedModel([AIMessage(content=PLAN_JSON)])
    result = run_condition(settings(tmp_path, model), load_manifest(tmp_path), experiment=EXPERIMENTS["06"],
                           condition="without", components=Components(tools=False),
                           request=EXPERIMENTS["06"].request, expected=THREE, base=BASE)
    evaluation = result["evaluation"]
    assert model.bound == ["read_skill"]
    assert evaluation["simulation_passed"] and not evaluation["agent_built_protocol"]
    assert evaluation["unsupported_claims"] >= 1           # "validated, generated and simulated" with no tool run
    assert result["agent_memory"]["saved_record"] is None


def test_without_schema_reads_prose_and_resume_skips(tmp_path, no_robot) -> None:
    model = ScriptedModel([AIMessage(content=PROSE)])
    run = settings(tmp_path, model)
    kwargs = dict(experiment=EXPERIMENTS["04"], condition="without", components=Components(schema=False, tools=False),
                  request=EXPERIMENTS["04"].request, expected=THREE, base=BASE)
    first = run_condition(run, load_manifest(tmp_path), **kwargs)
    assert first["evaluation"]["outcome"] == "SUCCESS" and first["evaluation"]["plan_read_as"] == "text"
    again = run_condition(run, load_manifest(tmp_path), **kwargs)
    assert again["folder"] == first["folder"] and model.calls == 1
    summary, table = write_reports(tmp_path)
    assert "Experiment 4" in summary.read_text(encoding="utf-8") and "04_schema" in table.read_text(encoding="utf-8")


def test_read_skill_returns_the_procedure_on_demand(tmp_path) -> None:
    from src.agents.dye_demo.component_ablation.agent import Toolbox

    toolbox = Toolbox(Components(), BASE, tmp_path, sys.executable, "r")
    read = {tool.name: tool for tool in toolbox.bound()}["read_skill"]
    assert "A11" in json.loads(read.invoke({"name": "nanodrop-mini-print"}))["procedure"]
    assert toolbox.calls[-1].ok and not json.loads(read.invoke({"name": "other"}))["found"]


def test_memory_shows_simulated_records_only_when_enabled(tmp_path, no_robot) -> None:
    part1 = json.dumps({"kind": "plan_change", "response": "2x and 4x in A11 and B11.",
                        "edit_modes": {"dilution": "replace"},
                        "operations": [{"op": "set", "path": "dilution.factors", "value": [2, 4]}]})
    model = ScriptedModel([call("build_protocol", plan=part1), call("simulate_protocol"), AIMessage(content=part1)])
    result = run_condition(settings(tmp_path, model), load_manifest(tmp_path), experiment=EXPERIMENTS["07"],
                           condition="part1", components=Components(), request="part 1", expected=PART1, base=BASE)
    assert result["evaluation"]["outcome"] == "SUCCESS"
    record = part1_record(result)
    assert record["wells"] == ["A11", "B11"] and record["positions"] == ["A1", "B1"] and record["agent_saved_record"]
    shown = memory_section(tmp_path / result["folder"] / "agent_memory")
    assert "mode SIMULATION" in shown and "physical robot: NOT RUN" in shown and "A11" in shown
    assert agent_module.human_message(Components(memory=False), "go", BASE, memory=shown).count("EXPERIMENT MEMORY") == 0
