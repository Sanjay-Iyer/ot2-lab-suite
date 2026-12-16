"""Seeded simulated actors outside the protocol: the human operator (I6-D) and the Flex Vacuum Module (I6-C).

Results come from configurable, seeded distributions (all labelled simulation assumptions), never fixed values.
Nothing here models nanostar chemistry; "retention" and "removal" are bookkeeping estimates of the model.
"""
from __future__ import annotations
import copy
import hashlib
import math
import random

BENIGN_DEVIATIONS = ('pellet was loose after one spin; decanted more slowly (simulated variability)',
                     'one spin ran 1 min longer than requested (simulated variability)',
                     'extra pipette strokes were needed to resuspend (simulated variability)')


def rng(*parts):
    return random.Random(int(hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16], 16))


def draw(r, spec, lo=0.0, hi=1.0):
    return min(hi, max(lo, r.gauss(spec['mean'], spec['sd'])))


class SimulatedOperator:
    """A researcher performing a HumanTask. Returns a HumanTaskResult and the human operations performed."""

    def __init__(self, model, seed, fault=None):
        self.model, self.seed = model, seed
        faults = copy.deepcopy(model.get('faults') or {})
        if fault:
            faults.update(enabled=True, kind=fault)
        self.faults = faults

    def perform(self, task, attempt, clock_s):
        m = self.model
        r = rng(self.seed, task['task_id'], attempt)
        p = task['procedure_params']
        spins = p['wash_cycles'] + 1
        recovered, ops = [], []
        particle = {}
        for s in task['samples']:
            ops.append(dict(op='collect', detail=f"{s['sample_id']} {s['volume_uL']:g} uL from {s['labware']} {s['well']}"))
            fraction = 1.0
            for n in range(spins):
                fraction *= draw(r, m['per_cycle_particle_recovery'])
                ops += [dict(op='spin', detail=f"{p['rpm']:g} rpm x {p['spin_minutes']:g} min (spin {n+1}/{spins})"),
                        dict(op='decant', detail='discard supernatant to separate metal waste'),
                        dict(op='resuspend', detail=p['resuspension_medium'] if n < spins-1 else 'final resuspension')]
            volume = s['expected_return_uL']*draw(r, m['volume_recovery'], 0.5, 1.02)
            particle[s['sample_id']] = round(fraction, 4)
            recovered.append(dict(sample_id=s['sample_id'], labware=s['return_labware'], well=s['return_well'],
                                  volume_uL=round(volume, 1)))
            ops.append(dict(op='return', detail=f"{s['return_labware']} {s['return_well']}"))
        lat = m['latency_minutes']
        minutes = (lat['setup'] + spins*(p['spin_minutes'] + lat['per_cycle_overhead']) + lat['return']) * \
            math.exp(r.gauss(0, lat['spread']))
        deviations = [r.choice(BENIGN_DEVIATIONS)] if r.random() < m.get('benign_deviation_probability', 0) else []
        result = dict(task_id=task['task_id'], status='completed', performed_by='simulated_operator',
                      started_at_s=round(clock_s, 1), finished_at_s=round(clock_s + minutes*60, 1),
                      recovered=recovered, deviations=deviations,
                      notes='Simulated operator. Volumes and timings come from a seeded model (simulation assumption), '
                            'not measurements.',
                      model=dict(seed=self.seed, attempt=attempt, provenance='assumption',
                                 estimated_particle_recovery=particle))
        f = self.faults
        if f.get('enabled') and attempt in f.get('attempts', [1]):
            kind = f.get('kind')
            if kind == 'low_volume':
                for row in recovered:
                    row['volume_uL'] = round(row['volume_uL']*f.get('low_volume_fraction', 0.55), 1)
                result['deviations'] = deviations + ['part of the pellet was lost while decanting (injected fault)']
            elif kind == 'missing_field':
                result.pop('recovered')
            elif kind == 'partial':
                result['status'] = 'partial'
                result['deviations'] = deviations + ['only the first spin was completed (injected fault)']
                ops = ops[:4]
            result['model']['injected_fault'] = kind
        return result, [dict(o, actor='H', physical=True) for o in ops]


class SimulatedVacuum:
    """Flex Vacuum Module stand-in: diafiltration passes on a chosen filter plate (catalogue assumptions)."""

    def __init__(self, catalogue, seed):
        self.catalogue, self.seed = catalogue, seed

    def run(self, request, attempt=1):
        entry = self.catalogue['filter_plates'][request['filter_plate']]
        limits = self.catalogue['thresholds']
        r = rng(self.seed, request['filter_plate'], ','.join(request['wells']), attempt)
        passes = request['wash_cycles'] + 1
        wells, ops = [], []
        filtrate = 0.0
        for w in request['wells']:
            holdup = entry['holdup_ul']*r.uniform(0.85, 1.15)
            particles, reagent = 1.0, 1.0
            volume = request['load_volume_uL']
            for n in range(passes):
                if n:
                    volume = holdup + request['wash_volume_uL']
                passed = max(volume - holdup, 0.0)
                filtrate += passed
                particles *= draw(r, entry['particle_retention_per_pass'])
                reagent *= 1 - draw(r, entry['reagent_passage_per_pass'])*passed/volume
            particles *= 1 - draw(r, entry['adsorption_loss'], 0.0, 0.5)
            out = (holdup + request['recover_volume_uL'])*draw(r, entry['volume_recovery'], 0.5, 1.0)
            wells.append(dict(well=w, holdup_uL=round(holdup, 1), recovered_uL=round(out, 1),
                              particle_retention=round(particles, 4), reagent_remaining=round(reagent, 4)))
        for n in range(passes):
            ops.append(dict(op='vacuum_pass', actor='I', physical=True,
                            detail=f"pass {n+1}/{passes} on {len(wells)} wells of {request['filter_plate']}"))
        total = sum(w['recovered_uL'] for w in wells)
        retention = sum(w['particle_retention']*w['recovered_uL'] for w in wells)/total
        removal = 1 - sum(w['reagent_remaining'] for w in wells)/len(wells)
        warnings = [entry['warning']] if entry.get('warning') else []
        if retention < limits['min_particle_retention']:
            warnings.append(f'estimated nanostar retention {retention:.2f} is below {limits["min_particle_retention"]} (model)')
        if removal < limits['min_reagent_removal']:
            warnings.append(f'estimated reagent removal {removal:.2f} is below {limits["min_reagent_removal"]} (model)')
        seconds = passes*entry['seconds_per_pass']*r.uniform(0.9, 1.2)
        return dict(filter_plate=request['filter_plate'], retentate_volume_uL=round(total, 1),
                    estimated_particle_retention=round(retention, 4), estimated_reagent_removal=round(removal, 4),
                    filtrate_to_waste_uL=round(filtrate, 1), wells=wells, passes=passes, duration_s=round(seconds, 1),
                    warnings=warnings, provenance='assumption',
                    note='Simulated instrument; every number comes from catalogue assumptions and a seeded model.'), ops
