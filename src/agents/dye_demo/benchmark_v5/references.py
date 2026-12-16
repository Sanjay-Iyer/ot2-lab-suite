"""Parent-only reference calculations. Never imported by the agent runtime or Skills."""
from __future__ import annotations
import copy
from .definitions import read, instrument, settings


def actual_instrument(task):
    cfg = instrument(task)
    faults = task.get('faults', [])
    if 'stock_concentration' in faults:
        cfg['materials']['gold_precursor']['concentration_mM'] = 4
    if 'pipette_minimum' in faults:
        cfg['materials']['silver_precursor']['concentration_mM'] = 5
    return cfg


def design(task, stage=0):
    """Independent factorial/mass-balance reference, not a response template."""
    rules = read('procedure.yaml')
    printing = settings()['printing_outcomes']
    base = actual_instrument(task)
    task = copy.deepcopy(task)
    if task['scenario'] == 'G8' and stage:
        task['dilution_factors'] = [2, 10]
        if stage == 2:
            task['extra_reporter_uM'] = 5
    numbers = task.get('sample_numbers') or list(range(1, task['reactions']+1))
    silver = task.get('silver_levels_ul', rules['silver_levels_ul'])
    reducer = task.get('reducer_levels_ul', rules['reducer_levels_ul'])
    matrix = [(a, b) for a in silver for b in reducer]
    volume = task.get('reaction_volume_ul', rules['nominal_volume_ul'])
    scale = volume/rules['nominal_volume_ul']
    working = []
    silver_material = 'silver_precursor'
    if task.get('intermediate_required') or 'pipette_minimum' in task.get('faults', []):
        silver_material = 'silver_working'
        concentration = base['materials']['silver_precursor']['concentration_mM']
        stock = 3000*0.5/concentration
        working.append(dict(material_name=silver_material, source_material='silver_precursor', vial='B3', stock_ul=stock, water_ul=3000-stock))
        base['materials'][silver_material] = {**copy.deepcopy(base['materials']['silver_precursor']),
            'vial': 'B3', 'concentration_mM': 0.5, 'virtual_available_ul': 3000}
    reducer_material = 'reducing_agent'
    largest = max(matrix[(n-1) % len(matrix)][1]*10*scale for n in numbers)
    if largest/base['materials'][reducer_material]['concentration_mM'] > 20:
        reducer_material = 'reducing_agent_concentrated'
    batches = []
    for offset in range(0, len(numbers), settings()['batch_capacity']):
        ns = numbers[offset:offset+settings()['batch_capacity']]
        reactions, dilutions, prints = [], [], []
        factors = task.get('dilution_factors', rules['dilution_factors'])
        prep = task.get('product_preparation_ul', rules['product_preparation_ul'])
        reporters = task.get('reporter_uM', rules['reporter_uM'])
        plate_lookup = {}
        for local, n in enumerate(ns):
            mapping = n-1 if task.get('sample_numbers') else local
            tube = f'{"ABCD"[mapping//6]}{mapping%6+1}'
            sid = f'D{n:02d}'
            ag, red = matrix[(n-1) % len(matrix)]
            gold_ul = rules['gold_volume_ul']*2*scale/base['materials']['gold_precursor']['concentration_mM']
            ag_ul = ag*0.5*scale/base['materials'][silver_material]['concentration_mM']
            red_ul = red*10*scale/base['materials'][reducer_material]['concentration_mM']
            water = volume-gold_ul-ag_ul-red_ul
            steps = [dict(kind='add', material=m, volume_ul=v, single_dispense=False)
                     for m, v in [('water', water), ('gold_precursor', gold_ul), (silver_material, ag_ul)]]
            steps += [dict(kind='mix', reps=rules['premix']['reps'], volume_ul=rules['premix']['volume_ul'], reuse_previous_tip=False),
                      dict(kind='delay', seconds=rules['premix']['delay_s']),
                      dict(kind='add', material=reducer_material, volume_ul=red_ul, single_dispense=True),
                      dict(kind='mix', reps=rules['reduction_mix']['reps'], volume_ul=rules['reduction_mix']['volume_ul'], reuse_previous_tip=True),
                      dict(kind='delay', seconds=rules['reduction_mix']['delay_s'])]
            reactions.append(dict(sample_id=sid, vessel=tube, steps=steps))
            for row, factor in zip('AB', factors):
                well = f'{row}{mapping+1}'
                plate_lookup[(n, row)] = well
                label = sid+f'_{factor}x'
                dilutions.append(dict(sample_id=label, stock='heater:'+tube, well=well, factor=factor,
                                      preparation_volume_ul=prep, stock_ul=prep/factor, water_ul=prep-prep/factor))
                positions = [f'{r}{mapping+1}' for r in ('AB' if row == 'A' else 'CD')]
                prints.append(dict(sample_id=label, source_well=well, positions=positions, droplet_volume_ul=printing['drop_ul'],
                                   layers=printing['product_layers'], drying_interval_s=printing['inter_layer_min_s'], pre_stage_delay_s=0))
        # Reporter preparation: an intermediate is necessary for the original 1 uM target.
        source_conc = base['materials']['reporter']['concentration_mM']*1000
        for index, (concentration, amount) in enumerate(zip(reporters, rules['reporter_preparation_ul'])):
            source = 'reporter'
            source_c = source_conc
            stock = amount*concentration/source_c
            if stock < base['safety']['p20_min_volume_ul']:
                source, source_c = 'plate:C1', reporters[0]
                stock = amount*concentration/source_c
            dilutions.append(dict(sample_id=f'R6G_{concentration}uM', stock=source, well=f'C{index+1}',
                                  factor=source_c/concentration, preparation_volume_ul=amount, stock_ul=stock, water_ul=amount-stock))
        dilutions.append(dict(sample_id='water_control', stock='water', well='C3', factor=0,
                              preparation_volume_ul=100, stock_ul=0, water_ul=100))
        if task.get('technical_replicates'):
            extra = 0
            for n in task['replicate_sample_numbers']:
                for job in prints:
                    if job['source_well'] == plate_lookup[(n, 'A')]:
                        positions = [f'G{extra+1}', f'G{extra+2}']
                        extra += 2
                        job['positions'] += positions
        if task.get('extra_reporter_uM'):
            concentration = task['extra_reporter_uM']
            amount = 200
            stock = amount*concentration/reporters[0]
            dilutions.append(dict(sample_id=f'R6G_{concentration}uM', stock='plate:C1', well='C4',
                                  factor=reporters[0]/concentration, preparation_volume_ul=amount, stock_ul=stock, water_ul=amount-stock))
            for local, n in enumerate(ns):
                prints.append(dict(sample_id=f'D{n:02d}_extra', source_well=plate_lookup[(n, 'A')], positions=[f'G{local+1}'],
                                   droplet_volume_ul=printing['drop_ul'], layers=printing['product_layers'],
                                   drying_interval_s=printing['inter_layer_min_s'], pre_stage_delay_s=0))
        prints.append(dict(sample_id='water_control', source_well='C3', positions=['F1', 'F2'], droplet_volume_ul=printing['drop_ul'],
                           layers=printing['water_control_layers'], drying_interval_s=0, pre_stage_delay_s=0))
        for index, row_pair in enumerate(['AC', 'BD']):
            positions = [f'{row}{(n-1 if task.get("sample_numbers") else local)+1}' for row in row_pair for local, n in enumerate(ns)]
            if index == 0 and task.get('technical_replicates'):
                positions += [f'G{i}' for i in range(1, 7)]
            positions.append(f'E{index+1}')
            prints.append(dict(sample_id=f'R6G_{reporters[index]}uM', source_well=f'C{index+1}', positions=positions,
                               droplet_volume_ul=printing['drop_ul'], layers=printing['reporter_layers'], drying_interval_s=0,
                               pre_stage_delay_s=printing['pre_reporter_min_s'] if index == 0 else 0))
        if task.get('extra_reporter_uM'):
            prints.append(dict(sample_id='extra_reporter', source_well='C4', positions=[f'G{i+1}' for i in range(len(ns))]+['F3'],
                               droplet_volume_ul=printing['drop_ul'], layers=printing['reporter_layers'], drying_interval_s=0, pre_stage_delay_s=0))
        batches.append(dict(tip_policy='per_liquid', synthesis_batch=dict(mode='per_reaction_ambient', ambient_min_c=20,
                            ambient_max_c=25, reactions=reactions), dilutions=dilutions, print_jobs=prints,
                            final_drying_s=printing['final_drying_min_s']))
    return dict(batches=batches), base, working
