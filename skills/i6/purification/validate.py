"""Validation for the purification stage and its backend parameters."""
import re

WELL = re.compile(r'^[A-H](?:[1-9]|1[0-2])$')


def predicted(entry, cycles):
    """Catalogue-mean prediction used for planning warnings (simulation assumption, not a measurement)."""
    passes = cycles + 1
    retention = entry['particle_retention_per_pass']['mean'] ** passes * (1 - entry['adsorption_loss']['mean'])
    removal = 1 - (1 - entry['reagent_passage_per_pass']['mean']) ** passes
    return retention, removal


def validate(params, context):
    errors, warnings = [], []
    backend = params.get('backend')
    if backend not in ('none', 'vacuum_membrane', 'human_centrifuge'):
        return dict(errors=['backend must be none, vacuum_membrane or human_centrifuge'], warnings=[])
    if context.get('variant_backend') and backend != context['variant_backend']:
        errors.append(f"this variant uses backend {context['variant_backend']}, not {backend}")
    available = context.get('source_available_ul')
    minimum = context['min_transfer_ul']
    if backend == 'none':
        if not (params.get('reason') or '').strip():
            errors.append('a no-op purification still needs a recorded reason')
    elif backend == 'vacuum_membrane':
        v = params.get('vacuum') or {}
        catalogue = context['catalogue']
        entry = catalogue.get(v.get('filter_plate'))
        if not entry:
            errors.append('choose filter_plate from the membrane catalogue: ' + ', '.join(catalogue))
            return dict(errors=errors, warnings=warnings)
        wells = v.get('wells') or []
        if not wells or len(set(wells)) != len(wells) or not all(WELL.match(w) for w in wells):
            errors.append('wells must be distinct 96-well names')
        load = v.get('load_volume_ul') or 0
        cap = min(entry['max_load_ul'], context['filter_capacity_ul'])
        for key in ('load_volume_ul', 'wash_volume_ul', 'recover_volume_ul'):
            value = v.get(key) or 0
            if value > cap + 1e-6:
                errors.append(f'{key} {value:g} uL exceeds the {cap:g} uL per-well capacity of {v["filter_plate"]}')
            if value < minimum - 1e-9:
                errors.append(f'{key} {value:g} uL is below the {minimum:g} uL minimum transfer')
        if available is not None and load * len(wells) > available + 1e-6:
            errors.append(f'loading {load * len(wells):g} uL needs more than the {available:g} uL available above reserve')
        cycles = v.get('wash_cycles', 0)
        if not isinstance(cycles, int) or cycles < 0:
            errors.append('wash_cycles must be a non-negative integer')
        else:
            retention, removal = predicted(entry, cycles)
            limits = context['thresholds']
            if entry.get('warning'):
                warnings.append(entry['warning'])
            if retention < limits['min_particle_retention']:
                warnings.append(f'predicted nanostar retention {retention:.2f} is below {limits["min_particle_retention"]} (model assumption)')
            if removal < limits['min_reagent_removal']:
                warnings.append(f'predicted reagent removal {removal:.2f} is below {limits["min_reagent_removal"]} (model assumption)')
        pool = v.get('pool_into') or {}
        if not pool.get('zone') or not pool.get('well'):
            errors.append('pool_into needs a zone and well for the pooled retentate')
    else:
        h = params.get('human') or {}
        if not h.get('samples'):
            errors.append('list the samples the operator must purify')
        for key in ('rpm', 'spin_minutes'):
            if not isinstance(h.get(key), (int, float)) or h[key] <= 0:
                errors.append(key + ' must be positive')
        if not isinstance(h.get('wash_cycles'), int) or h['wash_cycles'] < 1:
            errors.append('wash_cycles must be a positive integer')
        if not (h.get('resuspension_medium') or '').strip():
            errors.append('name the resuspension medium')
        ret = h.get('return_to') or {}
        if not ret.get('zone') or not ret.get('well'):
            errors.append('return_to needs a zone and well for the purified dispersion')
        if h.get('rotor', 'unknown') == 'unknown':
            warnings.append('rotor unknown: the spin speed is stated in rpm, not RCF')
    return dict(errors=errors, warnings=warnings)
