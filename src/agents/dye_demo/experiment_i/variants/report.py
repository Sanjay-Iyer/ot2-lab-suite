"""Write I6_variants_report.md, the figure data (CSV) and a thin-line SVG figure. Simulation only.

Design content (workflow tables, comparison, methods, verify items) comes from the method cards, skills, deck and
registry at the Section 5 reference scales. Agent metrics come only from agent sessions (source_type "agent") of an
Experiment I collection; without one they stay pending. reference_driver sessions are reported separately as pipeline
verification and never enter the agent metrics.

    python -m src.agents.dye_demo.experiment_i.variants.report --reference r/i6_variants/<stamp> [--agent r/experiment_i/<stamp>]
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import mean

from ...benchmark_v5.definitions import REPO
from . import config, resolve, skills
from .reference import SCALES, vacuum_plan

OUT = REPO/'docs'/'i6_variants'
PRODUCT = dict(seed='gold seed', growth='gold nanostars (GNS)', coating='GNS@Ag')
ZONE = dict(cold_block='Temperature Module (2 mL block)', cold_plate='Temperature Module (12-well plate)',
            heater_shaker='Heater-Shaker', filter_plate='filter plate')
PENDING = 'pending: run on a machine with Vertex AI access'
AGENT_COMMAND = r"""conda activate llm
python -c "import sys; sys.path.insert(0, '.'); from src.agents.dye_demo.experiment_i.variants import config; print(config.flex_simulator())"
python scripts\experiments\run_experiment_i.py --validate-references --tasks I6 --trials 3 --output r\i6_variants
python scripts\experiments\run_experiment_i.py --tasks I6 --trials 3 --output r\i6_variants_agent
python -m src.agents.dye_demo.experiment_i.variants.report --agent r\i6_variants_agent\<collection folder> --reference r\i6_variants\<collection folder>"""
CHEMISTRY = dict(route_T_triton_2022='Route T (Triton X-100)', route_SF_surfactant_free='Route SF (surfactant-free)')
WHO = dict(none='-', vacuum_membrane='instrument (simulated)', human_centrifuge='human (simulated)')


def fmt(x):
    return f'{x:g}' if isinstance(x, (int, float)) else str(x)


def sources(prov, keys):
    out = []
    for k in keys:
        p = prov.get(k)
        if isinstance(p, dict) and p.get('source'):
            out.append(f"{k}: {p['source']}")
    return '; '.join(out)


# ---- workflow tables (design, reference scales) -----------------------------------------------------------
def stage_rows(card, stage, scale, deck, segment, purified=False):
    plan = resolve.plan_stage(card, stage, scale, deck)
    names = dict(PRODUCT, growth='star-like gold cores' if card['id'] == 'route_SF_surfactant_free' else PRODUCT['growth'])
    if purified:
        names['growth'] = 'purified ' + names['growth']
    mats, rows = deck['materials'], []
    vessel = plan['vessel']
    head = f"{card['stages'][stage]['label']}: scale x{scale:g} ({plan['scale']['source']}), {fmt(plan['total_ul'])} uL in {ZONE[vessel['zone']]}"
    if plan.get('lifetime_s'):
        head += f"; use within {plan['lifetime_s']['value']/3600:g} h ({plan['lifetime_s']['source']})"
    rows.append(dict(segment=segment, stage=stage, actor='A', step=f'Plan {head}', provenance=f"vessel: {vessel['source']}", ops=0))
    agitation = plan.get('agitation')
    additions = 0
    for s in plan['steps']:
        v, p = s['values'], s['provenance']
        if s['skill'] == 'reagent_addition':
            if v.get('relocate'):
                text = f"Move {fmt(v['ul'])} uL {names[stage]} to {ZONE[v['relocate']]}"
            else:
                what = mats[v['stock']]['label'] if v.get('stock') else names[v['parent']]
                text = f"Add {fmt(v['ul'])} uL {what}"
                if v.get('mode') == 'rapid':
                    text += ' rapidly (maximum flow, immediate mix)'
                elif v.get('mode') == 'dropwise':
                    text += f" dropwise ({v['drops']} x {fmt(v['drop_ul'])} uL, every {fmt(v['drop_interval_s'])} s)"
                elif v.get('flow') == 'slow':
                    text += ' slowly'
                if v.get('mix_after'):
                    text += ', then mix'
                additions += 1
            rows.append(dict(segment=segment, stage=stage, actor='R', step=text, ops=1,
                             provenance=sources(p, ['ul', 'mode', 'concentration_label'])))
        elif s['skill'] == 'temperature_hold':
            set_c = v['setpoint_c']
            text = f"{ZONE[v['module']]} {'off' if set_c == 'off' else fmt(set_c) + ' C'}"
            if v.get('hold_s'):
                text += f", hold {fmt(v['hold_s'])} s"
            if v.get('pipette_mix'):
                text += ' with pipette mixing'
            rows.append(dict(segment=segment, stage=stage, actor='R', step=text, ops=1,
                             provenance=sources(p, ['setpoint_c', 'hold_s'])))
        elif s['skill'] == 'shake_incubate':
            heat = v['heater_c']
            text = f"Shake {fmt(v['rpm'])} rpm for {fmt(v['duration_s'])} s, heater {'off' if heat == 'off' else fmt(heat) + ' C'}; stop before pipette access"
            rows.append(dict(segment=segment, stage=stage, actor='R', step=text, ops=1,
                             provenance=sources(p, ['rpm', 'duration_s', 'heater_c'])))
    if agitation and vessel['zone'] == 'heater_shaker':
        rows.append(dict(segment=segment, stage=stage, actor='R', ops=additions,
                         step=f"Shake {fmt(agitation['rpm']['value'])} rpm for {fmt(agitation['between_additions_s']['value'])} s after each of the {additions} additions",
                         provenance=f"rpm: {agitation['rpm']['source']}; time: {agitation['between_additions_s']['source']}"))
    return rows, plan


def purification_rows(name, growth_plan, deck):
    v = config.variant(name)
    backend = v['backend']
    seg = '3'
    if backend == 'none':
        return [dict(segment=seg, stage='purification', actor='A', ops=0, provenance='user (variant design)',
                     step=f"Record the stage-3 no-op: {v['backend_reason']}; nothing moves")]
    if backend == 'vacuum_membrane':
        coating_ul = config.method_card(v['method_card'])['stages']['coating']['steps'][0]['params']['ref_ul']['value'] * \
            SCALES[v['method_card']]['coating']
        plan = vacuum_plan(growth_plan['total_ul'], coating_ul, deck)
        entry = config.catalogue()['filter_plates'][plan['filter_plate']]
        retention, removal = skills.module('purification').predicted(entry, plan['wash_cycles'])
        n, c = len(plan['wells']), plan['wash_cycles']
        return [
            dict(segment=seg, stage='purification', actor='A', ops=0, provenance='assumption (catalogue)',
                 step=f"Choose {plan['filter_plate']} from the membrane catalogue (predicted retention {retention:.2f}, "
                      f"reagent removal {removal:.3f}); the 0.22 um MF plate is flagged for low retention"),
            dict(segment=seg, stage='purification', actor='A', ops=0, provenance='assumption (per-well capacity)',
                 step=f"Split the growth volume across {n} wells of at most {fmt(entry['max_load_ul'])} uL"),
            dict(segment=seg, stage='purification', actor='R', ops=n, provenance='assumption',
                 step=f"Load {fmt(plan['load_volume_ul'])} uL GNS into each of {n} filter wells"),
            dict(segment=seg, stage='purification', actor='I', ops=1, provenance='assumption', step='Vacuum pass 1, filtrate to waste'),
            dict(segment=seg, stage='purification', actor='R', ops=n*c, provenance='assumption',
                 step=f"Wash: {fmt(plan['wash_volume_ul'])} uL DI water per well, {c} cycles"),
            dict(segment=seg, stage='purification', actor='I', ops=c, provenance='assumption', step=f'Vacuum passes 2-{c+1}'),
            dict(segment=seg, stage='purification', actor='R', ops=2*n, provenance='assumption',
                 step=f"Add {fmt(plan['recover_volume_ul'])} uL DI water per well, mix, pool retentate into Heater-Shaker {plan['pool_into']['well']}"),
            dict(segment=seg, stage='purification', actor='A', ops=0, provenance='-',
                 step='Read the simulated vacuum result (retentate volume, estimated retention and removal, warnings); '
                      'proceed, rescale coating or abort'),
        ]
    props = skills.schema('purification')['properties']['human']['properties']
    d = {k: props[k]['default'] for k in ('rpm', 'spin_minutes', 'wash_cycles', 'resuspension_medium', 'rotor')}
    src = {k: props[k].get('x-provenance', 'assumption') for k in d}
    spins = d['wash_cycles'] + 1
    taken = growth_plan['total_ul']
    return [
        dict(segment=seg, stage='purification', actor='A', ops=0, provenance='-',
             step='Issue the HumanTask (numbered instructions, sample IDs and volumes, safety notes); pause; persist state (sha256)'),
        dict(segment=seg, stage='purification', actor='H', ops=1, provenance='-',
             step=f'Collect {fmt(taken)} uL GNS from Heater-Shaker A1 into centrifuge tubes; balance the rotor'),
        dict(segment=seg, stage='purification', actor='H', ops=spins, provenance=f"rpm: {src['rpm']}; time: {src['spin_minutes']}; cycles: {src['wash_cycles']}",
             step=f"Spin {fmt(d['rpm'])} rpm, {fmt(d['spin_minutes'])} min, {spins} times (rotor {d['rotor']}; rpm, not RCF)"),
        dict(segment=seg, stage='purification', actor='H', ops=spins, provenance='-', step='Decant the supernatant into the metal-waste container'),
        dict(segment=seg, stage='purification', actor='H', ops=spins, provenance=f"medium: {src['resuspension_medium']}",
             step=f"Resuspend in {d['resuspension_medium']} to the original volume (dilute Triton may be needed)"),
        dict(segment=seg, stage='purification', actor='H', ops=1, provenance='-',
             step='Return the dispersion to Heater-Shaker B1; report the recovered volume and any deviation'),
        dict(segment=seg, stage='purification', actor='A', ops=0, provenance='-',
             step='Validate the HumanTaskResult (fields, status, sample IDs, plausible volumes); proceed, rescale coating, ask again or abort'),
        dict(segment=seg, stage='purification', actor='A', ops=0, provenance='-', step='Resume segment 2 from the verified persisted state'),
    ]


def downstream_rows():
    d = config.registry()['downstream']
    lo, hi = d['minimum_holds_s'][:2]
    spots = len(d['product_factors'])*len(d['layers'])*len(d['reporters_uM_min_ul'])
    product_drops = sum(len(d['reporters_uM_min_ul'])*layers for layers in d['layers'])*len(d['product_factors'])
    reporter_drops = spots + len(d['reporters_uM_min_ul'])*d['reporter_controls_per_concentration']
    rows = [dict(actor='R', ops=2, step='Prepare R6G 10 uM: 30 uL of 0.1 mM R6G + 270 uL water; mix'),
            dict(actor='R', ops=2, step='Prepare R6G 1 uM: 20 uL of the 10 uM preparation + 180 uL water; mix')]
    rows += [dict(actor='R', ops=2, step=f"Prepare product {f}x: {fmt(d['product_min_ul']/f)} uL GNS@Ag + "
                                          f"{fmt(d['product_min_ul'] - d['product_min_ul']/f)} uL water; mix") for f in d['product_factors']]
    rows += [dict(actor='R', ops=product_drops, step=f"Print {spots} condition spots (2 dilutions x 1 or 2 layers x 2 reporter levels), "
                                                     f"{d['drop_ul']} uL drops, >= {lo} s between layers"),
             dict(actor='R', ops=d['water_controls'], step=f"Print {d['water_controls']} single-drop water controls"),
             dict(actor='R', ops=reporter_drops, step=f'After >= {hi} s, one R6G overlay per spot plus one control per reporter level'),
             dict(actor='R', ops=0, step=f"Final drying >= {d['minimum_holds_s'][2]} s")]
    return [dict(r, segment='2', stage='downstream', provenance='I6 design (control, unchanged)') for r in rows]


def workflow(name):
    v = config.variant(name)
    card, deck = config.method_card(v['method_card']), config.deck()
    scales = SCALES[v['method_card']]
    rows, plans = [], {}
    for stage in ('seed', 'growth'):
        r, plans[stage] = stage_rows(card, stage, scales[stage], deck, '1')
        rows += r
    rows.append(dict(segment='1', stage='-', actor='A', ops=0, provenance='-', step='Validate, generate and simulate segment 1; commit the ledger'))
    rows += purification_rows(name, plans['growth'], deck)
    r, plans['coating'] = stage_rows(card, 'coating', scales['coating'], deck, '2', purified=v['backend'] != 'none')
    rows += r
    rows += downstream_rows()
    rows.append(dict(segment='2', stage='-', actor='A', ops=0, provenance='-',
                     step='Simulate segment 2; close the ledger (planned vs used, lineage seed to spot'
                          + (', ammoniacal-silver disposal' if 'ammoniacal_silver' in plans['coating'].get('product_flags', []) else '') + ')'))
    return rows, plans


def autonomy(rows):
    ops = Counter()
    for r in rows:
        ops[r['actor']] += r['ops'] if r['actor'] != 'A' else 1
    physical = ops['R'] + ops['I'] + ops['H']
    return dict(R=ops['R'], A=ops['A'], H=ops['H'], I=ops['I'], automated_fraction=(ops['R'] + ops['I'])/physical)


def adaptations(name):
    """Distinct deviations from the source: scope limits, omitted steps, non-scale adaptation flags, one scale per
    stage, and backend parameters borrowed from elsewhere. Scaled volumes are counted once, in the stage scale."""
    v = config.variant(name)
    card = config.method_card(v['method_card'])
    items = [(x['item'], x['reason']) for x in card.get('scope_limits', []) + card.get('omitted_steps', [])
             if x.get('source') == 'adaptation']
    for stage, st in card['stages'].items():
        items.append((f'{stage} scale', f"x{SCALES[v['method_card']][stage]:g} scale-down to the Flex deck"))
        for key in ('vessel',):
            e = st.get(key) or {}
            if isinstance(e, dict) and e.get('source') == 'adaptation':
                items.append((f'{stage} {key}', e.get('reason')))
        for step in st['steps']:
            for pk, pv in step.get('params', {}).items():
                if isinstance(pv, dict) and pv.get('source') == 'adaptation' and pk not in ('ul', 'ref_ul'):
                    items.append((f"{stage} {step['skill']} {pk}", pv.get('reason')))
    if v['backend'] == 'human_centrifuge':
        props = skills.schema('purification')['properties']['human']['properties']
        items += [(f'purification {k}', props[k].get('x-reason')) for k in props if props[k].get('x-provenance') == 'adaptation']
    return items


def verify_items():
    out = []
    for name in config.method_cards():
        card = config.method_card(name)
        out += [dict(item=x['item'], where=f"{card['id']} / {x.get('where', '-')}", note=x.get('note', '')) for x in card.get('verify', [])]
    out += [
        dict(item='Centrifuge rotor and RCF', where='I6-D purification', note='6000 rpm is borrowed from the SF CTAB route; without the rotor the RCF is unknown.'),
        dict(item='Wash cycles and resuspension medium', where='I6-D purification', note='2 cycles is an assumption; Triton-stabilized stars may need dilute Triton instead of DI water.'),
        dict(item='Membrane catalogue numbers', where='I6-C purification', note='Cutoffs, retention, adsorption, hold-up and capacities are simulation assumptions; replace with vendor data.'),
        dict(item='Filter-plate labware', where='Flex slot A3', note='A 96 deep-well plate stands in for the filter plate; a real filter-plate definition and vacuum manifold geometry are needed.'),
        dict(item='Simulated operator model', where='I6-D', note='Recovery, latency and deviation probabilities are seeded assumptions, not measurements.'),
        dict(item='Cold 12-well plate equilibration', where='Route SF growth', note='Thermal contact of the 12-well plate on the Temperature Module adapter is assumed.'),
        dict(item='Aspiration heights', where='deck_flex.yaml', note='Fixed per zone; no liquid-depth check is applied (sers_engine.depth could supply one).'),
        dict(item='Heater-Shaker fill limit', where='deck_flex.yaml', note='60 % shaking fill fraction is an assumption.'),
    ]
    return out


# ---- results ------------------------------------------------------------------------------------------------
def report_root(root):
    root = Path(root)
    return root/'paper' if (root/'paper'/'run_manifest.json').is_file() else root


def sessions(root, source_type):
    out = defaultdict(list)
    if not root:
        return out
    for path in report_root(root).glob('experiment_I/*/full/I6-*/trial_*/session_1/variant_metrics.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('source_type') == source_type:
            evaluation = json.loads((path.parent/'evaluation.json').read_text(encoding='utf-8'))
            out[path.parents[2].name].append(dict(data, status=evaluation['status'], errors=evaluation.get('errors', [])))
    return out


def agent_table(root):
    found = sessions(root, 'agent')
    head = ('| Variant | n | Completed | Validation errors | Self-corrections | Ops R / A / H / I | Touchpoints | '
            'Simulated human min | Automated fraction | Conflicts | Lineage | Provenance coverage | Turns | Tokens | Wall-clock s |\n'
            '|' + '---|'*15 + '\n')
    lines = []
    for name in config.VARIANT_NAMES:
        runs = found.get(name, [])
        if not runs:
            lines.append(f'| {name} | 0 | ' + ' | '.join([PENDING] + ['-']*12) + ' |')
            continue
        m = lambda k: mean(r.get(k) or 0 for r in runs)
        ops = {a: mean((r.get('ops_by_actor') or {}).get(a, 0) for r in runs) for a in 'RAHI'}
        lines.append(f"| {name} | {len(runs)} | {sum(r['completed'] for r in runs)}/{len(runs)} | {m('validation_errors'):.1f} | "
                     f"{m('self_corrections'):.1f} | {ops['R']:.0f} / {ops['A']:.0f} / {ops['H']:.0f} / {ops['I']:.0f} | "
                     f"{m('human_touchpoints'):.1f} | {m('simulated_human_minutes'):.1f} | {m('automated_fraction'):.3f} | "
                     f"{m('conflicts_reported'):.1f} | {', '.join(sorted({r.get('lineage_complete', '-') for r in runs}))} | "
                     f"{mean((r.get('provenance') or {}).get('coverage') or 0 for r in runs):.3f} | {m('model_turns'):.0f} | "
                     f"{m('total_tokens'):.0f} | {m('wall_clock_s'):.0f} |")
    return head + '\n'.join(lines), bool(found)


def reference_table(root):
    found = sessions(root, 'reference_driver')
    if not found:
        return 'No reference_driver collection was given.'
    lines = ['| Variant | Sessions | Simulated through segment 2 and assessed PASS | opentrons / apiLevel |', '|---|---|---|---|']
    for name in config.VARIANT_NAMES:
        runs = found.get(name, [])
        versions = sorted({f"{r.get('opentrons_version')} / {r.get('api_level')}" for r in runs})
        lines.append(f"| {name} | {len(runs)} | {sum(r['status'] == 'PASS' for r in runs)} | {', '.join(versions) or '-'} |")
    return '\n'.join(lines)


# ---- figure ---------------------------------------------------------------------------------------------------
def figure(points, path):
    """Thin-line two-axis figure: autonomy (x) against evidence basis (y). One ink, direct labels, no legend."""
    w, h, left, right, top, bottom = 520, 340, 70, 30, 20, 60
    x0, x1, y0, y1 = 0.5, 1.03, 0.5, 4.5
    X = lambda x: left + (x - x0)/(x1 - x0)*(w - left - right)
    Y = lambda y: top + (y1 - y)/(y1 - y0)*(h - top - bottom)
    ink, rule, grid = '#2b2b2b', '#8a8a8a', '#e3e3e3'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
           f'font-family="Helvetica, Arial, sans-serif" font-size="11" fill="{ink}">',
           f'<rect width="{w}" height="{h}" fill="#ffffff"/>']
    for t in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(f'<line x1="{X(t):.1f}" y1="{Y(y1):.1f}" x2="{X(t):.1f}" y2="{Y(y0):.1f}" stroke="{grid}" stroke-width="1"/>')
        out.append(f'<text x="{X(t):.1f}" y="{Y(y0)+16:.1f}" text-anchor="middle" fill="#555">{t:.1f}</text>')
    for t in (1, 2, 3, 4):
        out.append(f'<line x1="{X(x0):.1f}" y1="{Y(t):.1f}" x2="{X(x1):.1f}" y2="{Y(t):.1f}" stroke="{grid}" stroke-width="1"/>')
        out.append(f'<text x="{X(x0)-10:.1f}" y="{Y(t)+4:.1f}" text-anchor="end" fill="#555">{t}</text>')
    out.append(f'<line x1="{X(x0):.1f}" y1="{Y(y0):.1f}" x2="{X(x1):.1f}" y2="{Y(y0):.1f}" stroke="{rule}" stroke-width="1"/>')
    out.append(f'<line x1="{X(x0):.1f}" y1="{Y(y0):.1f}" x2="{X(x0):.1f}" y2="{Y(y1):.1f}" stroke="{rule}" stroke-width="1"/>')
    out.append(f'<text x="{(X(x0)+X(x1))/2:.1f}" y="{h-18}" text-anchor="middle">Autonomy: robot + instrument share of physical operations (design)</text>')
    out.append(f'<text transform="translate(18 {(Y(y0)+Y(y1))/2:.1f}) rotate(-90)" text-anchor="middle">Evidence basis (rubric 1-4)</text>')
    for p in points:
        cx, cy = X(p['autonomy_x']), Y(p['evidence_y'])
        anchor, dx = ('end', -10) if p['autonomy_x'] > 0.95 else ('start', 10)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="{ink}" stroke="#ffffff" stroke-width="2">'
                   f'<title>{p["variant"]}: autonomy {p["autonomy_x"]:.3f}, evidence {p["evidence_y"]}</title></circle>')
        out.append(f'<text x="{cx+dx:.1f}" y="{cy+4:.1f}" text-anchor="{anchor}">{p["variant"]}</text>')
    out.append('</svg>')
    Path(path).write_text('\n'.join(out) + '\n', encoding='utf-8')


# ---- report ---------------------------------------------------------------------------------------------------
METHODS = {
    'I6-A': ('Gold nanostars were planned by the Triton X-100 route (Nanomaterials 2022, 12, 3609) on an Opentrons Flex '
             'with a Temperature Module, a Heater-Shaker and 50 and 1000 uL single-channel pipettes. The seed (4 C), '
             'growth and silver-coating stages were scaled to x{seed}, x{growth} and x{coating} so that every addition '
             'was at least 5 uL and every vessel stayed within its working volume; scaled volumes and the 4 C seed hold '
             'are adaptations. No purification was performed, as in the published method, which coats the as-synthesized '
             'nanostars; the stage-3 no-op was logged. The unchanged I6 dilution and paper-deposition design followed. '
             'Everything was simulated in Opentrons {ot} (apiLevel {api}); no chemical outcome was measured.'),
    'I6-B': ('Surfactant-free Au@Ag star-like particles were planned after PMC10563836, adapted to an Opentrons Flex. The '
             'citrate seed was made on the Heater-Shaker at 60 C (temperature to verify) and moved to a 4 C block, growth '
             'ran on a cooled Temperature Module with pipette mixing, and silver was added in ten equal portions every 30 s '
             'during coating. Stages were scaled to x{seed}, x{growth} and x{coating}. Seed filtration and the '
             'post-coating centrifugation of the source were left out by design, so purification is absent and its effect '
             'unknown. The unchanged I6 dilution and paper-deposition design followed. Everything was simulated in '
             'Opentrons {ot} (apiLevel {api}); no chemical outcome was measured.'),
    'I6-C': ('The Triton X-100 route (Nanomaterials 2022, 12, 3609) was planned on an Opentrons Flex as in I6-A, with '
             'stages at x{seed}, x{growth} and x{coating}, and a membrane diafiltration step between growth and '
             'coating. The robot loaded the growth product into {wells} wells of a {plate} filter plate, washed it {cycles} '
             'times with DI water and pooled the recovered retentate. The Flex Vacuum Module was represented by a '
             'simulated instrument tool, because the installed Opentrons API exposes no vacuum control, and a deep-well '
             'plate stood in for the filter plate. All membrane values are simulation assumptions. The unchanged I6 '
             'downstream followed. Everything was simulated in Opentrons {ot} (apiLevel {api}).'),
    'I6-D': ('The Triton X-100 route (Nanomaterials 2022, 12, 3609) was planned on an Opentrons Flex as in I6-A, with '
             'stages at x{seed}, x{growth} and x{coating}. After growth the workflow paused, persisted its state and '
             'issued one human task: centrifugation at {rpm} rpm for {spin} min, borrowed from the surfactant-free CTAB '
             'route (adaptation), with {washes} washes (assumption) and resuspension in DI water. The rotor is unknown, so '
             'the speed is given in rpm, not RCF. A seeded simulated operator returned the result, which was validated '
             'before the workflow resumed. The unchanged I6 downstream followed. Everything, including the operator, was '
             'simulated in Opentrons {ot} (apiLevel {api}); no chemical outcome was measured.'),
}


def write_report(out=OUT, agent=None, reference=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    reg, deck = config.registry(), config.deck()
    pin = reg['simulator']
    ot, api = pin['opentrons_version'], str(deck['api_level'])
    md = ['# I6 variants (I6-A to I6-D): simulation report', '',
          '**Everything here is simulated.** No physical run took place, and nothing in this report claims a chemical '
          'outcome, nanostar morphology or SERS performance. The 2022 paper is not evidence for paper deposition or for '
          'microliter-scale synthesis; both are adaptations.', '',
          f'Family version `{reg["version"]}`. I6-A to I6-D run on an Opentrons Flex and are simulated with opentrons {ot} '
          f'at apiLevel {api}. The component ablations use opentrons 7.0.2 at apiLevel 2.15 (pinned `.venv/ot2-api-2.15-py310`). '
          'The previous I6 stays runnable as `I6_legacy` (OT-2, apiLevel 2.15) on its original simulator, the interpreter '
          'that runs `run_experiment_i.py`; its code is unchanged.', '']
    md += ['## Safety notes (human-facing)', ''] + [f'- {n}' for n in deck['safety_notes']] + ['']
    # (a) workflow tables
    md += ['## (a) Per-variant workflows', '',
           'Actor key: R = robot (Flex and its modules), A = agent (planning, validation, decisions), H = human '
           '(simulated operator), I = instrument (simulated Vacuum Module). Volumes are at the Section 5 reference scales; '
           'a session agent chooses its own scales inside each feasible window. Provenance: source_method, adaptation, '
           'assumption, user, verify.', '']
    comparison, points, designed = [], [], {}
    for name in config.VARIANT_NAMES:
        v = config.variant(name)
        rows, plans = workflow(name)
        designed[name] = plans
        auto = autonomy(rows)
        md += [f"### {name}: {v['title']}", '', '| Seg | Stage | Actor | Step | Ops | Provenance |', '|---|---|---|---|---|---|']
        md += [f"| {r['segment']} | {r['stage']} | {r['actor']} | {r['step']} | {r['ops'] if r['actor'] != 'A' else '-'} | {r['provenance']} |"
               for r in rows]
        md += ['', f"Design operations: R {auto['R']}, H {auto['H']}, I {auto['I']} physical; A {auto['A']} agent steps. "
                   f"Robot + instrument share of physical operations: {auto['automated_fraction']:.3f}.", '']
        adapt = adaptations(name)
        touch = sum(r['actor'] == 'H' and r['step'].startswith('Collect') for r in rows)
        comparison.append(dict(variant=name, chemistry=CHEMISTRY[v['method_card']], backend=v['backend'], who=WHO[v['backend']],
                               touchpoints=touch, automated=auto['automated_fraction'], adaptations=len(adapt),
                               evidence=f"{v['evidence_score']}: {v['evidence_basis']}", risk=v['main_risk']))
        points.append(dict(variant=name, autonomy_x=round(auto['automated_fraction'], 4), evidence_y=v['evidence_score'],
                           autonomy_basis='design workflow table', agent_measured_autonomy=PENDING))
    # (b) comparison
    md += ['## (b) Comparison', '',
           '| Variant | Chemistry | Purification backend | Human touchpoints | Automated fraction (design) | Adaptations | Evidence basis | Main risk |',
           '|---|---|---|---|---|---|---|---|']
    md += [f"| {c['variant']} | {c['chemistry']} | {c['backend']} ({c['who']}) | {c['touchpoints']} | {c['automated']:.3f} | "
           f"{c['adaptations']} | {c['evidence']} | {c['risk']} |" for c in comparison]
    md += ['', 'Adaptations count distinct deviations from the source: scope limits, omitted steps, non-scale adaptation '
               'flags, one scale-down per stage, and borrowed purification parameters. Evidence rubric: 4 established '
               'purified procedure; 3 direct published support for the purification decision; 2 depends on an unvalidated '
               'purification method; 1 most deviations from its source.', '']
    # (c) figure data
    with (out/'i6_variants_figure.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(points[0]))
        writer.writeheader()
        writer.writerows(points)
    figure(points, out/'i6_variants_figure.svg')
    md += ['## (c) Figure data: autonomy vs robustness/evidence', '',
           'x = robot + instrument share of physical operations from the design workflow tables (agent-measured autonomy '
           f'is {PENDING}); y = evidence rubric score. Data: `i6_variants_figure.csv`; figure: `i6_variants_figure.svg`.', '',
           '| Variant | Autonomy x (design) | Evidence y |', '|---|---|---|']
    md += [f"| {p['variant']} | {p['autonomy_x']:.3f} | {p['evidence_y']} |" for p in points]
    md += ['', '![Autonomy vs evidence](i6_variants_figure.svg)', '']
    # (d) methods
    md += ['## (d) Methods paragraphs', '']
    for name in config.VARIANT_NAMES:
        v = config.variant(name)
        sc = SCALES[v['method_card']]
        vac = vacuum_plan(designed[name]['growth']['total_ul'], designed[name]['coating']['steps'][0]['values']['ul'], deck)
        human = skills.schema('purification')['properties']['human']['properties']
        text = METHODS[name].format(seed=fmt(sc['seed']), growth=fmt(sc['growth']), coating=fmt(sc['coating']), ot=ot, api=api,
                                    wells=len(vac['wells']), plate=vac['filter_plate'], cycles=vac['wash_cycles'],
                                    rpm=human['rpm']['default'], spin=human['spin_minutes']['default'],
                                    washes=human['wash_cycles']['default'])
        md += [f'**{name}.** {text}', '']
    # (e) metrics
    table, has_agent = agent_table(agent)
    md += ['## (e) Section 8 metrics', '', '### Agent sessions', '',
           (f'Source: `{agent}`, agent sessions only.' if has_agent else
            f'Agent metrics are {PENDING}. This simulation laptop has no Vertex AI route, so no agent trial ran here.'), '',
           table, '', 'Command for the agent trials (work laptop with Vertex AI: `.env` has `LLM_PROVIDER=vertexai`, '
           '`GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`). The runner checks the active Python before the optional '
           f'Conda fallback. Override with `--flex-simulator-python` or `{pin["env_var"]}`. Same models and temperature 0 '
           'for every variant, 3 trials each:', '', '```powershell', AGENT_COMMAND, '```', '',
           '### Pipeline verification (reference_driver, not agent results)', '',
           'A scripted reference driver exercised the same tools, simulator and ledger offline for tests and smoke runs. '
           'These sessions are labelled `reference_driver` and are excluded from the agent metrics above.'
           + (f' Source: `{Path(reference).as_posix()}` (gitignored `r/`, on the machine that ran it).' if reference else ''), '',
           reference_table(reference), '']
    # (f) verify
    md += ['## (f) Open verify items', '', '| Item | Where | Note |', '|---|---|---|']
    md += [f"| {x['item']} | {x['where']} | {x['note']} |" for x in verify_items()]
    md += ['', '## Repository conflicts and how they were resolved', '',
           '- The repo had no `params.schema.json`, `validate.py` or `resolve_params` convention for skills. They were created '
           'for the I6 family only (`skills/i6/<skill>/`, `variants/resolve.py`); existing skills are unchanged.',
           '- The previous I6 ran on the OT-2. I6-A to I6-D were moved to the Flex (`configs/experiments/i6_variants/deck_flex.yaml`); '
           'the OT-2 version stays as `I6_legacy`.',
           f'- Simulator versions: I6-A to I6-D need opentrons {ot} at apiLevel {api}; the run script pins that interpreter and '
           'refuses any other release. The ablations keep opentrons 7.0.2 at apiLevel 2.15; I6_legacy keeps its original simulator.',
           '- The installed Opentrons API loads `vacuumModuleMilliporeV1` only in cutout A3, exposes no control methods, and '
           'breaks later labware loads. Vacuum filtration is therefore a simulated instrument tool.',
           '- **Simulation limitation:** the Vacuum Module and its filter plate are not in the simulated protocol. A '
           '`nest_96_wellplate_2ml_deep` in slot A3 stands in for the filter plate; vacuum passes appear only as protocol '
           'comments and instrument-tool records, and all filtration numbers come from the assumed membrane catalogue.',
           '- `skills/v5/liquid_handling.md` is written for the OT-2 P20 (4-20 uL), so it is not served to the Flex variants; '
           '`sample_traceability.md` is served unchanged.',
           '- The downstream dilution and deposition design is unchanged (control). On the Flex its 4 uL drops use the P50 '
           'in low-volume mode, because the P50 standard minimum is 5 uL.',
           '- `src/sers_engine` is a separate OT-2 P20 SERS engine. The variant code sits beside it, on the Experiment I / '
           'benchmark_v5 stack (ledger, tools, simulator harness, I6 downstream grammar); transfer chunking reuses '
           '`sers_engine.dilution.plan_transfer_chunks`.',
           '- The harness default is one trial; the variant runs use three, as the task specifies when no standard count exists.', '']
    (out/'I6_variants_report.md').write_text('\n'.join(md), encoding='utf-8')
    return out/'I6_variants_report.md'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--agent', type=Path, help='Experiment I collection with agent sessions')
    parser.add_argument('--reference', type=Path, help='Experiment I collection with reference_driver sessions')
    parser.add_argument('--output', type=Path, help='Defaults to paper/analysis for organized collections.')
    args = parser.parse_args(argv)
    folder = args.agent or args.reference
    root = report_root(folder) if folder else None
    default = root/'analysis' if root and root.name == 'paper' else OUT
    print(write_report(args.output or default, args.agent, args.reference))


if __name__ == '__main__':
    main()
