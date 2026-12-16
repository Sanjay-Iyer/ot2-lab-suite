"""Validation for a temperature hold against the module's range."""


def validate(params, context):
    errors, warnings = [], []
    zone = context['zone']
    setpoint = params.get('setpoint_c')
    kind = 'heater_shaker' if zone.get('can_shake') else 'temperature_module'
    if setpoint == 'off':
        if kind != 'heater_shaker':
            warnings.append('a Temperature Module set to off holds no temperature')
    elif not isinstance(setpoint, (int, float)):
        errors.append('setpoint_c must be a number or "off"')
    else:
        if setpoint < zone['min_c'] or setpoint > zone['max_c']:
            errors.append(f"{setpoint:g} C is outside the {zone['min_c']}-{zone['max_c']} C range of {params['module']}")
        if kind == 'heater_shaker' and setpoint < context['ambient_c']:
            errors.append('the Heater-Shaker cannot cool below ambient; use a Temperature Module')
    if params.get('hold_s', 0) < 0:
        errors.append('hold_s must be non-negative')
    if params.get('pipette_mix') and context.get('fill_ul', 0) <= 0:
        errors.append('pipette mixing needs liquid in the vessel')
    return dict(errors=errors, warnings=warnings)
