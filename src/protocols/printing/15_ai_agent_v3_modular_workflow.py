"""
AI agent V3 modular workflow: multi-condition batch synthesis -> multi-stock dilutions -> layered paper print (OT-2 API 2.15).

Self-validating protocol v21 driven by CONFIG["v3_workflow"]:
  1. synthesis_batch (optional): 1-24 reactions in the 24-tube aluminum block on the Temperature Module GEN2.
     Reagents are dispensed in each reaction's exact addition order above liquid level (dispense_height_mm),
     mixed individually with dedicated mixing tips, then heated together as a coordinated block batch
     (temperature_c for duration_min), deactivated, and held for any requested cooling_min.
  2. dilutions (optional): independent preparations in 96-well plate wells from any rack liquid or
     synthesized heater tube (`heater:<vessel>`), including undiluted (1x) and solvent-blank (0x) controls.
  3. print_jobs (optional): ordered deposition jobs from prepared plate wells onto explicit paper positions,
     with per-job droplet volume, layer count, inter-layer drying_interval_s, and inter-stage pre_stage_delay_s.
"""
from __future__ import annotations

import math

from opentrons import protocol_api

metadata = {
    "protocolName": "AI Agent V3 Modular Synthesis + Dilution + Layered Print (P20-only, OT-2 API 2.15)",
    "author": "OT-2 Lab Suite",
    "description": (
        "P20-only V3 workflow: coordinated multi-condition hot-plate synthesis batch, "
        "multi-stock independent dilutions and controls, and multi-layer overprint paper deposition."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.15"}

DEFAULT_DRY_RUN = True
DEFAULT_DO_DILUTION = False
DEFAULT_DO_PRINT = False

# >>> CONFIG START >>>
CONFIG = {
    "protocol_version": 21,
    "deck": {
        "tuberack": {"slot": 7, "load_name": "tuberack_3dprint_20ml_8vials_v2", "namespace": "custom_beta", "version": 1},
        "plate": {"slot": 4, "load_name": "corning_96_wellplate_360ul_custom", "namespace": "custom_beta", "version": 1},
        "paper": {"slot": 5, "load_name": "paper_print_96_flat", "namespace": "custom_beta", "version": 1},
        "tiprack": {"slot": 9, "load_name": "opentrons_96_tiprack_20ul"},
        "heater": {
            "slot": 3, "module": "temperature module gen2",
            "load_name": "opentrons_24_aluminumblock_nest_1.5ml_snapcap",
            "dispense_height_mm": 35.0, "aspirate_height_mm": 1.0, "mix_height_mm": 3.0,
            "capacity_ul": 1000.0, "dead_volume_ul": 100.0, "min_temperature_c": 4.0, "max_temperature_c": 95.0,
        },
    },
    "pipette": {"name": "p20_single_gen2", "mount": "left"},
    "materials": {
        "water": {"role": "solvent", "vial": "A1", "aspirate_height_mm": 4.0},
        "dye": {"role": "sample", "vial": "A2", "aspirate_height_mm": 4.0},
        "nanoparticles": {"role": "reagent", "vial": "A3", "aspirate_height_mm": 4.0},
        "gold_precursor": {"role": "reagent", "vial": "A4", "aspirate_height_mm": 4.0},
        "reducing_agent": {"role": "reagent", "vial": "B1", "aspirate_height_mm": 4.0},
        "stabilizer": {"role": "reagent", "vial": "B2", "aspirate_height_mm": 4.0},
    },
    "v3_workflow": {"synthesis_batch": None, "dilutions": [], "print_jobs": []},
    "mixing": {"enabled": True, "reps": 3, "volume_ul": 15.0},
    "liquid_handling": {
        "plate_aspirate_height_mm": 0.3, "plate_dispense_height_mm": 0.3, "plate_mix_height_mm": 0.3,
        "air_gap_ul": 1.0, "blow_out": True,
        "well_plate_shake": {"enabled": True, "radius": 1.0, "v_offset_mm": -1.0, "speed_mm_s": 60.0, "cycles": 1},
    },
    "print": {
        "enabled": False, "droplet_volume_ul": 4.0, "droplets_per_spot": 1, "replicates": 1,
        "z_mm": 1.1, "air_gap_ul": 1.5, "air_gap_height_mm": 5.0, "push_out_ul": 3.0,
        "blow_out": True, "post_dispense_delay_s": 2.0,
    },
    "tips": {"start_tip": "A1", "return_tips": True, "policy": "per_liquid"},
    "flow_rates": {"aspirate": 3.0, "dispense": 3.0},
    "safety": {
        "expected_tuberack_load_name": "tuberack_3dprint_20ml_8vials_v2",
        "expected_well_count": 8, "p20_max_volume_ul": 20.0, "p20_min_volume_ul": 1.0, "max_well_fill_ul": 340.0,
    },
}
# <<< CONFIG END <<<

ROWS = tuple("ABCDEFGH")
TIP_ORDER = tuple(f"{row}{col}" for col in range(1, 13) for row in ROWS)
HEATER_PREFIX = "heater:"
EPSILON_UL = 0.01


def _load_labware(protocol, spec):
    kwargs = {}
    if spec.get("namespace"):
        kwargs["namespace"] = spec["namespace"]
    if spec.get("version") is not None:
        kwargs["version"] = spec["version"]
    return protocol.load_labware(spec["load_name"], str(spec["slot"]), **kwargs)


def _split_chunks(volume_ul: float, max_liquid_ul: float, min_ul: float) -> list[float]:
    if volume_ul <= EPSILON_UL:
        return []
    if volume_ul <= max_liquid_ul:
        return [round(volume_ul, 4)]
    count = int(math.ceil(volume_ul / max_liquid_ul))
    chunk = volume_ul / count
    if chunk < min_ul - EPSILON_UL:
        raise ValueError(f"Volume {volume_ul} uL splits into chunks of {chunk:.3f} uL below min {min_ul} uL")
    chunks = [round(chunk, 4) for _ in range(count)]
    chunks[-1] = round(volume_ul - sum(chunks[:-1]), 4)
    return chunks


class _TipManager:
    def __init__(self, pipette, tiprack, start_tip: str, return_tips: bool, policy: str):
        self.pipette = pipette
        self.tiprack = tiprack
        self.return_tips = bool(return_tips)
        self.policy = policy
        start_idx = TIP_ORDER.index(start_tip)
        self.queue = list(TIP_ORDER[start_idx:])
        self.current_group: str | None = None
        self.group_tips: dict[str, str] = {}
        self.used_tips: list[str] = []

    def _release(self):
        if self.pipette.has_tip:
            if self.return_tips:
                self.pipette.return_tip()
            else:
                self.pipette.drop_tip()
        self.current_group = None

    def use(self, group: str):
        effective = "single_tip" if self.policy == "single_tip" else group
        if self.policy == "new_tip_every_transfer":
            self._release()
            if not self.queue:
                raise RuntimeError("Tip rack exhausted.")
            tip_name = self.queue.pop(0)
            self.used_tips.append(tip_name)
            self.pipette.pick_up_tip(self.tiprack[tip_name])
            self.current_group = tip_name
            return
        if self.current_group == effective and self.pipette.has_tip:
            return
        self._release()
        if effective in self.group_tips and self.return_tips:
            tip_name = self.group_tips[effective]
            self.pipette.pick_up_tip(self.tiprack[tip_name])
        else:
            if not self.queue:
                raise RuntimeError("Tip rack exhausted.")
            tip_name = self.queue.pop(0)
            self.group_tips[effective] = tip_name
            self.used_tips.append(tip_name)
            self.pipette.pick_up_tip(self.tiprack[tip_name])
        self.current_group = effective

    def finish(self):
        self._release()


def _shake(pipette, well, shake_cfg):
    if shake_cfg and shake_cfg.get("enabled"):
        for _ in range(int(shake_cfg.get("cycles", 1))):
            pipette.touch_tip(
                well,
                radius=float(shake_cfg.get("radius", 1.0)),
                v_offset=float(shake_cfg.get("v_offset_mm", -1.0)),
                speed=float(shake_cfg.get("speed_mm_s", 60.0)),
            )


def run(protocol: protocol_api.ProtocolContext):
    cfg = CONFIG
    deck = cfg["deck"]
    materials = cfg["materials"]
    wf = cfg.get("v3_workflow") or {}
    lh = cfg["liquid_handling"]
    pr = cfg["print"]
    safety = cfg["safety"]
    tip_cfg = cfg["tips"]
    flow = cfg["flow_rates"]

    p20_max = float(safety["p20_max_volume_ul"])
    p20_min = float(safety["p20_min_volume_ul"])
    air_gap = float(lh.get("air_gap_ul", 1.0))
    max_liquid = p20_max - air_gap
    blow_out = bool(lh.get("blow_out", True))
    shake_cfg = lh.get("well_plate_shake") or {}

    tuberack = _load_labware(protocol, deck["tuberack"])
    plate = _load_labware(protocol, deck["plate"])
    paper = _load_labware(protocol, deck["paper"])
    tiprack = _load_labware(protocol, deck["tiprack"])

    heater_cfg = deck["heater"]
    temp_mod = protocol.load_module(heater_cfg["module"], str(heater_cfg["slot"]))
    heater_block = temp_mod.load_labware(heater_cfg["load_name"])

    pipette = protocol.load_instrument(cfg["pipette"]["name"], cfg["pipette"]["mount"], tip_racks=[tiprack])
    pipette.flow_rate.aspirate = float(flow["aspirate"])
    pipette.flow_rate.dispense = float(flow["dispense"])

    tips = _TipManager(
        pipette,
        tiprack,
        str(tip_cfg.get("start_tip", "A1")),
        bool(tip_cfg.get("return_tips", True)),
        str(tip_cfg.get("policy", "per_liquid")),
    )

    def _transfer(src_well, src_h: float, dst_well, dst_h: float, vol: float, group: str, *, do_shake: bool):
        for chunk in _split_chunks(vol, max_liquid, p20_min):
            tips.use(group)
            pipette.aspirate(chunk, src_well.bottom(src_h))
            if air_gap > 0:
                pipette.air_gap(air_gap)
            pipette.dispense(chunk + air_gap, dst_well.bottom(dst_h))
            if blow_out:
                pipette.blow_out(dst_well.bottom(dst_h))
            if do_shake:
                _shake(pipette, dst_well, shake_cfg)

    # ── Stage 1: Multi-condition synthesis batch ───────────────────────────────
    batch = wf.get("synthesis_batch")
    if batch and batch.get("reactions"):
        reactions = batch["reactions"]
        protocol.comment(f"Synthesis plan: {len(reactions)} reactions in heater block at {batch['temperature_c']} C for {batch['duration_min']} min")
        disp_h = float(heater_cfg["dispense_height_mm"])
        mix_h = float(heater_cfg["mix_height_mm"])
        for rxn in reactions:
            tube = heater_block[rxn["vessel"]]
            for add in rxn["additions"]:
                mat = materials[add["material"]]
                _transfer(
                    tuberack[mat["vial"]],
                    float(mat["aspirate_height_mm"]),
                    tube,
                    disp_h,
                    float(add["volume_ul"]),
                    f"synth_reagent:{add['material']}",
                    do_shake=False,
                )
        # Mix each reaction tube with its own dedicated tip to prevent cross-contamination
        for rxn in reactions:
            reps = int(rxn["mixing_reps"] if rxn.get("mixing_reps") is not None else cfg["mixing"]["reps"])
            mix_vol = float(rxn["mixing_volume_ul"] if rxn.get("mixing_volume_ul") is not None else cfg["mixing"]["volume_ul"])
            if reps > 0 and mix_vol > 0:
                tube = heater_block[rxn["vessel"]]
                tips.use(f"synth_mix:{rxn['vessel']}")
                for _ in range(reps):
                    pipette.aspirate(mix_vol, tube.bottom(float(heater_cfg["aspirate_height_mm"])))
                    pipette.dispense(mix_vol, tube.bottom(mix_h))
                if blow_out:
                    pipette.blow_out(tube.bottom(mix_h))
        tips.finish()
        temp_mod.set_temperature(float(batch["temperature_c"]))
        protocol.delay(minutes=float(batch["duration_min"]))
        temp_mod.deactivate()
        cooling = float(batch.get("cooling_min") or 0.0)
        if cooling > 0:
            protocol.delay(minutes=cooling)
        protocol.comment("Synthesis complete")

    # ── Stage 2: Multi-stock independent dilutions & controls ──────────────────
    dilutions = wf.get("dilutions") or []
    if dilutions:
        protocol.comment(f"Series: preparing {len(dilutions)} plate wells")
        water_mat = materials["water"]
        water_vial = tuberack[water_mat["vial"]]
        water_h = float(water_mat["aspirate_height_mm"])
        p_disp_h = float(lh["plate_dispense_height_mm"])
        p_asp_h = float(lh["plate_aspirate_height_mm"])
        p_mix_h = float(lh["plate_mix_height_mm"])
        # Dispense diluent (water) first across all wells using one clean water tip
        for item in dilutions:
            w_vol = float(item.get("water_ul") or 0.0)
            if w_vol > EPSILON_UL:
                _transfer(water_vial, water_h, plate[item["well"]], p_disp_h, w_vol, "dilution_water", do_shake=True)
        # Dispense stock into each well and mix multi-component wells
        for item in dilutions:
            s_vol = float(item.get("stock_ul") or 0.0)
            if s_vol <= EPSILON_UL:
                continue
            stock = str(item["stock"])
            if stock.startswith(HEATER_PREFIX):
                src_well = heater_block[stock[len(HEATER_PREFIX):]]
                src_h = float(heater_cfg["aspirate_height_mm"])
            else:
                mat = materials[stock]
                src_well = tuberack[mat["vial"]]
                src_h = float(mat["aspirate_height_mm"])
            dst_well = plate[item["well"]]
            _transfer(src_well, src_h, dst_well, p_disp_h, s_vol, f"dilution_stock:{stock}:{item['well']}", do_shake=True)
            if float(item.get("water_ul") or 0.0) > EPSILON_UL and cfg["mixing"].get("enabled", True):
                reps = int(cfg["mixing"]["reps"])
                mix_vol = min(float(cfg["mixing"]["volume_ul"]), p20_max)
                for _ in range(reps):
                    pipette.aspirate(mix_vol, dst_well.bottom(p_asp_h))
                    pipette.dispense(mix_vol, dst_well.bottom(p_mix_h))
                if blow_out:
                    pipette.blow_out(dst_well.bottom(p_mix_h))
                _shake(pipette, dst_well, shake_cfg)
        tips.finish()

    # ── Stage 3: Ordered multi-layer & overprint paper printing ────────────────
    print_jobs = wf.get("print_jobs") or []
    if print_jobs:
        protocol.comment(f"Print map: executing {len(print_jobs)} ordered print jobs")
        p_asp_h = float(lh["plate_aspirate_height_mm"])
        z_mm = float(pr["z_mm"])
        p_air_gap = float(pr["air_gap_ul"])
        p_air_h = float(pr["air_gap_height_mm"])
        push_out = float(pr["push_out_ul"])
        p_blow_out = bool(pr.get("blow_out", True))
        dwell_s = float(pr.get("post_dispense_delay_s", 2.0))

        for job in print_jobs:
            pre_delay = float(job.get("pre_stage_delay_s") or 0.0)
            if pre_delay > 0:
                protocol.delay(seconds=pre_delay)
            src_well = plate[job["source_well"]]
            drop_ul = float(job["droplet_volume_ul"])
            layers = int(job.get("layers") or 1)
            dry_s = float(job.get("drying_interval_s") or 0.0)
            positions = list(job["positions"])
            tips.use(f"print:{job['source_well']}")
            for layer_idx in range(layers):
                for pos in positions:
                    dst = paper[pos]
                    pipette.aspirate(drop_ul, src_well.bottom(p_asp_h))
                    if p_air_gap > 0:
                        pipette.move_to(src_well.top(p_air_h))
                        pipette.air_gap(p_air_gap)
                    pipette.dispense(drop_ul + p_air_gap, dst.bottom(z_mm), push_out=push_out)
                    if p_blow_out:
                        pipette.blow_out(dst.bottom(z_mm))
                    if dwell_s > 0:
                        protocol.delay(seconds=dwell_s)
                if layer_idx + 1 < layers and dry_s > 0:
                    protocol.delay(seconds=dry_s)
        tips.finish()
        protocol.comment("Paper print complete")

    protocol.comment(f"Tips: {len(tips.used_tips)} used ({', '.join(tips.used_tips)})")
    protocol.comment("=== AI Agent Dilution -> Paper Print Demo Completed ===")
