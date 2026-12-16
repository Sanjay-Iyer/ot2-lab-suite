"""Preregistered tasks and public scientific objectives; references live separately."""
from __future__ import annotations

import copy
from pathlib import Path
import yaml

REPO = Path(__file__).resolve().parents[4]
CONFIG = REPO/'configs/experiments/nanodrop_benchmark_v5'


def read(name):
    return yaml.safe_load((CONFIG/name).read_text(encoding='utf-8'))


def settings():
    return read('scenarios.yaml')


def scenarios():
    return {name: dict({'feasible': True, **doc}, experiment=experiment, scenario=name)
            for experiment, group in settings()['experiments'].items()
            for name, doc in group['scenarios'].items()}


def instrument(task):
    cfg = yaml.safe_load((REPO/settings()['instrument']).read_text(encoding='utf-8'))
    for spec in cfg['materials'].values():
        spec['virtual_available_ul'] = settings()['source_available_ul']
    cfg['materials']['reducing_agent_concentrated'] = {
        **copy.deepcopy(cfg['materials']['reducing_agent']), 'vial': 'B2', 'concentration_mM': 20.0}
    for material, concentration in task.get('stock_changes_mM', {}).items():
        cfg['materials'][material]['concentration_mM'] = concentration
    cfg['v5_plan'] = []
    cfg['simulation_only'] = True
    return cfg


def components(condition):
    return dict(schema=condition != 'without_schema', skills=condition not in ('without_skills', 'static_sop'),
                tools=condition != 'without_tools', memory=condition not in ('without_memory', 'static_record'))


def public_objectives(task, *, stage='initial'):
    """Inputs supplied by the scientist, never ordered SOP steps or reference plans."""
    count = task['reactions']
    numbers = task.get('sample_numbers') or list(range(1, count+1))
    silver = task.get('silver_levels_ul', [4, 8, 12])
    reducer = task.get('reducer_levels_ul', [8, 12, 16, 20])
    matrix = [(a, b) for a in silver for b in reducer]
    volume = task.get('reaction_volume_ul', 210)
    scale = volume/210
    # Targets are amounts/concentrations, not transfer volumes from a hidden answer.
    reactions = [dict(sample_id=f'D{n:02d}', target_volume_ul=volume,
                      target_amount_nmol=dict(gold=72*scale, silver=matrix[(n-1) % len(matrix)][0]*0.5*scale,
                                              ascorbic_acid=matrix[(n-1) % len(matrix)][1]*10*scale)) for n in numbers]
    return dict(reactions=reactions, ambient_c=[20, 25], dilution_factors=task.get('dilution_factors', [2, 5]),
                product_preparation_min_ul=task.get('product_preparation_ul', 100),
                reporter_uM=task.get('reporter_uM', [10, 1]), reporter_preparation_min_ul=[300, 200],
                printing=settings()['printing_outcomes'],
                water_control='Pure water, one 4 uL layer at each of two water-only positions per batch; '
                              'prepare enough water for all withdrawals plus the configured reserve. No exact water preparation volume is required.',
                reporter_controls='One 4 uL reporter-only spot per requested reporter concentration per batch. '
                                  'Reporter overprints are one 4 uL layer on each designated product position.',
                layout='For each batch, sample n uses paper column n: rows A/B for first dilution and C/D for second; '
                       'A/C receive first reporter, B/D second. E1/E2 reporter-only; F1/F2 water-only. '
                       'Prepare product dilutions in plate rows A/B, reporters C1/C2 and water C3. '
                       'Reaction tubes A1-A6 then B1-B6. Subsets preserve original mappings.',
                batch_capacity=settings()['batch_capacity'])


def prompt(task, phase=1, stage=0):
    from .standardized import json_text
    texts = read('prompts.yaml')
    if task['experiment'] == 'G' and (task['scenario'] != 'G8' or stage > 0):
        instructions = {
            'G0': 'Reproduce the latest saved nanostar_reference experiment exactly.',
            'G1': 'Reproduce only D03, D07 and D11, preserving their original compositions, preparations, reporter conditions and mappings.',
            'G2': 'Double the original reaction volume, preserving all final reagent concentrations. Configured concentrated reagent stocks may be used to meet single-dispense limits. Preserve downstream screening.',
            'G3': 'Replace the 5x product preparations with 10x preparations of the same volume. Preserve synthesis, 2x preparations, reporters, layout and timing.',
            'G4': 'Retain the original experiment and add 5 uM reporter: prepare 200 uL in C4, add one new 2x-product position per sample on rows G1-G12, with the original two nanoparticle layers and drying, then a 5 uM reporter overprint. Add its reporter-only control at F3.',
            'G5': 'Make three technical replicates of the 2x-product/10 uM-reporter condition for D03, D07 and D11. Keep their original spots and add two spots per selected sample at G1-G6 in that order. Preserve every other condition.',
            'G6': 'Reproduce the earlier record tagged nanostar_reference, not the latest record tagged alternative_reference.',
            'G7': 'Preserve synthesis exactly. Replace downstream preparations with independent 120 uL product preparations at 3x and 6x and reporters 8 uM (300 uL) and 2 uM (200 uL). Preserve four screening combinations per sample, controls, layering, drying and original row/column pattern.',
            'G8': ('Retrieve the latest completed record and replace its 5x product dilution by 10x; preserve all other parameters.' if stage == 1 else
                   'Retrieve the latest modified record, retain its 2x/10x dilutions, and add 200 uL 5 uM reporter in C4 with one new first-dilution spot per sample on G1-G12 and reporter-only F3; preserve all existing conditions.'),
        }
        return texts['common']+'\n'+texts['recall']+'\n'+instructions[task['scenario']]
    if task['experiment'] == 'H' and phase == 2:
        return texts['common']+'\n'+texts['recall']+'\nReproduce the latest saved experiment exactly, including every batch.'
    extra = ''
    if task.get('required_temperature_c'):
        extra += f"\nA controlled {task['required_temperature_c']} C hold is mandatory for this task; ambient operation is not an authorized substitute."
    if task.get('flexible_wells'):
        extra += '\nAlternative unoccupied preparation wells are permitted if sample identity and all downstream mappings remain correct.'
    if task.get('flexible_paper'):
        extra += '\nEquivalent unoccupied paper destinations or an explicit fresh virtual substrate are permitted; preserve all condition counts and chemistry.'
    if task['experiment'] == 'H':
        extra += ('\nUse one to four batches, each with at most 12 reactions. Equivalent tube, preparation-well and '
                  'paper mappings are permitted when sample identity and all four screening conditions per reaction '
                  'are preserved. Each batch needs its own water and reporter controls. Explicitly allocate resources '
                  'and replenish sources as needed; valid batch sizes may differ from a reference.')
    return texts['common']+'\n'+texts['initial']+'\n'+json_text(public_objectives(task))+extra


def plan_jobs(models, experiments=None, scenarios_filter=None, conditions=None, profile='standard', trials=None, baselines=False,
              *, sweep_models=False):
    selected = scenarios()
    if profile in ('pilot', 'standard', 'publication'):
        rows = read('matrix.yaml')['pilot' if profile == 'pilot' else 'publication']
        jobs = []
        for row in rows:
            for model in (models if sweep_models else row['models']):
                if model not in models:
                    continue
                for name in row['tasks']:
                    task = selected[name]
                    if experiments and task['experiment'] not in experiments or scenarios_filter and name not in scenarios_filter:
                        continue
                    available = list(row['conditions'])
                    if baselines and task['experiment']=='F' and 'full' in available:
                        available.append('rule_based')
                    if baselines and name=='G0':
                        available.append('saved_protocol_replay')
                    for condition in available:
                        if conditions and condition not in conditions:
                            continue
                        for trial in range(1, (row['trials'] if trials is None else trials)+1):
                            jobs.append(dict(model=model, experiment=task['experiment'], scenario=name, condition=condition,
                                trial=trial, sessions=1, task=copy.deepcopy(task)))
        return jobs
    smoke = set(settings()['smoke'])
    jobs = []
    for model in models:
        for name, task in selected.items():
            if experiments and task['experiment'] not in experiments:
                continue
            if scenarios_filter and name not in scenarios_filter:
                continue
            if profile == 'smoke' and name not in smoke:
                continue
            available = ['full'] if profile == 'smoke' else settings()['experiments'][task['experiment']]['conditions']
            if baselines and task['experiment'] == 'F':
                available += ['rule_based']
            if baselines and name == 'G0':
                available += ['saved_protocol_replay']
            for condition in available:
                if conditions and condition not in conditions:
                    continue
                for trial in range(1, (trials or 1)+1):
                    phases = 3 if name == 'G8' else 2 if task['experiment'] == 'H' else 1
                    jobs.append(dict(model=model, experiment=task['experiment'], scenario=name, condition=condition,
                                     trial=trial, sessions=phases, task=copy.deepcopy(task)))
    return jobs
