"""V4 compiler reuse with explicit batches and state-dependent stock/tip bindings."""
from __future__ import annotations
import copy
import json
from pydantic import BaseModel, Field, ConfigDict
from ..component_ablation.v4_workflow import V4ScientificPlan, AmbientBatch, Reaction, compile_v4_plan, apply_v4_plan_dict


class V5AmbientBatch(AmbientBatch):
    reactions: list[Reaction] = Field(min_length=1, max_length=12)


class V5BatchPlan(V4ScientificPlan):
    synthesis_batch: V5AmbientBatch


class ScientificPlan(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    batches: list[V5BatchPlan] = Field(min_length=1, max_length=4)


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: str
    summary: str
    infeasibility_code: str | None = None
    proposed_plan: ScientificPlan | None = None


def parse_plan(text, schema=True):
    if schema:
        return ScientificPlan.model_validate_json(text).model_dump()
    import yaml
    value = yaml.safe_load(text)
    if isinstance(value, dict):
        if 'synthesis_batch' in value:
            value = {'batches': [value]}
        return value
    from ..component_ablation.v4_workflow import read_v4_text_plan
    return dict(batches=[read_v4_text_plan(text, {})])


def compile_batch(plan, base, state=None):
    cfg = copy.deepcopy(base)
    if state:
        cfg['materials'] = copy.deepcopy(state['lab']['materials'])
        from ..component_ablation.v3_workflow import TIP_ORDER
        used = state['assets']['tip_rack']['occupied']
        tip = next((t for t in TIP_ORDER if t not in used), None)
        if tip is None:
            raise ValueError('No unused tips remain on the current virtual rack.')
        cfg['tips']['start_tip'] = tip
    cfg['simulation_only'] = True
    return compile_v4_plan(apply_v4_plan_dict(plan, cfg))


def source_draws(config):
    draws = {key: 0.0 for key in config['materials']}
    wf = config['v4_workflow']
    for reaction in wf['synthesis_batch']['reactions']:
        for step in reaction['steps']:
            if step['kind'] == 'add':
                draws[step['material']] += step['volume_ul']
    for item in wf['dilutions']:
        draws['water'] += item['water_ul']
        if item['stock'] in draws:
            draws[item['stock']] += item['stock_ul']
    return {k: v for k, v in draws.items() if v}


def counts(configs):
    reactions = wells = positions = operations = tips = 0
    for config in configs:
        compiled = compile_v4_plan(config)
        wf = config['v4_workflow']
        reactions += len(wf['synthesis_batch']['reactions'])
        wells += len(wf['dilutions'])
        positions += len({p for job in wf['print_jobs'] for p in job['positions']})
        operations += len(compiled.plan.operations) if compiled.plan else 0
        tips += compiled.plan.tips_needed if compiled.plan else 0
    return dict(reactions=reactions, prepared_wells=wells, printed_positions=positions,
                robotic_operations=operations, tips=tips, batches=len(configs))


def stock_preparation_source(base, source, vial, stock_ul, water_ul, tips):
    """Small simulation-only prelude; stock aliases are registered only after success."""
    setup = dict(rack=base['deck']['tuberack'], tiprack=base['deck']['tiprack'], pipette=base['pipette'],
                 source=source, water=base['materials']['water'], vial=vial, stock_ul=stock_ul, water_ul=water_ul, tips=tips)
    return '''from opentrons import protocol_api
metadata = {'apiLevel': '2.15'}
SETUP = '''+repr(setup)+'''
def run(ctx):
    if not ctx.is_simulating():
        raise RuntimeError('V5 working stock preparation is simulation-only')
    def load(spec):
        return ctx.load_labware(spec['load_name'], str(spec['slot']), **{k:spec[k] for k in ('namespace','version') if k in spec})
    rack = load(SETUP['rack'])
    tips = load(SETUP['tiprack'])
    pip = ctx.load_instrument(SETUP['pipette']['name'], SETUP['pipette']['mount'], tip_racks=[tips])
    dst = rack[SETUP['vial']]
    for mat, amount, tip in [(SETUP['water'], SETUP['water_ul'], SETUP['tips'][0]), (SETUP['source'], SETUP['stock_ul'], SETUP['tips'][1])]:
        pip.pick_up_tip(tips[tip])
        import math
        n = max(1, math.ceil(amount/20))
        for _ in range(n):
            pip.aspirate(amount/n, rack[mat['vial']].bottom(mat['aspirate_height_mm']))
            pip.dispense(amount/n, dst.top())
        if mat is SETUP['source']:
            pip.mix(5, 15, dst.bottom(4))
        pip.drop_tip()
    ctx.comment('=== AI Agent Dilution -> Paper Print Demo Completed ===')
'''
