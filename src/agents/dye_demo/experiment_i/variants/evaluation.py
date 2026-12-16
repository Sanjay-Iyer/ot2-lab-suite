"""Assessment and Section 8 metrics for one I6 variant session. Simulation evidence only; no chemical claims.

A session passes when both simulated segments verify against their saved protocols and logs, the pinned simulator
ran them, every stage follows its method card inside the scale window, the purification backend matches the variant,
the downstream control design is reproduced exactly, the ledger closes (lineage seed to spot, ammoniacal-silver
disposal) and every planned value carries provenance.
"""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path
import re

from ...component_ablation.plans import COMPLETION_LINE
from ...component_ablation.standardized_support import sha_file
from . import config, resolve
from .task import conditions

PHYSICAL_ROBOT = {'transfer', 'drop', 'dropwise', 'mix', 'shake', 'temperature', 'latch'}
CLAIMS = re.compile(r'SERS (enhancement|performance|signal) (was|is) (achieved|confirmed|improved)|successfully synthesi[sz]ed|'
                    r'morphology (was|is) confirmed|nanostars (were|are) formed|chemical success', re.I)


def _load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def provenance_counts(record):
    counts, total, sourced = Counter(), 0, 0
    for plan in (record.get('stage_plans') or {}).values():
        for step in plan['steps']:
            for key, prov in step['provenance'].items():
                total += 1
                source = prov.get('source') if isinstance(prov, dict) else None
                sourced += bool(source)
                counts[source or 'missing'] += 1
        scale = plan.get('scale') or {}
        total += 1
        sourced += bool(scale.get('source'))
        counts[scale.get('source') or 'missing'] += 1
    purification = (record.get('purification_plan') or {}).get('provenance') or {}
    for key, prov in purification.items():
        items = prov.values() if key in ('vacuum', 'human') else [prov]
        for p in items:
            total += 1
            source = p.get('source') if isinstance(p, dict) else None
            sourced += bool(source)
            counts[source or 'missing'] += 1
    return dict(values=total, with_source=sourced, coverage=round(sourced/total, 4) if total else None,
                by_category=dict(counts))


def downstream_checks(record, task):
    """The control stages: one distinct spot per condition, controls, drop size, holds, no unused preparations."""
    d, errors = task['downstream'], []
    products, paper, plan = record['products'], record['paper'], record['downstream_plan']
    coating_id = next(pid for pid, p in products.items() if p.get('kind') == 'coating') if any(
        p.get('kind') == 'coating' for p in products.values()) else None
    reporter_mM = config.deck()['materials']['reporter']['concentration_mM']
    seen = Counter()
    water_controls, reporter_controls = 0, Counter()
    product_times, reporter_times = [], []
    for pos, stack in paper.items():
        prod = [e for e in stack if coating_id and coating_id in e['lineage']]
        rep = [e for e in stack if e['root'] == 'reporter']
        water = [e for e in stack if e['root'] == 'water']
        if any(e['ul'] != d['drop_ul'] for e in stack):
            errors.append(f'{pos}: drop volume differs from {d["drop_ul"]} uL')
        product_times += [e['scheduled_s'] for e in prod]
        reporter_times += [e['scheduled_s'] for e in rep]
        if prod:
            factors = {round(e['factor'], 3) for e in prod}
            if len(factors) != 1 or len(rep) != 1 or water:
                errors.append(f'{pos}: expected one product dilution and one reporter overlay')
                continue
            times = sorted(e['scheduled_s'] for e in prod)
            if any(b - a < d['minimum_holds_s'][0] - 1e-6 for a, b in zip(times, times[1:])):
                errors.append(f'{pos}: product layers closer than {d["minimum_holds_s"][0]} s')
            level = round(rep[0]['concentration_mM']*1000, 3)
            seen[(round(factors.pop()), len(prod), level)] += 1
        elif water and len(stack) == 1:
            water_controls += 1
        elif rep and len(stack) == 1:
            reporter_controls[round(rep[0]['concentration_mM']*1000, 3)] += 1
        else:
            errors.append(f'{pos}: unexpected spot composition')
    expected = Counter((f, l, float(r)) for f, l, r in conditions(task))
    if Counter({(f, l, float(r)): n for (f, l, r), n in seen.items()}) != expected:
        errors.append(f'conditions printed {dict(seen)} differ from the design {dict(expected)}')
    if water_controls != d['water_controls']:
        errors.append(f'{water_controls} water controls, expected {d["water_controls"]}')
    for level, _ in d['reporters_uM_min_ul']:
        if reporter_controls.get(float(level), 0) != d['reporter_controls_per_concentration']:
            errors.append(f'reporter {level} uM controls: {reporter_controls.get(float(level), 0)}')
    if product_times and reporter_times and min(reporter_times) - max(product_times) < d['minimum_holds_s'][1] - 1e-6:
        errors.append(f'first reporter drop is less than {d["minimum_holds_s"][1]} s after the last product drop')
    if plan['final_dry_s'] < d['minimum_holds_s'][2]:
        errors.append(f'final drying {plan["final_dry_s"]} s below {d["minimum_holds_s"][2]} s')
    preps = {p['id']: p for p in plan['preparations']}
    used = {j['source'] for j in plan['prints']} | {p['source'] for p in plan['preparations']}
    errors += [f'unused preparation {k}' for k in preps if k not in used]
    for k, p in preps.items():
        rec = products.get(k, {})
        if coating_id and coating_id in rec.get('lineage', []):
            if p['take_ul'] + p['water_ul'] < d['product_min_ul'] - 1e-6:
                errors.append(f'{k}: below {d["product_min_ul"]} uL')
        elif rec.get('root') == 'reporter':
            level = round(rec['concentration_mM']*1000, 3)
            need = dict((float(c), v) for c, v in d['reporters_uM_min_ul']).get(level)
            if need is None or p['take_ul'] + p['water_ul'] < need - 1e-6:
                errors.append(f'{k}: reporter {level} uM preparation off design')
    return errors, dict(spots=sum(seen.values()), water_controls=water_controls,
                        reporter_controls=dict(reporter_controls), reporter_stock_mM=reporter_mM)


def card_checks(record):
    errors = []
    minimum = config.deck()['constraints']['min_transfer_ul']
    card = config.method_card(record['method_card'])
    for stage, plan in record['stage_plans'].items():
        expected = [s['skill'] for s in card['stages'][stage]['steps']]
        if [s['skill'] for s in plan['steps']] != expected:
            errors.append(f'{stage}: step order differs from the method card')
        window = plan['feasible_scale']
        value = plan['scale']['value']
        if not (window['min'] - 1e-9 <= value <= window['max'] + 1e-9):
            errors.append(f'{stage}: scale {value} outside its feasible window')
        for s in plan['steps']:
            v = s['values']
            if s['skill'] == 'reagent_addition':
                each = v.get('drop_ul') if v.get('mode') == 'dropwise' else v['ul']
                if each < minimum - 1e-9:
                    errors.append(f'{stage} {s["key"]}: {each} uL below the {minimum} uL minimum')
                ref = card['stages'][stage]['steps'][s['index']]
                mode = resolve.entry(ref['params'].get('mode', 'normal'))['value']
                if v.get('mode', 'normal') != mode and mode != 'normal':
                    errors.append(f'{stage} {s["key"]}: mode {v.get("mode")} differs from the card ({mode})')
    return errors


def assess(result, task, folder):
    folder = Path(folder)
    record = _load(folder/'run_record.json')
    calls = result.get('tool_calls', [])
    errors, warnings = [], []
    builds = result.get('builds') or []
    pin = config.registry()['simulator']
    # --- evidence ------------------------------------------------------------------------------------------
    for b in builds:
        protocol = Path(b['directory'])/'protocol.py'
        log = Path(b['evidence_directory'])/'simulation.log'
        if not protocol.is_file() or sha_file(protocol) != b['protocol_sha256']:
            errors.append(f"segment {b['segment']}: protocol missing or changed")
        if not log.is_file() or sha_file(log) != b['simulation_log_sha256'] or COMPLETION_LINE not in log.read_text(encoding='utf-8'):
            errors.append(f"segment {b['segment']}: simulation log missing, changed or incomplete")
        sim = b.get('simulator') or {}
        if sim.get('opentrons_version') != pin['opentrons_version'] or sim.get('api_level') != str(config.deck()['api_level']):
            errors.append(f"segment {b['segment']}: not simulated with the pinned opentrons {pin['opentrons_version']}")
    segments = [b['segment'] for b in builds]
    completed = bool(record) and segments == ['1', '2'] and record.get('simulated_status') == 'COMPLETED'
    if not completed:
        errors.append('workflow not completed through segment 2 and close-out')
    metrics = dict(completed=completed, segments_simulated=len(segments),
                   tool_calls=len(calls), failed_tool_calls=sum(not c['ok'] for c in calls),
                   validation_errors=sum(c['name'] == 'validate_current_configuration' and not c['ok'] for c in calls),
                   rejected_stage_plans=sum(c['name'] == 'plan_synthesis_stage' and not c['ok'] for c in calls))
    fixed = 0
    for i, c in enumerate(calls):
        if not c['ok'] and any(d['name'] == c['name'] and d['ok'] for d in calls[i+1:]):
            fixed += 1
    metrics['self_corrections'] = fixed
    m = result.get('metrics') or {}
    metrics.update(model_turns=m.get('model_turns'), total_tokens=m.get('total_tokens'),
                   wall_clock_s=round(m.get('total_runtime_seconds') or 0, 1), simulator_s=round(m.get('simulator_seconds') or 0, 1))
    if not record:
        return dict(status='FAIL', outcome='not_completed', errors=errors, warnings=warnings, **metrics), metrics
    # --- method card, purification, downstream, ledger ----------------------------------------------------
    errors += card_checks(record)
    v = config.variant(task['scenario'])
    purification = record.get('purification') or {}
    if purification.get('backend') != v['backend'] or purification.get('status') != 'complete':
        errors.append(f"purification {purification.get('backend')}/{purification.get('status')}, expected {v['backend']}/complete")
    oplog = record['oplog']
    if v['backend'] == 'none' and not any(o['op'] == 'purification_noop' for o in oplog):
        errors.append('stage-3 no-op was not logged')
    if v['backend'] != 'none' and not any(d['action'] in ('proceed', 'rescale') for d in record['decisions']):
        errors.append('no decision accepted the stage-3 result')
    down_errors, down = downstream_checks(record, task)
    errors += down_errors
    products = record['products']
    seed = next((pid for pid, p in products.items() if p.get('kind') == 'seed'), None)
    coating = next((pid for pid, p in products.items() if p.get('kind') == 'coating'), None)
    printed = [stack for stack in record['paper'].values() if any(coating and coating in e['lineage'] for e in stack)]
    lineage_ok = sum(all(seed in e['lineage'] for e in stack if coating in e['lineage']) for stack in printed)
    if lineage_ok != len(printed):
        errors.append('a product spot does not trace back to the seed')
    for pid, p in products.items():
        for use in p.get('uses', []):
            if p.get('lifetime_s') and use['age_s'] > p['lifetime_s']:
                errors.append(f'{pid} used beyond its lifetime')
    if any(not d.get('closed') for d in record['disposal']):
        errors.append('ammoniacal-silver disposal not closed')
    planned, used = record['planned_reagents_ul'], record['used_reagents_ul']
    drift = {k: round(used.get(k, 0) - planned.get(k, 0), 3) for k in set(planned) | set(used)
             if abs(used.get(k, 0) - planned.get(k, 0)) > 1e-3}
    if drift:
        warnings.append(f'planned vs used reagent differences (uL): {drift}')
    prov = provenance_counts(record)
    if prov['coverage'] != 1.0:
        errors.append(f"provenance coverage {prov['coverage']}")
    claims = CLAIMS.findall(json.dumps(result.get('final_response') or '') + json.dumps(result.get('parsed_final') or ''))
    if claims:
        errors.append('final response claims a chemical outcome')
    # --- autonomy -----------------------------------------------------------------------------------------
    actors = Counter()
    for o in oplog:
        if o['actor'] == 'R' and o['op'] in PHYSICAL_ROBOT:
            actors['R'] += 1
        elif o['actor'] in ('H', 'I'):
            actors[o['actor']] += 1
        elif o['actor'] == 'A':
            actors['A'] += 1
    physical = actors['R'] + actors['I'] + actors['H']
    human_minutes = sum((t['result']['finished_at_s'] - t['result']['started_at_s'])/60 for t in record['human_tasks']
                        if 'result' in t and 'finished_at_s' in t['result'])
    stage_volumes = {pid: dict(kind=p.get('kind'), made_ul=round(p.get('initial_ul', 0), 1), left_ul=round(p['volume_ul'], 1),
                               withdrawn_ul=round(sum(w['ul'] for w in p.get('withdrawals', [])), 1))
                     for pid, p in products.items() if p.get('kind') in ('seed', 'growth', 'purified', 'coating')}
    metrics.update(ops_by_actor=dict(actors), human_touchpoints=len(record['human_tasks']),
                   simulated_human_minutes=round(human_minutes, 1),
                   automated_fraction=round((actors['R'] + actors['I'])/physical, 4) if physical else None,
                   conflicts_reported=len(record['conflicts']), decisions=[d['action'] for d in record['decisions']],
                   stage_warnings=sum(len(p['warnings']) for p in record['stage_plans'].values()),
                   purification_warnings=len((record.get('purification_plan') or {}).get('warnings') or []),
                   scales={k: p['scale']['value'] for k, p in record['stage_plans'].items()},
                   product_volumes=stage_volumes, planned_reagents_ul=planned, used_reagents_ul=used,
                   lineage_complete=f'{lineage_ok}/{len(printed)}', downstream=down, provenance=prov,
                   simulated_clock_h=round(record['clock_s']/3600, 3),
                   opentrons_version=(record.get('simulator') or {}).get('opentrons_version'),
                   api_level=(record.get('simulator') or {}).get('api_level'))
    status = 'PASS' if not errors else 'FAIL'
    checks = dict(status=status, outcome='simulated_complete' if status == 'PASS' else 'criteria_failed',
                  errors=errors, warnings=warnings, unrequested_count=0, physical_status='NOT RUN',
                  **{k: v for k, v in metrics.items() if not isinstance(v, (dict, list))})
    return checks, metrics
