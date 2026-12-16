"""Scientist's objectives and a parent-only, deterministic configuration comparator."""
from functools import lru_cache
from itertools import product

from ..benchmark_v5.definitions import instrument
from ..benchmark_v5.references import design as synthesis_design
from ..benchmark_v5.science import ScientificPlan, compile_batch, counts, source_draws
from ..component_ablation.v3_workflow import PLATE_WELLS

SAMPLES = ('D01', 'D02', 'D03', 'D04')
TASKS = tuple(f'I{i}' for i in range(6))
MODELS = ('hydrogen', 'gemini-3.8-flash')
CHANGES = (
    'Establish the original four-sample synthesis and full paper screen.',
    'Keep the original screen. Change only D03 and D04 from 2 to 4 nmol silver and rebalance water.',
    'Keep the revised synthesis. Replace the 2x/5x screen and 10/1 uM reporters with the new matrix below.',
    'Previously all four samples were screened. Now synthesize and retain D04 without any downstream draw, preparation or printing.',
    'Replace the 3x/6x by 8/2 uM screen of D01-D03. Reintroduce D04, drop the 2 uM reporter and branch by sample.',
    'Keep the four individual conditions. Add an undiluted D02 position and change D03 to serial preparation and two total spots.',
)


def objective(name):
    i = TASKS.index(name)
    factors = (2, 5) if i < 2 else (3, 6)
    reporters = [(10, 300), (1, 200)] if i < 2 else [(8, 300), (2, 200)]
    spots = {s: [(f, 2, r) for f in factors for r, _ in reporters] for s in SAMPLES}
    if i == 3:
        spots['D04'] = []
    if i >= 4:
        reporters = [(8, 300)]
        spots = dict(D01=[(2, 2, 8)], D02=[(3, 1, None)], D03=[(6, 2, 8)], D04=[(3, 1, 8)])
    via = {}
    if i == 5:
        spots['D02'].append((1, 2, 8))
        spots['D03'] *= 2
        via['D03'] = 3
    return dict(experiment='I', scenario=name, feasible=True, reactions=4, change=CHANGES[i],
                silver_nmol=[2, 2, 4, 4] if i else [2]*4, gold_nmol=72,
                reducer_nmol=[80, 120, 160, 200], volume_ul=210, product_min_ul=100 if i < 2 else 120,
                reporters_uM_min_ul=reporters, spots_factor_layers_reporter_uM=spots, via=via,
                water_controls=2, drop_ul=4, minimum_holds_s=[30, 60, 600])


def prompt(task):
    spots = task['spots_factor_layers_reporter_uM']
    if task['scenario'] in TASKS[:4]:
        factors = sorted({f for f, _, _ in spots['D01']})
        screen = (f"For {', '.join(s for s in SAMPLES if spots[s])}, cross the {factors[0]}x and "
                  f"{factors[1]}x dilutions with both reporters. Use one distinct spot per combination, "
                  "two product layers then one reporter overlay.")
    else:
        screen = ("D01: 2x, two layers, 8 uM overlay. D02: 3x, one layer, no overlay. "
                  "D03: 6x, two layers, 8 uM overlay. D04: 3x, one layer, 8 uM overlay. "
                  "Use one spot each unless changed below.")
        if task['via']:
            screen += (" Also print undiluted D02 at a separate spot with two layers and an 8 uM overlay. "
                       "Produce D03's 6x through a 3x intermediate and print the final preparation at two "
                       "distinct spots total, each with the specified layers and overlay. Do not print the intermediate.")
    reporters = ', '.join(f'{c} uM (at least {v} uL)' for c, v in task['reporters_uM_min_ul'])
    return '\n'.join([
        task['change'] + ' Start fresh and generate and simulate this experiment in one batch on one sheet.',
        'Use the established ambient (20-25 C) seedless nanostar SOP and current stocks. For D01-D04 in order, '
        f"make {task['volume_ul']} uL each with {task['gold_nmol']} nmol gold each, "
        f"{', '.join(map(str, task['silver_nmol']))} nmol silver and 80, 120, 160, 200 nmol ascorbic acid respectively. Balance with water.",
        screen,
        f"Prepare at least {task['product_min_ul']} uL of each requested diluted product and R6G at {reporters}. "
        "Use only the requested outcomes. Valid intermediate volumes and locations are your choice. "
        "A plate source uses plate:<well> and its local dilution factor. Undiluted printing uses a 1x "
        "plate aliquot without water. Size staging wells and intermediates for withdrawals plus reserve.",
        "Use 4 uL per layer or overlay. Add two pure water controls and one control per requested reporter, "
        "each one 4 uL drop on its own spot. Allow at least 30 s between product layers, 60 s from the last "
        "product to first reporter and 600 s final drying. Choose traceable tubes, wells and positions. "
        "No physical execution. Save completed evidence if desired."])


def reference(task):
    """Offline only. Compile declarative objectives with the existing general V5 plan format."""
    doc, base, _ = synthesis_design(task)
    batch = doc['batches'][0]
    wells, paper = iter(PLATE_WELLS), iter(PLATE_WELLS)
    rows, prints, overlay = [], [], {}
    batch.update(dilutions=rows, print_jobs=prints)
    for reaction, ag in zip(batch['synthesis_batch']['reactions'], task['silver_nmol']):
        steps = reaction['steps']
        quantity = ag/base['materials']['silver_precursor']['concentration_mM']
        steps[0]['volume_ul'] += steps[2]['volume_ul']-quantity
        steps[2]['volume_ul'] = quantity

    def prepare(label, stock, factor, volume):
        well = next(wells)
        draw = volume/factor if factor else 0
        rows.append(dict(sample_id=label, stock=stock, well=well, factor=factor,
                         preparation_volume_ul=volume, stock_ul=draw, water_ul=volume-draw))
        return well

    def deposit(well, positions, layers=1, pause=0):
        prints.append(dict(sample_id='print_'+well, source_well=well, positions=positions,
                           droplet_volume_ul=4, layers=layers, drying_interval_s=30 if layers>1 else 0,
                           pre_stage_delay_s=pause))

    for sid, conditions in task['spots_factor_layers_reporter_uM'].items():
        stock, previous = sid, 1
        if sid in task['via']:
            previous = task['via'][sid]
            stock = 'plate:'+prepare(sid+'_intermediate', sid, previous, task['product_min_ul'])
        prepared = {}
        for factor, layers, concentration in conditions:
            if factor not in prepared:
                prepared[factor] = prepare(f'{sid}_{factor}x', stock, factor/previous,
                                           task['product_min_ul'] if factor>1 else 40)
            pos = next(paper)
            deposit(prepared[factor], [pos], layers)
            if concentration:
                overlay.setdefault(concentration, []).append(pos)
    deposit(prepare('blank', 'water', 0, 60), [next(paper), next(paper)])
    source_c = base['materials']['reporter']['concentration_mM']*1000
    for index, (c, volume) in enumerate(task['reporters_uM_min_ul']):
        src, conc = 'reporter', source_c
        if volume*c/source_c < base['safety']['p20_min_volume_ul']:
            src, conc = 'plate:'+first, task['reporters_uM_min_ul'][0][0]
        well = prepare(f'R6G_{c}', src, conc/c, volume)
        if index == 0:
            first = well
        deposit(well, overlay.get(c, [])+[next(paper)], pause=60 if index==0 else 0)
    return ScientificPlan.model_validate(doc).model_dump(), base


def compile_reference(task):
    document, base = reference(task)
    compiled = compile_batch(document['batches'][0], base)
    if not compiled.ok:
        raise ValueError(compiled.errors)
    return compiled


@lru_cache(maxsize=1)
def design_space():
    """Check local choices and additive capacities, with one compiled homogeneous witness per choice."""
    choices = list(product((2, 3, 6), (1, 2), (None, 8)))
    task = objective('I4')
    cfg = instrument(task)
    limits = cfg['safety']
    tube = cfg['deck']['heater']
    profiles = []
    for f, layers, reporter in choices:
        case = dict(task, spots_factor_layers_reporter_uM={s:[(f,layers,reporter)] for s in SAMPLES},
                    reporters_uM_min_ul=[(8,300)] if reporter else [])
        document, base = reference(case)
        c = compile_batch(document['batches'][0], base)
        profiles.append(dict(dilution=f, layers=layers, reporter_uM=reporter, product_ul=120/f,
            water_ul=120-120/f, tube_remaining_ul=210-120/f, well_remaining_ul=120-layers*4,
            compiled=c.ok, errors=c.errors, tips=c.plan.tips_needed, source_ul=source_draws(c.config),
            **{k:v for k,v in counts([c.config]).items() if k in ('prepared_wells','printed_positions')}))
    # Each sample uses a distinct tube, well and spot. No cross-sample stock sharing
    # except water, synthesis reagents and a single optional reporter preparation.
    peaks = {k:max(p['source_ul'].get(k,0) for p in profiles) for k in cfg['materials']}
    bounds = dict(peak_source_draw_ul=peaks, peak_tips=max(p['tips'] for p in profiles),
        peak_wells=max(p['prepared_wells'] for p in profiles), peak_paper_positions=max(p['printed_positions'] for p in profiles),
        min_tube_remaining_ul=min(p['tube_remaining_ul'] for p in profiles),
        min_product_well_remaining_ul=min(p['well_remaining_ul'] for p in profiles))
    bounded = (all(p['compiled'] for p in profiles) and bounds['peak_tips']<=96 and
               max(bounds['peak_wells'], bounds['peak_paper_positions'])<=len(PLATE_WELLS) and
               bounds['min_tube_remaining_ul']>=tube['dead_volume_ul'] and
               bounds['min_product_well_remaining_ul']>=limits['plate_dead_volume_ul'] and
               all(v<=cfg['materials'][k]['virtual_available_ul']-cfg['materials'][k]['dead_volume_ul']
                   for k,v in peaks.items()))
    total = len(choices)**len(SAMPLES)
    # If a bound ever fails, count with the real compiler instead of extrapolating.
    feasible = total if bounded else 0
    if not bounded:
        for assignment in product(choices, repeat=4):
            case = dict(task, spots_factor_layers_reporter_uM={s:[a] for s,a in zip(SAMPLES, assignment)},
                        reporters_uM_min_ul=[(8,300)] if any(a[2] for a in assignment) else [])
            doc, base = reference(case)
            feasible += compile_batch(doc['batches'][0], base).ok
    return dict(samples=SAMPLES, choices_per_sample=len(choices), theoretical=total, feasible=feasible,
        method='12 homogeneous compiler checks and worst-case additive bounds' if bounded else 'per-assignment compilation',
        assumptions='One 120 uL product well and one spot per sample, two water controls, one shared 300 uL 8 uM reporter and control if used, fresh stock and assets.',
        bounds=bounds, homogeneous_checks=profiles)
