"""Protocol v20 (hot-plate synthesis + selectable dilution stock) against the recording fake OT-2, plan.py and the
validator. No opentrons install is needed; the real simulator is exercised by tests/test_modular_ablation.py."""
from __future__ import annotations

from copy import deepcopy

import pytest

from src.agents.dye_demo import synthesis
from src.agents.dye_demo.model import DEFAULT_CONFIG, REPO, liquid_handling, load_config
from src.agents.dye_demo.plan import build_plan
from src.agents.dye_demo.redteam.fake_opentrons import load_protocol_module, run_protocol
from src.agents.dye_demo.validation import validate

V20 = REPO / "src" / "protocols" / "printing" / "14_ai_agent_synthesis_dilution_print.py"
V20_CONFIG = REPO / "configs" / "workflows" / "defaults" / "ai_agent_synthesis_dilution_print.yaml"
RACK = "tuberack_3dprint_20ml_8vials_v2"
PLATE = "corning_96_wellplate_360ul_custom"
PAPER = "paper_print_96_flat"
BLOCK = "opentrons_24_aluminumblock_nest_1.5ml_snapcap"

SYNTHESIS = {"enabled": True, "vessel": "A1", "temperature_c": 50.0, "duration_min": 60.0,
             "additions": [{"material": "water", "volume_ul": 240.0},
                           {"material": "gold_precursor", "volume_ul": 300.0},
                           {"material": "reducing_agent", "volume_ul": 60.0}]}


@pytest.fixture(scope="module")
def v20():
    return load_protocol_module(V20)


@pytest.fixture(scope="module")
def v19():
    return load_protocol_module()


@pytest.fixture()
def config():
    return load_config(V20_CONFIG)


def synthesis_only(config):
    config["synthesis"] = deepcopy(SYNTHESIS)
    config["dilution"]["enabled"] = False
    config["print"]["enabled"] = False
    return config


def nanoparticle_stock(config):
    config["dilution"].update(stock="nanoparticles", plate_column="3", rows=["C", "D", "E"], factors=[2, 4, 8],
                              total_volume_ul=150.0)
    config["print"]["source_map"] = [{"source": "C3", "positions": ["B5"]}, {"source": "D3", "positions": ["C5"]},
                                     {"source": "E3", "positions": ["D5"]}]
    return config


def synthesis_then_print(config):
    config["synthesis"] = {**deepcopy(SYNTHESIS), "vessel": "B2"}
    config["dilution"].update(stock="synthesis", plate_column="5", rows=["A", "B"], factors=[2, 5],
                              total_volume_ul=100.0)
    config["print"].update(droplet_volume_ul=4.0, source_map=[{"source": "A5", "positions": ["F1"]},
                                                              {"source": "B5", "positions": ["G1"]}])
    return config


def policy(name, variant):
    def apply(config):
        config = variant(config)
        config["tips"]["policy"] = name
        return config
    return apply


VARIANTS = {
    "synthesis_off": lambda config: config,
    "synthesis_only": synthesis_only,
    "nanoparticle_stock": nanoparticle_stock,
    "synthesis_then_print": synthesis_then_print,
    "synthesis_then_print_per_liquid": policy("per_liquid", synthesis_then_print),
    "synthesis_then_print_new_tips": policy("new_tip_every_transfer", synthesis_then_print),
}


def _location(op_source):
    """(labware, well) of a plan source: a rack vial, or heater:<tube>."""
    if op_source.startswith(synthesis.HEATER_PREFIX):
        return BLOCK, op_source[len(synthesis.HEATER_PREFIX):]
    return RACK, op_source


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_v20_motion_matches_the_plan(v20, config, variant):
    config = VARIANTS[variant](config)
    assert validate(config).ok, validate(config).error_messages()
    plan = build_plan(config)
    log = run_protocol(v20, config).log
    gap = liquid_handling(config)["air_gap_ul"]

    assert [entry[1] for entry in log if entry[0] == "pick_up_tip"] == [tip.tip for tip in plan.tips]
    # every liquid drawn from a vial or from the synthesis tube (additions, the tube mix, product draws), in order
    drawn = [(e[2][0], e[2][1], e[1]) for e in log if e[0] == "aspirate" and e[2][0] in (RACK, BLOCK)]
    expected = []
    for op in plan.operations:
        if op.kind in ("transfer", "synthesis_transfer"):
            expected.append((*_location(op.source), op.volume_ul))
        elif op.kind == "synthesis_mix":
            expected += [(*_location(op.source), op.volume_ul)] * op.reps
    assert drawn == expected
    # what goes into the synthesis tube, and what goes into the plate
    block = [(e[2][1], e[1]) for e in log if e[0] == "dispense" and e[2][0] == BLOCK]
    expected_block = []
    for op in plan.operations:
        if op.kind == "synthesis_transfer":
            expected_block.append((op.destination.split(":")[1], op.volume_ul + gap))
        elif op.kind == "synthesis_mix":
            expected_block += [(op.destination.split(":")[1], op.volume_ul)] * op.reps
    assert block == expected_block
    plate = [(e[2][1], e[1]) for e in log if e[0] == "dispense" and e[2][0] == PLATE]
    expected_plate = []
    for op in plan.operations:
        if op.kind == "transfer":
            expected_plate.append((op.destination, op.volume_ul + gap))
        elif op.kind == "mix":
            expected_plate += [(op.destination, op.volume_ul)] * op.reps
    assert plate == expected_plate
    drops = [e[2][1] for e in log if e[0] == "dispense" and e[2][0] == PAPER]
    assert drops == [op.destination for op in plan.operations if op.kind == "print" for _ in range(op.droplets)]

    heating = [entry for entry in log if entry[0] in ("set_temperature", "deactivate")]
    if plan.synthesis is None:
        assert heating == []
        return
    assert heating == [("set_temperature", 50.0), ("deactivate",)]
    order = [entry[0] for entry in log]
    heat, off = order.index("set_temperature"), order.index("deactivate")
    assert log[heat + 1] == ("delay", 3600.0) and off == heat + 2
    last_block = max(i for i, entry in enumerate(log) if entry[0] == "dispense" and entry[2][0] == BLOCK)
    assert last_block < heat                                  # every addition and the mix happen before heating
    # the tip is released before heating, and nothing touches the plate or paper until the heater is off
    assert any(entry[0] in ("drop_tip", "return_tip") for entry in log[last_block:heat])
    assert all(entry[2][0] not in (PLATE, PAPER) for entry in log[:off] if entry[0] in ("aspirate", "dispense"))


def test_v20_without_synthesis_moves_exactly_like_v19(v19, v20):
    gui_default = load_config(DEFAULT_CONFIG)
    assert run_protocol(v20, gui_default).log == run_protocol(v19, gui_default).log


def test_synthesis_fresh_tip_per_addition_even_under_single_tip(config):
    plan = build_plan(synthesis_then_print(config))
    groups = [tip.group for tip in plan.tips]
    assert groups == ["synthesis:1:water", "synthesis:2:gold_precursor", "synthesis:3:reducing_agent", "run"]


BAD = {
    "too_hot": (lambda c: synthesis_only(c)["synthesis"].update(temperature_c=120.0), "synthesis.temperature"),
    "not_a_tube": (lambda c: synthesis_only(c)["synthesis"].update(vessel="E1"), "synthesis.vessel"),
    "overfilled": (lambda c: synthesis_only(c)["synthesis"]["additions"].append(
        {"material": "water", "volume_ul": 500.0}), "synthesis.capacity"),
    "below_p20": (lambda c: synthesis_only(c)["synthesis"]["additions"].append(
        {"material": "water", "volume_ul": 0.5}), "synthesis.volume"),
    "no_time": (lambda c: synthesis_only(c)["synthesis"].update(duration_min=0), "synthesis.duration"),
    "product_without_synthesis": (lambda c: c["dilution"].update(stock="synthesis"), "dilution.stock"),
    "unknown_stock": (lambda c: c["dilution"].update(stock="gold_dust"), "dilution.stock"),
    "drains_the_product": (lambda c: synthesis_then_print(c)["synthesis"].update(
        additions=[{"material": "gold_precursor", "volume_ul": 150.0}]), "dilution.stock_volume"),
    "heater_on_the_plate": (lambda c: synthesis_only(c)["deck"]["heater"].update(slot=4), "synthesis.heater_collision"),
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_validator_and_preflight_refuse_the_same_bad_plans(v20, config, case):
    change, code = BAD[case]
    change(config)
    report = validate(config)
    assert code in {issue.code for issue in report.errors}, report.error_messages()
    with pytest.raises(RuntimeError, match="PRE-FLIGHT VALIDATION FAILED"):
        run_protocol(v20, config)


def test_dry_run_checks_synthesis_and_moves_nothing(v20, config):
    log = run_protocol(v20, synthesis_then_print(config), dry_run=True).log
    assert log == []


@pytest.mark.parametrize("field,value,code", [
    ("volume_ul", 25, "mixing.volume"),
    ("volume_ul", 0, "mixing.volume"),
    ("volume_ul", float("nan"), "mixing.volume"),
    ("volume_ul", "invalid", "mixing.values"),
    ("reps", 0, "mixing.reps"),
    ("reps", -1, "mixing.reps"),
    ("reps", "invalid", "mixing.values"),
])
def test_synthesis_only_rejects_invalid_mixing_before_motion(v20, config, field, value, code):
    synthesis_only(config)["mixing"][field] = value
    assert code in {issue.code for issue in validate(config).errors}
    with pytest.raises(RuntimeError, match="PRE-FLIGHT VALIDATION FAILED"):
        run_protocol(v20, config)


def test_synthesis_mixing_can_be_disabled(v20, config):
    synthesis_only(config)["mixing"].update(enabled=False, volume_ul=25, reps=0)
    assert validate(config).ok
    log = run_protocol(v20, config).log
    assert ("set_temperature", 50.0) in log


@pytest.mark.parametrize("section,field,value,code", [
    ("liquid_handling", "air_gap_ul", 20, "liquid_handling.air_gap"),
    ("liquid_handling", "air_gap_ul", -1, "liquid_handling.air_gap"),
    ("liquid_handling", "air_gap_ul", float("nan"), "liquid_handling.air_gap"),
    ("liquid_handling", "air_gap_ul", "invalid", "liquid_handling.air_gap"),
    ("dilution", "max_transfer_ul", 0, "dilution.max_transfer"),
    ("dilution", "max_transfer_ul", 0.5, "dilution.max_transfer"),
    ("dilution", "max_transfer_ul", 25, "dilution.max_transfer"),
    ("dilution", "max_transfer_ul", float("nan"), "dilution.max_transfer"),
])
def test_synthesis_only_refuses_invalid_transfer_limits_before_splitting(v20, config, section, field, value, code):
    synthesis_only(config)[section][field] = value
    assert code in {issue.code for issue in validate(config).errors}
    with pytest.raises(RuntimeError, match="PRE-FLIGHT VALIDATION FAILED"):
        run_protocol(v20, config)


@pytest.mark.parametrize("volume", [float("inf"), float("nan")])
def test_synthesis_refuses_nonfinite_additions(v20, config, volume):
    synthesis_only(config)["synthesis"]["additions"][0]["volume_ul"] = volume
    assert "synthesis.volume" in {issue.code for issue in validate(config).errors}
    with pytest.raises(RuntimeError, match="PRE-FLIGHT VALIDATION FAILED"):
        run_protocol(v20, config)
    with pytest.raises(synthesis.SynthesisError, match="finite"):
        synthesis.normalize_synthesis(config["synthesis"], config)


def test_agent_values_are_normalized_without_guessing(config):
    written = {"vessel": "tube b2", "temperature_c": "50 °C", "duration_min": "1 h",
               "additions": [{"material": "Water", "volume_ul": "200 µL"},
                             {"material": "gold precursor (HAuCl4)", "volume_ul": 250},
                             {"material": "reducing_agent", "volume_ul": 50.0}]}
    assert synthesis.normalize_synthesis(written, config) == {
        "enabled": True, "vessel": "B2", "temperature_c": 50.0, "duration_min": 60.0,
        "additions": [{"material": "water", "volume_ul": 200.0}, {"material": "gold_precursor", "volume_ul": 250.0},
                      {"material": "reducing_agent", "volume_ul": 50.0}]}
    assert synthesis.normalize_stock("Gold nanoparticle stock", config) == "nanoparticles"
    assert synthesis.normalize_stock("synthesized product", config) == "synthesis"
    assert synthesis.normalize_stock(None, config) is None
    with pytest.raises(synthesis.SynthesisError, match="not a liquid"):
        synthesis.normalize_synthesis({**written, "additions": [{"material": "silver", "volume_ul": 10}]}, config)
    with pytest.raises(synthesis.SynthesisError, match="diluent"):
        synthesis.normalize_stock("water", config)
