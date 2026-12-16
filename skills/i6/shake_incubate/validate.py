"""Validation for a shake/incubate step against the Heater-Shaker limits."""


def validate(params, context):
    errors, warnings = [], []
    zone = context['zone']
    if not zone.get('can_shake'):
        errors.append(f"{context['zone_name']} cannot shake; use pipette mixing on a Temperature Module")
        return dict(errors=errors, warnings=warnings)
    rpm = params.get('rpm')
    if not isinstance(rpm, (int, float)) or not zone['min_rpm'] <= rpm <= zone['max_rpm']:
        errors.append(f"shake speed {rpm} rpm is outside {zone['min_rpm']}-{zone['max_rpm']} rpm")
    if params.get('duration_s', 0) < 0:
        errors.append('duration_s must be non-negative')
    heat = params.get('heater_c', 'off')
    if heat != 'off':
        if not isinstance(heat, (int, float)) or not zone['min_c'] <= heat <= zone['max_c']:
            errors.append(f"heater setpoint {heat} C is outside {zone['min_c']}-{zone['max_c']} C")
    fill, capacity = context.get('fill_ul', 0), zone['capacity_ul']
    limit = zone.get('shaking_fill_fraction', 1) * capacity
    if fill > limit + 1e-6:
        errors.append(f'{fill:g} uL exceeds the {limit:g} uL shaking headroom limit')
    if fill <= 0:
        warnings.append('shaking an empty well')
    return dict(errors=errors, warnings=warnings)
