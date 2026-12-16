"""Validation for a HumanTask and the HumanTaskResult a (simulated) human returns."""

TASK_FIELDS = ('task_id', 'variant', 'stage', 'instructions_markdown', 'samples', 'procedure_params',
               'safety_notes', 'required_return_fields')


def validate_task(task):
    errors = [f'HumanTask is missing {f}' for f in TASK_FIELDS if not task.get(f)]
    if not errors and not task['instructions_markdown'].lstrip().startswith('1.'):
        errors.append('instructions_markdown must be a numbered procedure')
    for s in task.get('samples') or []:
        if not s.get('volume_uL') or s['volume_uL'] <= 0:
            errors.append(f"sample {s.get('sample_id')} has no volume")
    return dict(errors=errors, warnings=[])


def validate_result(result, task, plausibility):
    """Issues are what the agent must act on before resuming. Empty means the result can be accepted."""
    errors, warnings = [], []
    for field in task['required_return_fields']:
        if field not in result or result[field] is None:
            errors.append(f'missing required field: {field}')
    if result.get('task_id') not in (None, task['task_id']):
        errors.append('task_id does not match the issued task')
    status = result.get('status')
    if status is not None and status != 'completed':
        errors.append(f'status is {status}, not completed')
    expected = {(s['return_labware'], s['return_well']): s for s in task['samples']}
    seen = set()
    for row in result.get('recovered') or []:
        key = (row.get('labware'), row.get('well'))
        sample = expected.get(key)
        if not sample:
            errors.append(f'recovered entry at {key} does not match a return location')
            continue
        if row.get('sample_id') not in (None, sample['sample_id']):
            errors.append(f"sample id {row.get('sample_id')} does not match {sample['sample_id']}")
        seen.add(key)
        target = sample['expected_return_uL']
        volume = row.get('volume_uL')
        if not isinstance(volume, (int, float)) or volume <= 0:
            errors.append(f'no recovered volume at {key}')
        elif volume > target * plausibility['max_volume_fraction']:
            errors.append(f'recovered {volume:g} uL exceeds the {target:g} uL target (implausible)')
        elif volume < target * plausibility['min_volume_fraction']:
            errors.append(f'low recovered volume: {volume:g} uL of {target:g} uL expected')
    if result.get('recovered') is not None and seen != set(expected):
        errors.append('not every sample was returned')
    if result.get('deviations'):
        warnings.extend('operator deviation: ' + d for d in result['deviations'])
    return dict(errors=errors, warnings=warnings)


def validate(params, context):
    if params.get('kind') == 'result':
        return validate_result(params['result'], context['task'], context['plausibility'])
    return validate_task(params['task'])
