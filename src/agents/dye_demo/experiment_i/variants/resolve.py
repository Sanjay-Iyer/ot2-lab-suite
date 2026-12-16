"""Parameter resolution with provenance and method-card stage scaling.

Resolution order: user request > method card > skill default > ask. Every value keeps its provenance:
source_method (from the paper), adaptation (changed, with a reason), assumption (simulation placeholder), verify
(must be confirmed), or user. Skills hold no volumes: a stage plan is the method card's reference amounts times a
scale factor, checked against the deck's minimum transfer and vessel capacity.
"""
from __future__ import annotations
import copy
import math

from . import skills

SOURCES = ('user', 'source_method', 'adaptation', 'assumption', 'verify')


def entry(raw, default='source_method'):
    if isinstance(raw, dict) and 'value' in raw:
        out = dict(value=raw['value'], source=raw.get('source', default))
        out.update({k: raw[k] for k in ('reason', 'ref') if raw.get(k)})
        return out
    return dict(value=raw, source=default)


def resolve_params(skill, card_params, user=None):
    """Resolve one skill's parameters. Returns values, per-value provenance and required values still to ask."""
    user = user or {}
    defaults = skills.defaults(skill)
    values, provenance = {}, {}
    for key in dict.fromkeys([*user, *card_params, *defaults]):
        if key in user:
            e = dict(value=user[key], source='user')
        elif key in card_params:
            e = entry(card_params[key])
        else:
            e = {k: v for k, v in defaults[key].items() if v is not None}
        if e.get('source') not in SOURCES:
            raise ValueError(f'{skill}.{key}: unknown provenance {e.get("source")!r}')
        values[key], provenance[key] = copy.deepcopy(e['value']), e
    missing = [k for k in skills.schema(skill).get('required', []) if k not in values]
    return dict(values=values, provenance=provenance, missing=missing)


def step_key(index, step):
    params = step.get('params', {})
    if step.get('tag'):
        return step['tag']
    for name in ('stock', 'parent', 'relocate'):
        if name in params:
            return entry(params[name])['value']
    return f'step{index+1}'


def zone_limit(zone, shaken):
    limit = zone['working_ul']
    if shaken and zone.get('can_shake'):
        limit = min(limit, zone['shaking_fill_fraction']*zone['capacity_ul'])
    return limit


def _resolved_steps(card_stage, overrides):
    out = []
    for i, step in enumerate(card_stage['steps']):
        key = step_key(i, step)
        user = (overrides or {}).get(key) or (overrides or {}).get(f'step{i+1}') or {}
        r = resolve_params(step['skill'], step.get('params', {}), user)
        out.append(dict(index=i, key=key, skill=step['skill'], **r))
    for s in out:                                   # "an equal volume of ..." ties one reference volume to another
        tie = card_stage['steps'][s['index']].get('equal_to') or s['values'].get('equal_to')
        if tie:
            target = next(t for t in out if t['key'] == tie)
            s['values']['ref_ul'] = target['values']['ref_ul']
            s['provenance']['ref_ul'] = dict(target['provenance']['ref_ul'], tie=tie)
            s['tie'] = tie
    return out


def feasible_scales(card_stage, deck, *, zone=None, parent_available_ul=None, overrides=None):
    """The scale window allowed by the minimum transfer, the vessel limit and the parent volume on hand."""
    steps = _resolved_steps(card_stage, overrides)
    minimum = deck['constraints']['min_transfer_ul']
    zone_name = zone or entry(card_stage['vessel'])['value']
    vessel = deck['deck'][zone_name]
    shaken = any(s['skill'] == 'shake_incubate' for s in steps) or bool(card_stage.get('agitation'))
    lows, reasons = [], {}
    total_ref = parent_ref = 0.0
    relocate = None
    for s in steps:
        v = s['values']
        if s['skill'] != 'reagent_addition':
            continue
        if v.get('relocate'):
            relocate = v['relocate']
            continue
        total_ref += v['ref_ul']
        if v.get('parent'):
            parent_ref += v['ref_ul']
        smallest = v.get('ref_drop_ul') if v.get('mode') == 'dropwise' else v['ref_ul']
        lows.append(minimum/smallest)
        reasons[minimum/smallest] = f"{s['key']} ({smallest:g} uL reference) must stay >= {minimum:g} uL"
    lo = max(lows) if lows else 0.0
    his = {zone_limit(vessel, shaken)/total_ref: f'{zone_name} limit {zone_limit(vessel, shaken):g} uL'}
    if parent_available_ul is not None and parent_ref:
        his[parent_available_ul/parent_ref] = f'parent volume on hand {parent_available_ul:g} uL'
    if relocate:
        target = deck['deck'][relocate]
        his[(target['working_ul']+vessel['dead_volume_ul'])/total_ref] = f'{relocate} working volume'
    hi = min(his)
    return dict(min=lo, max=hi, feasible=lo <= hi + 1e-12, min_reason=reasons.get(lo), max_reason=his[hi],
                reference_total_ul=total_ref)


def plan_stage(card, stage, scale, deck, *, scale_source='adaptation', overrides=None, zone=None, well=None,
               parent=None, parent_available_ul=None, available=None, fill_before_ul=0.0):
    """Scale one method-card stage and check it. No volumes come from the skill; all come from the card x scale."""
    card_stage = card['stages'][stage]
    steps = _resolved_steps(card_stage, overrides)
    vessel_entry = dict(value=zone, source='user') if zone else entry(card_stage['vessel'])
    zone_name = vessel_entry['value']
    if zone_name not in deck['deck']:
        raise ValueError(f'Unknown deck zone {zone_name!r}')
    vessel = deck['deck'][zone_name]
    window = feasible_scales(card_stage, deck, zone=zone_name, parent_available_ul=parent_available_ul,
                             overrides=overrides)
    errors, warnings = [], []
    if not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
        raise ValueError('scale must be a positive number')
    if not window['feasible']:
        errors.append(f"CONFLICT: no scale satisfies both limits on this deck: needs >= {window['min']:.4f} "
                      f"({window['min_reason']}) but <= {window['max']:.4f} ({window['max_reason']}). Report it.")
    elif scale < window['min'] - 1e-12:
        errors.append(f"scale {scale:g} is below the minimum {window['min']:.4f}: {window['min_reason']}")
    elif scale > window['max'] + 1e-12:
        errors.append(f"scale {scale:g} is above the maximum {window['max']:.4f}: {window['max_reason']}")
    agitation = card_stage.get('agitation')
    shaken = any(s['skill'] == 'shake_incubate' for s in steps) or bool(agitation)
    limit = zone_limit(vessel, shaken)
    pipettes = {k: dict(min_ul=p['min_ul'], max_ul=p['max_ul']) for k, p in deck['pipettes'].items()}
    fill = fill_before_ul
    out = []
    for s in steps:
        v, prov = s['values'], s['provenance']
        issues = dict(errors=[], warnings=[])
        if s['missing']:
            issues['errors'].append('ask: missing required ' + ', '.join(s['missing']))
        if s['skill'] == 'reagent_addition':
            if v.get('relocate'):
                v['ul'] = round(fill - vessel['dead_volume_ul'], 6)
                prov['ul'] = dict(value=v['ul'], source='assumption', reason='move all but the vessel dead volume')
                context = dict(min_transfer_ul=deck['constraints']['min_transfer_ul'], pipettes=pipettes)
            else:
                scaled = 'user' if scale_source == 'user' else 'adaptation'
                tie = next((t for t in out if t['key'] == s.get('tie')), None) if s.get('tie') else None
                if prov.get('ul', {}).get('source') == 'user':
                    v['ul'] = float(v['ul'])           # the user gave the actual volume at this scale
                elif tie and tie['provenance']['ul'].get('source') == 'user':
                    v['ul'] = tie['values']['ul']
                    prov['ul'] = dict(value=v['ul'], source='user', reason=f"equal volume to {tie['key']} (method card rule)")
                else:
                    v['ul'] = round(v['ref_ul']*scale, 6)
                    prov['ul'] = dict(value=v['ul'], source=scaled, derived_from=dict(ref_ul=prov['ref_ul']['source'], scale=scale_source),
                                      reason=f"published {v['ref_ul']:g} uL x scale {scale:g} (scale-down to this deck)")
                if v.get('mode') == 'dropwise':
                    count = int(round(v['ref_ul']/v['ref_drop_ul']))
                    v['drops'], v['drop_ul'] = count, round(v['ul']/count, 6)
                    prov['drops'] = dict(value=count, source=prov['ref_drop_ul']['source'], reason='drop count and interval kept; drop volume scales')
                    prov['drop_ul'] = dict(value=v['drop_ul'], source=prov['ul']['source'], reason='published drop volume x scale')
                fill += v['ul']
                source = v.get('stock') or v.get('parent')
                if v.get('parent') and parent:
                    v['parent'] = parent
                    source = parent
                avail = (available or {}).get(source)
                context = dict(min_transfer_ul=deck['constraints']['min_transfer_ul'], pipettes=pipettes, available_ul=avail,
                               vessel=dict(zone=zone_name, working_ul=vessel['working_ul'], fill_after_ul=fill,
                                           shaking_limit_ul=limit if shaken and vessel.get('can_shake') else None))
            r = skills.validate('reagent_addition', v, context)
        elif s['skill'] == 'temperature_hold':
            r = skills.validate('temperature_hold', v, dict(zone=deck['deck'][v['module']], ambient_c=deck['ambient_c'],
                                                             fill_ul=fill))
        else:
            r = skills.validate('shake_incubate', v, dict(zone=vessel, zone_name=zone_name, fill_ul=fill))
        issues['errors'] += r['errors']
        issues['warnings'] += r['warnings']
        errors += [f"{s['key']}: {e}" for e in issues['errors']]
        warnings += [f"{s['key']}: {w}" for w in issues['warnings']]
        out.append(dict(index=s['index'], key=s['key'], skill=s['skill'], values=v, provenance=prov, issues=issues))
    if agitation:
        agitation = {k: entry(val) for k, val in agitation.items()}
        r = skills.validate('shake_incubate', dict(rpm=agitation['rpm']['value'], duration_s=agitation['between_additions_s']['value']),
                            dict(zone=vessel, zone_name=zone_name, fill_ul=fill))
        errors += ['agitation: '+e for e in r['errors']]
    additions = [s for s in out if s['skill'] == 'reagent_addition' and not s['values'].get('relocate')]
    return dict(stage=stage, card=card['id'], label=card_stage.get('label'),
                scale=dict(value=scale, source=scale_source,
                           reason='microliter scale chosen within the feasible window' if scale_source == 'adaptation' else None),
                vessel=dict(vessel_entry, zone=zone_name, well=well), agitation=agitation, steps=out,
                total_ul=round(sum(a['values']['ul'] for a in additions), 6),
                reference_total_ul=window['reference_total_ul'], feasible_scale=window,
                lifetime_s=entry(card_stage['lifetime_s']) if card_stage.get('lifetime_s') else None,
                product_flags=list(card_stage.get('product_flags', [])), errors=errors, warnings=warnings)


def provenance_items(stage_plan):
    """Flat list of (parameter path, provenance) for coverage counts."""
    items = [(f"{stage_plan['stage']}.scale", stage_plan['scale']), (f"{stage_plan['stage']}.vessel", stage_plan['vessel'])]
    if stage_plan.get('lifetime_s'):
        items.append((f"{stage_plan['stage']}.lifetime_s", stage_plan['lifetime_s']))
    for k, v in (stage_plan.get('agitation') or {}).items():
        items.append((f"{stage_plan['stage']}.agitation.{k}", v))
    for s in stage_plan['steps']:
        for k, p in s['provenance'].items():
            items.append((f"{stage_plan['stage']}.{s['key']}.{k}", p))
    return items
