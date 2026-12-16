"""Validation for one scaled reagent addition. Pure function: params + deck context -> errors/warnings."""


def validate(params, context):
    errors, warnings = [], []
    minimum = context['min_transfer_ul']
    pipettes = context['pipettes']
    largest = max(p['max_ul'] for p in pipettes.values())
    small = min(p['max_ul'] for p in pipettes.values())
    ul = params.get('ul')
    if params.get('relocate'):
        if ul is not None and ul < minimum:
            errors.append(f'relocation of {ul:g} uL is below the {minimum:g} uL minimum transfer')
        return dict(errors=errors, warnings=warnings)
    if not (params.get('stock') or params.get('parent')):
        errors.append('an addition needs a stock or a parent product')
    if ul is None or ul <= 0:
        errors.append('addition volume missing')
        return dict(errors=errors, warnings=warnings)
    mode = params.get('mode', 'normal')
    if mode == 'dropwise':
        drop, count = params.get('drop_ul'), params.get('drops')
        if not drop or not count or count < 2:
            errors.append('dropwise addition needs a drop volume and at least two drops')
        else:
            if drop < minimum - 1e-9:
                errors.append(f'drop of {drop:g} uL is below the {minimum:g} uL minimum transfer')
            if drop > small:
                warnings.append(f'drop of {drop:g} uL exceeds the small pipette; the 1000 uL pipette is less precise')
            if abs(drop * count - ul) > 1e-6:
                errors.append('drops x drop volume must equal the addition volume')
        if params.get('drop_interval_s') is None or params['drop_interval_s'] < 0:
            errors.append('dropwise addition needs a non-negative drop interval')
    elif ul < minimum - 1e-9:
        errors.append(f'{ul:g} uL is below the {minimum:g} uL minimum transfer')
    if mode == 'rapid' and ul > largest:
        errors.append(f'rapid addition of {ul:g} uL does not fit one dispense (max {largest:g} uL)')
    vessel = context.get('vessel') or {}
    if vessel:
        fill = vessel['fill_after_ul']
        if fill > vessel['working_ul'] + 1e-6:
            errors.append(f"vessel {vessel['zone']} would hold {fill:g} uL, above its {vessel['working_ul']:g} uL working volume")
        limit = vessel.get('shaking_limit_ul')
        if limit and fill > limit + 1e-6:
            errors.append(f"vessel {vessel['zone']} would hold {fill:g} uL, above the {limit:g} uL shaking headroom limit")
    available = context.get('available_ul')
    if available is not None and ul > available + 1e-6:
        errors.append(f'only {available:g} uL of the source is available above its reserve')
    return dict(errors=errors, warnings=warnings)
